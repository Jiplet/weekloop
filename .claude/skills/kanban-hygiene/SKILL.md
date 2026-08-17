---
name: kanban-hygiene
description: Read-only hygiene pass over the kanban board, validate card frontmatter, find missing due dates, flag stale cards (no update in 14+ days), surface malformed sector tags, orphan cards, and cards sitting in the wrong column. Use when the user says "kanban hygiene", "tidy the board", "/kanban-hygiene", or when the weekloop skill needs hygiene findings.
---

# Skill: kanban-hygiene

## What this does

Runs a single-pass hygiene audit over the kanban board. Default mode is read-only:
produces a structured findings report, proposes fixes, does not mutate. Mutations
apply only on explicit approval ("apply all" / "fix that one").

When invoked from `weekloop`, return findings as a structured list and let `weekloop`
roll them into its diff (`tools/kanban.py apply` is the only thing that ever mutates
the board: this skill never calls it directly).

---

## Scope

Read all files under `kanban/` in a single pass:
- `master.md` (board state)
- `cards/*.md` (all `WL-NN-*.md` tickets)

---

## Checks

Run all six checks on every card. Each finding cites the filename and the specific
field or value.

**1. Frontmatter completeness**
Every card must have `status`, `tags`, `parent_initiative`, and `owner`. Flag any card
missing one or more of these.

**2. Status validity**
`status` must be exactly one of: `Backlog`, `This week`, `In Progress`, `Review`,
`Done`. Flag any other value (including case variants, extra spaces, blank).

**3. Sector tag presence**
Every card must have exactly one tag matching `sector/<x>`, where `<x>` is one of the
sectors listed in `weekloop.config.yaml`. Flag: missing sector tag, duplicate sector
tags, invalid sector value, or wrong-case tag (tags are lowercase kebab-case; a tag
like `sector/Utilities` should be `sector/utilities`).

**4. Missing due dates**
Cards with `status: In Progress` or `status: Review` that have no `due` field, or where
`due` is blank. Flag each.

**5. Stale cards**
Cards where `updated` is more than 14 days before today AND `status` is not `Done`.
Flag each with the calculated days-since-update.

**6. Orphan cards**
Card files on disk not referenced anywhere in `master.md`. Flag each orphan by
filename. Fix: a status move where old and new status are the same value (see the
`weekloop` skill, Step 5) puts it on the board without changing anything else about it.

---

## Report format

Group findings under these headings. Omit a heading if it has no findings.

```
## Frontmatter issues
- cards/WL-NN-foo.md: missing field: owner

## Missing due dates
- cards/WL-NN-foo.md: no due date (status: In Progress)

## Stale cards
- cards/WL-NN-foo.md: updated 2026-07-01 (40 days ago, status: In Progress)

## Tag fixes needed
- cards/WL-NN-foo.md: no sector tag found
- cards/WL-NN-bar.md: sector/Utilities (should be sector/utilities)

## Orphans
- cards/WL-NN-baz.md: not referenced in master.md
```

End with a one-line summary: "N issues across M cards."

---

## Mutation rules

Default: read-only. Suggest fixes only.

On explicit approval:
- "apply all": apply every proposed fix
- "fix that one" / "fix WL-NN": apply only the named fix

Mutations here mean drafting the corresponding diff lines and handing them to
`tools/kanban.py apply` (status move, due-date change, or tag fix), not editing card
files directly: keep the board's only write path in one place.

When invoked from `weekloop`: skip the report output, return findings as a plain
structured list. Do not prompt for approval, that is `weekloop`'s job.
