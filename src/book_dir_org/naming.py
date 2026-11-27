"""Guess a book's name from its files and build the target filename for each role."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from book_dir_org.models import ROLE_ORDER, Kind, MediaInfo, Role

ROLE_SUFFIX: dict[Role, str] = {
    Role.EBOOK: "",
    Role.EBOOK_COVER: " cover",
    Role.AUDIOBOOK: "",
    Role.AUDIOBOOK_COVER: " audiobook cover",
    Role.READALOUD: " (readaloud)",
}
"""Text appended to the book name for each role's filename stem."""

# Words that describe the *file* rather than the book, by file kind. A role word
# is only stripped from the kind of file it describes, so an ebook titled
# "Under Cover" keeps its name. Multi-word phrases come first so
# "audiobook cover" is removed as one unit before "cover".
_NOISE_BY_KIND: dict[Kind, tuple[str, ...]] = {
    Kind.IMAGE: (
        "audiobook cover",
        "audio book cover",
        "ebook cover",
        "e-book cover",
        "front cover",
        "cover art",
        "cover",
        "hq",
        "hd",
    ),
    Kind.AUDIO: ("unabridged", "abridged", "audiobook", "audio book"),
    Kind.EPUB: (
        "read-aloud",
        "read aloud",
        "readaloud",
        "storyteller",
        "synced",
        "ebook",
        "e-book",
        "epub",
        "retail",
    ),
}
_ALL_NOISE: tuple[str, ...] = tuple(
    sorted({p for phrases in _NOISE_BY_KIND.values() for p in phrases}, key=len, reverse=True)
)
_ANY_NOISE_RE = re.compile(rf"\b(?:{'|'.join(re.escape(p) for p in _ALL_NOISE)})\b", re.IGNORECASE)
_PAREN_RE = re.compile(r"\(([^()]*)\)")
_BRACKET_RE = re.compile(r"\[[^\]]*\]|\{[^}]*\}")
_JUNK_TOKEN_RE = re.compile(
    r"\b(?:\d{3,5}x\d{3,5}"  # resolution, e.g. 1600x2400
    r"|97[89]\d{10}"  # ISBN-13
    r"|B0[A-Z0-9]{8})\b",  # Amazon ASIN
    re.IGNORECASE,
)
_DOT_RE = re.compile(r"(?<!\d)\.|\.(?!\d)")  # dots, except decimals like "1.5"
_SMALL_WORDS = frozenset(
    {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to"}
)
_ILLEGAL_RE = re.compile(r"[/\\:\x00-\x1f]")


@dataclass(frozen=True, slots=True)
class NameGuess:
    """Result of :func:`guess_book_name`.

    Attributes:
        name: Best guess for the book name, or ``None`` if nothing usable was found.
        confident: ``True`` when every file that yielded a name agreed on it,
            so the user need not be asked.
    """

    name: str | None
    confident: bool


def _is_noise(text: str) -> bool:
    """``True`` when parenthesized ``text`` is only descriptor words, a year or punctuation.

    Used for ``(...)`` groups, which are clearly tags, so every kind's words count.
    """
    leftover = _ANY_NOISE_RE.sub(" ", text).strip(" -_,.")
    return not leftover or bool(re.fullmatch(r"\d{4}", leftover))


def _strip_trailing_noise(text: str, phrases: Sequence[str]) -> str:
    """Remove descriptor words from the end of ``text``.

    Each phrase is removed at most once, so "Under Cover cover" becomes
    "Under Cover" rather than "Under".
    """
    remaining = list(phrases)
    changed = True
    while changed:
        changed = False
        for phrase in remaining:
            match = re.search(rf"[\s\-_,]*\b{re.escape(phrase)}$", text, re.IGNORECASE)
            if match and match.start() > 0:
                text = text[: match.start()].strip(" -_,")
                remaining.remove(phrase)
                changed = True
                break
    return text


def _smart_title(text: str) -> str:
    """Title-case ``text`` while keeping short joining words lowercase."""
    words = text.split()
    return " ".join(
        w.lower() if i and w.lower() in _SMALL_WORDS else w[:1].upper() + w[1:].lower()
        for i, w in enumerate(words)
    )


def clean_stem(stem: str, kind: Kind | None = None) -> str:
    """Reduce a filename stem to the book name it most likely contains.

    Removes bracketed tags, noise-only parentheticals, trailing descriptor
    words for the file's kind ("cover" on images, "unabridged" on audio, …),
    resolutions, ISBNs/ASINs and separator characters, then fixes casing if the
    stem was all-lowercase or all-uppercase.

    Args:
        stem: Filename without its extension.
        kind: The file's kind; ``None`` strips every kind's descriptor words.

    Returns:
        The cleaned name; may be empty if the stem held nothing but noise.
    """
    text = _BRACKET_RE.sub(" ", stem)
    text = _PAREN_RE.sub(lambda m: " " if _is_noise(m.group(1)) else m.group(0), text)
    text = text.replace("_", " ")
    text = _DOT_RE.sub(" ", text)
    if " " not in text.strip() and "-" in text:
        text = text.replace("-", " ")  # slug-style names: the-primal-hunter-1
    text = _JUNK_TOKEN_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" -_,")
    phrases = _NOISE_BY_KIND.get(kind, ()) if kind is not None else _ALL_NOISE
    text = _strip_trailing_noise(text, phrases)
    # A stem that is *only* a descriptor ("cover.jpg") holds no name.
    if (kind is None or kind in _NOISE_BY_KIND) and _ANY_NOISE_RE.fullmatch(text.strip()):
        text = ""
    text = re.sub(r"\s+", " ", text)
    if text and (text.islower() or text.isupper()):
        text = _smart_title(text)
    return text


def _drop_creators(name: str, creators: Sequence[str]) -> str:
    """Remove ``" - "``-separated segments that are just an author's name."""
    lowered = {c.casefold() for c in creators}
    segments = [s for s in name.split(" - ") if s.strip().casefold() not in lowered]
    return " - ".join(segments) if segments else name


def _common_segments(candidates: Sequence[str]) -> str | None:
    """Return the ``" - "`` segments shared by every candidate, in order.

    Lets ``"Zogarth - The Primal Hunter 1"`` and ``"The Primal Hunter 1"``
    agree on ``"The Primal Hunter 1"``. The shared part only counts when it is
    some file's *entire* name; otherwise two different titles by the same
    author would "agree" on the author.
    """
    split = [c.split(" - ") for c in candidates]
    shared = set.intersection(*({s.casefold() for s in parts} for parts in split))
    common = " - ".join(s for s in split[0] if s.casefold() in shared)
    if common and common.casefold() in {c.casefold() for c in candidates}:
        return common
    return None


def guess_book_name(items: Mapping[Role, MediaInfo] | Sequence[MediaInfo]) -> NameGuess:
    """Guess the book name from the selected files.

    Each file's stem is cleaned with :func:`clean_stem`; segments matching an
    EPUB's author are dropped. If every non-empty candidate agrees (ignoring
    case, or after removing segments only some files have), the guess is
    confident. Otherwise the most common candidate wins, ties going to the
    file whose role comes first in :data:`~book_dir_org.models.ROLE_ORDER`;
    with no candidates at all, the EPUB's embedded title is used.

    Args:
        items: Classified files (role → info), or a plain sequence in priority order.

    Returns:
        A :class:`NameGuess`.
    """
    ordered = [items[r] for r in ROLE_ORDER if r in items] if isinstance(items, Mapping) else list(items)
    creators = tuple(c for i in ordered for c in i.creators)

    candidates = [c for i in ordered if (c := _drop_creators(clean_stem(i.path.stem, i.kind), creators))]
    if candidates:
        if len({c.casefold() for c in candidates}) == 1:
            return NameGuess(candidates[0], confident=True)
        common = _common_segments(candidates)
        if common:
            return NameGuess(common, confident=True)
        counts = Counter(c.casefold() for c in candidates)
        best = max(candidates, key=lambda c: (counts[c.casefold()], -candidates.index(c)))
        return NameGuess(best, confident=False)

    title = next((i.title for i in ordered if i.title), None)
    return NameGuess((sanitize_name(title) or None) if title else None, confident=False)


def sanitize_name(name: str) -> str:
    """Make ``name`` safe to use as a folder and file name on macOS.

    Replaces path separators and colons, collapses whitespace, and strips
    leading dots and trailing dots/spaces.
    """
    text = _ILLEGAL_RE.sub(lambda m: " -" if m.group(0) == ":" else "-", name)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.lstrip(".").rstrip(". ")
    return text[:200].strip()


def target_name(role: Role, book_name: str, suffix: str) -> str:
    """Build the final filename for a file playing ``role``.

    Args:
        role: The file's role.
        book_name: Sanitized book name.
        suffix: The file's original extension (e.g. ``".JPG"``); lowercased.
            Readalouds always get ``.epub``.

    Returns:
        e.g. ``"The Primal Hunter 1 audiobook cover.jpeg"``.
    """
    extension = ".epub" if role is Role.READALOUD else suffix.lower()
    return f"{book_name}{ROLE_SUFFIX[role]}{extension}"
