"""Tests for the status-card payload, helper discovery and launch fallback."""

from __future__ import annotations

import json
import stat
import time
from pathlib import Path

import pytest

from book_dir_org.models import Role
from book_dir_org.status_panel import (
    PANEL_ENV,
    build_payload,
    panel_binary,
    show_panel,
    status_text,
)


def test_payload_marks_each_role() -> None:
    """Every role appears once, in order, flagged present or missing."""
    payload = build_payload("Dune", Path("/books/Dune"), [Role.READALOUD, Role.EBOOK_COVER])
    assert payload["folder"] == "/books/Dune"
    assert payload["complete"] is False
    assert [(i["role"], i["present"]) for i in payload["items"]] == [
        ("ebook", True),
        ("ebook_cover", False),
        ("audiobook", True),
        ("audiobook_cover", True),
        ("readaloud", False),
    ]
    assert payload["items"][3]["label"] == "Audiobook Cover"
    json.dumps(payload)  # must be serialisable for the helper


def test_status_text() -> None:
    """Titles and subtitles reflect completeness."""
    assert status_text("Dune", []) == ("Book organized", "“Dune” has all 5 files.")
    assert status_text("Dune", [Role.EBOOK]) == ("Book folder incomplete", "“Dune” is missing 1 of 5 files.")


def test_panel_binary_respects_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The env override is used only when it points at an executable."""
    helper = tmp_path / "panel"
    helper.write_text("#!/bin/sh\n")
    monkeypatch.setenv(PANEL_ENV, str(helper))
    assert panel_binary() is None  # not executable yet
    helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
    assert panel_binary() == helper


def test_show_panel_without_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With no helper built, show_panel reports failure so callers can fall back."""
    monkeypatch.setenv(PANEL_ENV, str(tmp_path / "missing"))
    assert show_panel(build_payload("Dune", None, [])) is False


def test_show_panel_launches_helper(tmp_path: Path) -> None:
    """The helper is started with the JSON payload as its argument."""
    out = tmp_path / "args.json"
    helper = tmp_path / "panel"
    helper.write_text(f'#!/bin/sh\nprintf "%s" "$2" > "{out}"\n')
    helper.chmod(0o755)
    payload = build_payload("Dune", None, [Role.EBOOK])
    assert show_panel(payload, helper) is True
    for _ in range(50):  # detached process: wait briefly for it to write
        if out.exists() and out.stat().st_size:
            break
        time.sleep(0.05)
    assert json.loads(out.read_text()) == payload
