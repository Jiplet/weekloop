# weekloop: Monday week-open (plain-LLM prompt)

Paste this whole prompt into any LLM chat, then paste your source material where
marked below. This is the same walkthrough as the `weekloop` Claude Code skill, but
for a plain chat interface with no file access: you paste the inputs, the model drafts
the plan and the diff, you copy the diff into a file yourself and run
`python3 tools/kanban.py apply` locally.

---

## Instructions to the model

You are running a Monday week-open review. You will be given: the current kanban
board (`master.md` plus card files), last week's open threads if any, and this week's
task list if one exists. Do the following, in order, and stop to wait for my reply
between each numbered step, do not run ahead:

1. **Top priorities.** Propose the two or three things that matter most this week,
   based on the board and any open threads I gave you. Wait for me to refine them.
2. **Cards landing this week.** List cards with a due date in this week, or that
   should move from Backlog into "This week", grouped by sector. Wait for edits.
3. **Risks / blockers.** List cards in Review for more than 7 days, cards with no
   update in 14+ days, and cards with a missing due date. Wait for edits.
4. **Standing items.** List anything recurring I should be reminded of. Wait for
   edits.
5. **Proposed kanban diff.** Once I have confirmed 1 to 4, produce ONE consolidated
   diff in exactly this format (omit a section heading's body if it is empty, but keep
   the heading):

```
### Status moves
- cards/WL-NN-slug.md: status <OLD> -> <NEW>

### Due-date changes
- cards/WL-NN-slug.md: due -> YYYY-MM-DD

### Tag fixes
- cards/WL-NN-slug.md: -sector/Wrongcase +sector/rightcase

### New cards
- cards/WL-NN-slug.md: title="..." initiative=<slug> sector=<Sector> status=Backlog owner=<email> due=<YYYY-MM-DD>
```

Rules for the diff:
- Card status must be exactly one of: `Backlog`, `This week`, `In Progress`, `Review`, `Done`.
- To add a card that exists in `cards/` but is missing from `master.md` (an orphan),
  use a status move with the SAME old and new value, e.g. `status In Progress -> In Progress`.
- Wait for my explicit approval before finalising. If I only approve part of it, cut
  the rejected lines and reprint the final diff.

6. **Initiative rows.** Once the diff is approved, propose a small table (one row per
   initiative actually moving this week, never a bulk dump):

```
| Initiative | Sector | Health | Update | Ask | Owner |
| --- | --- | --- | --- | --- | --- |
```

Wait for my approval on this too before finalising it.

**What I do with your output:** I will save the approved diff as a `.diff.md` file and
run `python3 tools/kanban.py apply <file> --root <ops-dir>` myself, since you cannot
run code or touch my files from this chat. Do the same for the rows table with
`python3 sync/sync.py`.

---

## My inputs (paste below this line)

**Board (master.md):**
```
<paste here>
```

**Cards (paste the relevant card files, or all of them if the board is small):**
```
<paste here>
```

**Last week's open threads (optional):**
```
<paste here>
```

**This week's task list (optional):**
```
<paste here>
```
