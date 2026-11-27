"""Plan, check and perform the moves into the book folder, then audit what's missing."""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from book_dir_org.models import (
    AUDIO_EXTENSIONS,
    IMAGE_EXTENSIONS,
    ROLE_ORDER,
    MediaInfo,
    Role,
)
from book_dir_org.naming import ROLE_SUFFIX, target_name


@dataclass(frozen=True, slots=True)
class Move:
    """One file to move/rename.

    Attributes:
        role: The file's role.
        source: Where the file is now.
        target: Where it will end up.
    """

    role: Role
    source: Path
    target: Path


@dataclass(frozen=True, slots=True)
class Plan:
    """Every move needed to build one book folder.

    Attributes:
        book_name: Final, sanitized book name.
        destination: The book folder (``<current folder>/<book name>``).
        moves: Moves in :data:`~book_dir_org.models.ROLE_ORDER`.
    """

    book_name: str
    destination: Path
    moves: tuple[Move, ...]


def build_plan(assignments: Mapping[Role, MediaInfo], book_name: str, current_dir: Path) -> Plan:
    """Work out where each file goes, without touching the disk.

    Args:
        assignments: Classified files.
        book_name: Sanitized book name.
        current_dir: The folder the user was working in. The book folder is
            created inside it — unless it already *is* the book folder (same
            name), in which case the files are renamed in place rather than
            nested in ``<book>/<book>``.

    Returns:
        The :class:`Plan`.
    """
    if current_dir.name.casefold() == book_name.casefold():
        destination = current_dir
    else:
        destination = current_dir / book_name
    moves = tuple(
        Move(role, info.path, destination / target_name(role, book_name, info.path.suffix))
        for role in ROLE_ORDER
        if (info := assignments.get(role)) is not None
    )
    return Plan(book_name, destination, moves)


def _same_file(a: Path, b: Path) -> bool:
    """``True`` if ``a`` and ``b`` are the same file (handles case-only renames on APFS)."""
    try:
        return a.samefile(b)
    except OSError:
        return False


def find_conflicts(plan: Plan) -> list[str]:
    """List reasons the plan can't run without overwriting something.

    Returns:
        Human-readable problems; empty when it's safe to proceed.
    """
    problems: list[str] = []
    if plan.destination.exists() and not plan.destination.is_dir():
        problems.append(f"“{plan.destination}” exists and isn’t a folder.")
        return problems
    for move in plan.moves:
        if move.target.exists() and not _same_file(move.source, move.target):
            problems.append(f"“{move.target.name}” already exists in “{plan.destination.name}”.")
    return problems


def execute(plan: Plan) -> list[Path]:
    """Create the book folder and move every file into it.

    Callers must check :func:`find_conflicts` first; this never overwrites —
    a target that appeared in the meantime raises :class:`FileExistsError`.

    Returns:
        Final paths of the moved files.
    """
    plan.destination.mkdir(parents=True, exist_ok=True)
    moved: list[Path] = []
    for move in plan.moves:
        if move.source == move.target:
            moved.append(move.target)
            continue
        if move.target.exists() and not _same_file(move.source, move.target):
            raise FileExistsError(move.target)
        logger.info("Moving {} → {}", move.source, move.target)
        if _same_file(move.source, move.target):
            move.source.rename(move.target)  # case-only rename on a case-insensitive volume
        else:
            shutil.move(move.source, move.target)
        moved.append(move.target)
    return moved


def _allowed_extensions(role: Role) -> frozenset[str]:
    """Extensions a finished file for ``role`` may have."""
    if role in (Role.AUDIOBOOK,):
        return AUDIO_EXTENSIONS
    if role in (Role.EBOOK_COVER, Role.AUDIOBOOK_COVER):
        return IMAGE_EXTENSIONS
    return frozenset({".epub"})


def missing_roles(destination: Path, book_name: str) -> list[Role]:
    """Return the roles with no correctly named file in ``destination``.

    The folder may have existed before this run, so it is scanned rather than
    trusting what was just moved. Matching ignores case.
    """
    present: set[tuple[str, str]] = set()
    if destination.is_dir():
        present = {(p.stem.casefold(), p.suffix.casefold()) for p in destination.iterdir() if p.is_file()}
    missing: list[Role] = []
    for role in ROLE_ORDER:
        stem = f"{book_name}{ROLE_SUFFIX[role]}".casefold()
        if not any((stem, ext) in present for ext in _allowed_extensions(role)):
            missing.append(role)
    return missing
