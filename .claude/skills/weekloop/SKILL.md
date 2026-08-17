---
name: weekloop
description: Walk through the Monday week-open or Friday week-close draft, present one consolidated kanban diff, apply it atomically on approval, lock the file, then derive initiative-grain rows to your shared PMO tool. Auto-picks flavour by weekday, override by saying "open" or "close". Use when the user types /weekloop or asks for "week open", "week close", "Monday planning", "Friday retro", "weekly review".
---

# Skill: weekloop

## What this does

Walks the user through a week-open or week-close draft, presents one consolidated
kanban diff, applies changes atomically on approval, locks the weekly file, then
derives that week's initiative-grain rows to a shared PMO tool. Two flavours:

- **week-open**: Monday morning. Top priorities, cards landing this week, risks,
  standing items.
- **week-close**: Friday afternoon. Sessions roll-up, decisions made, due/overdue,
  open threads, hygiene findings.

Flavour is auto-picked by weekday, or any time the user types `/weekloop`. Override by
saying "open" or "close" explicitly.

This skill assumes the file layout in `templates/` and `ops-example/`: an
Obsidian-style kanban board (`kanban/master.md` + `kanban/cards/*.md`) and weekly
files (`weekly/YYYY-MM/YYYY-Www-open.md` / `-close.md`). If your setup differs, adapt
the paths below, the mechanism does not depend on Obsidian specifically.

---

## Step 1: determine flavour, then locate the draft

**Flavour selection:**
- If the user says "open" or "close" (or "week open" / "week close") when invoking, use that.
- Otherwise auto-pick by today's weekday: Monday to Wednesday goes to week-open. Thursday to Sunday goes to week-close.

Scan `weekly/` for files where frontmatter `status: draft` and `flavour` matches the
selected flavour. Sort by `created` descending, take the most recent.

If no draft exists, generate one from the matching template
(`templates/week-open.md` / `templates/week-close.md`):
- **week-close**: read all daily logs for the current ISO week plus all cards in
  `kanban/cards/`.
- **week-open**: read the current-week tasks file (`weekly/YYYY-MM/YYYY-Www-tasks.md`)
  if one exists, then read kanban cards.

Write the draft with `flavour: open` or `flavour: close` in frontmatter, then proceed.

---

## Step 2: pre-flight read

Before presenting anything, read every file the draft references: linked cards, daily
logs for the ISO week, `kanban/master.md`, and (for week-open) the current-week tasks
file. Do not present a claim not grounded in a file actually read this session.

---

## Step 3: invoke `kanban-hygiene`

Call the `kanban-hygiene` skill before walking through the draft (read-only mode).
Hold its findings for inclusion in the diff in Step 5.

---

## Step 4: walk through the draft, section by section

Present each section, pause, and wait for edits before moving on. Do not batch all
sections at once.

**week-close (Friday afternoon):**
1. Sessions this week: read aloud, pause for edits
2. Decisions made: read, pause
3. Due / overdue items: read, pause
4. Open threads: read, pause
5. Kanban hygiene: report the findings from Step 3
6. Proposed kanban diff (see Step 5)

**week-open (Monday morning):**
1. Top priorities: propose from the board and last week's open threads, pause for refinement
2. Cards landing this week: read, grouped by sector, pause
3. Risks / blockers: read, pause
4. Standing items: read, pause
5. Proposed kanban diff (see Step 5)

---

## Step 5: proposed kanban diff

Present one consolidated diff, grouped in this fixed order. Fold hygiene findings from
Step 3 into it as additions where there is a mechanical fix; note findings with no
mechanical fix (e.g. "needs a human decision on scope") in prose instead.

```
### Status moves
- cards/WL-NN-foo.md: status Backlog -> This week

### Due-date changes
- cards/WL-NN-foo.md: due -> YYYY-MM-DD

### Tag fixes
- cards/WL-NN-foo.md: -sector/Wrongcase +sector/rightcase

### New cards
- cards/WL-NN-foo.md: title="..." initiative=<slug> sector=<Sector> status=Backlog owner=<email> due=<YYYY-MM-DD>
```

An orphan card (exists in `cards/` but not on `master.md`) is fixed with a status move
where old and new are the same value: `status In Progress -> In Progress`. This is a
no-op on the card's frontmatter but still makes sure it lands on the board, in that
column. See `tools/kanban.py`'s docstring for why this is the same code path as an
ordinary status move.

Wait for explicit approval before touching any file. If the user rejects part of the
diff, only the approved subset goes into Step 6.

---

## Step 6: atomic apply

When the user approves the diff (in full or in part), write it to a `.diff.md` file
under `diffs/` (see `ops-example/diffs/` for the naming convention:
`YYYY-Www-open.diff.md` / `-close.diff.md`) containing only the approved lines, then
run:

```bash
python3 tools/kanban.py apply <diff-file> --root <ops-dir>
```

This edits card frontmatter directly, moves entries between `master.md` columns (or
adds a missing one, for the orphan-fix case), and creates any new card files, all in
one pass, or not at all: it validates every reference before writing anything, and
aborts with no partial writes if the diff no longer matches the board on disk (see the
"atomicity" note in the script's docstring).

Confirm with a count: "Applied N changes to M cards."

Then lock the weekly file:

```bash
python3 tools/kanban.py lock <weekly-file>
```

This is not the last step. Step 7 (deriving rows to the shared tool) still runs after
the lock, in both flavours.

---

## Step 7: derive rows to the shared tool

Fill in the `## Initiative rows` table in the weekly file (Plan for week-open, Actual
for week-close): one row per initiative that will actually move (or moved) this week,
typically a handful, never a bulk dump. Present it as a markdown table and get explicit
approval, same gate pattern as Step 5, before it goes into the file.

**Hard discipline rules:**
1. Initiative-grain only. Personal tasks, meeting micro-actions, and anything without
   an initiative name stay in your private notes, never in this table.
2. No candid behavioural or named-conduct content ever goes in this table: it is
   destined for a tool other people read.
3. One row per initiative per week per entry type.

Once the table is in the locked file, run:

```bash
python3 sync/sync.py <weekly-file> --config weekloop.config.yaml --dry-run
```

Show the printed table for a final check, then run it for real (drop `--dry-run`).
Add `--verify` to read the pushed rows back and confirm they landed. See
`sync/connectors/smartsheet.py`'s docstring for a documented case where a real push
succeeds but a naive read-back fails for an unrelated reason (an MFA policy blocking
GET on some tenants): do not treat a failed `--verify` as proof the push failed
without checking that first.

**week-close only:** if your setup has a downstream weekly leadership update that
reuses week-close as its spine (see `prompts/kanban-hygiene.md` and the design notes
in the README for that pattern), mention it here: "This close is the primary input for
the weekly leadership update. Run that next if today's the day for it."

---

## Conventions

**Card frontmatter fields** (do not invent new ones): `id`, `title`, `status`,
`parent_initiative`, `sector`, `owner`, `created`, `updated`, `due`, `tags`

**Valid status values** (must match `master.md` columns exactly): `Backlog`,
`This week`, `In Progress`, `Review`, `Done`

**Sector tags**: one `sector/<slug>` tag per card, `<slug>` lowercase kebab-case,
matching the `sectors` list in `weekloop.config.yaml`

**master.md column format**: `- [ ] [[WL-NN-slug]] #sector/x` (open columns) or
`- [x] [[WL-NN-slug]] #sector/x ✅ YYYY-MM-DD` (Done)

---

## Tone

Lead with the so-what. No preamble. Concise. Flag decisions that need the user's
judgement; do not make them silently.
