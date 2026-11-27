"""Command-line entry point (also what the Finder Quick Action runs)."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from typing import Annotated

import typer
from loguru import logger
from rich.console import Console

from book_dir_org.app import run
from book_dir_org.macos import MacUI

LOG_FILE = Path.home() / "Library" / "Logs" / "book-dir-org.log"

app = typer.Typer(add_completion=False, help="Gather a book's files into one consistently named folder.")


def configure_logging(verbose: bool) -> None:
    """Log to ``~/Library/Logs/book-dir-org.log`` (Quick Actions have no visible stderr),
    and to stderr as well when run from a terminal."""
    logger.remove()
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logger.add(LOG_FILE, level="DEBUG", rotation="1 MB", retention=3)
    if sys.stderr.isatty():
        logger.add(sys.stderr, level="DEBUG" if verbose else "WARNING")


@app.command()
def main(
    paths: Annotated[
        list[Path] | None,
        typer.Argument(help="Items selected in Finder. Their folder is where the chooser opens."),
    ] = None,
    selected: Annotated[
        bool, typer.Option("--selected", "-s", help="Use PATHS as the selection; skip the file chooser.")
    ] = False,
    name: Annotated[str | None, typer.Option("--name", "-n", help="Book name; skip guessing.")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show the plan; move nothing.")] = False,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Debug logging to stderr.")] = False,
) -> None:
    """Pick up to 5 book files, name them after the book, and move them into
    ``<current folder>/<book name>/``."""
    configure_logging(verbose)
    ui = MacUI()
    console = Console(stderr=True) if sys.stderr.isatty() else None
    try:
        code = run(paths or [], ui, selected=selected, name=name, dry_run=dry_run, console=console)
    except Exception as exc:  # surface anything unexpected instead of failing silently in Finder
        logger.exception("Organize Book failed")
        with contextlib.suppress(RuntimeError):
            ui.alert("Organize Book failed", f"{exc}\n\nSee {LOG_FILE}", ["OK"])
        code = 1
    raise typer.Exit(code)
