---
description: Thermo-nuclear code quality bar. Structure first, then write the code.
globs: *
alwaysApply: true
---

# Thermo-Nuclear Code Quality (apply while writing code)

Full review procedure: `thermo-nuclear-code-quality-review` skill. These are the rules to follow before it ever gets to review.

- Before patching, look for a restructuring that makes branches, helpers or layers disappear. Prefer deleting complexity over moving it.
- No ad-hoc `if`s, flags or nullable modes bolted into unrelated flows. Give special cases their own function or module.
- Never push a file from under 1000 lines to over 1000. Decompose first.
- Logic lives in its canonical layer. Reuse the existing helper instead of writing a near-duplicate.
- Typed contracts live in `src/rag/models/`. No loose dicts, `Any`, casts or needless `| None` where an explicit type fixes the invariant.
- No pass-through wrappers or magic generic handlers hiding simple data shapes.
- Related state updates are atomic. Independent work is not needlessly serialized.
- Before reporting a change done, self-review the diff against these. "It works" is not the bar.
