"""test_row_extract.py: tests for sync/sync.py's extraction logic.

No network involved: these test the pure parsing and date-math functions against the
ops-example fixtures. Connector round-trips are covered separately in test_sinks.py.

Run: pytest tests/test_row_extract.py -q
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sync import sync  # noqa: E402

CLOSE_FILE = REPO_ROOT / "ops-example" / "weekly" / "2026-08" / "2026-W32-close.md"
OPEN_FILE = REPO_ROOT / "ops-example" / "weekly" / "2026-08" / "2026-W33-open.md"
CONFIG_FILE = REPO_ROOT / "weekloop.config.example.yaml"


def test_week_ending_computes_friday_of_iso_week():
    assert sync.week_ending("2026-W32") == date(2026, 8, 7)
    assert sync.week_ending("2026-W33") == date(2026, 8, 14)


def test_week_ending_rejects_malformed_input():
    with pytest.raises(sync.SyncError):
        sync.week_ending("not-a-week")


def test_read_frontmatter():
    fm = sync.read_frontmatter(CLOSE_FILE.read_text())
    assert fm["flavour"] == "close"
    assert fm["status"] == "locked"
    assert fm["iso_week"] == "2026-W32"


def test_extract_rows_table_close_file():
    rows = sync.extract_rows_table(CLOSE_FILE.read_text())
    assert len(rows) == 3
    initiatives = {r["Initiative"] for r in rows}
    assert initiatives == {"fleet-telematics-rollout", "depot-consolidation", "vendor-panel-refresh"}
    fleet = next(r for r in rows if r["Initiative"] == "fleet-telematics-rollout")
    assert fleet["Health"] == "Green"
    assert fleet["Owner"] == "Alex Chen"


def test_build_sync_rows_close_is_actual_entry():
    config = yaml.safe_load(CONFIG_FILE.read_text())
    rows, meta = sync.build_sync_rows(CLOSE_FILE, config)
    assert meta["flavour"] == "close"
    assert meta["week_ending"] == date(2026, 8, 7)
    assert len(rows) == 3
    assert all(r["Entry"] == "Actual" for r in rows)
    assert all(r["Week Ending"] == "2026-08-07" for r in rows)


def test_build_sync_rows_open_is_plan_entry():
    config = yaml.safe_load(CONFIG_FILE.read_text())
    rows, meta = sync.build_sync_rows(OPEN_FILE, config)
    assert meta["flavour"] == "open"
    assert len(rows) == 3
    assert all(r["Entry"] == "Plan" for r in rows)


def test_unlisted_initiative_is_skipped_not_pushed():
    config = yaml.safe_load(CONFIG_FILE.read_text())
    config["initiatives"] = ["fleet-telematics-rollout"]  # drop the other two
    rows, meta = sync.build_sync_rows(CLOSE_FILE, config)
    assert len(rows) == 1
    assert rows[0]["Initiative"] == "fleet-telematics-rollout"
    assert set(meta["skipped_initiatives"]) == {"depot-consolidation", "vendor-panel-refresh"}
