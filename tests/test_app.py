"""End-to-end tests of the Quick Action flow with a scripted fake UI."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from book_dir_org.app import CHOOSE_AGAIN, resolve_current_dir, run
from book_dir_org.models import Role
from tests.conftest import write_png, write_sized

BOOK = "The Primal Hunter 1"
EXPECTED = sorted(
    [
        f"{BOOK}.epub",
        f"{BOOK}.m4b",
        f"{BOOK} (readaloud).epub",
        f"{BOOK} cover.jpg",
        f"{BOOK} audiobook cover.png",
    ]
)


@dataclass
class FakeUI:
    """Replays scripted answers and records what was shown."""

    selections: list[list[Path] | None] = field(default_factory=list)
    texts: list[str | None] = field(default_factory=list)
    buttons: list[str | None] = field(default_factory=list)
    alerts: list[tuple[str, str]] = field(default_factory=list)
    statuses: list[tuple[str, Path, list[Role]]] = field(default_factory=list)
    asked: list[tuple[str, str]] = field(default_factory=list)

    def choose_files(self, directory: Path, prompt: str) -> list[Path] | None:
        """Return the next scripted selection."""
        return self.selections.pop(0)

    def ask_text(self, prompt: str, default: str) -> str | None:
        """Record the prompt and return the next scripted answer."""
        self.asked.append((prompt, default))
        return self.texts.pop(0)

    def alert(self, message: str, detail: str, buttons: Sequence[str]) -> str | None:
        """Record the alert and return the next scripted button (default: last)."""
        self.alerts.append((message, detail))
        return self.buttons.pop(0) if self.buttons else buttons[-1]

    def show_status(self, book_name: str, folder: Path, missing: Sequence[Role]) -> None:
        """Record the status report."""
        self.statuses.append((book_name, folder, list(missing)))


def test_complete_book(tmp_path: Path, book_files: dict[str, Path]) -> None:
    """A full valid set lands in a book folder inside the current folder with every file renamed."""
    ui = FakeUI(selections=[list(book_files.values())])
    assert run([book_files["ebook"]], ui) == 0
    assert sorted(p.name for p in (tmp_path / "incoming" / BOOK).iterdir()) == EXPECTED
    assert ui.statuses == [(BOOK, tmp_path / "incoming" / BOOK, [])]
    assert ui.asked == []  # name was parsed confidently


def test_partial_book_reports_missing(tmp_path: Path, book_files: dict[str, Path]) -> None:
    """The status report lists the roles the folder still lacks."""
    ui = FakeUI(selections=[[book_files["ebook"], book_files["audiobook"]]])
    assert run([book_files["ebook"]], ui) == 0
    assert ui.statuses[0][2] == [Role.EBOOK_COVER, Role.AUDIOBOOK_COVER, Role.READALOUD]


def test_invalid_selection_reprompts(tmp_path: Path, book_files: dict[str, Path]) -> None:
    """An invalid pick is explained and the chooser opens again."""
    junk = write_sized(tmp_path / "incoming" / "notes.txt", 5)
    ui = FakeUI(selections=[[junk], [book_files["audiobook"]]], buttons=[CHOOSE_AGAIN])
    assert run([junk], ui) == 0
    assert "notes.txt" in ui.alerts[0][1]
    assert (tmp_path / "incoming" / BOOK / f"{BOOK}.m4b").exists()


def test_cancel_chooser_does_nothing(tmp_path: Path, book_files: dict[str, Path]) -> None:
    """Cancelling the chooser creates and moves nothing."""
    ui = FakeUI(selections=[None])
    assert run([book_files["ebook"]], ui) == 0
    assert not (tmp_path / "incoming" / BOOK).exists()
    assert ui.statuses == []


def test_ambiguous_name_prompts_with_best_guess(tmp_path: Path) -> None:
    """Disagreeing filenames trigger the name prompt, pre-filled with the guess."""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    audio = write_sized(incoming / "Dune.m4b", 10)
    cover = write_png(incoming / "IMG_0001.png", 10, 10)
    ui = FakeUI(selections=[[audio, cover]], texts=["Dune: Messiah"])
    assert run([audio], ui) == 0
    assert ui.asked[0][1] == "Dune"
    assert sorted(p.name for p in (incoming / "Dune - Messiah").iterdir()) == [
        "Dune - Messiah audiobook cover.png",
        "Dune - Messiah.m4b",
    ]


def test_cancel_name_prompt_moves_nothing(tmp_path: Path) -> None:
    """Cancelling the name prompt leaves the files in place."""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    cover = write_png(incoming / "cover.png", 10, 10)
    ui = FakeUI(selections=[[cover]], texts=[None])
    assert run([cover], ui) == 0
    assert cover.exists()


def test_conflict_aborts_before_moving(tmp_path: Path, book_files: dict[str, Path]) -> None:
    """An existing target file aborts the run before anything moves."""
    (tmp_path / "incoming" / BOOK).mkdir()
    write_sized(tmp_path / "incoming" / BOOK / f"{BOOK}.epub", 1)
    ui = FakeUI(selections=[list(book_files.values())])
    assert run([book_files["ebook"]], ui) == 1
    assert ui.alerts[0][0] == "Nothing was moved"
    assert all(p.exists() for p in book_files.values())


def test_selected_mode_and_dry_run(tmp_path: Path, book_files: dict[str, Path]) -> None:
    """--selected skips the chooser and --dry-run moves nothing."""
    ui = FakeUI()
    assert run(list(book_files.values()), ui, selected=True, dry_run=True) == 0
    assert not (tmp_path / "incoming" / BOOK).exists()
    assert all(p.exists() for p in book_files.values())


def test_name_override(tmp_path: Path, book_files: dict[str, Path]) -> None:
    """An explicit name bypasses guessing."""
    ui = FakeUI()
    assert run([book_files["audiobook"]], ui, selected=True, name="Primal Hunter 01") == 0
    assert (tmp_path / "incoming" / "Primal Hunter 01" / "Primal Hunter 01.m4b").exists()


def test_resolve_current_dir(tmp_path: Path) -> None:
    """Folder, file and empty inputs each resolve to the right current folder."""
    folder = tmp_path / "f"
    folder.mkdir()
    file = write_sized(folder / "a.mp3", 1)
    assert resolve_current_dir([folder]) == folder
    assert resolve_current_dir([file]) == folder
    assert resolve_current_dir([], finder=lambda: tmp_path) == tmp_path
