# book-dir-org

A Finder **Quick Action** ("Organize Book") that gathers one book's files into a
single, consistently named folder.

## What it does

1. Right-click a file (or a folder) in Finder → **Quick Actions → Organize Book**.
2. A file chooser opens in the current folder. Pick 1–5 files, one per role:

   | Role            | Accepted                                                         | Rule                                                         |
   | --------------- | ---------------------------------------------------------------- | ------------------------------------------------------------ |
   | Audiobook       | `.mp3 .m4b .m4a .aac .flac .ogg .opus .wav`                      | at most one                                                  |
   | Audiobook cover | `.png .jpg .jpeg .gif .webp .avif .bmp .tif .tiff .heic`         | roughly square (long side ≤ 10% longer than short side)      |
   | Ebook           | `.epub`                                                          | smaller than the audiobook, or < 100 MB without one          |
   | Ebook cover     | same image types                                                 | rectangular                                                  |
   | Readaloud       | `.epub` with synced audio (SMIL media overlays)                  | larger than the audiobook                                    |

   An invalid selection shows why and lets you choose again.
3. The book name is parsed from the filenames (author segments, "cover",
   "(Unabridged)", `[ASIN]` tags etc. are stripped). If the files disagree or no
   name can be found, you're asked for it, pre-filled with the best guess.
4. A folder named after the book is created in the current folder (if you're
   already inside a folder with the book's name, the files are just renamed
   there), and the files are moved and renamed:

   ```
   The Primal Hunter 1.epub
   The Primal Hunter 1 cover.jpeg
   The Primal Hunter 1.m4b
   The Primal Hunter 1 audiobook cover.jpeg
   The Primal Hunter 1 (readaloud).epub
   ```

   Nothing is ever overwritten: if a target name already exists, nothing moves.
5. A status card slides in at the top right with one tile per file type.
   Files that are present show as completed tiles (check mark, calm gradient in
   that type's colour); missing ones are hollow with a vibrant, pulsing dashed
   outline. Click the card to reveal the folder in Finder; it dismisses itself
   after 4 seconds (6 if files are missing; hovering keeps it open). If the panel helper isn't
   built, a plain notification lists what's missing instead.

Logs go to `~/Library/Logs/book-dir-org.log`.

## Install

```bash
./install-quick-action.sh
```

This runs `uv sync`, builds the SwiftUI status card (`panel/BookStatusPanel.swift`,
needs Xcode or the command-line tools), copies `quick-action/Organize Book.workflow` into
`~/Library/Services` pointed at this checkout, and refreshes the Services menu.
Re-run it if you move the project.

### Organize Book with Claude

A second Quick Action hands the selection to Claude Code instead of the CLI:

```bash
./install-claude-quick-action.sh
```

This installs the `organize-book-files` skill into `~/.claude/skills` and the
**Organize Book with Claude** Quick Action. Select files or a folder in Finder →
right-click → **Quick Actions → Organize Book with Claude**. A Terminal window
opens running `claude "/organize-book-files <selected paths>"` in the folder
that contains the selection; Claude shows a dry-run plan before moving anything.

## Command line

```bash
uv run book-dir-org --help
uv run book-dir-org --selected --dry-run ~/Downloads/incoming/*   # preview, no chooser
uv run book-dir-org --selected --name "The Primal Hunter 1" FILES…
```

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests
```

Layout: `models` (roles, extensions, thresholds) · `media` (sips/EPUB probing) ·
`classify` (role assignment + validation) · `status_panel` (status card payload/launch) · `naming` (name guessing, target
filenames) · `organize` (plan, conflict check, move, missing audit) · `macos`
(AppleScript dialogs/notifications) · `app` (the flow) · `cli` (Typer entry point).

Preview the status card without organizing anything:

```bash
.build/book-status-panel --payload "$(uv run python -c 'import json; from pathlib import Path; from book_dir_org.models import Role; from book_dir_org.status_panel import build_payload; print(json.dumps(build_payload("Demo Book", Path.home(), [Role.READALOUD])))')"
```

Add `--snapshot card.png [--dark]` to render it to an image instead.
