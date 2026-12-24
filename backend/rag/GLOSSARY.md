# Glossary

Domain terms for this codebase. Architecture vocabulary (module, interface, seam, adapter, depth) follows the `improve-codebase-architecture` skill.

- **Document**: one submitted item, a `documents` row keyed by `(source_type, source_document_id)`. Its Postgres UUID (`documents.id`) is the identity everywhere else.
- **Registration**: creating or updating the document row and deciding whether it is a duplicate (`document_service.register_document`). It happens before any indexing.
- **Dedup key**: `documents.raw_content_hash`, the SHA-256 of the cleaned submitted text (`TransformationService.content_hash`). Not the same thing as `NormalizedDocument.raw_content_hash`.
- **Extraction**: turning a source payload (email, messaging, ticketing, wiki) into text plus `DocumentMetadata` (`SourceExtractor`). Worker only.
- **Indexing**: normalize -> chunk -> chunk rows -> embed -> points for one registered document (`services/indexing.py`). `index_document` writes both stores, `preview_document` writes nothing.
- **Chunk**: a token-bounded piece of a document. Id `{documents.id}_chunk_{n}`, stored as a `chunks` row.
- **Point**: a Qdrant vector for one chunk. Id `uuid5(chunk_id)`, payload `document_id` = the Postgres UUID.
- **Task / stage**: one indexing run of a document (`tasks` row; the worker and the visualizer both create one) and its position in `TaskStage`. Clients poll it.
- **Lifecycle**: the transitions of a task and its document, owned by `TaskService`. A transition moves `tasks.stage` and `documents.status` together. COMPLETED and FAILED are where webhooks will hook in.
- **Sweep**: `document_service.sweep_orphans`, which deletes points whose document row is gone.
