"""Tests for the aa-epub-fetch helper: OPF verification and record ranking."""

from __future__ import annotations

import importlib.util
import sys
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "aa_epub.py"


def _load() -> ModuleType:
    """Import the script as a module (it lives outside any package)."""
    spec = importlib.util.spec_from_file_location("aa_epub", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["aa_epub"] = module
    spec.loader.exec_module(module)
    return module


aa = _load()

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def make_epub(
    tmp: Path,
    *,
    lang: str | None = "en",
    cover: str = "epub3",
    title: str | None = "Project Hail Mary",
    creator: str | None = "Andy Weir",
    cover_size: int = 10_000,
) -> Path:
    """Write a minimal EPUB whose OPF has the given metadata and cover style."""
    meta = []
    if title:
        meta.append(f"<dc:title>{title}</dc:title>")
    if creator:
        meta.append(f"<dc:creator>{creator}</dc:creator>")
    if lang:
        meta.append(f"<dc:language>{lang}</dc:language>")
    items = ['<item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>']
    if cover == "epub3":
        items.append('<item id="img" href="images/c.jpg" media-type="image/jpeg" properties="cover-image"/>')
    elif cover == "epub2":
        meta.append('<meta name="cover" content="img1"/>')
        items.append('<item id="img1" href="images/c.jpg" media-type="image/jpeg"/>')
    elif cover == "named":
        items.append('<item id="cover-jpg" href="images/c.jpg" media-type="image/jpeg"/>')
    elif cover == "dangling":
        items.append(
            '<item id="img" href="images/missing.jpg" media-type="image/jpeg" properties="cover-image"/>'
        )
    opf = f"""<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">{"".join(meta)}</metadata>
  <manifest>{"".join(items)}</manifest>
</package>"""
    path = tmp / "book.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/ch1.xhtml", "<html/>")
        if cover != "none":
            z.writestr("OEBPS/images/c.jpg", b"\xff" * cover_size)
    return path


@pytest.mark.parametrize("style", ["epub3", "epub2", "named"])
def test_verify_finds_cover_styles(tmp_path: Path, style: str) -> None:
    """All three ways of declaring a cover are recognised."""
    report = aa.verify_epub(make_epub(tmp_path, cover=style))
    assert report.ok, report.problems
    assert report.cover == "OEBPS/images/c.jpg"


def test_verify_rejects_missing_cover(tmp_path: Path) -> None:
    """An EPUB without a declared cover fails."""
    report = aa.verify_epub(make_epub(tmp_path, cover="none"))
    assert not report.ok
    assert any("no cover" in p for p in report.problems)


def test_verify_rejects_dangling_cover(tmp_path: Path) -> None:
    """A cover declared in the OPF but absent from the zip fails."""
    report = aa.verify_epub(make_epub(tmp_path, cover="dangling"))
    assert not report.ok


def test_verify_rejects_non_english(tmp_path: Path) -> None:
    """A German dc:language fails; en-US passes."""
    assert not aa.verify_epub(make_epub(tmp_path, lang="de")).ok
    assert aa.verify_epub(make_epub(tmp_path, lang="en-US")).ok


def test_verify_requires_title_creator_language(tmp_path: Path) -> None:
    """Missing Dublin Core basics are reported."""
    report = aa.verify_epub(make_epub(tmp_path, title=None, creator=None, lang=None))
    assert {"missing dc:title", "missing dc:creator", "missing dc:language"} <= set(report.problems)


def test_verify_flags_tiny_cover(tmp_path: Path) -> None:
    """A placeholder-size cover image fails."""
    assert not aa.verify_epub(make_epub(tmp_path, cover_size=100)).ok


def test_verify_not_a_zip(tmp_path: Path) -> None:
    """Garbage input yields a report, not an exception."""
    bad = tmp_path / "x.epub"
    bad.write_text("nope")
    assert not aa.verify_epub(bad).ok


def _rec(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "md5": "a" * 32,
        "title": "The Primal Hunter 1: A LitRPG Adventure",
        "author": "Zogarth",
        "publisher": "Aethon Books",
        "languages": ["en"],
        "extension": "epub",
        "size_bytes": 1_700_000,
        "cover_url": "https://example/c.jpg",
        "description": "Jake…",
        "identifiers": {"isbn13": ["978-1-23"]},
        "content_type": "book_fiction",
        "sources": ["zlib"],
    }
    base.update(kw)
    return base


def _eval(rec: dict[str, Any], number: str | None = "1") -> Any:
    return aa.evaluate(rec, title="The Primal Hunter", author="Zogarth", number=number, allow_omnibus=False)


def test_evaluate_passes_good_record() -> None:
    """A complete English record for the right book passes."""
    assert _eval(_rec()).passes


@pytest.mark.parametrize(
    ("overrides", "needle"),
    [
        ({"languages": ["en", "es"]}, "English-only"),
        ({"languages": []}, "no language"),
        ({"cover_url": ""}, "no cover"),
        ({"publisher": "", "description": "", "identifiers": {}}, "no publisher"),
        ({"extension": "pdf"}, "not an EPUB"),
        ({"title": "The Primal Hunter 13"}, "series number"),
        ({"title": "The Primal Hunter Series - Books 1 to 8"}, "omnibus"),
        ({"title": "The Primal Hunter 1-8: A LitRPG Adventure Anthology"}, "omnibus"),
        ({"author": "Someone Else"}, "author mismatch"),
    ],
)
def test_evaluate_rejections(overrides: dict[str, Any], needle: str) -> None:
    """Each hard requirement rejects on its own."""
    cand = _eval(_rec(**overrides))
    assert not cand.passes
    assert any(needle in p for p in cand.problems), cand.problems


def test_number_is_whole_word() -> None:
    """Book 1 does not match 13/14/1.5 but does match 'Book 1'."""
    assert aa.has_number("The Primal Hunter 1", "1")
    assert aa.has_number("Primal Hunter Book 1: A LitRPG", "1")
    assert not aa.has_number("The Primal Hunter 13", "1")
    assert not aa.has_number("The Primal Hunter 1.5", "1")


def test_prefilter_drops_wrong_numbers_and_bundles() -> None:
    """Search rows for other volumes and box sets are skipped before info calls."""
    rows = [
        ("1" * 32, "The Primal Hunter 14: A LitRPG Adventure Zogarth"),
        ("2" * 32, "The Primal Hunter Series - Books 1 to 8 Zogarth"),
        ("3" * 32, "The Primal Hunter 1: A LitRPG Adventure Zogarth"),
        ("4" * 32, "The Primal Hunter: Book One Zogarth"),
        ("5" * 32, "Defiance of the Fall 1 JF Brink"),
    ]
    assert aa.prefilter(rows, "The Primal Hunter", "1", False) == ["3" * 32, "4" * 32]


def test_main_title_strips_subtitle() -> None:
    """Subtitles and bracketed series notes are removed."""
    assert aa.main_title("Project Hail Mary: A Novel") == "Project Hail Mary"
    assert aa.main_title("Dungeon Crawler Carl (Book 3)") == "Dungeon Crawler Carl"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Andy Weir", "exact"),
        ("Weir, Andy", "exact"),
        ("Andy Weir; cloudLibrary", "exact"),
        ("A. Weir", "partial"),
        ("Matt Dinniman", ""),
    ],
)
def test_author_match_handles_inversion_and_lists(raw: str, expected: str) -> None:
    """Inverted names and multi-author fields still count as an exact match."""
    assert aa.author_match("Andy Weir", raw) == expected


@pytest.mark.parametrize(
    ("publisher", "author", "title", "quality"),
    [
        ("Ballantine Books", "Andy Weir", "Project Hail Mary", "real"),
        ("Independently Published", "Zogarth", "The Primal Hunter 1", "weak"),
        ("Matt Dinniman", "Matt Dinniman", "Dungeon Crawler Carl", "placeholder"),
        ("Primal Hunter", "Zogarth", "The Primal Hunter 1", "placeholder"),
        ("", "Zogarth", "The Primal Hunter 1", "placeholder"),
    ],
)
def test_publisher_quality(publisher: str, author: str, title: str, quality: str) -> None:
    """Placeholder publishers (author's name, series title) are not rewarded."""
    assert aa.publisher_quality(publisher, author, title) == quality


def test_isbn_and_real_publisher_outrank_bare_record() -> None:
    """A retail record with ISBN beats an otherwise-equal record without one."""
    bare = _eval(_rec(md5="b" * 32, identifiers={}, publisher="Zogarth"))
    retail = _eval(_rec(md5="c" * 32))
    assert bare.passes and retail.passes
    assert retail.score > bare.score


def test_number_conflict_reports_the_records_number() -> None:
    """Right title, wrong number everywhere → conflict names the number the records carry."""
    cands = [
        aa.evaluate(
            _rec(
                title="The Gate of the Feral Gods: Dungeon Crawler Carl Book 4",
                author="Matt Dinniman",
                series_index="4",
            ),
            title="The Gate of the Feral Gods",
            author="Matt Dinniman",
            number="3",
            allow_omnibus=False,
        )
        for _ in range(2)
    ]
    assert not any(c.passes for c in cands)
    conflict = aa.number_conflict(cands, "3")
    assert conflict and conflict["records_say"] == "4"
    assert aa.number_conflict(cands, None) is None
