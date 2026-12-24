---
description: Deep-module architecture rules. Small interface, rich implementation, tests through the interface.
globs: *
alwaysApply: true
---

# Codebase Architecture (apply while writing code)

Full scan procedure: `improve-codebase-architecture` skill. Vocabulary: module, interface, implementation, depth, seam, adapter, leverage, locality.

- Prefer deep modules: small interface, substantial implementation. Avoid shallow ones whose interface is nearly as complex as their body.
- Deletion test before adding a module: if deleting it would only move complexity around, it should not exist.
- Locality: keep a concept's logic, and its bugs, in one place instead of spread across many small files.
- Tests exercise the interface, not extracted internals.
- Add a seam only with two real adapters (for example real Qdrant and in-memory Qdrant). One adapter is a hypothetical seam, so skip it.
- Do not let modules leak across their seams. Callers must not need to know a module's internals.
