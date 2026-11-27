"""Shared fixtures: builders for fake media facts and small real files on disk."""

from __future__ import annotations

import struct
import zipfile
import zlib
from collections.abc import Sequence
from pathlib import Path

import pytest

from book_dir_org.models import MediaInfo, kind_for

CONTAINER_XML = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

OPF_TEMPLATE = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{title}</dc:title>{creators}
  </metadata>
</package>"""


def info(
    name: str,
    size: int = 1_000,
    *,
    dims: tuple[int, int] | None = None,
    overlay: bool | None = None,
    title: str | None = None,
    creators: Sequence[str] = (),
) -> MediaInfo:
    """Build a :class:`MediaInfo` without touching the disk."""
    path = Path("/books/incoming") / name
    width, height = dims if dims else (None, None)
    return MediaInfo(
        path=path,
        size=size,
        kind=kind_for(path),
        width=width,
        height=height,
        has_media_overlay=overlay,
        title=title,
        creators=tuple(creators),
    )


def write_png(path: Path, width: int, height: int) -> Path:
    """Write a minimal valid RGB PNG of the given size."""
    raw = b"".join(b"\x00" + b"\x80\x40\x20" * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        """Encode one PNG chunk with its length and CRC."""
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    return path


def write_epub(
    path: Path,
    *,
    title: str = "A Book",
    creators: Sequence[str] = (),
    readaloud: bool = False,
    padding: int = 0,
) -> Path:
    """Write a tiny EPUB; ``readaloud`` adds a SMIL overlay, ``padding`` adds stored bytes."""
    creator_xml = "".join(f"\n    <dc:creator>{c}</dc:creator>" for c in creators)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", CONTAINER_XML)
        archive.writestr("OEBPS/content.opf", OPF_TEMPLATE.format(title=title, creators=creator_xml))
        if readaloud:
            archive.writestr("OEBPS/chapter1.smil", "<smil/>")
        if padding:
            archive.writestr("OEBPS/audio.bin", bytes(padding), compress_type=zipfile.ZIP_STORED)
    return path


def write_sized(path: Path, size: int) -> Path:
    """Create a (sparse) file of exactly ``size`` bytes."""
    with path.open("wb") as handle:
        handle.truncate(size)
    return path


@pytest.fixture
def book_files(tmp_path: Path) -> dict[str, Path]:
    """A complete, valid set of five files in ``tmp_path/incoming``.

    Sizes satisfy the spec: ebook < audiobook < readaloud.
    """
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    return {
        "ebook": write_epub(incoming / "The Primal Hunter 1.epub", title="The Primal Hunter 1"),
        "audiobook": write_sized(incoming / "The Primal Hunter 1 (Unabridged).m4b", 20_000),
        "readaloud": write_epub(
            incoming / "the_primal_hunter_1_readaloud.epub", readaloud=True, padding=40_000
        ),
        "ebook_cover": write_png(incoming / "The Primal Hunter 1 cover.jpg", 40, 60),
        "audiobook_cover": write_png(incoming / "The Primal Hunter 1 [audiobook cover].png", 50, 50),
    }
