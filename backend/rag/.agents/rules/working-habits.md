---
description: AI-assisted coding habits. Keep the human in control of the codebase.
globs: *
alwaysApply: true
---

# Working Habits (AI-assisted coding)

Docs live in `docs/` except `ARCHITECTURE.md` (repo root). Keep them short and true. Stale docs are worse than none.

- **Start of session:** read `docs/HANDOVER.md`, `docs/CONSTRAINTS.md`, `ARCHITECTURE.md`. Never touch what `CONSTRAINTS.md` lists.
- **End of session:** rewrite `docs/HANDOVER.md` (state, what changed, verified evidence, next steps, open issues).
- **Why before what:** for non-trivial work, state the reasoning and tradeoff before writing code. Append a dated entry to `docs/DECISIONS.md` (why this approach or library, what was traded away, and which model made the call).
- **One change per request:** small, traceable, reviewable. Propose extra improvements instead of folding them in.
- **Comments explain intent**, not mechanics. Mark deliberate shortcuts with `# ponytail:`.
- **Flow and architecture:** when entry points, call chains or system shape change, update `docs/FLOW.md` and `ARCHITECTURE.md` in the same change.
- **Bugs and features:** one entry per change in `docs/BUGS.md` or `docs/FEATURES.md` (symptom or goal, root cause or approach, files, test evidence, rollback, model). Anyone should be able to pick the task up cold.
- **Skill:** the `own-your-build` skill (`/own-your-build start|build|explain|end|audit`) runs this loop interactively and teaches the diff.
- **Evidence over promises:** "done" means the test or live check output was seen, with counts. Never "should work".
- **Rollback:** name the revert path for any change touching infra, schema or data (what to `git revert`, what state to restore).
- **Diffs are for humans:** end each task with the diff summary and tell the user exactly what to review. No silent extra edits.
