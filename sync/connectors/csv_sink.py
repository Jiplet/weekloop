"""csv_sink.py: append sync rows to a local CSV file, and read them back.

The simplest possible connector: no network, no auth, just a file. Useful as the
default while you are still deciding what your shared tool should be, or as a
break-glass fallback if the real connector is down: the row table on the weekly file
does not disappear just because the push failed.

Config (under `csv:` in weekloop.config.yaml):
    path: state/weekloop-rows.csv    # created (with header) on first push, then appended

Usage: not run directly. sync/sync.py imports push_rows() and read_rows().
"""
from __future__ import annotations

import csv
from pathlib import Path

FIELDS = ["Initiative", "Week Ending", "Entry", "Sector", "Health", "Update", "Owner", "Ask"]


def _path(config: dict) -> Path:
    return Path(config["csv"]["path"])


def push_rows(rows: list[dict], config: dict) -> dict:
    path = _path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists()
    with path.open("a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in FIELDS})
    return {"pushed": len(rows), "path": str(path)}


def read_rows(config: dict) -> list[dict]:
    path = _path(config)
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))
