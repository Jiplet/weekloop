"""test_kanban_apply.py: tests for tools/kanban.py.

Every test copies ops-example/ into pytest's tmp_path first, so nothing here ever
touches the tracked fixtures. Covers: dry-run makes no changes, a real apply produces
the expected frontmatter and master.md changes, the orphan-fix path, and that a stale
diff (one whose claimed "old" status no longer matches the file) aborts cleanly with
no partial writes.

Run: pytest tests/test_kanban_apply.py -q
"""
from __future__ import annotations

import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import kanban  # noqa: E402

DIFF_PATH = REPO_ROOT / "ops-example" / "diffs" / "2026-W33-open.diff.md"
AS_OF = date(2026, 8, 10)


@pytest.fixture
def ops_copy(tmp_path):
    dest = tmp_path / "ops-example"
    shutil.copytree(REPO_ROOT / "ops-example", dest)
    return dest


def _kanban_dir(ops_copy: Path) -> Path:
    return ops_copy / "kanban"


def test_dry_run_changes_nothing(ops_copy):
    kanban_dir = _kanban_dir(ops_copy)
    before = {p: p.read_text() for p in kanban_dir.rglob("*.md")}

    diff = kanban.parse_diff(DIFF_PATH.read_text())
    plan = kanban.apply_diff(diff, kanban_dir, AS_OF, dry_run=True)

    after = {p: p.read_text() for p in kanban_dir.rglob("*.md")}
    assert before == after
    assert any("Status moves (3)" in line for line in plan)


def test_apply_status_move_updates_frontmatter_and_master(ops_copy):
    kanban_dir = _kanban_dir(ops_copy)
    diff = kanban.parse_diff(DIFF_PATH.read_text())
    kanban.apply_diff(diff, kanban_dir, AS_OF, dry_run=False)

    wl04 = (kanban_dir / "cards" / "WL-04-migrate-legacy-fleet-telemetry-data.md").read_text()
    assert "status: This week" in wl04
    assert "updated: 2026-08-10" in wl04

    wl01 = (kanban_dir / "cards" / "WL-01-confirm-telematics-hardware-vendor-shortlist.md").read_text()
    assert "status: Review" in wl01

    master = (kanban_dir / "master.md").read_text()
    assert "[[WL-04-migrate-legacy-fleet-telemetry-data]]" in master.split("## This week")[1].split("## In Progress")[0]
    assert "[[WL-01-confirm-telematics-hardware-vendor-shortlist]]" in master.split("## Review")[1].split("## Done")[0]
    # Cards should not appear in their old columns any more.
    assert "WL-04-migrate" not in master.split("## Backlog")[1].split("## This week")[0]
    assert "WL-01-confirm" not in master.split("## In Progress")[1].split("## Review")[0]


def test_apply_fixes_orphan_card_onto_board(ops_copy):
    kanban_dir = _kanban_dir(ops_copy)
    master_before = (kanban_dir / "master.md").read_text()
    assert "WL-06" not in master_before  # confirms the fixture really is an orphan

    diff = kanban.parse_diff(DIFF_PATH.read_text())
    kanban.apply_diff(diff, kanban_dir, AS_OF, dry_run=False)

    master_after = (kanban_dir / "master.md").read_text()
    in_progress_section = master_after.split("## In Progress")[1].split("## Review")[0]
    assert "[[WL-06-review-incumbent-panel-scorecards]]" in in_progress_section
    assert "#sector/utilities" in in_progress_section  # tag fix applied to the board line too

    wl06_fm, _ = kanban.split_frontmatter(
        (kanban_dir / "cards" / "WL-06-review-incumbent-panel-scorecards.md").read_text()
    )
    assert kanban.fm_get_tags(wl06_fm) == ["ticket", "vendor-panel-refresh", "sector/utilities"]


def test_apply_due_date_change(ops_copy):
    kanban_dir = _kanban_dir(ops_copy)
    diff = kanban.parse_diff(DIFF_PATH.read_text())
    kanban.apply_diff(diff, kanban_dir, AS_OF, dry_run=False)

    wl03 = (kanban_dir / "cards" / "WL-03-shortlist-vendors-for-panel-refresh-rfq.md").read_text()
    assert "due: 2026-08-21" in wl03


def test_apply_creates_new_card_and_places_on_board(ops_copy):
    kanban_dir = _kanban_dir(ops_copy)
    diff = kanban.parse_diff(DIFF_PATH.read_text())
    kanban.apply_diff(diff, kanban_dir, AS_OF, dry_run=False)

    wl07_path = kanban_dir / "cards" / "WL-07-schedule-vendor-panel-refresh-kickoff.md"
    assert wl07_path.exists()
    wl07 = wl07_path.read_text()
    assert 'title: "Schedule vendor panel refresh kickoff with category leads"' in wl07
    assert "status: Backlog" in wl07
    assert "due: 2026-08-24" in wl07

    master = (kanban_dir / "master.md").read_text()
    backlog_section = master.split("## Backlog")[1].split("## This week")[0]
    assert "[[WL-07-schedule-vendor-panel-refresh-kickoff]]" in backlog_section


def test_stale_diff_aborts_with_no_partial_writes(ops_copy):
    kanban_dir = _kanban_dir(ops_copy)
    # Sabotage the diff's premise: claim WL-01 is still "Backlog" when the fixture has
    # it as "In Progress". This should be rejected before anything is written.
    bad_diff_text = DIFF_PATH.read_text().replace(
        "cards/WL-01-confirm-telematics-hardware-vendor-shortlist.md: status In Progress -> Review",
        "cards/WL-01-confirm-telematics-hardware-vendor-shortlist.md: status Backlog -> Review",
    )
    before = {p: p.read_text() for p in kanban_dir.rglob("*.md")}

    diff = kanban.parse_diff(bad_diff_text)
    with pytest.raises(kanban.DiffError, match="diff is stale"):
        kanban.apply_diff(diff, kanban_dir, AS_OF, dry_run=False)

    after = {p: p.read_text() for p in kanban_dir.rglob("*.md")}
    assert before == after, "a rejected diff must not leave any card partially edited"


def test_lock_sets_status_and_timestamp(tmp_path):
    weekly = tmp_path / "week.md"
    weekly.write_text((REPO_ROOT / "ops-example" / "weekly" / "2026-08" / "2026-W33-open.md").read_text())

    kanban.lock_weekly(weekly, kanban.datetime.fromisoformat("2026-08-10T09:15:00+10:00"))
    text = weekly.read_text()
    assert "status: locked" in text
    assert "locked: 2026-08-10T09:15:00+10:00" in text


def test_lock_refuses_to_relock(tmp_path):
    weekly = tmp_path / "week.md"
    weekly.write_text((REPO_ROOT / "ops-example" / "weekly" / "2026-08" / "2026-W32-close.md").read_text())

    with pytest.raises(kanban.DiffError, match="already locked"):
        kanban.lock_weekly(weekly, kanban.datetime.now())


def test_new_card_over_existing_path_is_rejected(ops_copy):
    kanban_dir = _kanban_dir(ops_copy)
    diff_text = DIFF_PATH.read_text().replace(
        "cards/WL-07-schedule-vendor-panel-refresh-kickoff.md",
        "cards/WL-01-confirm-telematics-hardware-vendor-shortlist.md",
    )
    diff = kanban.parse_diff(diff_text)
    with pytest.raises(kanban.DiffError, match="already exists"):
        kanban.apply_diff(diff, kanban_dir, AS_OF, dry_run=True)
