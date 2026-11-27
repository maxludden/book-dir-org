"""Tests for role assignment and the spec's validation rules."""

from __future__ import annotations

from book_dir_org.classify import classify
from book_dir_org.models import EBOOK_SIZE_LIMIT, Role
from tests.conftest import info

MB = 1_000_000


def test_full_valid_set() -> None:
    """All five roles are filled from a valid selection."""
    result = classify(
        [
            info("book.epub", 2 * MB, overlay=False),
            info("book.m4b", 500 * MB),
            info("book readaloud.epub", 520 * MB, overlay=True),
            info("cover.jpg", dims=(1600, 2560)),
            info("square.png", dims=(3000, 3000)),
        ]
    )
    assert result.ok, result.errors
    assert {r: i.path.name for r, i in result.assignments.items()} == {
        Role.EBOOK: "book.epub",
        Role.AUDIOBOOK: "book.m4b",
        Role.READALOUD: "book readaloud.epub",
        Role.EBOOK_COVER: "cover.jpg",
        Role.AUDIOBOOK_COVER: "square.png",
    }


def test_nearly_square_image_is_audiobook_cover() -> None:
    """Images within the square tolerance are audiobook covers."""
    result = classify([info("a.webp", dims=(2400, 2500))])
    assert list(result.assignments) == [Role.AUDIOBOOK_COVER]


def test_rectangular_image_is_ebook_cover() -> None:
    """Clearly rectangular images are ebook covers."""
    result = classify([info("a.heic", dims=(1000, 1500))])
    assert list(result.assignments) == [Role.EBOOK_COVER]


def test_unreadable_image_is_an_error() -> None:
    """An image without dimensions can't be classified."""
    result = classify([info("a.avif")])
    assert not result.ok
    assert "dimensions" in result.errors[0]


def test_two_square_images_rejected() -> None:
    """Only one audiobook cover is allowed."""
    result = classify([info("a.png", dims=(10, 10)), info("b.png", dims=(20, 20))])
    assert not result.ok
    assert "More than one audiobook cover" in result.errors[0]


def test_two_audiobooks_rejected() -> None:
    """Only one audiobook is allowed."""
    result = classify([info("a.mp3"), info("b.mp3")])
    assert not result.ok


def test_unsupported_extension_rejected() -> None:
    """Files outside the accepted extensions are rejected by name."""
    result = classify([info("notes.txt")])
    assert not result.ok
    assert "notes.txt" in result.errors[0]


def test_empty_and_too_many() -> None:
    """Selections must hold between 1 and 5 files."""
    assert not classify([]).ok
    six = [info(f"{n}.mp3") for n in range(6)]
    assert "at most 5" in classify(six).errors[0]


def test_ebook_must_be_smaller_than_audiobook() -> None:
    """An ebook as large as the audiobook is rejected."""
    result = classify([info("book.epub", 600 * MB, overlay=False), info("book.m4b", 500 * MB)])
    assert not result.ok
    assert "smaller than the audiobook" in result.errors[0]


def test_ebook_without_audiobook_must_be_under_100mb() -> None:
    """Without an audiobook, ebooks must be under 100 MB."""
    assert classify([info("book.epub", 99 * MB, overlay=False)]).ok
    result = classify([info("book.epub", EBOOK_SIZE_LIMIT, overlay=False)])
    assert not result.ok
    assert "100.0 MB" in result.errors[0]


def test_readaloud_must_be_larger_than_audiobook() -> None:
    """A readaloud smaller than its audiobook is rejected."""
    result = classify([info("r.epub", 400 * MB, overlay=True), info("book.m4b", 500 * MB)])
    assert not result.ok
    assert "larger than the audiobook" in result.errors[0]


def test_readaloud_alone_is_fine() -> None:
    """A readaloud needs no audiobook alongside it."""
    result = classify([info("r.epub", 400 * MB, overlay=True)])
    assert result.ok
    assert list(result.assignments) == [Role.READALOUD]


def test_unreadable_epubs_fall_back_to_size_with_audiobook() -> None:
    """Unreadable EPUBs are split around the audiobook's size."""
    result = classify(
        [info("x.epub", 600 * MB), info("y.epub", 3 * MB), info("book.m4b", 500 * MB)],
    )
    assert result.ok, result.errors
    assert result.assignments[Role.READALOUD].path.name == "x.epub"
    assert result.assignments[Role.EBOOK].path.name == "y.epub"


def test_unreadable_epub_without_audiobook_uses_100mb_limit() -> None:
    """Unreadable EPUBs without an audiobook use the 100 MB limit."""
    assert list(classify([info("big.epub", 300 * MB)]).assignments) == [Role.READALOUD]
    assert list(classify([info("small.epub", 3 * MB)]).assignments) == [Role.EBOOK]


def test_two_plain_epubs_are_not_split_into_a_readaloud() -> None:
    """Both EPUBs were read and neither has overlays, so neither may become the readaloud."""
    result = classify([info("big.epub", 80 * MB, overlay=False), info("small.epub", 2 * MB, overlay=False)])
    assert not result.ok
    assert "More than one ebook" in result.errors[0]


def test_two_readalouds_rejected() -> None:
    """Two EPUBs with overlays are two readalouds, not a readaloud and an ebook."""
    result = classify([info("a.epub", 80 * MB, overlay=True), info("b.epub", 90 * MB, overlay=True)])
    assert not result.ok
    assert "More than one readaloud" in result.errors[0]


def test_unreadable_pair_split_by_size() -> None:
    """When the content check is inconclusive, the smaller EPUB is the ebook."""
    result = classify([info("big.epub", 80 * MB), info("small.epub", 2 * MB, overlay=False)])
    assert result.ok, result.errors
    assert result.assignments[Role.EBOOK].path.name == "small.epub"
    assert result.assignments[Role.READALOUD].path.name == "big.epub"


def test_three_epubs_rejected() -> None:
    """At most two EPUBs (ebook and readaloud) can be organized."""
    result = classify([info(f"{n}.epub", n * MB, overlay=False) for n in (1, 2, 3)])
    assert not result.ok
