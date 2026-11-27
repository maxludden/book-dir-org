"""Probe files on disk: size, image dimensions and EPUB metadata.

Everything that touches the filesystem or external tools (``sips``, ``mdls``)
lives here, so :mod:`book_dir_org.classify` and :mod:`book_dir_org.naming`
can stay pure and easy to test.
"""

from __future__ import annotations

import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath

from loguru import logger

from book_dir_org.models import Kind, MediaInfo, kind_for

SIPS = "/usr/bin/sips"
MDLS = "/usr/bin/mdls"

_SIPS_RE = re.compile(r"pixel(Width|Height):\s*(\d+)")
_MDLS_RE = re.compile(r"kMDItemPixel(Width|Height)\s*=\s*(\d+)")

_DC = "{http://purl.org/dc/elements/1.1/}"
_CONTAINER_NS = "{urn:oasis:names:tc:opendocument:xmlns:container}"


def parse_dimensions(output: str, *, pattern: re.Pattern[str] = _SIPS_RE) -> tuple[int, int] | None:
    """Extract ``(width, height)`` from ``sips``/``mdls`` text output.

    Args:
        output: Raw stdout of the tool.
        pattern: Regex with a ``Width|Height`` group and a number group.

    Returns:
        The dimensions, or ``None`` if either value is missing or zero.
    """
    found = {name: int(value) for name, value in pattern.findall(output)}
    width, height = found.get("Width"), found.get("Height")
    if not width or not height:
        return None
    return width, height


def _run(args: list[str]) -> str | None:
    """Run a command and return stdout, or ``None`` on failure."""
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("Command {} failed: {}", args[0], exc)
        return None
    if result.returncode != 0:
        logger.debug("Command {} exited {}: {}", args, result.returncode, result.stderr.strip())
        return None
    return result.stdout


def image_dimensions(path: Path) -> tuple[int, int] | None:
    """Return an image's pixel ``(width, height)``.

    Uses ``sips`` (ImageIO, so HEIC/WebP/AVIF work) and falls back to the
    Spotlight metadata from ``mdls`` if ``sips`` cannot read the file.
    """
    output = _run([SIPS, "-g", "pixelWidth", "-g", "pixelHeight", str(path)])
    dims = parse_dimensions(output) if output else None
    if dims is None:
        output = _run([MDLS, "-name", "kMDItemPixelWidth", "-name", "kMDItemPixelHeight", str(path)])
        dims = parse_dimensions(output, pattern=_MDLS_RE) if output else None
    if dims is None:
        logger.warning("Could not read dimensions of {}", path)
    return dims


def _opf_path(archive: zipfile.ZipFile) -> str | None:
    """Locate the OPF package document via ``META-INF/container.xml``."""
    try:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
    except KeyError, ET.ParseError:
        return None
    rootfile = container.find(f".//{_CONTAINER_NS}rootfile")
    return rootfile.get("full-path") if rootfile is not None else None


def epub_facts(path: Path) -> tuple[bool | None, str | None, tuple[str, ...]]:
    """Inspect an EPUB without extracting it.

    Returns:
        ``(has_media_overlay, title, creators)``. ``has_media_overlay`` is
        ``True`` when the archive holds SMIL files (a synced readaloud),
        ``False`` when it does not, and ``None`` if the file is not a readable
        zip. Title/creators come from the OPF's Dublin Core metadata.
    """
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            has_overlay = any(PurePosixPath(n).suffix.lower() == ".smil" for n in names)
            title: str | None = None
            creators: tuple[str, ...] = ()
            opf = _opf_path(archive)
            if opf and opf in names:
                try:
                    root = ET.fromstring(archive.read(opf))
                except ET.ParseError:
                    root = None
                if root is not None:
                    title_el = root.find(f".//{_DC}title")
                    if title_el is not None and title_el.text:
                        title = title_el.text.strip() or None
                    creators = tuple(
                        el.text.strip() for el in root.iter(f"{_DC}creator") if el.text and el.text.strip()
                    )
            return has_overlay, title, creators
    except (zipfile.BadZipFile, OSError) as exc:
        logger.warning("Could not read EPUB {}: {}", path, exc)
        return None, None, ()


def probe(path: Path) -> MediaInfo:
    """Gather every fact classification needs about ``path``.

    Args:
        path: File to inspect. Must exist.

    Returns:
        A populated :class:`MediaInfo`.
    """
    path = path.expanduser().resolve()
    kind = kind_for(path)
    size = path.stat().st_size
    if kind is Kind.IMAGE:
        dims = image_dimensions(path)
        width, height = dims if dims else (None, None)
        return MediaInfo(path=path, size=size, kind=kind, width=width, height=height)
    if kind is Kind.EPUB:
        overlay, title, creators = epub_facts(path)
        return MediaInfo(
            path=path, size=size, kind=kind, has_media_overlay=overlay, title=title, creators=creators
        )
    return MediaInfo(path=path, size=size, kind=kind)
