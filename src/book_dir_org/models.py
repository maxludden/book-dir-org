"""Shared data types: file kinds, book-file roles and probed media facts."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {".mp3", ".m4b", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wav"}
)
IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".tif", ".tiff", ".heic"}
)
EPUB_EXTENSIONS: frozenset[str] = frozenset({".epub"})

MAX_ITEMS = 5
"""Most files a single run may organize (one per role)."""

EBOOK_SIZE_LIMIT = 100_000_000
"""An ebook must be under 100 MB (decimal, as Finder reports) when no audiobook is chosen."""

SQUARE_TOLERANCE = 0.10
"""An image whose long side is at most 10% longer than its short side counts as square."""


class Kind(Enum):
    """Broad file kind, decided by extension alone."""

    AUDIO = "audio"
    IMAGE = "image"
    EPUB = "epub"
    OTHER = "other"


class Role(Enum):
    """The part a file plays in a finished book folder."""

    EBOOK = "ebook"
    EBOOK_COVER = "ebook cover"
    AUDIOBOOK = "audiobook"
    AUDIOBOOK_COVER = "audiobook cover"
    READALOUD = "readaloud"


ROLE_ORDER: tuple[Role, ...] = (
    Role.EBOOK,
    Role.EBOOK_COVER,
    Role.AUDIOBOOK,
    Role.AUDIOBOOK_COVER,
    Role.READALOUD,
)
"""Canonical order used for listing roles to the user."""


def kind_for(path: Path) -> Kind:
    """Return the :class:`Kind` of ``path`` based on its (case-insensitive) extension."""
    suffix = path.suffix.lower()
    if suffix in AUDIO_EXTENSIONS:
        return Kind.AUDIO
    if suffix in IMAGE_EXTENSIONS:
        return Kind.IMAGE
    if suffix in EPUB_EXTENSIONS:
        return Kind.EPUB
    return Kind.OTHER


@dataclass(frozen=True, slots=True)
class MediaInfo:
    """Facts about one selected file, gathered once so classification stays pure.

    Attributes:
        path: Absolute path to the file.
        size: Size in bytes.
        kind: Kind derived from the extension.
        width: Pixel width (images only, ``None`` if unreadable).
        height: Pixel height (images only, ``None`` if unreadable).
        has_media_overlay: For EPUBs, whether it carries SMIL media overlays
            (i.e. is a synced readaloud). ``None`` if the EPUB could not be read.
        title: Title from embedded metadata (EPUB ``dc:title``), if any.
        creators: Authors from embedded metadata (EPUB ``dc:creator``).
    """

    path: Path
    size: int
    kind: Kind
    width: int | None = None
    height: int | None = None
    has_media_overlay: bool | None = None
    title: str | None = None
    creators: tuple[str, ...] = field(default_factory=tuple)

    @property
    def aspect_ratio(self) -> float | None:
        """Long side divided by short side (always >= 1), or ``None`` if unknown."""
        if not self.width or not self.height:
            return None
        return max(self.width, self.height) / min(self.width, self.height)
