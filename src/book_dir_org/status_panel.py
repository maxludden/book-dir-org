"""Show the result as a visual status card (the native ``book-status-panel`` helper).

The helper is a small SwiftUI app compiled from ``panel/BookStatusPanel.swift``
by ``install-quick-action.sh``. It draws one tile per file role: completed
tiles in a calm gradient, missing ones with a vibrant outline. When the helper
isn't available, callers fall back to a plain text notification built by
:func:`status_text`.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Collection
from pathlib import Path
from typing import Any

from loguru import logger

from book_dir_org.models import ROLE_ORDER, Role

PANEL_ENV = "BOOK_DIR_ORG_PANEL"
"""Environment variable that overrides the helper's path."""

DEFAULT_PANEL = Path(__file__).resolve().parents[2] / ".build" / "book-status-panel"
"""Where the installer builds the helper (project root, editable install)."""

ROLE_LABELS: dict[Role, str] = {
    Role.EBOOK: "Ebook",
    Role.EBOOK_COVER: "Ebook Cover",
    Role.AUDIOBOOK: "Audiobook",
    Role.AUDIOBOOK_COVER: "Audiobook Cover",
    Role.READALOUD: "Readaloud",
}


def panel_binary() -> Path | None:
    """Return the helper executable, or ``None`` if it isn't built."""
    candidate = Path(os.environ.get(PANEL_ENV, DEFAULT_PANEL)).expanduser()
    return candidate if candidate.is_file() and os.access(candidate, os.X_OK) else None


def status_text(book_name: str, missing: Collection[Role]) -> tuple[str, str]:
    """Return ``(title, subtitle)`` describing the folder's completeness."""
    total = len(ROLE_ORDER)
    if not missing:
        return "Book organized", f"“{book_name}” has all {total} files."
    return "Book folder incomplete", f"“{book_name}” is missing {len(missing)} of {total} files."


def build_payload(book_name: str, folder: Path | None, missing: Collection[Role]) -> dict[str, Any]:
    """Build the JSON payload the helper expects.

    Args:
        book_name: The book's name, shown in the subtitle.
        folder: The book folder, revealed in Finder when the card is clicked.
        missing: Roles with no file in the folder.

    Returns:
        A JSON-serialisable dict with one item per role in :data:`ROLE_ORDER`.
    """
    title, subtitle = status_text(book_name, missing)
    return {
        "title": title,
        "subtitle": subtitle,
        "folder": str(folder) if folder else None,
        "complete": not missing,
        "items": [
            {"role": role.name.lower(), "label": ROLE_LABELS[role], "present": role not in missing}
            for role in ROLE_ORDER
        ],
    }


def show_panel(payload: dict[str, Any], binary: Path | None = None) -> bool:
    """Launch the helper detached, so the Quick Action can finish immediately.

    Returns:
        ``True`` if the helper was started, ``False`` if it's missing or failed to launch.
    """
    binary = binary or panel_binary()
    if binary is None:
        logger.info("Status panel helper not built; falling back to a notification")
        return False
    try:
        subprocess.Popen(
            [str(binary), "--payload", json.dumps(payload)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # outlive this process; don't hold Automator's pipes
        )
    except OSError as exc:
        logger.warning("Could not launch status panel {}: {}", binary, exc)
        return False
    return True
