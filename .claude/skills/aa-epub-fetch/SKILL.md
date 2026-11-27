---
name: aa-epub-fetch
description: Find (and optionally download) a specific EPUB ebook on Anna's Archive (annas-archive.gl) using the local `aa-meta` CLI, guaranteeing the pick is English, has a cover, and carries real metadata. Use this whenever the user asks to find, grab, get, fetch, look up or download an ebook / epub / "the book" for a title or series entry, wants an MD5 for a book on Anna's Archive or AA, mentions aa-meta or aa-tui, or is filling a missing ebook slot for book-dir-org — even if they don't say "Anna's Archive" or "English". Not for audiobooks or cover-art-only requests.
---

# Find an English EPUB with cover and metadata on Anna's Archive

The user has two local tools for Anna's Archive:

- **`aa-meta`**: a scriptable CLI. Use this one. It has four commands: `search`, `info <md5> --json`, `download <md5> -o DIR` and `cookies`.
- **`aa-tui`**: an interactive Textual browser. You can't drive it from Bash. Only suggest it when the user wants to browse by hand, e.g. `aa-tui "project hail mary"`.

The mirror defaults to `annas-archive.gl`. `AA_BASE_URL` overrides it.

## What counts as a good result

Search results are noisy. The same query returns omnibus bundles, the wrong book in the series, other languages, samples, and bare files with no metadata. The user wants exactly **one** file, and it must be all of the following:

1. **The right book**: right title, right author, and the exact series number. Book 1 must not match 13 or 14. Not a box set unless the user asked for one.
2. **English only**: the record's `languages` are all `en*`, and the EPUB's own `dc:language` is English.
3. **Has a cover**: the record has a `cover_url`, and, once downloaded, the EPUB itself embeds a cover image. These are separate checks. `cover_url` is often an OpenLibrary picture that says nothing about the file.
4. **Has metadata**: the record has a publisher, description or ISBN/ASIN, and the EPUB's OPF has `dc:title` and `dc:creator`.

## Workflow

### 1. Pin down the book

Pull these out of the request:
- **title**: no series number, no subtitle.
- **author**.
- **series number**, if any.

If the user gives only a series name plus "book 3", pass `--number 3`.
If they give both an entry title and a number (*"DCC book 3 (The Gate of the Feral Gods)"*), search by the entry title with `--number`. Users often misremember numbers, and the script will flag a mismatch. If the title is ambiguous and there's no author, a quick web check for the author is cheaper than ranking the wrong books. Book-dir-org names look like `The Primal Hunter 1`. Read that as title `The Primal Hunter`, number `1`.

### 2. Search and rank (no download)

```bash
python3 .claude/skills/aa-epub-fetch/scripts/aa_epub.py find \
  --title "The Primal Hunter" --author "Zogarth" --number 1
```

Here is what it does:
1. Runs `aa-meta search … -e epub -l en`.
2. Drops rows that are clearly wrong: title mismatch, a different number, or an omnibus.
3. Fetches `info --json` for at most 10 of the remaining rows. Each one is a page load behind DDoS-Guard, so don't raise this casually.
4. Applies the requirements above and ranks the passing records.

It prints JSON:
- `best` is the top passing candidate.
- `candidates` lists every record that was examined, each with `reasons` and `problems`.

It exits 1 when nothing passes.

**How ranking works.** Records that pass the requirements are ranked mainly on how likely they are to be a retail edition with complete metadata inside the file. That means:
- **ISBN** and a **real publisher** count most. Placeholder publishers (the author's own name, or a repeat of the series title) get no credit, and self-publishing imprints get a little.
- Then cover, description and title match.

Trust `best` unless its `reasons` show something the script can't judge. If you overrule it, say why.

**When `number_conflict` is set.** The title and author matched, but every match carried a different series number. For example, `records_say: "4"` when the user asked for 3. This usually means the user's number is wrong. Don't just drop `--number` and pick something. Tell the user that the records list this title as book N, and ask which they want, or offer both picks if that's cheap: rerun with the corrected number and, optionally, search the actual book 3 by its title.

The script runs in about 30 seconds. Run it from the book-dir-org repo root, or use the absolute script path.

**When nothing passes:**
- Read the `problems` lists and adjust. You can drop `--number` if the editions spell it out ("Book One") and there is no `number_conflict`. You can try `--query "<isbn>"` or `--query "<title> <author>"`. You can raise `--limit`.
- Retry at most twice.
- If it still fails, tell the user what was found and why each candidate failed. A near miss they can judge, like "only an English/Spanish dual-language record", is more useful than silence.

**Never relax the English, cover or metadata requirements silently.** If the only copies fail one of them, say so and let the user decide.

**When `incomplete` is true,** some records couldn't be fetched, so `best` is only the best of the records that were. Don't present it as the pick. If `blocked` is also true, the script stopped early because lookups kept failing. Fix access first (see below), then rerun.

**Other entries in a series.** Don't name other books in a series from memory, such as "book 3 is actually X". Series orders are easy to misremember. Name one only when a record shows it, e.g. a `series_index` or "#3" in `publisher_line`. Otherwise just say the number didn't match and ask.

**When blocked:** if `aa-meta` reports a 403 or DDoS-Guard block, it re-reads cookies from Chrome and retries once by itself. If it still fails, or errors say "No annas-archive.gl cookies in chrome", stop. Ask the user to open annas-archive.gl in Chrome (signed in, past the browser check) and then run `aa-meta cookies`. Don't hunt for cookies yourself.

### 3. Report the pick

Show the user:
- title, author, publisher and year
- MD5
- size
- ISBN/ASIN if present
- why it won, plus a one-line note on any runner-up that was close

If the user only asked to *find* the book, stop here.

### 4. Download (only when asked)

There are **25 fast downloads a day**, so download only the top candidate:

```bash
aa-meta download <md5> -o "<dest dir>"
```

- **Always pass `-o`.** The default is a relative `downloads/` folder, not `~/Downloads`. If the user gives no destination, use `~/Downloads`.
- **Auth:** the download needs `AA_SECRET_KEY` or `AA_OP_REF`, which is a 1Password reference read with `op`. If it fails with "No API key source" or an `op read` error:
  1. Stop.
  2. Tell the user to set one, e.g. `export AA_OP_REF="op://<vault>/<item>/<field>"` in `~/.zshenv`.
  3. Give them the MD5 and the exact command to run once it's set.

  Don't search the disk or the vault for keys.

### 5. Verify the file

```bash
python3 .claude/skills/aa-epub-fetch/scripts/aa_epub.py verify "<downloaded.epub>"
```

This checks the OPF for `dc:title`, `dc:creator` and English `dc:language`, and checks that the cover image is embedded:
- an EPUB 3 `cover-image` item,
- an EPUB 2 `<meta name="cover">` entry, or
- an image item named cover.

**If `ok` is false:**
- Tell the user which check failed.
- Offer the next passing candidate from step 2. It costs another download, so ask unless they already said to keep trying.
- Leave the failed file where it is and mention it. Don't delete it.

### 6. Hand off to book-dir-org (optional)

If the user is assembling a book folder, the verified EPUB is the **Ebook** role. They can run the Finder "Organize Book" quick action or use:

```bash
uv run book-dir-org --selected --name "<Title N>" <files…>
```

## Reference: the record fields used

`aa-meta info <md5> --json` returns:

| Field | Type | Notes |
|---|---|---|
| `title` | string | |
| `author` | string | |
| `publisher` | string | |
| `publisher_line` | string | Often holds "Book 1". |
| `series` | string | Unreliable: it often parses as just "Book". |
| `year` | number | |
| `languages` | list | |
| `extension` | string | |
| `size_bytes` | number | |
| `content_type` | string | `book_fiction`, `book_nonfiction` or `book_unknown`. |
| `cover_url` | string | |
| `description` | string | |
| `identifiers` | object | Keys: `isbn13`, `isbn10`, `asin`, `open_library`, … |
| `sources` | list | `zlib`, `lgli`, … |

A record with more independent sources is usually a better-maintained copy.
