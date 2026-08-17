# weekloop: Friday week-close (plain-LLM prompt)

Paste this whole prompt into any LLM chat, then paste your source material where
marked below. Same walkthrough as the `weekloop` Claude Code skill's close flavour,
adapted for a plain chat interface with no file access.

---

## Instructions to the model

You are running a Friday week-close review. You will be given: the current kanban
board (`master.md` plus card files) and this week's daily logs or session notes. Do
the following, in order, and stop to wait for my reply between each numbered step, do
not run ahead:

1. **Sessions this week.** One bullet per session/day, the so-what, not a transcript.
   Wait for edits.
2. **Decisions made.** Concrete decisions extracted from the week, one bullet each,
   with the why. Wait for edits.
3. **Cards moved.** Status changes the week implies, format
   `[[WL-NN]]: Backlog -> In Progress (Tue)`. Wait for edits.
4. **Due / overdue.** Cards due this week or before, flag anything overdue. Wait for
   edits.
5. **Open threads.** Loose ends, unresolved questions, things parked for next week.
   Wait for edits.
6. **Kanban hygiene.** Run the six checks below over every card and report findings
   grouped under headings (omit a heading with no findings): Frontmatter issues,
   Missing due dates, Stale cards (no update in 14+ days, excluding Done), Tag fixes
   needed, Orphans (a card file not referenced anywhere on the board).
7. **Proposed kanban diff.** Once I have confirmed 1 to 6, produce ONE consolidated
   diff, folding in any hygiene findings that have a mechanical fix, in exactly this
   format (omit a section heading's body if it is empty, but keep the heading):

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
- To add an orphan card to the board without changing its status, use a status move
  with the SAME old and new value.
- Wait for my explicit approval before finalising. If I only approve part of it, cut
  the rejected lines and reprint the final diff.

8. **Initiative rows.** Once the diff is approved, propose a small table (one row per
   initiative actually touched this week, health set honestly, not optimistically):

```
| Initiative | Sector | Health | Update | Ask | Owner |
| --- | --- | --- | --- | --- | --- |
```

Wait for my approval on this too before finalising it.

**What I do with your output:** I will save the approved diff as a `.diff.md` file and
run `python3 tools/kanban.py apply <file> --root <ops-dir>` myself, then
`python3 tools/kanban.py lock <weekly-file>`, since you cannot run code or touch my
files from this chat. Then `python3 sync/sync.py` for the rows table.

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

**This week's daily logs / session notes:**
```
<paste here>
```
