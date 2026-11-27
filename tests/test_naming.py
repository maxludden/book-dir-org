"""Tests for book-name guessing, sanitizing and target filenames."""

from __future__ import annotations

import pytest

from book_dir_org.models import Kind, Role
from book_dir_org.naming import clean_stem, guess_book_name, sanitize_name, target_name
from tests.conftest import info


@pytest.mark.parametrize(
    ("stem", "expected"),
    [
        ("The Primal Hunter 1", "The Primal Hunter 1"),
        ("The Primal Hunter 1 (Unabridged)", "The Primal Hunter 1"),
        ("The Primal Hunter 1 (readaloud)", "The Primal Hunter 1"),
        ("The Primal Hunter 1 cover", "The Primal Hunter 1"),
        ("The Primal Hunter 1 audiobook cover", "The Primal Hunter 1"),
        ("The Primal Hunter 1 [B0ABCDEFGH]", "The Primal Hunter 1"),
        ("the_primal_hunter_1_readaloud", "The Primal Hunter 1"),
        ("the-primal-hunter-1", "The Primal Hunter 1"),
        ("The.Primal.Hunter.1", "The Primal Hunter 1"),
        ("Cradle 1.5 - Blackflame", "Cradle 1.5 - Blackflame"),
        ("Dungeon Crawler Carl 1 1600x2560", "Dungeon Crawler Carl 1"),
        ("THE WAY OF KINGS", "The Way of Kings"),
        ("cover", ""),
        ("Mistborn (The Final Empire)", "Mistborn (The Final Empire)"),
        ("Cover Her Face", "Cover Her Face"),
        ("Ebook Wars (Unabridged)", "Ebook Wars"),
    ],
)
def test_clean_stem(stem: str, expected: str) -> None:
    """Descriptor words, tags and separators are removed; real title words survive."""
    assert clean_stem(stem) == expected


@pytest.mark.parametrize(
    ("stem", "kind", "expected"),
    [
        ("Under Cover", Kind.EPUB, "Under Cover"),
        ("Under Cover cover", Kind.IMAGE, "Under Cover"),
        ("The Audiobook", Kind.EPUB, "The Audiobook"),
        ("Dune Unabridged Audiobook", Kind.AUDIO, "Dune"),
        ("Unabridged Audiobook", Kind.AUDIO, ""),
    ],
)
def test_clean_stem_by_kind(stem: str, kind: Kind, expected: str) -> None:
    """Role words are stripped only from the kind of file they describe, once each."""
    assert clean_stem(stem, kind) == expected


def test_guess_confident_when_all_agree() -> None:
    """Matching names across files are trusted without asking."""
    guess = guess_book_name(
        [
            info("The Primal Hunter 1.epub"),
            info("the_primal_hunter_1 (Unabridged).m4b"),
            info("The Primal Hunter 1 cover.jpg"),
        ]
    )
    assert guess.name == "The Primal Hunter 1"
    assert guess.confident


def test_guess_ignores_noise_only_image_names() -> None:
    """A generic 'cover.jpg' doesn't make the guess ambiguous."""
    guess = guess_book_name([info("The Primal Hunter 1.epub"), info("cover.jpg")])
    assert guess.name == "The Primal Hunter 1"
    assert guess.confident


def test_guess_drops_author_segment_shared_by_only_some_files() -> None:
    """An author prefix present on only some files is dropped."""
    guess = guess_book_name([info("Zogarth - The Primal Hunter 1.m4b"), info("The Primal Hunter 1.epub")])
    assert guess.name == "The Primal Hunter 1"
    assert guess.confident


def test_guess_drops_author_from_epub_metadata() -> None:
    """Segments matching the EPUB's author are dropped."""
    guess = guess_book_name([info("Zogarth - The Primal Hunter 1.epub", creators=["Zogarth"])])
    assert guess.name == "The Primal Hunter 1"
    assert guess.confident


def test_guess_not_confident_when_only_author_is_shared() -> None:
    """Two different titles by one author must not "agree" on the author's name."""
    guess = guess_book_name(
        [
            info("Zogarth - The Primal Hunter 1.epub"),
            info("Zogarth - Primal Hunter, Book 1 (Unabridged).m4b"),
        ]
    )
    assert not guess.confident
    assert guess.name != "Zogarth"


def test_guess_not_confident_when_files_disagree() -> None:
    """Conflicting names fall back to the majority and ask the user."""
    guess = guess_book_name(
        [info("The Primal Hunter 1.epub"), info("IMG_4031.jpg"), info("The Primal Hunter 1.m4b")]
    )
    assert guess.name == "The Primal Hunter 1"
    assert not guess.confident


def test_guess_falls_back_to_epub_title() -> None:
    """With no usable filenames the EPUB title is offered."""
    guess = guess_book_name([info("cover.jpg"), info("ebook.epub", title="Dune: Deluxe Edition")])
    assert guess.name == "Dune - Deluxe Edition"
    assert not guess.confident


def test_guess_nothing_found() -> None:
    """No filename or metadata name yields no guess."""
    guess = guess_book_name([info("cover.png")])
    assert guess.name is None
    assert not guess.confident


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  The   Primal Hunter 1  ", "The Primal Hunter 1"),
        ("Dune: Messiah", "Dune - Messiah"),
        ("AC/DC Story", "AC-DC Story"),
        ("..hidden", "hidden"),
        ("Trailing dots...", "Trailing dots"),
        ("", ""),
    ],
)
def test_sanitize_name(raw: str, expected: str) -> None:
    """Names are made safe for macOS folders and files."""
    assert sanitize_name(raw) == expected


@pytest.mark.parametrize(
    ("role", "suffix", "expected"),
    [
        (Role.EBOOK, ".epub", "The Primal Hunter 1.epub"),
        (Role.EBOOK_COVER, ".JPEG", "The Primal Hunter 1 cover.jpeg"),
        (Role.AUDIOBOOK, ".m4b", "The Primal Hunter 1.m4b"),
        (Role.AUDIOBOOK_COVER, ".jpeg", "The Primal Hunter 1 audiobook cover.jpeg"),
        (Role.READALOUD, ".EPUB", "The Primal Hunter 1 (readaloud).epub"),
    ],
)
def test_target_name(role: Role, suffix: str, expected: str) -> None:
    """Each role gets the spec's filename, with readalouds forced to .epub."""
    assert target_name(role, "The Primal Hunter 1", suffix) == expected
