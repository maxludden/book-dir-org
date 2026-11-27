"""Assign each selected file a :class:`~book_dir_org.models.Role` and validate the set.

Rules (from the Quick Action spec):

* **Audiobook**: any audio extension.
* **Audiobook cover**: an image that is roughly square.
* **Ebook cover**: an image that is clearly rectangular.
* **Ebook**: an EPUB smaller than the audiobook, or under 100 MB if no
  audiobook is selected.
* **Readaloud**: an EPUB (synced ebook + audio) larger than the audiobook.

EPUBs are told apart by looking inside them first (readalouds carry SMIL
media overlays). When an EPUB cannot be opened, or two EPUBs land in the same
role, file size decides. The size rules above are then enforced as validation.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from book_dir_org.models import (
    EBOOK_SIZE_LIMIT,
    MAX_ITEMS,
    SQUARE_TOLERANCE,
    Kind,
    MediaInfo,
    Role,
)


@dataclass(slots=True)
class Classification:
    """Outcome of :func:`classify`.

    Attributes:
        assignments: The file chosen for each role that was filled.
        errors: Human-readable reasons the selection is invalid (empty when valid).
    """

    assignments: dict[Role, MediaInfo] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """``True`` when the selection can be organized."""
        return not self.errors and bool(self.assignments)


def _mb(size: int) -> str:
    """Format a byte count as decimal megabytes for messages."""
    return f"{size / 1_000_000:,.1f} MB"


def _assign(result: Classification, role: Role, item: MediaInfo) -> None:
    """Put ``item`` in ``role``, recording an error if the role is already taken."""
    existing = result.assignments.get(role)
    if existing is not None:
        result.errors.append(
            f"More than one {role.value} selected: “{existing.path.name}” and “{item.path.name}”."
        )
        return
    result.assignments[role] = item


def _classify_image(result: Classification, item: MediaInfo, square_tolerance: float) -> None:
    """Route an image to the audiobook-cover (square) or ebook-cover (rectangular) role."""
    ratio = item.aspect_ratio
    if ratio is None:
        result.errors.append(f"Couldn’t read the dimensions of “{item.path.name}”.")
        return
    role = Role.AUDIOBOOK_COVER if ratio <= 1 + square_tolerance else Role.EBOOK_COVER
    _assign(result, role, item)


def _epub_roles(epubs: Sequence[MediaInfo], audiobook: MediaInfo | None, ebook_limit: int) -> list[Role]:
    """Decide ebook vs readaloud for each EPUB, returning roles in input order."""

    def by_size(item: MediaInfo) -> Role:
        """Fallback for unreadable EPUBs: compare against the audiobook or the 100 MB limit."""
        if audiobook is not None:
            return Role.READALOUD if item.size > audiobook.size else Role.EBOOK
        return Role.READALOUD if item.size >= ebook_limit else Role.EBOOK

    roles = [
        (Role.READALOUD if e.has_media_overlay else Role.EBOOK)
        if e.has_media_overlay is not None
        else by_size(e)
        for e in epubs
    ]
    # Two EPUBs in the same role and at least one couldn't be opened: the content
    # check was inconclusive, so fall back to the spec's ordering — the smaller is
    # the ebook. When both were read, trust the content and let the duplicate be
    # reported instead of renaming a plain EPUB as a readaloud (or vice versa).
    inconclusive = any(e.has_media_overlay is None for e in epubs)
    if len(epubs) == 2 and roles[0] is roles[1] and inconclusive:
        small_first = epubs[0].size <= epubs[1].size
        roles = [Role.EBOOK, Role.READALOUD] if small_first else [Role.READALOUD, Role.EBOOK]
    return roles


def _validate_sizes(result: Classification, ebook_limit: int) -> None:
    """Enforce the spec's size relationships between ebook, readaloud and audiobook."""
    audiobook = result.assignments.get(Role.AUDIOBOOK)
    ebook = result.assignments.get(Role.EBOOK)
    readaloud = result.assignments.get(Role.READALOUD)
    if ebook is not None:
        if audiobook is not None and ebook.size >= audiobook.size:
            result.errors.append(
                f"The ebook “{ebook.path.name}” ({_mb(ebook.size)}) must be smaller than the "
                f"audiobook “{audiobook.path.name}” ({_mb(audiobook.size)})."
            )
        elif audiobook is None and ebook.size >= ebook_limit:
            result.errors.append(
                f"The ebook “{ebook.path.name}” ({_mb(ebook.size)}) must be smaller than {_mb(ebook_limit)}."
            )
    if readaloud is not None and audiobook is not None and readaloud.size <= audiobook.size:
        result.errors.append(
            f"The readaloud “{readaloud.path.name}” ({_mb(readaloud.size)}) must be larger than the "
            f"audiobook “{audiobook.path.name}” ({_mb(audiobook.size)})."
        )


def classify(
    items: Sequence[MediaInfo],
    *,
    max_items: int = MAX_ITEMS,
    ebook_limit: int = EBOOK_SIZE_LIMIT,
    square_tolerance: float = SQUARE_TOLERANCE,
) -> Classification:
    """Assign roles to ``items`` and validate them against the spec.

    Args:
        items: Probed facts for each selected file.
        max_items: Most files allowed in one selection.
        ebook_limit: Size an ebook must stay under when no audiobook is selected.
        square_tolerance: How far from 1:1 an audiobook cover may be.

    Returns:
        A :class:`Classification`; check :attr:`Classification.ok` before using it.
    """
    result = Classification()
    if not items:
        result.errors.append("No files were selected.")
        return result
    if len(items) > max_items:
        result.errors.append(f"Select at most {max_items} files ({len(items)} were selected).")
        return result

    epubs: list[MediaInfo] = []
    for item in items:
        match item.kind:
            case Kind.AUDIO:
                _assign(result, Role.AUDIOBOOK, item)
            case Kind.IMAGE:
                _classify_image(result, item, square_tolerance)
            case Kind.EPUB:
                epubs.append(item)
            case Kind.OTHER:
                result.errors.append(f"“{item.path.name}” isn’t an audiobook, cover image or EPUB.")

    audiobook = result.assignments.get(Role.AUDIOBOOK)
    for epub, role in zip(epubs, _epub_roles(epubs, audiobook, ebook_limit), strict=True):
        _assign(result, role, epub)

    _validate_sizes(result, ebook_limit)
    return result
