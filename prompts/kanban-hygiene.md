# kanban-hygiene (plain-LLM prompt)

Paste this whole prompt into any LLM chat, then paste your board below. Read-only:
this produces a findings report, it never edits anything. Same six checks as the
`kanban-hygiene` Claude Code skill.

---

## Instructions to the model

Run all six checks below on every card I paste. Cite the filename and the specific
field or value for every finding.

1. **Frontmatter completeness.** Every card must have `status`, `tags`,
   `parent_initiative`, and `owner`. Flag any missing one or more.
2. **Status validity.** `status` must be exactly one of: `Backlog`, `This week`,
   `In Progress`, `Review`, `Done`. Flag anything else, including case variants,
   extra spaces, or blank.
3. **Sector tag presence.** Every card needs exactly one `sector/<x>` tag, lowercase
   kebab-case. Flag: missing, duplicate, invalid value, or wrong case.
4. **Missing due dates.** Cards with `status: In Progress` or `status: Review` and no
   `due` value. Flag each.
5. **Stale cards.** Cards where `updated` is more than 14 days before today and
   `status` is not `Done`. Flag each with days-since-update. I will tell you today's
   date if it is not obvious from context.
6. **Orphan cards.** A card I pasted that is not referenced anywhere in the `master.md`
   I pasted. Flag each by filename.

Report format, grouping findings under these headings (omit a heading with no
findings), then end with a one-line summary "N issues across M cards":

```
## Frontmatter issues
## Missing due dates
## Stale cards
## Tag fixes needed
## Orphans
```

For anything with a mechanical fix, also propose the diff line that would fix it (see
the `weekloop` prompts for the diff format), but do not apply anything: I will decide
what to approve and run `tools/kanban.py apply` myself.

---

## My inputs (paste below this line)

**Board (master.md):**
```
<paste here>
```

**Cards (paste all of them, or as many as fit):**
```
<paste here>
```

**Today's date (if not already clear):** <YYYY-MM-DD>
