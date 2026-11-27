"""Tests for probing real files: image sizes and EPUB internals."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from book_dir_org.media import _MDLS_RE, epub_facts, parse_dimensions, probe
from book_dir_org.models import Kind
from tests.conftest import write_epub, write_png, write_sized

needs_sips = pytest.mark.skipif(shutil.which("sips") is None, reason="sips is macOS-only")


def test_parse_sips_output() -> None:
    """Dimensions are read from sips output."""
    out = "/x/a.png\n  pixelWidth: 1600\n  pixelHeight: 2560\n"
    assert parse_dimensions(out) == (1600, 2560)


def test_parse_mdls_output() -> None:
    """Dimensions are read from mdls output."""
    out = "kMDItemPixelHeight = 300\nkMDItemPixelWidth  = 200\n"
    assert parse_dimensions(out, pattern=_MDLS_RE) == (200, 300)


def test_parse_missing_values() -> None:
    """Missing or null dimensions yield None."""
    assert parse_dimensions("kMDItemPixelWidth = (null)", pattern=_MDLS_RE) is None
    assert parse_dimensions("") is None


def test_epub_facts_plain(tmp_path: Path) -> None:
    """A plain EPUB reports no overlay plus its title and author."""
    path = write_epub(tmp_path / "a.epub", title="Dune", creators=["Frank Herbert"])
    assert epub_facts(path) == (False, "Dune", ("Frank Herbert",))


def test_epub_facts_readaloud(tmp_path: Path) -> None:
    """An EPUB with SMIL files is detected as a readaloud."""
    overlay, _, _ = epub_facts(write_epub(tmp_path / "r.epub", readaloud=True))
    assert overlay is True


def test_epub_facts_not_a_zip(tmp_path: Path) -> None:
    """A corrupt EPUB reports unknown rather than raising."""
    path = tmp_path / "broken.epub"
    path.write_text("not a zip")
    assert epub_facts(path) == (None, None, ())


def test_probe_audio(tmp_path: Path) -> None:
    """Audio files are probed for kind and size, case-insensitively."""
    media = probe(write_sized(tmp_path / "a.M4B", 12_345))
    assert media.kind is Kind.AUDIO
    assert media.size == 12_345


@needs_sips
def test_probe_image_dimensions(tmp_path: Path) -> None:
    """Real image dimensions come back from sips."""
    media = probe(write_png(tmp_path / "c.png", 20, 30))
    assert (media.width, media.height) == (20, 30)
    assert media.aspect_ratio == pytest.approx(1.5)
