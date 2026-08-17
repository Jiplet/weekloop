#!/usr/bin/env python3
"""sync.py: derive initiative-grain rows from a locked weekly file and push them out.

What this does
--------------
This is the "derive, never author twice" step. It reads a weekly file that has already
been walked through, approved, and locked (see tools/kanban.py lock), pulls the
"## Initiative rows" table out of it, and pushes those rows to whatever shared tool
your team actually uses (Smartsheet by default here, or a CSV/JSON file while you wire
up something else).

Everything else in the weekly file (sessions, decisions, open threads, the full kanban
diff) stays private. Only the initiative rows table leaves the file, and only rows for
initiatives your config.yaml actually lists: anything not on that list is skipped, not
pushed, since an unlisted initiative usually means "not something the shared tool
tracks" rather than "forgot to configure it".

Usage
-----
    python3 sync/sync.py path/to/weekly-file.md --config weekloop.config.yaml --dry-run
    python3 sync/sync.py path/to/weekly-file.md --config weekloop.config.yaml
    python3 sync/sync.py path/to/weekly-file.md --config weekloop.config.yaml --verify

--dry-run prints the row table and stops: no connector is called, nothing leaves your
machine. --verify (real push only) reads the rows back through the connector afterwards
and confirms they landed, since some APIs (see the Smartsheet connector's docstring)
let a write succeed while a naive read-back fails for an unrelated reason.
"""
from __future__ import annotations

import argparse
import importlib
import re
import sys
from datetime import date
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

ROW_FIELDS = ["Initiative", "Sector", "Health", "Update", "Ask", "Owner"]

FRONTMATTER_RE = re.compile(r"\A---\n(.*?\n)---\n", re.DOTALL)
ISO_WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")


class SyncError(Exception):
    pass


def read_frontmatter(text: str) -> dict:
    m = FRONTMATTER_RE.match(text)
    if not m:
        raise SyncError("weekly file has no --- frontmatter block")
    fm = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        fm[key.strip()] = value.strip()
    return fm


def week_ending(iso_week: str) -> date:
    """Friday of the given ISO week (e.g. '2026-W33' -> the Friday that falls in it)."""
    m = ISO_WEEK_RE.match(iso_week)
    if not m:
        raise SyncError(f"iso_week frontmatter is not in YYYY-Www form: {iso_week!r}")
    year, week = int(m.group(1)), int(m.group(2))
    return date.fromisocalendar(year, week, 5)  # ISO weekday 5 = Friday


def extract_rows_table(text: str) -> list[dict]:
    """Pull the markdown table under '## Initiative rows' into a list of row dicts."""
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith("## Initiative rows"):
            start = i + 1
            break
    if start is None:
        raise SyncError("no '## Initiative rows' section found in weekly file")

    table_lines = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        if line.strip().startswith("|"):
            table_lines.append(line.strip())
    if len(table_lines) < 2:
        return []  # header + separator only, or nothing: no rows this week

    header = [c.strip() for c in table_lines[0].strip("|").split("|")]
    rows = []
    for line in table_lines[2:]:  # skip header and the --- separator row
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != len(header):
            raise SyncError(f"initiative row has {len(cells)} cells, expected {len(header)}: {line!r}")
        rows.append(dict(zip(header, cells)))
    return rows


def build_sync_rows(weekly_path: Path, config: dict) -> tuple[list[dict], dict]:
    text = weekly_path.read_text()
    fm = read_frontmatter(text)

    flavour = fm.get("flavour")
    entry = {"open": "Plan", "close": "Actual"}.get(flavour)
    if entry is None:
        raise SyncError(f"weekly file flavour must be 'open' or 'close', got {flavour!r}")

    iso_week = fm.get("iso_week")
    if not iso_week:
        raise SyncError("weekly file frontmatter has no iso_week")
    ending = week_ending(iso_week)

    raw_rows = extract_rows_table(text)
    known_initiatives = set(config.get("initiatives", []))
    known_sectors = set(config.get("sectors", []))

    rows, skipped = [], []
    for r in raw_rows:
        initiative = r.get("Initiative", "")
        if known_initiatives and initiative not in known_initiatives:
            skipped.append(initiative)
            continue
        if known_sectors and r.get("Sector") and r["Sector"] not in known_sectors:
            print(f"warning: {initiative!r} has sector {r['Sector']!r}, not in config.sectors", file=sys.stderr)
        rows.append({
            "Initiative": initiative,
            "Week Ending": ending.isoformat(),
            "Entry": entry,
            "Sector": r.get("Sector", ""),
            "Health": r.get("Health", ""),
            "Update": r.get("Update", ""),
            "Owner": r.get("Owner", ""),
            "Ask": r.get("Ask", ""),
        })
    return rows, {"skipped_initiatives": skipped, "flavour": flavour, "week_ending": ending}


def print_table(rows: list[dict]) -> None:
    if not rows:
        print("(no rows)")
        return
    cols = ["Initiative", "Week Ending", "Entry", "Sector", "Health", "Update", "Owner", "Ask"]
    widths = {c: max(len(c), *(len(str(r.get(c, ""))) for r in rows)) for c in cols}
    header = " | ".join(c.ljust(widths[c]) for c in cols)
    print(header)
    print("-+-".join("-" * widths[c] for c in cols))
    for r in rows:
        print(" | ".join(str(r.get(c, "")).ljust(widths[c]) for c in cols))


def load_config(path: Path) -> dict:
    with path.open() as f:
        return yaml.safe_load(f) or {}


def load_connector(sink_name: str):
    return importlib.import_module(f"sync.connectors.{sink_name}_sink" if sink_name in ("csv", "json") else f"sync.connectors.{sink_name}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("weekly_file", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true", help="read rows back after a real push")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        fm = read_frontmatter(args.weekly_file.read_text())
        if not args.dry_run and fm.get("status") != "locked":
            raise SyncError(f"{args.weekly_file} is not locked (status: {fm.get('status')!r}), lock it first")

        rows, meta = build_sync_rows(args.weekly_file, config)
        print(f"{meta['flavour']} week, week ending {meta['week_ending'].isoformat()}: {len(rows)} row(s)")
        if meta["skipped_initiatives"]:
            print(f"skipped (not in config.initiatives): {', '.join(meta['skipped_initiatives'])}")
        print_table(rows)

        if args.dry_run:
            print("\nDry run: nothing was pushed.")
            return 0
        if not rows:
            print("\nNothing to push.")
            return 0

        connector = load_connector(config["sink"])
        summary = connector.push_rows(rows, config)
        print(f"\nPushed {summary.get('pushed', len(rows))} row(s) via {config['sink']}.")

        if args.verify:
            read_back = connector.read_rows(config)
            pushed_keys = {(r["Initiative"], r["Week Ending"], r["Entry"]) for r in rows}
            found_keys = {(r["Initiative"], r["Week Ending"], r["Entry"]) for r in read_back}
            missing = pushed_keys - found_keys
            if missing:
                print(f"verify FAILED: {len(missing)} row(s) not found on read-back: {missing}", file=sys.stderr)
                return 1
            print(f"verify OK: all {len(pushed_keys)} pushed row(s) found on read-back.")

    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
