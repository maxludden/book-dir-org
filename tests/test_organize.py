"""Tests for planning, moving and the missing-file audit."""

from __future__ import annotations

from pathlib import Path

from book_dir_org.models import MediaInfo, Role
from book_dir_org.organize import build_plan, execute, find_conflicts, missing_roles
from tests.conftest import write_sized

BOOK = "The Primal Hunter 1"


def _media(path: Path) -> MediaInfo:
    """Build MediaInfo for a real file without probing images."""
    from book_dir_org.models import kind_for

    return MediaInfo(path=path, size=path.stat().st_size, kind=kind_for(path))


def test_destination_is_inside_current_folder(tmp_path: Path) -> None:
    """The book folder is created inside the current folder."""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    audio = write_sized(incoming / "x.m4b", 10)
    plan = build_plan({Role.AUDIOBOOK: _media(audio)}, BOOK, incoming)
    assert plan.destination == incoming / BOOK
    assert plan.moves[0].target == incoming / BOOK / f"{BOOK}.m4b"


def test_execute_moves_and_renames(tmp_path: Path) -> None:
    """Files are moved and renamed; the source folder is kept."""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    audio = write_sized(incoming / "x.m4b", 10)
    cover = write_sized(incoming / "c.JPG", 10)
    plan = build_plan({Role.AUDIOBOOK: _media(audio), Role.EBOOK_COVER: _media(cover)}, BOOK, incoming)
    assert find_conflicts(plan) == []
    execute(plan)
    assert sorted(p.name for p in (incoming / BOOK).iterdir()) == [f"{BOOK} cover.jpg", f"{BOOK}.m4b"]
    assert not audio.exists()
    assert incoming.exists()  # the source folder is left alone


def test_conflict_blocks_and_nothing_is_overwritten(tmp_path: Path) -> None:
    """An existing target is reported and left untouched."""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / BOOK).mkdir()
    existing = write_sized(incoming / BOOK / f"{BOOK}.m4b", 99)
    audio = write_sized(incoming / "x.m4b", 10)
    plan = build_plan({Role.AUDIOBOOK: _media(audio)}, BOOK, incoming)
    assert len(find_conflicts(plan)) == 1
    assert existing.stat().st_size == 99


def test_destination_that_is_a_file_conflicts(tmp_path: Path) -> None:
    """A file squatting on the folder name is a conflict."""
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    write_sized(incoming / BOOK, 1)
    plan = build_plan({Role.AUDIOBOOK: _media(write_sized(incoming / "x.m4b", 10))}, BOOK, incoming)
    assert "isn’t a folder" in find_conflicts(plan)[0]


def test_current_folder_already_named_after_book_renames_in_place(tmp_path: Path) -> None:
    """If the current folder is the book folder, files are renamed in place, not nested."""
    current = tmp_path / BOOK.lower()
    current.mkdir()
    audio = write_sized(current / "x.m4b", 10)
    plan = build_plan({Role.AUDIOBOOK: _media(audio)}, BOOK, current)
    assert plan.destination == current
    execute(plan)
    assert [p.name for p in current.iterdir()] == [f"{BOOK}.m4b"]


def test_case_only_rename(tmp_path: Path) -> None:
    """Renaming that only changes case works on case-insensitive volumes."""
    current = tmp_path / BOOK
    current.mkdir()
    audio = write_sized(current / f"{BOOK.lower()}.m4b", 10)
    plan = build_plan({Role.AUDIOBOOK: _media(audio)}, BOOK, current)
    assert find_conflicts(plan) == []
    execute(plan)
    assert [p.name for p in current.iterdir()] == [f"{BOOK}.m4b"]


def test_missing_roles(tmp_path: Path) -> None:
    """Roles without a correctly named file are reported missing."""
    folder = tmp_path / BOOK
    folder.mkdir()
    for name in (f"{BOOK}.epub", f"{BOOK} cover.jpeg", f"{BOOK}.mp3", "unrelated.txt"):
        write_sized(folder / name, 1)
    assert missing_roles(folder, BOOK) == [Role.AUDIOBOOK_COVER, Role.READALOUD]


def test_missing_roles_complete_and_case_insensitive(tmp_path: Path) -> None:
    """A complete folder reports nothing missing, ignoring case."""
    folder = tmp_path / BOOK
    folder.mkdir()
    for name in (
        f"{BOOK}.EPUB",
        f"{BOOK} cover.png",
        f"{BOOK}.m4b",
        f"{BOOK} audiobook cover.webp",
        f"{BOOK} (readaloud).epub",
    ):
        write_sized(folder / name, 1)
    assert missing_roles(folder, BOOK) == []


def test_missing_roles_when_folder_absent(tmp_path: Path) -> None:
    """A non-existent folder is missing everything."""
    assert len(missing_roles(tmp_path / "nope", BOOK)) == 5
