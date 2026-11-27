"""The Quick Action's end-to-end flow: pick files → classify → name → move → report."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from loguru import logger
from rich.console import Console
from rich.table import Table

from book_dir_org.classify import Classification, classify
from book_dir_org.macos import UI, finder_current_folder
from book_dir_org.media import probe
from book_dir_org.models import MAX_ITEMS, Role
from book_dir_org.naming import guess_book_name, sanitize_name
from book_dir_org.organize import Plan, build_plan, execute, find_conflicts, missing_roles

CHOOSE_PROMPT = (
    f"Select up to {MAX_ITEMS} files for one book: audiobook, audiobook cover (square), "
    "ebook (.epub), ebook cover (rectangular) and readaloud (.epub). "
    "⌘-click to select several."
)
CHOOSE_AGAIN = "Choose Again"


def resolve_current_dir(
    paths: Sequence[Path], finder: Callable[[], Path | None] = finder_current_folder
) -> Path | None:
    """Work out which folder the user is "in".

    * One folder selected in Finder → that folder.
    * Files selected → the folder containing the first one.
    * Nothing passed → the frontmost Finder window's folder.
    """
    if not paths:
        return finder()
    first = paths[0].expanduser().resolve()
    if len(paths) == 1 and first.is_dir():
        return first
    return first.parent


def evaluate(files: Sequence[Path]) -> Classification:
    """Probe and classify ``files``, rejecting folders and missing paths up front."""
    errors: list[str] = []
    for path in files:
        if path.is_dir():
            errors.append(f"“{path.name}” is a folder; select files only.")
        elif not path.exists():
            errors.append(f"“{path}” doesn’t exist.")
    if errors:
        return Classification(errors=errors)
    return classify([probe(p) for p in files])


def _choose_valid_files(
    ui: UI, current_dir: Path, preselected: Sequence[Path] | None
) -> Classification | None:
    """Get a valid selection, re-prompting until it's valid or the user cancels.

    With ``preselected`` files there is no chooser: an invalid set is reported
    once and ``None`` is returned.
    """
    while True:
        files = list(preselected) if preselected is not None else ui.choose_files(current_dir, CHOOSE_PROMPT)
        if files is None:
            logger.info("User canceled file selection")
            return None
        result = evaluate(files)
        if result.ok:
            return result
        logger.info("Rejected selection {}: {}", [f.name for f in files], result.errors)
        detail = "\n\n".join(result.errors)
        if preselected is not None:
            ui.alert("These files can’t be organized", detail, ["OK"])
            return None
        if ui.alert("That selection can’t be organized", detail, ["Cancel", CHOOSE_AGAIN]) != CHOOSE_AGAIN:
            return None


def _book_name(ui: UI, result: Classification, override: str | None) -> str | None:
    """Return the book name: the override, a confident guess, or the user's answer."""
    if override:
        return sanitize_name(override) or None
    guess = guess_book_name(result.assignments)
    logger.info("Name guess: {!r} (confident={})", guess.name, guess.confident)
    if guess.confident and guess.name and (name := sanitize_name(guess.name)):
        return name
    prompt = "Couldn’t work out the book’s name from the filenames. What is it?"
    default = guess.name or ""
    while True:
        answer = ui.ask_text(prompt, default)
        if answer is None:
            return None
        if name := sanitize_name(answer):
            return name
        prompt, default = "The book name can’t be empty. What is it?", answer


def render_plan(plan: Plan, console: Console) -> None:
    """Print the planned moves as a table."""
    table = Table(title=f"[bold]{plan.book_name}[/] → {plan.destination}")
    table.add_column("Role", style="cyan")
    table.add_column("From")
    table.add_column("To", style="green")
    for move in plan.moves:
        table.add_row(move.role.value, move.source.name, move.target.name)
    console.print(table)


def report(ui: UI, plan: Plan) -> list[Role]:
    """Show the user which files the book folder has, and return any still-missing roles."""
    missing = missing_roles(plan.destination, plan.book_name)
    ui.show_status(plan.book_name, plan.destination, missing)
    return missing


def run(
    paths: Sequence[Path],
    ui: UI,
    *,
    selected: bool = False,
    name: str | None = None,
    dry_run: bool = False,
    console: Console | None = None,
    finder: Callable[[], Path | None] = finder_current_folder,
) -> int:
    """Run the whole Quick Action.

    Args:
        paths: Items Finder passed in (or files given on the command line).
        ui: Dialog/notification implementation.
        selected: Treat ``paths`` as the final selection instead of opening the chooser.
        name: Book name to use instead of guessing/asking.
        dry_run: Show the plan without moving anything.
        console: Where to print the plan (``None`` for silent, e.g. under Automator).
        finder: Fallback for finding the current folder when ``paths`` is empty.

    Returns:
        Process exit code: 0 on success or user cancel, 1 on failure.
    """
    paths = [p.expanduser().resolve() for p in paths]
    current_dir = resolve_current_dir(paths, finder)
    if current_dir is None:
        ui.alert("No folder to work in", "Select a file or folder in Finder, then run Organize Book.", ["OK"])
        return 1
    logger.info("Current folder: {}", current_dir)

    result = _choose_valid_files(ui, current_dir, paths if selected else None)
    if result is None:
        return 0 if not selected else 1

    book_name = _book_name(ui, result, name)
    if book_name is None:
        logger.info("User canceled naming")
        return 0

    plan = build_plan(result.assignments, book_name, current_dir)
    if console is not None:
        render_plan(plan, console)
    if conflicts := find_conflicts(plan):
        logger.warning("Conflicts: {}", conflicts)
        ui.alert("Nothing was moved", "\n\n".join(conflicts), ["OK"])
        return 1
    if dry_run:
        logger.info("Dry run; not moving anything")
        return 0

    execute(plan)
    missing = report(ui, plan)
    logger.info("Organized {} into {} (missing: {})", book_name, plan.destination, [r.value for r in missing])
    return 0
