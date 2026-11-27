"""macOS dialogs and notifications, driven through ``osascript``.

Values (paths, book names, messages) are always passed as ``argv`` to an
``on run argv`` handler, never spliced into AppleScript source, so names with
quotes or backslashes can't break — or inject into — the script.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from loguru import logger

from book_dir_org.models import ROLE_ORDER, Role
from book_dir_org.status_panel import ROLE_LABELS, build_payload, show_panel, status_text

OSASCRIPT = "/usr/bin/osascript"
APP_TITLE = "Organize Book"
USER_CANCELED = "-128"


class UI(Protocol):
    """What the workflow needs from the user interface (faked in tests)."""

    def choose_files(self, directory: Path, prompt: str) -> list[Path] | None:
        """Let the user pick files; ``None`` if they cancel."""
        ...

    def ask_text(self, prompt: str, default: str) -> str | None:
        """Ask for a line of text; ``None`` if they cancel."""
        ...

    def alert(self, message: str, detail: str, buttons: Sequence[str]) -> str | None:
        """Show an alert and return the clicked button; ``None`` if canceled."""
        ...

    def show_status(self, book_name: str, folder: Path, missing: Sequence[Role]) -> None:
        """Tell the user which of the book's files the folder has and lacks."""
        ...


def run_applescript(script: str, *args: str) -> str | None:
    """Run ``script`` with ``args`` as ``argv``.

    Returns:
        Stripped stdout, or ``None`` if the user canceled.

    Raises:
        RuntimeError: If ``osascript`` fails for any other reason.
    """
    result = subprocess.run(
        [OSASCRIPT, "-", *args], input=script, capture_output=True, text=True, check=False
    )
    if result.returncode == 0:
        return result.stdout.rstrip("\n")
    if USER_CANCELED in result.stderr:
        return None
    raise RuntimeError(f"osascript failed: {result.stderr.strip()}")


_CHOOSE_FILES = """
on run argv
    activate
    set chosen to choose file with prompt (item 2 of argv) ¬
        default location (POSIX file (item 1 of argv)) ¬
        with multiple selections allowed
    set out to ""
    repeat with f in chosen
        set out to out & POSIX path of f & linefeed
    end repeat
    return out
end run
"""

_ASK_TEXT = """
on run argv
    activate
    set reply to display dialog (item 1 of argv) default answer (item 2 of argv) ¬
        with title (item 3 of argv) buttons {"Cancel", "OK"} ¬
        default button "OK" cancel button "Cancel"
    return text returned of reply
end run
"""

_ALERT = """
on run argv
    activate
    set btns to items 3 thru -1 of argv
    set reply to display alert (item 1 of argv) message (item 2 of argv) ¬
        buttons btns default button (last item of btns)
    return button returned of reply
end run
"""

_NOTIFY = """
on run argv
    display notification (item 1 of argv) with title (item 2 of argv) subtitle (item 3 of argv)
end run
"""

_FINDER_FOLDER = """
tell application "Finder"
    if (count of Finder windows) > 0 then
        return POSIX path of (target of front Finder window as alias)
    end if
    return POSIX path of (insertion location as alias)
end tell
"""


class MacUI:
    """Real :class:`UI` built on AppleScript's Standard Additions."""

    def choose_files(self, directory: Path, prompt: str) -> list[Path] | None:
        """Show the standard open panel in ``directory`` with multi-select."""
        out = run_applescript(_CHOOSE_FILES, str(directory), prompt)
        if out is None:
            return None
        return [Path(line) for line in out.splitlines() if line.strip()]

    def ask_text(self, prompt: str, default: str) -> str | None:
        """Show a text-entry dialog pre-filled with ``default``."""
        return run_applescript(_ASK_TEXT, prompt, default, APP_TITLE)

    def alert(self, message: str, detail: str, buttons: Sequence[str]) -> str | None:
        """Show an alert; the last button is the default."""
        return run_applescript(_ALERT, message, detail, *buttons)

    def show_status(self, book_name: str, folder: Path, missing: Sequence[Role]) -> None:
        """Show the visual status card, or a text notification if it can't launch."""
        if show_panel(build_payload(book_name, folder, missing)):
            return
        title, subtitle = status_text(book_name, missing)
        message = (
            "Still missing: " + ", ".join(ROLE_LABELS[r].lower() for r in ROLE_ORDER if r in missing) + "."
            if missing
            else subtitle
        )
        self.notify(message, subtitle=title)

    def notify(self, message: str, subtitle: str = "") -> None:
        """Post a notification; failures are logged, never raised."""
        try:
            run_applescript(_NOTIFY, message, APP_TITLE, subtitle)
        except RuntimeError as exc:
            logger.warning("Notification failed: {}", exc)


def finder_current_folder() -> Path | None:
    """Return the folder shown in the frontmost Finder window, if Finder will say."""
    try:
        out = run_applescript(_FINDER_FOLDER)
    except RuntimeError as exc:
        logger.warning("Couldn’t ask Finder for its current folder: {}", exc)
        return None
    return Path(out) if out else None
