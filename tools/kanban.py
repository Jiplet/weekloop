#!/usr/bin/env python3
"""kanban.py: apply an approved weekloop diff to a kanban board, atomically.

What this does
--------------
weekloop's whole trust model rests on one idea: the human approves ONE consolidated
diff, and the machine applies ALL of it or NONE of it. This script is that apply step.

It reads a diff file in the fixed weekloop format (see ops-example/diffs/*.diff.md for
a worked example) and:
  1. Edits card frontmatter directly (status, due date, tags).
  2. Moves the corresponding line between columns on master.md, or adds it if the card
     was not on the board at all (an "orphan" fix: see the design note below).
  3. Creates new card files from templates/card.md for brand-new tickets, and places
     them on the board.

Two subcommands:
  apply <diff-file> --root <ops-dir> [--dry-run] [--as-of YYYY-MM-DD]
      Applies (or, with --dry-run, previews) a diff against <ops-dir>/kanban/.
  lock <weekly-file> [--as-of ISO-DATETIME]
      Sets status: locked and locked: <timestamp> on a weekly file's frontmatter.
      Refuses to re-lock an already-locked file.

Design note: status moves are also how you fix an orphan card (one that exists in
cards/ but was never added to master.md). A line like
`status In Progress -> In Progress` is a no-op on the card's frontmatter but still
walks master.md and makes sure the card has exactly one entry, in that column. This
means "move a card" and "put a missing card on the board" are the same code path,
which is one fewer thing to get wrong.

Atomicity: apply validates every referenced card exists (or, for new cards, does NOT
already exist) and that every status-move's claimed "old" status matches what is
actually on disk, before writing anything. A stale diff (something changed the board
since the diff was drafted) aborts cleanly with no partial writes, instead of applying
half a plan.

Usage
-----
    python3 tools/kanban.py apply path/to/diff.md --root ops-example --dry-run
    python3 tools/kanban.py apply path/to/diff.md --root ops-example
    python3 tools/kanban.py lock path/to/weekly-file.md
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CARD_TEMPLATE = REPO_ROOT / "templates" / "card.md"

COLUMN_ORDER = ["Backlog", "This week", "In Progress", "Review", "Done"]
DONE_COLUMN = "Done"

CARD_ID_RE = re.compile(r"^([A-Za-z]+-\d+)-")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DiffError(Exception):
    """Raised when a diff file is malformed, or no longer matches the board on disk."""


# --------------------------------------------------------------------------------------
# Diff parsing
# --------------------------------------------------------------------------------------

STATUS_MOVE_RE = re.compile(r"^-\s+(cards/[\w.\-]+\.md):\s*status\s+(.+?)\s*->\s*(.+)$")
DUE_CHANGE_RE = re.compile(r"^-\s+(cards/[\w.\-]+\.md):\s*due\s*->\s*(.+)$")
TAG_FIX_RE = re.compile(r"^-\s+(cards/[\w.\-]+\.md):\s*(.+)$")
NEW_CARD_RE = re.compile(r"^-\s+(cards/[\w.\-]+\.md):\s*(.+)$")
KV_RE = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)')
TAG_TOKEN_RE = re.compile(r"[+-]\S+")


def parse_diff(text: str) -> dict:
    """Split a diff file into its four fixed sections and parse each one's lines."""
    sections = {"Status moves": [], "Due-date changes": [], "Tag fixes": [], "New cards": []}
    current = None
    for line in text.splitlines():
        heading = re.match(r"^###\s+(.+?)\s*$", line)
        if heading:
            name = heading.group(1)
            if name not in sections:
                raise DiffError(f"unknown diff section: {name!r} (expected one of {list(sections)})")
            current = name
            continue
        if current is None or not line.startswith("- "):
            continue
        sections[current].append(line)

    status_moves = []
    for line in sections["Status moves"]:
        m = STATUS_MOVE_RE.match(line)
        if not m:
            raise DiffError(f"malformed status move line: {line!r}")
        status_moves.append({"path": m.group(1), "old": m.group(2), "new": m.group(3)})

    due_changes = []
    for line in sections["Due-date changes"]:
        m = DUE_CHANGE_RE.match(line)
        if not m:
            raise DiffError(f"malformed due-date change line: {line!r}")
        value = m.group(2).strip()
        if value != "(clear)" and not DATE_RE.match(value):
            raise DiffError(f"due date must be YYYY-MM-DD or (clear), got {value!r} in: {line!r}")
        due_changes.append({"path": m.group(1), "due": value})

    tag_fixes = []
    for line in sections["Tag fixes"]:
        m = TAG_FIX_RE.match(line)
        if not m:
            raise DiffError(f"malformed tag fix line: {line!r}")
        tokens = TAG_TOKEN_RE.findall(m.group(2))
        if not tokens:
            raise DiffError(f"no +tag/-tag tokens found in: {line!r}")
        tag_fixes.append({"path": m.group(1), "ops": [(t[0], t[1:]) for t in tokens]})

    new_cards = []
    for line in sections["New cards"]:
        m = NEW_CARD_RE.match(line)
        if not m:
            raise DiffError(f"malformed new card line: {line!r}")
        fields = {}
        for key, raw in KV_RE.findall(m.group(2)):
            fields[key] = raw[1:-1] if raw.startswith('"') and raw.endswith('"') else raw
        required = {"title", "initiative", "sector", "status"}
        missing = required - fields.keys()
        if missing:
            raise DiffError(f"new card {m.group(1)} missing fields: {sorted(missing)}")
        new_cards.append({"path": m.group(1), "fields": fields})

    return {
        "status_moves": status_moves,
        "due_changes": due_changes,
        "tag_fixes": tag_fixes,
        "new_cards": new_cards,
    }


# --------------------------------------------------------------------------------------
# Card frontmatter: targeted regex edits, not a full YAML round-trip. A hand-rolled
# parser sounds worse than PyYAML until you remember PyYAML will happily reformat
# quoting, key order, and comments you never touched. Editing the raw text in place
# means a diff of the card file shows exactly the one field that changed.
# --------------------------------------------------------------------------------------

FRONTMATTER_RE = re.compile(r"\A---\n(.*?\n)---\n", re.DOTALL)


def split_frontmatter(text: str) -> tuple[str, str]:
    m = FRONTMATTER_RE.match(text)
    if not m:
        raise DiffError("file has no --- frontmatter block")
    return m.group(0), text[m.end():]


def fm_get(fm_block: str, field: str) -> str | None:
    # [ \t]*, not \s*: \s matches newlines, which would let an empty "due:" line
    # bleed into capturing the following line's content.
    m = re.search(rf"^{re.escape(field)}:[ \t]*(.*)$", fm_block, re.MULTILINE)
    if not m:
        return None
    value = m.group(1).strip()
    if value.startswith('"') and value.endswith('"'):
        value = value[1:-1]
    return value or None


def fm_set(fm_block: str, field: str, raw_value: str) -> str:
    pattern = re.compile(rf"^{re.escape(field)}:.*$", re.MULTILINE)
    line = f"{field}: {raw_value}"
    if pattern.search(fm_block):
        return pattern.sub(line, fm_block, count=1)
    # Field not present: insert just before the closing ---
    return fm_block[:-4] + line + "\n" + fm_block[-4:]


def fm_get_tags(fm_block: str) -> list[str]:
    m = re.search(r"^tags:[ \t]*\[(.*?)\][ \t]*$", fm_block, re.MULTILINE)
    if not m or not m.group(1).strip():
        return []
    return [t.strip() for t in m.group(1).split(",") if t.strip()]


def fm_set_tags(fm_block: str, tags: list[str]) -> str:
    return fm_set(fm_block, "tags", "[" + ", ".join(tags) + "]")


# --------------------------------------------------------------------------------------
# master.md: column parsing and rewriting
# --------------------------------------------------------------------------------------

def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def split_master(text: str) -> tuple[str, dict, str]:
    """Return (header, {column: [lines]}, footer). Header/footer preserved verbatim."""
    body_start = text.find("## " + COLUMN_ORDER[0])
    if body_start == -1:
        raise DiffError(f"master.md has no '## {COLUMN_ORDER[0]}' column")
    footer_start = text.find("\n%% kanban:settings", body_start)
    if footer_start == -1:
        footer_start = len(text)
    header, body, footer = text[:body_start], text[body_start:footer_start], text[footer_start:]

    columns = {c: [] for c in COLUMN_ORDER}
    current = None
    for line in body.splitlines():
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            name = heading.group(1)
            current = name if name in columns else None
            continue
        if current and line.startswith("- "):
            columns[current].append(line)
    return header, columns, footer


def render_master(header: str, columns: dict, footer: str) -> str:
    parts = [header]
    for col in COLUMN_ORDER:
        parts.append(f"## {col}\n\n")
        for line in columns[col]:
            parts.append(line + "\n")
        parts.append("\n\n")
    return "".join(parts) + footer


def master_remove(columns: dict, card_id: str) -> None:
    pattern = re.compile(rf"\[\[{re.escape(card_id)}(-[^\]]*)?\]\]")
    for col in COLUMN_ORDER:
        columns[col] = [line for line in columns[col] if not pattern.search(line)]


def master_insert(columns: dict, column: str, card_stem: str, sector: str, as_of: date) -> None:
    checkbox = "[x]" if column == DONE_COLUMN else "[ ]"
    line = f"- {checkbox} [[{card_stem}]] #sector/{slugify(sector)}"
    if column == DONE_COLUMN:
        line += f" ✅ {as_of.isoformat()}"
    columns[column].append(line)


# --------------------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------------------

def card_id_from_stem(stem: str) -> str:
    m = CARD_ID_RE.match(stem)
    if not m:
        raise DiffError(f"card filename does not start with an ID prefix: {stem}")
    return m.group(1)


def build_plan(diff: dict, kanban_dir: Path, as_of: date) -> list[str]:
    """Read current state and produce a human-readable plan. Never writes anything."""
    plan = []

    plan.append(f"Status moves ({len(diff['status_moves'])}):")
    for mv in diff["status_moves"]:
        path = kanban_dir / mv["path"]
        if not path.exists():
            raise DiffError(f"status move references a card that does not exist: {mv['path']}")
        fm, _ = split_frontmatter(path.read_text())
        current_status = fm_get(fm, "status")
        note = ""
        if mv["old"] == mv["new"]:
            note = " (board placement only, no frontmatter change)"
        elif current_status != mv["old"]:
            raise DiffError(
                f"{mv['path']}: diff expects status {mv['old']!r} but file has "
                f"{current_status!r}: diff is stale, re-draft it before applying"
            )
        plan.append(f"  {path.name}: {mv['old']} -> {mv['new']}{note}")

    plan.append(f"\nDue-date changes ({len(diff['due_changes'])}):")
    for ch in diff["due_changes"]:
        path = kanban_dir / ch["path"]
        if not path.exists():
            raise DiffError(f"due-date change references a card that does not exist: {ch['path']}")
        fm, _ = split_frontmatter(path.read_text())
        was = fm_get(fm, "due") or "unset"
        plan.append(f"  {path.name}: due -> {ch['due']} (was {was})")

    plan.append(f"\nTag fixes ({len(diff['tag_fixes'])}):")
    for fx in diff["tag_fixes"]:
        path = kanban_dir / fx["path"]
        if not path.exists():
            raise DiffError(f"tag fix references a card that does not exist: {fx['path']}")
        ops = " ".join(f"{sign}{tag}" for sign, tag in fx["ops"])
        plan.append(f"  {path.name}: {ops}")

    plan.append(f"\nNew cards ({len(diff['new_cards'])}):")
    for nc in diff["new_cards"]:
        path = kanban_dir / nc["path"]
        if path.exists():
            raise DiffError(f"new card already exists on disk: {nc['path']}")
        f = nc["fields"]
        plan.append(f"  {path.name}: \"{f['title']}\" ({f['initiative']} / {f['sector']} / {f['status']})")

    return plan


def apply_diff(diff: dict, kanban_dir: Path, as_of: date, dry_run: bool) -> list[str]:
    plan = build_plan(diff, kanban_dir, as_of)  # also validates everything up front
    if dry_run:
        return plan

    master_path = kanban_dir / "master.md"
    header, columns, footer = split_master(master_path.read_text())

    # 1. Status moves (frontmatter + board placement)
    for mv in diff["status_moves"]:
        path = kanban_dir / mv["path"]
        fm, body = split_frontmatter(path.read_text())
        if mv["old"] != mv["new"]:
            fm = fm_set(fm, "status", mv["new"])
            fm = fm_set(fm, "updated", as_of.isoformat())
            path.write_text(fm + body)
        card_id = card_id_from_stem(path.stem)
        master_remove(columns, card_id)
        sector = fm_get(fm, "sector") or "group"
        master_insert(columns, mv["new"], path.stem, sector, as_of)

    # 2. Due-date changes
    for ch in diff["due_changes"]:
        path = kanban_dir / ch["path"]
        fm, body = split_frontmatter(path.read_text())
        value = "" if ch["due"] == "(clear)" else ch["due"]
        fm = fm_set(fm, "due", value)
        fm = fm_set(fm, "updated", as_of.isoformat())
        path.write_text(fm + body)

    # 3. Tag fixes
    for fx in diff["tag_fixes"]:
        path = kanban_dir / fx["path"]
        fm, body = split_frontmatter(path.read_text())
        tags = fm_get_tags(fm)
        for sign, tag in fx["ops"]:
            if sign == "+" and tag not in tags:
                tags.append(tag)
            elif sign == "-" and tag in tags:
                tags.remove(tag)
        fm = fm_set_tags(fm, tags)
        fm = fm_set(fm, "updated", as_of.isoformat())
        path.write_text(fm + body)

    # 4. New cards
    template = CARD_TEMPLATE.read_text()
    for nc in diff["new_cards"]:
        path = kanban_dir / nc["path"]
        f = nc["fields"]
        card_id = card_id_from_stem(path.stem)
        tags = f.get("tags")
        tags_list = [t.strip() for t in tags.split(",")] if tags else [
            "ticket", f["initiative"], f"sector/{slugify(f['sector'])}"
        ]
        rendered = (
            template.replace("{{id}}", card_id)
            .replace("{{title}}", f["title"])
            .replace("{{status}}", f["status"])
            .replace("{{initiative}}", f["initiative"])
            .replace("{{sector}}", f["sector"])
            .replace("{{sector_slug}}", slugify(f["sector"]))
            .replace("{{owner}}", f.get("owner", ""))
            .replace("{{created}}", as_of.isoformat())
            .replace("{{updated}}", as_of.isoformat())
            .replace("{{due}}", f.get("due", ""))
        )
        # templates/card.md builds its own tags line from initiative/sector_slug;
        # only override it when the diff explicitly supplied a custom tags= field.
        if tags:
            fm, body = split_frontmatter(rendered)
            fm = fm_set_tags(fm, tags_list)
            rendered = fm + body
        path.write_text(rendered)
        master_insert(columns, f["status"], path.stem, f["sector"], as_of)

    master_path.write_text(render_master(header, columns, footer))
    return plan


# --------------------------------------------------------------------------------------
# Lock
# --------------------------------------------------------------------------------------

def lock_weekly(path: Path, as_of: datetime) -> None:
    text = path.read_text()
    fm, body = split_frontmatter(text)
    if fm_get(fm, "status") == "locked":
        raise DiffError(f"{path} is already locked (locked: {fm_get(fm, 'locked')})")
    fm = fm_set(fm, "status", "locked")
    fm = fm_set(fm, "locked", as_of.isoformat(timespec="seconds"))
    path.write_text(fm + body)


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p_apply = sub.add_parser("apply", help="apply a diff file to a kanban board")
    p_apply.add_argument("diff_file", type=Path)
    p_apply.add_argument("--root", type=Path, default=Path("."), help="ops dir containing kanban/")
    p_apply.add_argument("--dry-run", action="store_true")
    p_apply.add_argument("--as-of", type=str, default=None, help="override today's date, for tests")

    p_lock = sub.add_parser("lock", help="lock a weekly file")
    p_lock.add_argument("weekly_file", type=Path)
    p_lock.add_argument("--as-of", type=str, default=None, help="override the lock timestamp, for tests")

    args = parser.parse_args(argv)

    try:
        if args.command == "apply":
            as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
            diff = parse_diff(args.diff_file.read_text())
            kanban_dir = args.root / "kanban"
            plan = apply_diff(diff, kanban_dir, as_of, args.dry_run)
            prefix = "[dry-run] " if args.dry_run else "[applied] "
            print(prefix + f"\n{prefix}".join("\n".join(plan).splitlines()))
            if args.dry_run:
                print("\nNo files were changed (dry run).")
            else:
                print("\nDone. master.md and all referenced cards updated.")
        elif args.command == "lock":
            as_of = datetime.fromisoformat(args.as_of) if args.as_of else datetime.now().astimezone()
            lock_weekly(args.weekly_file, as_of)
            print(f"Locked {args.weekly_file} at {as_of.isoformat(timespec='seconds')}.")
    except DiffError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
