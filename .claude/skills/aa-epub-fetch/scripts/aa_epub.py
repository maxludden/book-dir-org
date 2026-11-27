#!/usr/bin/env python3
"""Find and verify English EPUBs on Anna's Archive through the ``aa-meta`` CLI.

Two subcommands, both printing JSON on stdout:

``find``
    Search for EPUBs in English, fetch full records for the most plausible hits
    and rank them. A candidate passes the record-level filter only if it is an
    English-only EPUB that has a cover image and real metadata (publisher,
    description or an ISBN/ASIN). Omnibus/box-set files and wrong series numbers
    are rejected. Nothing is downloaded.

``verify``
    Open a downloaded ``.epub`` and check what is *inside the file*: Dublin Core
    title, creator and an English ``dc:language`` in the OPF, plus an embedded
    cover image. A record's ``cover_url`` only proves Anna's Archive has a cover
    picture for the record, not that the EPUB carries one, so this is the real
    gate after a download.

Only the standard library is used, so the script runs under any Python 3.11+.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

MD5_RE = re.compile(r"\b[0-9a-f]{32}\b")
# Titles that bundle several books. Rejected unless the user asked for one.
OMNIBUS_RE = re.compile(
    r"\b(box(ed)?\s*set|omnibus|anthology|collection|compilation|complete\s+series|"
    r"(?<![\d.])\d{1,3}\s*[-–]\s*\d{1,3}(?![\d.])|"
    r"books?\s+\d+\s*(-|–|to|through)\s*\d+|series\s*-\s*books?|\d+\s*-\s*book\s+set)\b",
    re.IGNORECASE,
)
# Records smaller than this are almost always samples or broken files.
MIN_SIZE_BYTES = 50_000
# Records larger than this are usually image-heavy scans or bundles.
MAX_SIZE_BYTES = 150_000_000

OPF_NS = "{http://www.idpf.org/2007/opf}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"
CONTAINER_NS = "{urn:oasis:names:tc:opendocument:xmlns:container}"
IMAGE_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp", "image/svg+xml")


# --------------------------------------------------------------------------- #
# aa-meta wrappers
# --------------------------------------------------------------------------- #
class AaMetaError(RuntimeError):
    """``aa-meta`` failed (blocked, network error, bad MD5…)."""


def _aa(*args: str, timeout: int = 120) -> str:
    """Run ``aa-meta`` with a wide fake terminal and return stdout.

    ``COLUMNS`` is pinned so the results table never drops the MD5 column when
    stdout is not a TTY.
    """
    env = {**os.environ, "COLUMNS": "220", "NO_COLOR": "1"}
    try:
        proc = subprocess.run(
            ["aa-meta", *args], capture_output=True, text=True, timeout=timeout, env=env, check=False
        )
    except FileNotFoundError as exc:
        raise AaMetaError("aa-meta is not on PATH (expected ~/.local/bin/aa-meta).") from exc
    except subprocess.TimeoutExpired as exc:
        raise AaMetaError(f"aa-meta {' '.join(args)} timed out after {timeout}s") from exc
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip().splitlines()
        raise AaMetaError(msg[-1] if msg else f"aa-meta exited {proc.returncode}")
    return proc.stdout


def search_titles(query: str, limit: int) -> list[tuple[str, str]]:
    """Return ``(md5, row_text)`` pairs so hits can be pre-filtered by title.

    The Rich table wraps long titles over several lines; every line until the
    next MD5-bearing line belongs to the same row, so the row text is joined.
    """
    try:
        out = _aa("search", query, "-e", "epub", "-l", "en", "-n", str(limit), "--no-prompt")
    except AaMetaError as exc:
        if "No results" in str(exc):
            return []
        raise
    rows: list[tuple[str, list[str]]] = []
    for line in out.splitlines():
        cells = [c.strip() for c in re.split(r"[│|]", line) if c.strip()]
        if not cells:
            continue
        found = MD5_RE.search(line)
        if found:
            rows.append((found.group(0), cells))
        elif rows and not set(line.strip()) <= set("─┼├┤╭╮╰╯┬┴━ "):
            rows[-1][1].extend(cells)
    seen: dict[str, str] = {}
    for md5, cells in rows:
        text = " ".join(c for c in cells if not MD5_RE.fullmatch(c) and not c.isdigit())
        seen.setdefault(md5, text)
    return list(seen.items())


def fetch_record(md5: str) -> dict[str, Any]:
    """Return ``aa-meta info <md5> --json`` as a dict."""
    out = _aa("info", md5, "--json")
    start = out.find("{")
    if start < 0:
        raise AaMetaError(f"no JSON in aa-meta info output for {md5}")
    return dict(json.loads(out[start:]))


# --------------------------------------------------------------------------- #
# Matching and scoring
# --------------------------------------------------------------------------- #
def normalize(text: str) -> str:
    """Lower-case, strip accents and punctuation, collapse whitespace."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9 ]+", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def main_title(title: str) -> str:
    """Drop subtitles such as ``: A LitRPG Adventure`` or ``(Book 1)``."""
    title = re.split(r"\s[:–—-]\s|:\s", title, maxsplit=1)[0]
    return re.sub(r"\s*[(\[].*?[)\]]\s*", " ", title).strip()


STOPWORDS = frozenset(
    "a an the of and or in on to for at by with from book books vol volume part".split()  # noqa: SIM905
)


def content_words(text: str) -> set[str]:
    """Normalised words of ``text`` minus stopwords and bare numbers."""
    return {w for w in normalize(text).split() if w not in STOPWORDS and not w.isdigit()}


def title_overlaps(want: str, got: str) -> bool:
    """Whether at least half (rounded up) of the wanted title's content words appear."""
    want_words = content_words(main_title(want))
    if not want_words:
        return True
    need = -(-len(want_words) // 2)
    return len(want_words & content_words(got)) >= need


def has_number(text: str, number: str) -> bool:
    """Whether ``number`` appears as a whole number in ``text`` (1 ≠ 13 ≠ 14)."""
    return re.search(rf"(?<![\d.]){re.escape(number)}(?![\d.])", text) is not None


def numbers_in(text: str) -> set[str]:
    """All standalone integers in ``text``."""
    return set(re.findall(r"(?<![\d.])\d{1,3}(?![\d.])", text))


def author_names(raw: str) -> list[str]:
    """Split an author field into normalised "first last" names.

    Handles ``"Weir, Andy"`` (inverted), ``"Andy Weir; cloudLibrary"`` and
    ``"A & B"`` / ``"A and B"`` lists.
    """
    names: list[str] = []
    for part in re.split(r"\s*(?:;|&|\band\b|/)\s*", raw):
        part = part.strip()
        if part.count(",") == 1:
            last, first = (x.strip() for x in part.split(","))
            part = f"{first} {last}"
        if norm := normalize(part):
            names.append(norm)
    return names


def author_match(wanted: str, raw: str) -> str:
    """Return ``"exact"``, ``"partial"`` (surname only) or ``""`` for no match."""
    want = normalize(wanted)
    names = author_names(raw)
    if not want:
        return ""
    if want in names or any(set(want.split()) == set(n.split()) for n in names):
        return "exact"
    surname = want.split()[-1]
    return "partial" if any(surname in n.split() for n in names) else ""


SELF_PUBLISHED = frozenset({"independently published", "self published", "createspace", "kdp"})


def publisher_quality(publisher: str, author: str, title: str) -> str:
    """Rate a publisher field as ``"real"``, ``"weak"`` or ``"placeholder"``.

    Placeholders are empty/"unknown", the author's own name, or a repeat of the
    series title ("Primal Hunter"). Self-publishing imprints are "weak": honest,
    but they say less about the record's quality than a named house.
    """
    pub = normalize(publisher)
    if not pub or pub == "unknown":
        return "placeholder"
    if any(set(pub.split()) == set(n.split()) for n in author_names(author)):
        return "placeholder"
    words = content_words(pub)
    if words and words <= content_words(title):
        return "placeholder"
    return "weak" if pub in SELF_PUBLISHED else "real"


@dataclass
class Candidate:
    """One ranked record with the reasons behind its score."""

    md5: str
    title: str
    author: str
    score: int
    passes: bool
    reasons: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    publisher: str = ""
    year: int | None = None
    size_bytes: int | None = None
    cover_url: str = ""
    isbns: list[str] = field(default_factory=list)
    asin: list[str] = field(default_factory=list)
    content_type: str = ""
    series_index: str = ""
    publisher_line: str = ""


def _isbns(rec: dict[str, Any]) -> list[str]:
    ids = rec.get("identifiers") or {}
    raw = [*ids.get("isbn13", []), *ids.get("isbn10", [])]
    return list(dict.fromkeys(i.replace("-", "") for i in raw))


def evaluate(
    rec: dict[str, Any],
    *,
    title: str,
    author: str | None,
    number: str | None,
    allow_omnibus: bool,
) -> Candidate:
    """Apply the record-level gate (English, EPUB, cover, metadata) and score."""
    problems: list[str] = []
    reasons: list[str] = []
    score = 0
    rec_title = str(rec.get("title", ""))
    rec_author = str(rec.get("author", ""))
    langs = [str(x).lower() for x in rec.get("languages") or []]
    isbns = _isbns(rec)
    asin = list((rec.get("identifiers") or {}).get("asin", []))
    size = rec.get("size_bytes")

    # --- hard requirements --------------------------------------------------
    if str(rec.get("extension", "")).lower() != "epub":
        problems.append(f"not an EPUB ({rec.get('extension') or 'unknown'})")
    if not langs:
        problems.append("no language recorded")
    elif any(not lang.startswith("en") for lang in langs):
        problems.append(f"not English-only (languages={langs})")
    if not rec.get("cover_url"):
        problems.append("record has no cover")
    has_meta = bool(rec.get("publisher") or rec.get("description") or isbns or asin)
    if not has_meta:
        problems.append("no publisher, description, ISBN or ASIN")
    if not allow_omnibus and OMNIBUS_RE.search(rec_title):
        problems.append("omnibus / multi-book bundle")
    if number is not None:
        # Use the title, then the publisher line ("…, Book 1, …") for the number.
        haystack = f"{rec_title} {rec.get('publisher_line', '')}"
        if not has_number(rec_title, number) and not has_number(haystack, number):
            problems.append(f"series number {number} not found")
        elif (other := numbers_in(main_title(rec_title)) - {number}) and not has_number(
            main_title(rec_title), number
        ):
            problems.append(f"title carries a different number ({', '.join(sorted(other))})")

    want = normalize(main_title(title))
    got = normalize(main_title(rec_title))
    # Substring either way, else word overlap ("Hail Mary" ~ "Project Hail Mary").
    if want and want not in got and got not in want and not title_overlaps(title, rec_title):
        problems.append(f"title mismatch ({rec_title!r})")
    match = author_match(author, rec_author) if author else ""
    if author and not match:
        problems.append(f"author mismatch ({rec_author!r})")

    # --- soft preferences ---------------------------------------------------
    # Identifiers and a real publisher are the best signal that the record is a
    # retail edition with complete OPF metadata, so they outweigh title polish.
    if got == want:
        score += 20
        reasons.append("exact title match")
    elif want and want in got:
        score += 10
        reasons.append("title contains query")
    if match == "exact":
        score += 10
        reasons.append("author match")
    if rec.get("cover_url"):
        score += 10
        reasons.append("has cover")
    if rec.get("description"):
        score += 6
        reasons.append("has description")
    publisher = str(rec.get("publisher", ""))
    quality = publisher_quality(publisher, rec_author, rec_title)
    if quality == "real":
        score += 10
        reasons.append(f"publisher: {publisher}")
    elif quality == "weak":
        score += 4
        reasons.append(f"self-published imprint: {publisher}")
    elif publisher:
        reasons.append(f"placeholder publisher ({publisher!r})")
    if isbns:
        score += 15
        reasons.append("has ISBN")
    if asin:
        score += 4
        reasons.append("has ASIN")
    if rec.get("year"):
        score += 2
    if str(rec.get("content_type", "")).startswith(("book_fiction", "book_nonfiction")):
        score += 4
        reasons.append(f"content type {rec['content_type']}")
    if isinstance(size, int):
        if size < MIN_SIZE_BYTES:
            score -= 25
            reasons.append("suspiciously small file (sample?)")
        elif size > MAX_SIZE_BYTES:
            score -= 10
            reasons.append("very large file")
    score += min(len(rec.get("sources") or []), 4) * 2

    return Candidate(
        md5=str(rec.get("md5", "")),
        title=rec_title,
        author=rec_author,
        score=score,
        passes=not problems,
        reasons=reasons,
        problems=problems,
        languages=langs,
        publisher=str(rec.get("publisher", "")),
        year=rec.get("year"),
        size_bytes=size if isinstance(size, int) else None,
        cover_url=str(rec.get("cover_url", "")),
        isbns=isbns,
        asin=asin,
        content_type=str(rec.get("content_type", "")),
        series_index=str(rec.get("series_index") or ""),
        publisher_line=str(rec.get("publisher_line") or ""),
    )


def prefilter(rows: list[tuple[str, str]], title: str, number: str | None, allow_omnibus: bool) -> list[str]:
    """Cheaply drop search rows that obviously are not the book, keeping order.

    Saves ``info`` requests (each one is a page fetch behind DDoS-Guard).
    """
    keep: list[tuple[int, str]] = []
    for idx, (md5, text) in enumerate(rows):
        if not title_overlaps(title, text):
            continue
        # Drop rows that name a *different* number; keep rows with no number at all
        # ("Book One" spelled out) so the detailed check can decide.
        if number is not None and not has_number(text, number) and numbers_in(text):
            continue
        if not allow_omnibus and OMNIBUS_RE.search(text):
            continue
        keep.append((idx, md5))
    return [md5 for _, md5 in keep]


def number_conflict(candidates: list[Candidate], number: str | None) -> dict[str, Any] | None:
    """Detect "right title, wrong number": every title/author match failed only on the number.

    That usually means the user's series number is wrong (e.g. they said book 3
    for a title that is book 4), which should be surfaced rather than retried.
    """
    if number is None:
        return None

    def is_number_problem(p: str) -> bool:
        return "series number" in p or "different number" in p

    # The right book in every respect except the number (other gaps, like a
    # missing cover, don't matter for *which* number the records carry).
    only_number = [
        c
        for c in candidates
        if any(is_number_problem(p) for p in c.problems)
        and not any("title mismatch" in p or "author mismatch" in p or "omnibus" in p for p in c.problems)
    ]
    if not only_number:
        return None
    seen: dict[str, int] = {}
    for c in only_number:
        found = {c.series_index, *numbers_in(main_title(c.title))}
        found |= set(re.findall(r"(?:book|#|vol\.?)\s*(\d{1,3})\b", f"{c.title} {c.publisher_line}", re.I))
        for n in (str(int(x)) for x in found if x.isdigit()):
            if n != number:
                seen[n] = seen.get(n, 0) + 1
    likely = max(seen, key=lambda k: seen[k]) if seen else None
    return {
        "requested": number,
        "records_say": likely,
        "matching_records": len(only_number),
        "hint": "Title matches but the series number does not; confirm the number with the user.",
    }


def cmd_find(args: argparse.Namespace) -> int:
    """Search, fetch details for the best few hits, rank and print JSON."""
    title: str = args.title or args.query
    query: str = args.query or " ".join(x for x in (title, args.number, args.author) if x)
    try:
        rows = search_titles(query, args.limit)
    except AaMetaError as exc:
        print(json.dumps({"error": str(exc), "query": query}), file=sys.stdout)
        return 2
    shortlist = prefilter(rows, title, args.number, args.allow_omnibus)
    dropped = len(rows) - len(shortlist)
    shortlist = shortlist[: args.max_details]
    candidates: list[Candidate] = []
    errors: dict[str, str] = {}
    blocked = False
    consecutive = 0
    for md5 in shortlist:
        try:
            rec = fetch_record(md5)
        except (AaMetaError, json.JSONDecodeError) as exc:
            errors[md5] = str(exc)
            consecutive += 1
            # Two failures in a row almost always mean the browser check is
            # blocking us; more requests only make it worse.
            if consecutive >= 2:
                blocked = True
                break
            continue
        consecutive = 0
        candidates.append(
            evaluate(
                rec, title=title, author=args.author, number=args.number, allow_omnibus=args.allow_omnibus
            )
        )
    candidates.sort(key=lambda c: (c.passes, c.score), reverse=True)
    best = next((c for c in candidates if c.passes), None)
    conflict = number_conflict(candidates, args.number) if best is None else None
    print(
        json.dumps(
            {
                "query": query,
                "search_hits": len(rows),
                "dropped_by_title_prefilter": dropped,
                "detailed": len(candidates),
                "best": asdict(best) if best else None,
                "candidates": [asdict(c) for c in candidates],
                "number_conflict": conflict,
                "blocked": blocked,
                "incomplete": blocked or len(candidates) < len(shortlist),
                "errors": errors,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if best else 1


# --------------------------------------------------------------------------- #
# EPUB verification
# --------------------------------------------------------------------------- #
@dataclass
class EpubReport:
    """What the EPUB file itself says about language, metadata and cover."""

    path: str
    ok: bool
    title: str | None = None
    creators: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    identifiers: list[str] = field(default_factory=list)
    publisher: str | None = None
    cover: str | None = None
    cover_method: str | None = None
    cover_bytes: int | None = None
    problems: list[str] = field(default_factory=list)


def _opf_path(archive: zipfile.ZipFile) -> str | None:
    """Locate the OPF package document via ``META-INF/container.xml``."""
    try:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
    except KeyError, ET.ParseError:
        return None
    rootfile = container.find(f".//{CONTAINER_NS}rootfile")
    return rootfile.get("full-path") if rootfile is not None else None


def _texts(meta: ET.Element, tag: str) -> list[str]:
    return [el.text.strip() for el in meta.iter(f"{DC_NS}{tag}") if el.text and el.text.strip()]


def find_cover(manifest: ET.Element, metadata: ET.Element) -> tuple[str | None, str | None]:
    """Return ``(href, method)`` of the cover image declared by the OPF.

    Checks, in order: the EPUB 3 ``properties="cover-image"`` item, the EPUB 2
    ``<meta name="cover" content="ID">`` pointer, then any image item whose id
    or href mentions "cover".
    """
    items = list(manifest.iter(f"{OPF_NS}item"))
    for item in items:
        if "cover-image" in (item.get("properties") or "").split():
            return item.get("href"), "epub3 cover-image property"
    for meta in metadata.iter(f"{OPF_NS}meta"):
        if (meta.get("name") or "").lower() == "cover" and (ref := meta.get("content")):
            for item in items:
                if item.get("id") == ref and (item.get("media-type") or "").startswith("image/"):
                    return item.get("href"), "epub2 meta name=cover"
    for item in items:
        if (item.get("media-type") or "") in IMAGE_TYPES and "cover" in (
            f"{item.get('id', '')} {item.get('href', '')}".lower()
        ):
            return item.get("href"), "image item named cover"
    return None, None


def verify_epub(path: Path) -> EpubReport:
    """Check the EPUB at ``path`` for English DC metadata and an embedded cover."""
    report = EpubReport(path=str(path), ok=False)
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        report.problems.append(f"not a readable EPUB/zip: {exc}")
        return report
    with archive:
        names = set(archive.namelist())
        opf = _opf_path(archive)
        if not opf or opf not in names:
            report.problems.append("no OPF package document")
            return report
        try:
            root = ET.fromstring(archive.read(opf))
        except ET.ParseError as exc:
            report.problems.append(f"OPF is not valid XML: {exc}")
            return report
        metadata = root.find(f"{OPF_NS}metadata")
        manifest = root.find(f"{OPF_NS}manifest")
        if metadata is None or manifest is None:
            report.problems.append("OPF lacks <metadata> or <manifest>")
            return report

        titles = _texts(metadata, "title")
        report.title = titles[0] if titles else None
        report.creators = _texts(metadata, "creator")
        report.languages = _texts(metadata, "language")
        report.identifiers = _texts(metadata, "identifier")
        pubs = _texts(metadata, "publisher")
        report.publisher = pubs[0] if pubs else None

        href, method = find_cover(manifest, metadata)
        if href:
            # hrefs are relative to the OPF's folder and may be URL-encoded.
            from urllib.parse import unquote

            full = str(PurePosixPath(opf).parent / unquote(href)).removeprefix("./")
            full = full[2:] if full.startswith("./") else full
            if full in names:
                report.cover, report.cover_method = full, method
                report.cover_bytes = archive.getinfo(full).file_size
            else:
                report.problems.append(f"cover declared ({href}) but missing from archive")
        else:
            report.problems.append("no cover image declared in OPF")

    if not report.title:
        report.problems.append("missing dc:title")
    if not report.creators:
        report.problems.append("missing dc:creator")
    if not report.languages:
        report.problems.append("missing dc:language")
    elif not any(lang.lower().startswith("en") for lang in report.languages):
        report.problems.append(f"dc:language is not English ({report.languages})")
    if report.cover_bytes is not None and report.cover_bytes < 2_000:
        report.problems.append(f"cover image is tiny ({report.cover_bytes} bytes), likely a placeholder")
    report.ok = not report.problems
    return report


def cmd_verify(args: argparse.Namespace) -> int:
    """Verify each EPUB given and print one JSON report per file."""
    reports = [verify_epub(Path(p)) for p in args.paths]
    print(json.dumps([asdict(r) for r in reports], indent=2, ensure_ascii=False))
    return 0 if all(r.ok for r in reports) else 1


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("find", help="search and rank English EPUB candidates (no download)")
    f.add_argument("--title", required=True, help="book title, without series number")
    f.add_argument("--author", help="author name (strongly recommended)")
    f.add_argument("--number", help="series number, e.g. 3 — matched as a whole number")
    f.add_argument("--query", help="override the search string sent to the site")
    f.add_argument("--limit", type=int, default=25, help="search results to read (default 25)")
    f.add_argument("--max-details", type=int, default=10, help="records to fetch with info (default 10)")
    f.add_argument("--allow-omnibus", action="store_true", help="keep box sets / multi-book bundles")
    f.set_defaults(func=cmd_find)

    v = sub.add_parser("verify", help="check a downloaded EPUB for English metadata and a cover")
    v.add_argument("paths", nargs="+")
    v.set_defaults(func=cmd_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
