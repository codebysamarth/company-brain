# Decisions

Format: date, decision, why, tradeoff accepted, model that decided. Newest last.

## 2026-10-18: Sprint 6 scope is search only (user decision)
Webhooks (Req 8) deferred to the next phase. Their models and tables already exist.

## 2026-10-18: Search 503 catches `qdrant_client ApiException`
Why: the base class of both `ResponseHandlingException` (unreachable, timeout) and `UnexpectedResponse` (for example a missing collection on a fresh deploy). One except covers every "vector store not usable" case. Tradeoff: a genuine server-side 5xx from Qdrant also reads as 503/retry, which is acceptable for a retryable client contract.

## 2026-10-18: Reuse one QdrantClient per host:port (`vector_store._shared_client`)
Why: measured. Building a `QdrantClient` took ~800ms per request, search p50 was 1054ms, and after caching it is 51ms (embed 17ms, query 34ms). The fix lives in the shared class, so the API, worker and visualizer all benefit. Tradeoff: process-global client, never closed. Fine for a long-lived server and worker.

## 2026-10-18: Strip `extra.chunk_text` at read time in `_point_to_result`
Why: results carried the text twice (top-level and inside `source_metadata.extra`). Stripping at read time also fixes points already stored, with no reindex. Tradeoff: stored payloads stay larger than needed. Cleaning the write path would need a reindex.

## 2026-10-18: Qdrant healthcheck via bash `/dev/tcp`
Why: the Qdrant image has no curl or wget, so the old check was always unhealthy and `app` and `celery-worker` never started under compose. Needed explicit user approval (infra change).

## 2026-10-18: Coding rules are always-on rule files, skills are copies
`.agents/rules/*` is the source (Antigravity), mirrored to `.agents/` (the coding assistant auto-loads `.md`). `ponytail.mdc` is imported from ARCHITECTURE.md because `.mdc` isn't auto-loaded. Skills are copied into `.agents/` because Windows symlinks need admin rights. Precedence: ponytail decides what to build, thermonuclear and architecture decide how it is shaped.

## 2026-10-18: Tab 6 is its own JS file, loaded through `API_BASE`
Why: the dashboard HTML is already ~1.3k lines. Keeping tab 6 in `static/live_pipeline.js` keeps the feature in one file and the HTML from growing further. It is loaded as `${API_BASE}/static/live_pipeline.js`, so it also works when the HTML is opened from disk. Tradeoff: it relies on the page globals (`API_BASE`, `escapeHtml`, `SAMPLES`), so renaming those breaks the tab. The verify step counts Qdrant points with a search capped at `top_k=100`, so a document with more than 100 chunks would show a false FAIL. That's fine for demo docs.

## 2026-10-18: Content dedup key = cleaned submitted text, any source; a duplicate returns 200
Why:
- The user chose "same text, any source" and "200 already ingested".
- The hash is over `content` after `TransformationService` cleaning, not over the extractor output: the email, ticket and wiki extractors prefix the title, which would make the same text differ by source and by title.
- 200 rather than 409, so bulk loaders that retry don't treat re-sends as errors.
- The unique index (migration 0002) is the real guarantee. The lookup in `register_document` only makes the common case cheap.

Tradeoffs:
- The second source's metadata is dropped.
- Title-only edits are ignored.
- Legacy rows were re-keyed by a heuristic (drop the title line), checked against their stored hash and the smoke source texts.



## 2026-10-18: Smoke script resets its own texts instead of tearing down
Why: with dedup, a rerun's texts are already stored and would only get 200. Deleting the stored copy of each smoke text (by hash) before submitting exercises the full pipeline every run and leaves exactly one copy behind, which the search eval and manual demos use. Tradeoff: the smoke script deletes data, but only rows whose hash equals one of its own texts.

## 2026-10-18: Delete order is Qdrant first, then Postgres; manual deletes are healed by a sweep
Why:
- Qdrant first: if Qdrant fails, nothing has changed (503, retry). If Postgres fails after Qdrant succeeded, the row is left without vectors (not searchable) and the same DELETE finishes the job. The reverse order could leave searchable vectors for a deleted row, which is the bug the user wants to avoid.
- The two stores can't share a transaction, so a manual SQL delete can't be blocked. Instead `sweep_orphans` makes Qdrant follow Postgres: Postgres is the source of truth.
- The sweep runs on worker start (no new scheduler or beat process) and as a script. A periodic beat schedule was the alternative, rejected as extra infrastructure for a rare event.
- DELETE addresses `(source_type, source_document_id)`, the key clients already know, not the internal UUID.
- 409 while ingesting, rather than deleting under a running worker.
- The visualizer now keys points by the Postgres UUID, so "orphan" has one meaning: a `document_id` with no row.

Traded away: orphan vectors stay searchable between a manual delete and the next sweep. One worker race remains (documented in FEAT-003).

## 2026-10-18: One indexing module; worker and visualizer are adapters over it
Why: the pipeline existed twice and the copies had already drifted into a data-loss bug (BUG-006). A deep module (`services/indexing.py`: two functions, all stage logic inside) puts point keying, write order and chunk-row shape in one place. It also gives the webhook phase one place to hook into.
- Stage reporting is a callback (`on_stage`), not a `task_id: str | None` argument, so the visualizer has no nullable mode.
- The worker uses one session per run instead of one per stage. The commits are unchanged, so progress stays visible. Tradeoff: one DB connection is held during embedding (fine at prefetch 1 and pool 10).
- Preview and store are two functions, not a `persist` flag. The ~3-line call sequence they share is accepted.
- A failed visualizer store re-runs the stages in memory for the response (it embeds twice, on failures only).
- Removed the unused `process_document_task` alias and the redundant worker hash write as part of the same change, because both existed only to support the nullable mode.
Traded away: a queued message for the old alias would now fail as unregistered. None was found.

## 2026-10-18: TaskService is the document lifecycle; index_document takes a task_id (supersedes the `on_stage` callback)
Why:
- Document status was written in 3 files and skipped 4 stages, which is how BUG-007 happened. One writer, one commit per transition, both rows: the readers (delete guard, dedup retry, sweep) can't drift from the worker.
- The `on_stage` callback (chosen earlier today) had one real caller, `update_stage`, so it was a seam with nothing on the other side. Passing `task_id` removes it and makes "task and document mismatched" impossible, because the document is derived from the task.
- The visualizer now creates tasks rather than getting a nullable-task mode.
- Kept the `TaskService` name and its static-method style to avoid churning call sites.

Traded away:
- The worker's `document_id` kwarg is gone, so drain the queues across the deploy.
- A brief window after `register_document` commits a re-ingest, before `create_task`, where status still shows the old value. This is harmless: the delete guard treats completed/failed as deletable, and that was true before too.



## 2026-10-18: BUG-008 model switch goes into a new Qdrant collection, re-embedded from the old one's payloads
Why:
- MiniLM and BGE vectors are both 384-dim, so Qdrant accepts a mix silently and cosine between them is meaningless. A collection per model makes mixing impossible by construction; the old collection is the rollback, nothing is deleted.
- The existing re-ingestion path can't re-index: identical content is rejected as a duplicate, and Postgres keeps only the content hash. The old points hold chunk id, text and metadata, so `indexing.reembed_all` re-embeds those (chunking is unchanged, so this equals a full re-ingest) through `TaskService` tasks, verifying the target count before COMPLETED.
- `embedding_model` on every point (`EmbeddingRecord.embedding_model`) makes "no mixed-model vectors" checkable (`count_points_from_other_models`).
- No explicit `max_seq_length` override: BGE's config already sets the 512 positional maximum; a warning on overflow instead of silent truncation.
Traded away: a stale copy of the old collection to clean up later; one more payload field; search filters unchanged (no per-query model filter: the collection already guarantees it). BGE query instruction measured offline but not shipped, to isolate the model change.

## 2026-10-19: Query instruction in EmbeddingService; reranking in one retrieval module; MiniLM cross-encoder over 10 candidates
Why:
- **Query instruction (plan #1)** lives in `EmbeddingService.embed_query`, keyed by model name (`_QUERY_INSTRUCTIONS`). The instruction belongs to the model, so a rollback to MiniLM drops it automatically. Queries only, so no re-index. +2 top-1 (31 -> 33).
- **One retrieval module** (`services/retrieval.py`: `search` + `Reranker`). The API and visualizer both had their own embed -> Qdrant code; adding a rerank stage to both would have been the same drift that caused BUG-006. The API keeps only validation and the 503 mapping.
- **10 candidates, not the planned 20.** Accuracy was identical at 5, 10 and 20; cost is linear (~0.14 s per candidate). The plan's 0.1-0.3 s per search estimate was ~10x low. 10 is 2.5x the deepest answer rank seen. Env `RERANK_CANDIDATES` changes it.
- **`relevance_score` becomes the reranker's sigmoid score.** An explicit sigmoid makes the scale the same for logit models (ms-marco) and probability models (bge-reranker). No extra response field (no client needs cosine).
- The model cache is now `embedding.load_model(cls, name)`, shared by both models, instead of a second copy of the mock-aware cache.

Traded away: search p50 ~50 ms -> 1.66 s on CPU. The reranker sees at most 512 WordPieces of query + chunk, so the tail of the longest chunks is not reranked (no eval answer there). There is no switch to turn reranking off (revert instead).

## 2026-10-19: Retrieval experiments run offline with their own harness, quote-based gold labels and pre-registered gates (EXP-001)
Why:
- **Offline, separate indexes** (Qdrant local mode under `experiments/_indexes/`) instead of the live stack: five chunkings and two embedding models must not mix in one collection, and the live collection and sweep stay untouched. Retrieval reuses the production extractor, `_normalize`, `TokenChunker`, `EmbeddingService.embed_query` and `Reranker`, so B0 is the deployed path, not a re-implementation.
- **Gold evidence as verbatim quotes**, not chunk ids: one label set scores 256, 512, child/parent and 1024-token units. `validate.py` checks every quote.
- **Primary metric = evidence completeness inside a fixed 2000-token context**, because Recall@k favours bigger units.
- **Gates written before running** (docs/EXPERIMENTS.md) and applied unchanged: D_full fails only stale-first, so B0 stays.
- **415 simulation records as frozen distractors**: the first pass on 30 docs hit the ceiling (ctx2000 99%).
- **BM25 in-process** (`# ponytail:`), no new dependency. A deployment would use Qdrant sparse vectors.
- **E model `Alibaba-NLP/gte-modernbert-base`**: 8192 tokens, native in transformers (no `trust_remote_code`), no query prompt.

Traded away: no answer-generation metrics (no LLM available). A small corpus (mean doc 154 tokens) means E's long-document case is untested. The 13-question stale gate is underpowered.

## 2026-10-22: Deploy experiment D (hybrid parent/child) before experiment F; webhooks as a Celery task with stored secrets
Why:
- **D now, not after F.** The user asked for "a final proper embedding architecture which gives us maximum accuracy". D_full is the best measured config on every accuracy metric (ctx2000 100 vs 85.3, MRR 0.941, p95 0.45 s vs 1.19 s). Its one failed gate, stale-first (7/13 vs 3/13), is a ranking-between-versions problem that F addresses on top of D, not a reason to keep B0. Departure from the earlier "adopt D only if F passes" note, recorded here.
- **Qdrant-native BM25** (sparse vector + `Modifier.IDF`) instead of the experiment's in-process BM25: same scoring (TF saturation and length normalisation written into the point, IDF applied by Qdrant at query time), no new dependency, filters run on both sides inside Qdrant. Average length is a measured constant (65 terms/child), `# ponytail:`. A replay of the deployed code reproduced D_full (MRR 0.9405 vs 0.9407).
- **Postgres keeps parents only.** The chunk table already holds what a reader gets; children exist only as points (their text is in `embedded_text`). No migration for the chunk layout.
- **Parents: 512 cl100k windows, overlap 0**, exactly as measured (`CHUNK_OVERLAP` stays for the visualizer's flat preview, `# ponytail:`). Children: 128/16 in bge tokens, so the embedder never truncates.
- **Search returns parents** (`chunk_text` = parent), one per parent at its best child's rank. Same response schema: no client change.
- **Webhook secret stored, not hashed** (migration 0003): HMAC-SHA256 signing needs the key. A hash cannot sign.
- **Delivery as a Celery task** (`deliver_webhook` on `low_priority`, dispatched by name to avoid an import cycle) with the spec's 1/2/4/8/16 s backoff, then `is_healthy=false`. Ingestion never waits on a subscriber.

Traded away: old collections cannot be re-embedded into the new layout (re-ingest needed). Stale-first is worse than B0 until F. No ACL filter (the API has no ACL field). Points per document grow ~2x (index 4.2 vs 2.3 MB on the experiment corpus). No endpoint to re-enable an unhealthy subscriber (re-register).

## 2026-10-27: Spec 1a audit: where the implementation deliberately departs from the requirements doc, and today's fixes
The user asked to check whether the 1a requirements are correct, best practice and feasible. Verdict per departure (all kept, all measured or justified):
- **Req 4.1 overlap 50 / design `ChunkingEngine` flat 512.** Kept as parents 512 cl100k, overlap 0, plus 128/16 bge-token children (parent/child retrieval). Overlap exists to stop an answer being cut at a boundary. Children overlap and search returns the whole parent, so parent overlap only duplicates text. Measured: ctx2000 85.3 -> 100 (EXP-001). `CHUNK_OVERLAP=50` stays configurable (flat `TokenChunker`).
- **Req 5.1 / design `all-MiniLM-L6-v2`.** Not feasible as specified: MiniLM truncates at 256 word pieces, so half of every 512-token chunk was never embedded (BUG-008). Replaced by `bge-small-en-v1.5` (same 384 dims, 512 window).
- **Req 7.1 "embedding + similarity search" / design `qdrant.search`.** Kept hybrid dense + BM25 (RRF) + cross-encoder rerank: top-1 31 -> 38/38 on the eval. `qdrant.search` is deprecated in qdrant-client 1.10+, so we use `query_points`. `relevance_score` is the reranker's 0-1 score, not cosine (stated in the API docs).
- **Design: `metadata.timestamp` as a FLOAT unix index.** Kept a DATETIME payload index (ISO strings, `DatetimeRange`): same filter, readable payloads.
- **Design webhook: in-process `asyncio.sleep` retries.** Kept Celery countdown retries: a dead subscriber never holds a worker slot that ingestion needs. Same 1/2/4/8/16 s schedule.
- **Design DB: PG `UUID`/`ARRAY` columns, `tasks.document_id ON DELETE SET NULL`.** Kept `String(36)`/JSON (tests run on SQLite with no live services) and CASCADE (a deleted document takes its task history with it, so no orphan task rows).
- **Req 1.4 "source unreachable".** Sources push documents to the API; nothing is pulled, so no source can be unreachable at extraction time. Worker-level retry (3x, `5 * 2**n` s, reason recorded) covers extraction failures. `extraction.retry_with_backoff` is tested but unused, `# ponytail:` candidate for deletion.
- **Req 9.5 Metadata Store write retry.** Covered by the same task-level retry: any Postgres error is transient -> re-queued, FAILED after 3 retries. No per-write retry wrapper, because retrying one write inside a half-done run would hide the error from the stage history.
- **Req 11.6 "all ingestion and search endpoints".** `/api/v1/visualize/*` (demo dashboard) runs ingestion and search with no key. Kept by design (CONSTRAINTS), but it is a gap for any real deployment: proposed below.

Fixed today, because code and spec disagreed (BUG-010, 012-015): skipped chunks shift vectors (5.4); FAILED during retries + invalid input retried (3.4, 2.4); chunked bodies skip 413 (11.5); completion without a Qdrant count check (6.5); `status` field contract. **`ValueError` = invalid input, never retried**: pydantic `ValidationError` and the unknown-source error are `ValueError`s and fail the same way every time; every infra error (psycopg2, qdrant, redis, httpx) is not a `ValueError`. **A retrying task is `queued`, not a new stage**: it is waiting in the queue, the spec's stage list has no retrying state, and the delete guard and dedup rules already treat `queued` correctly.

Traded away: a `ValueError` raised by a library for a transient reason would now fail at once (none known).

## 2026-10-27: OCR with RapidOCR at TRANSFORMING, fenced image fetching, hypothesis for the 27 properties
- **OCR engine: RapidOCR (PP-OCR models on onnxruntime).** pip-only, CPU, small models, no system binary. Tesseract needs a separate Windows/apt install; EasyOCR/PaddleOCR pull much larger stacks. Measured: 134/134 words on the simulation images. Traded away: ~5 s CPU per image and ~60 MB of models.
- **OCR only, no captioning model** (user choice). Pictures without text get only their alt/caption/context.
- **Where:** inside `indexing._normalize` (TRANSFORMING), so `index_document` and `preview_document` share it and there is no second pipeline copy. Not in extraction: extraction stays free of network I/O.
- **SSRF guard:** image URLs are submitter-controlled; only `IMAGE_FETCH_ALLOWED_HOSTS` are fetched, no redirects, size and content type capped. Defaults are local dev hosts (`localhost`, `127.0.0.1`, `host.docker.internal`); list the real media hosts in production. Failure policy: skip the image, never fail the document (Req 5.4 spirit).
- **Image chunks are windowed** like body text (they were one unbounded chunk), so long OCR text cannot overflow the model window.
- **hypothesis** for Properties 1-27, with fake models so the suite stays ~2 minutes; the real bge model only for unit norm (P12).
- **Docker:** CPU torch wheel before requirements (BUG-004), one-shot `migrate` service (`alembic upgrade head`) that app and worker wait for, shared `hf_cache` volume. The user approved these file changes this session.

## 2026-10-27: Search for team 1-B: adopt their request shape, a separate public app, a Cloudflare quick tunnel
- **One contract, theirs:** nested `filters`, a `context` field, and `total_count`. We changed our endpoint rather than keep both the flat and nested shapes (a dual path is two contracts to keep in step). Our spec only says "optional filters", so this still conforms. The cost: our own callers (smoke, eval runner, dashboard, tests) moved to the nested shape in the same change.
- **`extra="forbid"`** on the request and the filters: a misspelled filter is a 422 instead of silently unfiltered results. That silent drop is exactly what 1-B's body hit before.
- **`context` accepted, not used:** retrieval is evaluated on the query alone. Up to 2,000 characters of context would overflow the 512-token bge and reranker windows. Using it is a future experiment with an ACCURACY row.
- **`total_count` = results returned:** hybrid dense+BM25 search has no finite "number of matches".
- **Quick tunnel** (user choice: no Cloudflare domain). It has a random URL that changes on restart and no SLA. Because it cannot filter paths, a **separate `public_app`** (search plus health only) is what the tunnel reaches. Rejected: a `Cf-Connecting-IP` branch inside the main app (a bolt-on `if`), and Caddy or nginx (new infra). Traded away: a second process holding the models (~0.5-1 GB RAM).
- **Auth stays `X-API-Key`** (1-B's bearer assumption is open on their side), with a key used only by 1-B in the public process's env.

## 2026-10-29: Scheduled source sync with Celery beat inside the worker, every 12 hours
- **Polling, not push:** the user accepted a 12-hour delay. Push would need Slack Socket Mode (a new `slack_sdk` dependency plus a listener service) and IMAP IDLE (not in Python 3.13's `imaplib`). Polling reuses the existing connectors unchanged.
- **Through the API, not the services:** the scheduled task is an API client like the manual script, so auth, validation and the content-hash dedup stay on one path (`POST /api/v1/documents`). Cost: the worker needs the API's address (`SOURCE_SYNC_API_URL`).
- **`worker -B`** instead of a separate beat service: one word in compose, valid while there is exactly one worker. A second worker would need beat moved to its own service.
- **7-day look-back on a 12-hour timer:** overlap is free, because unchanged items come back `duplicate` before any embedding. It also covers missed runs (worker down).
- **One shared module** (`connectors/sync.py`) for the script and the task, rather than the task importing from `scripts/`.

## 2026-10-31: Connect page for sources: one shared company connection, OAuth, tokens in Postgres
- **Shared, not per-user (option A):** per-user connections need login plus per-user filtering in search, a large change for a demo. The cost: everyone searches one index and one admin owns the connections.
- **OAuth click-through over pasted tokens:** the goal is "very easy". Traded away: each provider needs a registered OAuth app (a one-time step for the developer) and a callback URL.
- **Order Slack, Notion, Jira, Gmail:** Slack already has a connector, Notion is the simplest new OAuth, Gmail goes last because of Google's app-verification warning.
- **Confluence dropped:** Atlassian OAuth for Jira covers it later if wanted.
- **Tokens stored in Postgres** so the scheduled sync can use them; plaintext for the demo (rejected for now: encryption key management).

## 2026-11-01: Connect tab and Slack OAuth: state in Postgres, callback on the public app
- **The OAuth state lives in the `connections` row**, not in memory: the install starts on the internal app (:8000) but Slack redirects the browser to the tunnel, i.e. `public_app` (:8100), a different process. Single use, 10-minute expiry, constant-time compare.
- **Only the callback is public.** Starting an install and the status endpoint stay internal: a stranger who could start an install would connect their own workspace. A forged or replayed callback fails the state check before any code is exchanged.
- **First sync through Celery by task name** (like webhooks), so the API does not import the worker. A broker outage keeps the connection and leaves the sync to the next scheduled run.
- **Join public channels automatically** (`channels:join`, as the checklist asks): otherwise a new install reads only channels someone invited the bot to (the live workspace: 3 of 7). Private channels still need an invite.
- **`.env` credentials count as connected** so the existing `SLACK_BOT_TOKEN` / IMAP setups keep working and show green; a stored OAuth token wins.

## 2026-11-01: Notion: one generic OAuth route pair, a longer first sync, captions instead of images
- **Generic `/connect/{provider}`** once a second provider needed the same flow: settings named `{PROVIDER}_CLIENT_ID/SECRET/REDIRECT_URI` and a connector module with `authorize_url` + `exchange_code`. The alternative, a copied route pair per provider, would duplicate the state check and the first-sync dispatch four times.
- **First sync = 365 days, scheduled sync = 7 days:** connecting a wiki only to import last week's edits would miss almost everything. Later runs only need the overlap, because unchanged pages come back `duplicate`.
- **Notion images keep only their caption:** external image URLs are typed by page authors, so fetching them from the sync host would be an SSRF path; Notion-hosted files would need a download through signed URLs. Text-in-image search for Notion is the cost.
- **Pages, not databases rows' properties:** a database row is a page too, so it is found by search; only its body blocks and title are read, not its other properties.

## 2026-11-01: Jira: refresh inside the sync, a typed OAuthGrant, comments from the search result
- **Refresh at sync time, not on a timer:** Atlassian access tokens last an hour and the sync runs every 12, so every run refreshes. It happens inside the Jira source's own error handling, so a revoked install is reported on the Jira card and Slack / Notion still sync. The rotated refresh token is stored in the same session before the fetch starts: losing it would force a reconnect.
- **`OAuthGrant` instead of a `(token, account)` tuple:** Jira's install yields four values. One typed model for all three connectors, rather than a tuple whose length depends on the provider.
- **Comments embedded in the search result:** Jira returns the first page of comments with each issue (`fields=comment`). An issue with more comments than that loses the oldest extra ones; the upgrade path is one `/issue/{key}/comment` call per such issue.
- **Every granted site:** a user can grant several Jira sites in one consent; each is synced, and the card names them all.

## 2026-11-01: Gmail through the Gmail API with gmail.readonly, IMAP kept as the fallback, shared connector helpers
- **Gmail API, not IMAP with XOAUTH2:** IMAP over OAuth needs the `https://mail.google.com/` scope (full read, send and delete); the Gmail API works with `gmail.readonly`. Fetching `format=raw` keeps one RFC 822 parser (`email_imap.message_to_document`) for both paths, so the document shape cannot drift.
- **IMAP stays as the fallback, not deleted:** it serves mail providers other than Gmail (Outlook ...), and the teammate's scheduled sync and tests use it. A connected Gmail wins when both exist.
- **500 messages per run:** a first sync over 365 days of a real inbox can be thousands of API calls and embeddings. The newest 500 come in; older mail would need a stored paging cursor (marked `shortcut:` in the code).
- **Shared `request_json` / `token_grant`:** the third OAuth connector would have been the third copy of the same retry and error handling; Notion and Jira moved onto the helpers with their tests unchanged in substance (only the patched `time.sleep` target).

## 2026-11-01: Per-manager onboarding links replace the company-wide Connect tab
- **Why:** the user's model is 50 managers each connecting their own apps from one link, not one admin connecting each source once. Notion (`owner=user`), Gmail and Jira OAuth are already per user; storing tokens per (manager, provider) is the only change they need.
- **The four OAuth apps stay:** Slack, Notion, Google and Atlassian only show a consent page for an app registered with them, so the admin registers one app per source once (client id + secret, 8 values) and every manager uses it; managers never see them. What was removed is the per-source redirect-URL setting: one `PUBLIC_BASE_URL` gives all four.
- **Link = secret id, no manager login:** a 192-bit random id in the URL is enough for a page whose only power is starting an OAuth install for that manager; logins for 50 managers would be a second system. Removing a manager kills the link and deletes their tokens; indexed documents stay.
- **Slack stays a bot install:** the user asked to keep the Slack auth. Managers of one workspace get the same bot token, so the sync reads it once per run; a user-token (xoxp) install that reads only what each manager sees is the upgrade if needed.
- **Traded away:** the old `connections` rows are dropped by migration `0005` (only a company-wide install, none with a token on this PC); search results carry no "which manager" field yet.

## 2026-11-01: Testing OAuth onboarding against local fake providers, not mocks
- **Why:** there are no real OAuth apps yet, and mocks inside the process would skip the parts most likely to break: redirects through a browser, single-use codes, redirect_uri matching, token rotation, the worker's own HTTP calls. `scripts/fake_providers.py` is a real HTTP server that behaves like Slack, Notion, Google and Atlassian (strict the way they are); `scripts/run_with_fake_providers.py` starts the unchanged API and worker with only the provider hosts re-routed (an httpx transport + the consent-page redirect). Postgres, Redis, Qdrant, the worker and the browser are real.
- **Traded away:** provider quirks the fakes do not copy (real rate-limit tiers, Google's verification screens, Slack's per-workspace install rules). The first real OAuth app per source still needs one manual click-through.
