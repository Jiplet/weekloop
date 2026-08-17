"""test_sinks.py: round-trip tests for the csv and json connectors, plus a pure,
no-network test of the Smartsheet connector's row-to-cell mapping.

The Smartsheet connector's push_rows()/read_rows() need a live sheet and an API key,
so they are deliberately not exercised here: this repo does not spend API calls or
money to test itself. rows_to_cell_payload() is the part of that connector with real
logic in it (matching columns by name, shaping the cell payload), and it is a pure
function, so it gets tested directly.

Run: pytest tests/test_sinks.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sync.connectors import csv_sink, json_sink, smartsheet  # noqa: E402

SAMPLE_ROWS = [
    {
        "Initiative": "fleet-telematics-rollout",
        "Week Ending": "2026-08-07",
        "Entry": "Actual",
        "Sector": "Transport",
        "Health": "Green",
        "Update": "Two finalists remain.",
        "Owner": "Alex Chen",
        "Ask": "None",
    },
    {
        "Initiative": "depot-consolidation",
        "Week Ending": "2026-08-07",
        "Entry": "Actual",
        "Sector": "Facilities",
        "Health": "Amber",
        "Update": "Survey scope still pending.",
        "Owner": "Sam Patel",
        "Ask": "Confirm scope",
    },
]


def test_csv_sink_round_trip(tmp_path):
    config = {"csv": {"path": str(tmp_path / "rows.csv")}}
    summary = csv_sink.push_rows(SAMPLE_ROWS, config)
    assert summary["pushed"] == 2

    read_back = csv_sink.read_rows(config)
    assert len(read_back) == 2
    assert read_back[0]["Initiative"] == "fleet-telematics-rollout"
    assert read_back[1]["Owner"] == "Sam Patel"


def test_csv_sink_appends_across_two_pushes(tmp_path):
    config = {"csv": {"path": str(tmp_path / "rows.csv")}}
    csv_sink.push_rows(SAMPLE_ROWS[:1], config)
    csv_sink.push_rows(SAMPLE_ROWS[1:], config)
    read_back = csv_sink.read_rows(config)
    assert len(read_back) == 2  # header written once, both pushes present


def test_csv_sink_read_before_any_push_returns_empty(tmp_path):
    config = {"csv": {"path": str(tmp_path / "rows.csv")}}
    assert csv_sink.read_rows(config) == []


def test_json_sink_round_trip(tmp_path):
    config = {"json": {"path": str(tmp_path / "rows.json")}}
    summary = json_sink.push_rows(SAMPLE_ROWS, config)
    assert summary["pushed"] == 2

    read_back = json_sink.read_rows(config)
    assert read_back == SAMPLE_ROWS


def test_json_sink_appends_across_two_pushes(tmp_path):
    config = {"json": {"path": str(tmp_path / "rows.json")}}
    json_sink.push_rows(SAMPLE_ROWS[:1], config)
    json_sink.push_rows(SAMPLE_ROWS[1:], config)
    read_back = json_sink.read_rows(config)
    assert len(read_back) == 2


def test_smartsheet_rows_to_cell_payload_maps_by_column_id():
    column_ids = {
        "initiative": 111,
        "week_ending": 222,
        "entry": 333,
        "sector": 444,
        "health": 555,
        "update": 666,
        "owner": 777,
        "ask": 888,
    }
    payload = smartsheet.rows_to_cell_payload(SAMPLE_ROWS, column_ids)
    assert len(payload) == 2
    first = payload[0]
    assert first["toBottom"] is True
    cell_by_col = {c["columnId"]: c["value"] for c in first["cells"]}
    assert cell_by_col[111] == "fleet-telematics-rollout"
    assert cell_by_col[555] == "Green"
    assert cell_by_col[777] == "Alex Chen"


def test_smartsheet_rows_to_cell_payload_skips_unmapped_columns():
    # Only three of the eight columns configured: the rest should be silently omitted,
    # not raise, since a partial column contract is a valid (if incomplete) sheet.
    column_ids = {"initiative": 111, "health": 555, "owner": 777}
    payload = smartsheet.rows_to_cell_payload(SAMPLE_ROWS, column_ids)
    assert len(payload[0]["cells"]) == 3
