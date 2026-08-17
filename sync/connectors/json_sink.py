"""json_sink.py: append sync rows to a local JSON array file, and read them back.

Same idea as csv_sink, for when the next hop in your pipeline wants structured JSON
rather than a flat file (piping into another script, a Zapier/Make webhook replay,
feeding a dashboard build step).

Config (under `json:` in weekloop.config.yaml):
    path: state/weekloop-rows.json   # a JSON array, created on first push, then appended to

Usage: not run directly. sync/sync.py imports push_rows() and read_rows().
"""
from __future__ import annotations

import json
from pathlib import Path


def _path(config: dict) -> Path:
    return Path(config["json"]["path"])


def push_rows(rows: list[dict], config: dict) -> dict:
    path = _path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = read_rows(config)
    existing.extend(rows)
    path.write_text(json.dumps(existing, indent=2) + "\n")
    return {"pushed": len(rows), "path": str(path)}


def read_rows(config: dict) -> list[dict]:
    path = _path(config)
    if not path.exists():
        return []
    text = path.read_text().strip()
    if not text:
        return []
    return json.loads(text)
