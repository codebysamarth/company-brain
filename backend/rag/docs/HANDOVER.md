# Handover

## 2026-11-02: servers kept running for team 1-B
**Running (until the user says stop):** API :8010, one Celery worker, beat, `serve_public.py` (team 1-B search at the URL in `.secrets/public_url.txt`), all watched by `scripts/keep_servers_up.py` (every minute; restarts what is down; tested by killing the API, worker and beat: all three back in one check). Stop everything: kill the watchdog first, then the servers. Not committed yet.

## Session 2026-11-01 (managers e2e): Full test of manager onboarding with fake providers (BUG-029..032)
**Goal (user's words):** "test it once properly, like everything very, very much properly and with fake the fake ones".

**Built for testing:** `scripts/fake_providers.py` (local Slack / Notion / Google / Atlassian: consent pages, strict OAuth token endpoints, data APIs, test controls), `scripts/run_with_fake_providers.py` (the unchanged API, worker or public_app with only provider hosts re-routed), `scripts/managers_e2e.py` (119 checks, 50 managers). How to run: header of `managers_e2e.py`.

**Fixed (red first):** BUG-029 Redis down -> OAuth callback and webhook-firing deletes hung 65 s and answered 500 (`send_task` result-store subscription; `ignore_result=True`); BUG-030 jobs for deleted documents logged double ERROR tracebacks (now skipped); BUG-031 revoked apps showed "Connected" (now "Reconnect X", admin table "sync failed"); BUG-032 manager page unreadable on phones (stacks below 520 px).

**Verified evidence:** pytest **297 passed**. managers_e2e **119/119** (run 1: 111/118, run 2: 115/118, both diagnosed: 3 test bugs, 1 fake-data artefact, 4 real bugs above). 200 OAuth round trips by 50 managers 10 at a time in 51 s; 200 first syncs, exact item counts; 45/45 searches return the manager's own document first; shared Slack bot read once per run (2 calls, not 100); 50 Google + 50 Atlassian refreshes with rotation stored; one revoked manager fails alone and recovers by reconnecting; 429/503 retried; forged / replayed / expired / crossed / double-click callbacks refused; public_app round trip with forwarded https headers. Browser: full click-through of all four apps, Cancel path, reconnect, phone width (no horizontal scroll), dashboard XSS (name rendered as text). Regression: smoke 42/42, harsh 61/61, chaos 15/15 (after BUG-033), Kathica 22/23 (MRR 0.891, unchanged).

**Flaky chaos check fixed (test bug, not a product bug):** "high priority overtakes a default backlog of 8" gave 1, 2, 1. The check counted completed backlog items *after* noticing the urgent one finished (1 s poll + 8 GETs), so short items that finished in that gap counted as "before". Measured by completion timestamps the worker always ran at most 1 default first: old setting 8/8 runs, busy worker with 20 queued 1. The check now compares `updated_at`. (`worker_disable_prefetch` was tried too and reverted: the solo worker reports prefetch 16 but blocks while running, so it never hoards.) Chaos rerun: **15/15**.

**Incident:** while clearing port 8101 I stopped Docker Desktop's backend (it held the port), which stopped Postgres, Qdrant and Redis. Restarted; Postgres recovered from its WAL; verified 328 documents = 328 in Qdrant, 0 missing vectors, 0 orphans; the user's other containers came back by themselves.

## Session 2026-11-01 (managers): One onboarding link per manager (FEAT-021)
**Goal (user's words, condensed):** "50 managers... every manager gets one link... a checklist like Slack, Notion, email" and Jira; each click goes to that app's permission page, comes back, and after four the manager is done. Remove the per-source setup lines.

**Done:** `managers` table + `connections` per (manager, provider) (migration `0005`); admin `POST/GET/DELETE /api/v1/managers`; dashboard "Managers" tab (paste names, copy links, see 4 steps each, remove); manager page `/onboard/{id}` with the four-step checklist, `/onboard/{id}/connect/{provider}`, callback returns to the page with "X is connected" / "not connected (reason)"; all three also on `public_app` for the tunnel. One `PUBLIC_BASE_URL` replaces the four `*_REDIRECT_URI` settings. Sync walks every manager's apps, records per manager, reads a shared Slack bot token once; a connect queues a first sync for just that manager's app. The old company-wide `/connect/{provider}` and `/api/v1/connections` are gone.

**Verified evidence:** pytest **292 passed** (22 onboarding + 8 sync tests rewritten; written alongside the code, not red-first). Migration up/down/up on live Postgres. Live on :8010: link created, page 0/4, unset apps answer "not set up yet, ask your admin" (503), forged callback 400, old routes 404, admin list needs the key; dashboard bulk add of 2 managers and the 2/4 view checked in the browser; test managers removed (0 rows left). `public_app` with Cloudflare's forwarded headers: all four Connect buttons 307 to slack.com / api.notion.com / accounts.google.com / auth.atlassian.com with `redirect_uri=https://<tunnel>/connect/<app>/callback`; admin API 404 there; search still 200. Real Slack sync (`.env` bot token) still `{'duplicate': 2}`.

**One-time admin setup still needed (managers never see it):**
1. A fixed public https address: a named Cloudflare tunnel or domain (a quick-tunnel URL changes on restart and would break 50 sent links). Put it in `.env` as `PUBLIC_BASE_URL`.
2. One OAuth app per source, each with redirect `{PUBLIC_BASE_URL}/connect/<slack|notion|gmail|jira>/callback`, and its client id + secret in `.env` (`SLACK_`, `NOTION_`, `GMAIL_`, `JIRA_` + `CLIENT_ID` / `CLIENT_SECRET`).
   - Gmail: if the company uses Google Workspace, make the consent screen **Internal** (any company account can allow, no Google review). An External app in testing mode allows only listed test users and its tokens expire after 7 days; `gmail.readonly` in production needs Google verification.
   - Jira: enable **Sharing** under the app's Distribution, or only its creator can allow it.
   - Notion: the integration must be **Public**.
3. Restart the API, worker and `serve_public.py`; create the managers in the dashboard and send the links.

**Open:** no "which manager" field on indexed documents yet; Slack is a workspace bot install (same token for every manager of one workspace), not a per-user token; `graphify update .` not run (graphify not installed).

**Rollback:** `alembic downgrade 0004_connections` (drops managers and their tokens), then `git revert` the commit.

## Session 2026-11-01 (step 5): Checklist step 5: Gmail (FEAT-020); all four connectors built
**Goal (user's words):** "Go to Step 5".

**Done:** `connectors/gmail.py` (Google OAuth `gmail.readonly`, Gmail API, raw messages through the IMAP parser, max 500 per run); the email sync source prefers a connected Gmail over IMAP; token refresh shared by Jira and Gmail (`sync._live_token`); shared `request_json` / `token_grant` in `connectors/__init__.py` with Notion and Jira moved onto them; Gmail card button (every card now has one); compose passes `GMAIL_*` to the API and worker.

**Verified evidence:** pytest **288 passed** (8 new, red first). Live: all four install routes answer 503 naming their missing settings, forged callback 400, unknown source 404, real Slack still syncs. Final-check question set: Kathica tickets, emails and wiki loaded through the API (32/32 indexed), `test_questions.json` 22/23 week-1 non-Slack questions with the expected source in the top 5 (MRR 0.891); Slack-only 2/7 (only 2 Slack posts exist), week 2 not posted yet.

**Needs the user to finish the checklist:** OAuth apps for each source, with these in `.env`, then click Connect on each card (on this PC the API is on :8010, so register redirect URLs with port 8010):
- Slack: `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `SLACK_REDIRECT_URI=https://<tunnel>/connect/slack/callback` (bot token already works from `.env`).
- Notion: public integration -> `NOTION_CLIENT_ID`, `NOTION_CLIENT_SECRET`, `NOTION_REDIRECT_URI=http://localhost:8010/connect/notion/callback`.
- Jira: developer.atlassian.com OAuth 2.0 app -> `JIRA_CLIENT_ID`, `JIRA_CLIENT_SECRET`, `JIRA_REDIRECT_URI=http://localhost:8010/connect/jira/callback`.
- Gmail: Google Cloud Console -> enable the Gmail API -> OAuth consent screen (External, add yourself as a test user) -> OAuth client ID of type Web with redirect `http://localhost:8010/connect/gmail/callback` -> `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REDIRECT_URI`. Expect the "Google hasn't verified this app" warning: Advanced -> continue.
- Final check: `docker compose up --build` needs port 8000 free (another project uses it on this PC).

**Rollback:** `git revert` the commit (no schema change).

## Session 2026-11-01 (step 4): Checklist step 4: Jira (FEAT-019)
**Goal (user's words):** "Skip to Step 4" (Notion's live test waits for its client ID/secret).

**Done:** `connectors/jira.py` (3LO OAuth, accessible sites, enhanced JQL search, ADF to text, issue + comments -> ticket document), token refresh in `sync._live_jira_token` (rotated refresh token stored at once; a revoked install is reported on the card), `OAuthGrant` returned by every connector's `exchange_code`, Jira on the generic `/connect/{provider}` routes, Jira card button, `sync_sources.py --jira`, compose passes `JIRA_*` to the API and the worker.

**Verified evidence:** pytest **280 passed** (8 new, red first). Live: Jira 503 naming the missing settings, Gmail 404, forged callback 400, real Slack still syncs through the worker, dashboard checked in a browser.

**Needs the user (then I run it live):** developer.atlassian.com/console/myapps -> Create -> OAuth 2.0 integration -> Permissions: Jira API -> add `read:jira-work` and `read:jira-user` -> Authorization: callback URL `http://localhost:8010/connect/jira/callback` on this PC (port 8000 is taken; `localhost:8000` under Docker) -> Settings: copy Client ID and Secret into `.env` as `JIRA_CLIENT_ID`, `JIRA_CLIENT_SECRET`, plus `JIRA_REDIRECT_URI` with the same callback URL. Restart the API and worker, click Connect Jira, accept. Notion is still waiting for its `NOTION_CLIENT_ID` / `NOTION_CLIENT_SECRET` too.

**Next (checklist):** step 5 Gmail (Google OAuth replacing the IMAP password), after the user's go.

**Rollback:** `git revert` the commit (no schema change).

## Session 2026-11-01 (later): Checklist step 3: Notion (FEAT-018)
**Goal (user's words):** "Go to Step 3".

**Done:** `connectors/notion.py` (pages -> wiki documents, blocks as markdown, retries, OAuth helpers); OAuth routes made generic (`/connect/{provider}`, `/connect/{provider}/callback`; Slack moved onto them unchanged for its users); first sync after connecting reads 365 days (`SOURCE_FIRST_SYNC_DAYS`), the schedule stays 7; `sync.py` and `sync_sources.py --notion` sync a connected Notion; Notion card has Connect Notion; compose passes `NOTION_*` to the API.

**Verified evidence:** pytest **272 passed** (14 new, red first). Live: Notion 503 naming the missing settings, Jira 404, forged callback 400, the real Slack workspace re-synced through the generic path (2/2 duplicate), dashboard checked in a browser.

**Needs the user (then I run it live):** notion.so/my-integrations -> New integration -> type **Public** -> redirect URI `http://localhost:8000/connect/notion/callback` (on this PC the API runs on :8010 because :8000 is taken: register `http://localhost:8010/connect/notion/callback` and set `NOTION_REDIRECT_URI` to it) -> capabilities: Read content -> copy the OAuth client ID and secret into `.env` as `NOTION_CLIENT_ID`, `NOTION_CLIENT_SECRET`. Then click Connect Notion, pick the pages to share, and the card should turn green.

**Next (checklist):** step 4 Jira, step 5 Gmail, after the user's go.

**Rollback:** `git revert` the commit (no schema change).

## Session 2026-11-01: Checklist steps 1 + 2: Connect tab and Slack OAuth (FEAT-017)
**Goal (user's words):** "do as directed properly, test it properly and push it" (the Connect checklist), with the user's Slack bot token (in `.env`, git-ignored).

**Done:** `connections` table (migration `0004`), `GET /api/v1/connections`, dashboard Connect tab (four cards), Slack OAuth install + callback (callback also on `public_app`), stored token preferred over `SLACK_BOT_TOKEN` in `sync.py`, last sync recorded per card, auto-join of public channels, first sync queued after connecting. Teammate commits (scheduled sync, Kathica data) pulled first. Dashboard API base is now same-origin on any port.

**Verified evidence:** pytest **258 passed** (16 new, red first); smoke 42/42; live against the real Slack workspace "My-Company": migration up/down/up, card green "Connected (.env)", the `sync_sources` task joined 4 channels (7/7), queued 2 messages, both completed, top search hit 0.991, last sync on the card; dashboard toggle checked in a browser, no console errors.

**Not verified / needs the user:** the OAuth click itself: create the Slack app's Client ID/Secret, start the tunnel, register `https://<tunnel>/connect/slack/callback`, put `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `SLACK_REDIRECT_URI` in `.env`, restart the API and `serve_public.py`, click Connect Slack. The quick-tunnel URL changes on every restart (update both places each time). `graphify update .` not run (graphify is not installed on this PC).

**Next (checklist):** step 3 Notion (user creates the integration first), step 4 Jira, step 5 Gmail. Each needs the user's client ID/secret before it can be tested.

**Rollback:** `alembic downgrade 0003_webhook_secret`, then `git revert` the commit. Stop `serve_public.py` to close the public callback.

## Session 2026-10-31: Planning only, "Connect your sources" page (no code changed)
**Goal (user's words):** make source setup "very easy": a front page that tells the user to connect and authorize each source, instead of manual scripts and `.env` edits.

**Decided (interview):** one shared company connection, no user accounts (option A); click Connect, approve, done (OAuth, not pasted tokens); sources Slack, Gmail, Jira, Notion (Confluence skipped: Atlassian OAuth covers Jira); working demo first, tokens in Postgres, page = new tab on the existing dashboard. The user has accounts on all four providers (different accounts each).

**NEXT (do in this order, one change per request, failing pytest first):**
1. `connections` table (alembic migration) + `GET /api/v1/connections` status + a Connect tab with four cards. Slack card first.
2. Slack OAuth (install URL + callback). `sync.py` and the beat task read the token from Postgres, falling back to `SLACK_BOT_TOKEN`. Slack needs an https redirect URL, so use the Cloudflare tunnel URL.
3. Notion OAuth + connector (easiest new source).
4. Jira OAuth (Atlassian 3LO) + connector.
5. Gmail OAuth, replacing the IMAP password (last: Google shows an unverified-app warning; add test users only).
The user does once per provider: register an OAuth app, give client ID + secret (goes in `.env`, which I never edit). Other localhost callbacks: `http://localhost:8000/connect/<provider>/callback`.

**Open issues:** tokens in Postgres are plaintext unless encrypted (demo only; same trade-off as the webhook secret); tunnel URL changes on restart, so the Slack redirect URL must be updated each time. Earlier open issues in the 2026-10-29 entry still stand.

**Rollback:** nothing to revert, docs only.

## Session 2026-10-29: Branch harsh-testing-connectors-tunnel run in Docker, real Slack connected, Kathica test data, 12-hour scheduled sync
**Goal (user's words):** pull everything and run the newest branch; connect Slack and email; build a fake soap company ("Kathica") whose staff post real-looking messages by hand; sync Slack and email automatically ("even if it updates in 12 hours, it's fine").

**Done (committed on `harsh-testing-connectors-tunnel`, not pushed):**
- Checked out `harsh-testing-connectors-tunnel` (1 commit ahead of main). `docker compose up --build` worked first time on it (it had never been verified).
- Real Slack workspace `My-Company`, bot `ragingest` (read scopes + `groups:read` + `channels:join`; `xoxb` token in `.env`). The bot joined #social, #new-channel, #all-my-company. Manual sync: 2 threads completed and found by search.
- `fake_data/kathica/`: company profile, 58 Slack messages and 10 emails for Aayush, Tanishka and Mayank to post **by hand** (`slack_scripts/*.md`, `Kathica_posting_sheet.pdf`), 37 test questions. Also 12 tickets, 11 emails and 9 wiki pages already ingested through the API (kept on purpose): 22/23 of those questions hit top-3, 17/23 top-1.
- FEAT-016: scheduled Slack + email sync every 12 h (`connectors/sync.py`, beat entry `sync-sources`, `worker -B`, compose env for credentials; the user approved the compose edit).

**Verified evidence:** pytest **241 passed** (4 new tests red first). Rebuilt worker logs `beat: Starting...`. A triggered `sync_sources` run in the container: `{'slack': {'duplicate': 2}}` in 1.6 s (API reached at http://app:8000, email skipped: no IMAP credentials).

**Next steps:** create #operations, #marketing, #customer-support and have the bot join them (`conversations.join`); team posts week 1, then week 2; create the Kathica Gmail + app password (`IMAP_*` in `.env`), then `docker compose up -d celery-worker` so the worker gets them; sync and run `fake_data/kathica/test_questions.json`.

**Open issues:** `SLACK_BOT_TOKEN` scope comment in settings omits `groups:read` (needed by the connector's private-channel listing). 18 older documents have no vectors (`missing_vectors` at worker start). Replies to Slack threads older than `SOURCE_SYNC_SINCE_DAYS` are missed. First scheduled run is 12 h after worker start.

**Rollback:** `git revert` the session commit, then `docker compose up -d --build celery-worker`. No schema or collection change. The 32 Kathica documents in Postgres/Qdrant are data, not code: remove them through `DELETE /api/v1/documents/{source_type}/{source_document_id}` if needed.

## Session 2026-10-28: Harsh end-to-end testing, 5 bugs fixed, real connectors, one-command tunnel
**Goal (user's words):** test everything against the requirements "very harshly", resolve bugs, connect Slack/email/real inputs, tunnelling that turns on instantly, and a key team 1-B uses as their API key. Nothing pushed.

**Done (uncommitted):**
- `scripts/harsh_e2e.py` (63 adversarial live checks): found BUG-021..025 (NUL byte, >1 MB documents, raw HTML in search results, blank query, ticket priority type). All fixed, each with a red-first test.
- FEAT-014: `src/rag/connectors/` (Slack Web API, IMAP, folder) + `scripts/sync_sources.py`.
- FEAT-015: `scripts/serve_public.py` (key + public_app + cloudflared + self-check). Constant-time key compare; 64 KB body cap on the public app.
- `docs/TEAM_1B_SEARCH_API.md`: every [pending] filled with measured numbers.

**Verified evidence:** pytest **234 passed**; `smoke_e2e.py` **42/42**; `harsh_e2e.py --big` **63/63** (was 55/61); connectors 9/9 + live Slack sync against the simulation (chaos on): 5/5 completed, re-run 5/5 duplicate; tunnel self-check 7/7 through `*.trycloudflare.com`; 30 team-1-B-shaped queries through it p50 233 ms, p95 312 ms.

**Local setup used (this machine):** :8000 and :6379 belong to other software, so the API ran on :8010 and Redis in container `rag-redis-6380` (`REDIS_URL=redis://127.0.0.1:6380/0`). Live Postgres holds the simulation corpus (20 emails, 55 tickets, 5 Slack threads) plus test documents prefixed with run ids.

**Round 2 (same day, clean slate: `alembic downgrade base` -> `upgrade head`, collection dropped):** `scripts/chaos_e2e.py` stops Qdrant / Postgres / Redis / the worker mid-flow: 9/13 at first -> BUG-026..028 fixed -> **15/15** (incl. FIFO backlog and high priority overtaking 8 queued defaults). Webhooks live in `harsh_e2e.py --webhooks` (event order, HMAC, 5 retries -> unhealthy): harsh **69/69**. Accuracy eval on the noisy index: top-1 doc 38/38, answer 37/38, MRR 0.982 (`results/2026-10-28_round2_noisy_index.json`). Files connector on `docs/`: 10/10 completed, re-sync 10/10 duplicate. Public app under load: 460 requests, 0 errors, ~8 req/s, p95 1.06 s at 8 concurrent, 5.2 s at 32. Final: pytest **237 passed**, smoke **45/45**.

**Not verified:** IMAP against a real mailbox (needs an app password); a named Cloudflare tunnel (needs an account + domain); Docker Compose build.

**Next steps:** send team 1-B the URL printed by `serve_public.py` and the key from `.secrets/team1b.key` separately. For a URL that never changes, create a named tunnel in the Cloudflare dashboard and set `CLOUDFLARE_TUNNEL_TOKEN` + `PUBLIC_URL`.

**Open issues:** CJK/Arabic not searchable (English model); mixed markdown+HTML content keeps markdown markers (`#`, `**`) in chunks because HTML detection wins; no rate limit or concurrency cap on the public app (CPU-bound, ~8 req/s); points written before BUG-023 keep `raw_html` until re-ingested.

**Rollback:** `git restore` the modified files and delete the new ones; stopping `serve_public.py` ends all exposure. No schema or collection change.

## Session 2026-10-27 (evening): Search API for team 1-B over a Cloudflare quick tunnel (FEAT-013)
**Goal (user's words):** "setup cloudflare tunneling, cause i have to give search api to the next team 1-b, they need our search api", plus 1-B's six contract questions. User choices: quick tunnel (no domain), search + health only.

**Done (uncommitted, on top of the earlier 2026-10-27 diffs):**
- Search contract changed to 1-B's shape: `{query, context≤4000 (unused), top_k, filters: SearchFilters}` -> `{results, total_count}`. `extra="forbid"`, plus a `modality` filter. Before this, their body was accepted and the filters silently dropped. All our callers moved too: smoke, eval runner, props test, dashboard JS.
- `src/rag/api/public_app.py`: search + `/health` only, no docs. The tunnel targets it at 127.0.0.1:8100.
- `docs/TEAM_1B_SEARCH_API.md`: answers to all of 1-B's questions. The URL, latency through the tunnel, typical chunk size and sample queries are marked **[pending]**.
- Docs: FEATURES (FEAT-013), DECISIONS, CONSTRAINTS (+2), FLOW, ARCHITECTURE. `graphify update .` run.

**Verified evidence:** `pytest -q` gave **218 passed** (198 before; 9 tests red first, 20 new).

**Not verified / blocked:**
- Docker Desktop is unresponsive: `docker ps` hangs, and Qdrant :6333 doesn't answer (the same as the FEAT-012 note). No live search, smoke or tunnel run was possible.
- `winget install Cloudflare.cloudflared` was started and is likely waiting for a UAC prompt.

**Next steps:**
1. Restart Docker Desktop. Check `curl 127.0.0.1:6333/readyz` returns 200.
2. `cloudflared --version`; if it is missing, `winget install --id Cloudflare.cloudflared` from an admin shell.
3. Run `scripts/smoke_e2e.py` against the main API. It now sends nested filters.
4. Generate 1-B's key: `.venv/Scripts/python.exe -c "import secrets;print(secrets.token_urlsafe(32))"`.
5. Start the public app: `$env:API_KEYS='["<key>"]'; .venv/Scripts/python.exe -m uvicorn src.rag.api.public_app:app --host 127.0.0.1 --port 8100`.
6. Start the tunnel: `cloudflared tunnel --url http://127.0.0.1:8100`.
7. Check through the URL:
   - search with the key returns 200 with `total_count`
   - each filter works
   - an unknown filter returns 422
   - no key returns 401, and `default-dev-key` returns 401
   - `/api/v1/visualize/stats`, `/api/v1/documents` and `/docs` return 404
8. Run 50 queries for latency plus one cold start, measure the average `chunks.token_count`, and fill in the [pending] items in the 1-B sheet.
9. Send 1-B the URL and the sheet; send the key separately.

**Open issues:**
- The quick-tunnel URL changes on every restart.
- No rate limit.
- `context` is unused (a ranking experiment is possible).
- `source_metadata` has no guaranteed URL field.
- `static/live_pipeline.js` (unused) still uses the old flat shape.

**Rollback:** stop cloudflared and the :8100 uvicorn, which ends all exposure. `git restore` `src/rag/models/api.py`, `src/rag/api/search.py` and the 5 caller files; delete `public_app.py` and `tests/api/test_public_app.py`. No schema, data or collection change.

## Session 2026-10-27 (later): Image OCR, property tests P1-P27, Docker files
**Goal (user's words):** "complete data ingestion pipeline with all requirements fulfilled, see to it that image is also analysed like write on it ... we want image as well ... do these docker tests and changes as well" + Properties 1-27. Image mode chosen by the user: **OCR only**.

**Done (uncommitted, on top of the earlier 2026-10-27 diff):**
- BUG-017 (P1, P23): blank content / empty id -> 422; top-level `title`/`author`/`timestamp` accepted and preferred by every extractor (`extraction._field`).
- BUG-018 (Req 10.1): markdown image title no longer glued to the URL; `metadata.images` merged into image refs.
- FEAT-010: `services/image_analysis.analyze` OCRs every image ref at TRANSFORMING (RapidOCR on onnxruntime). Fetch fenced: `IMAGE_FETCH_ALLOWED_HOSTS`, no redirects, `image/*`, 10 MB, 3 retries on unreachable. Image chunks carry `Text in image: ...` and are windowed like text.
- BUG-019: inline `data:` images were chunked as base64 (found live; 16 chunks / 55 points for one PNG). Fixed.
- FEAT-011: `tests/properties/` (hypothesis), 17 tests for P1-P27. P8 found BUG-016: every chunk window repeated the previous window's last sentence even with overlap 0. Fixed in `TokenChunker.windows`.
- Docker (approved by the user this session): `Dockerfile` CPU torch 2.14.0 + libgl1/libglib2.0-0/libgomp1 + RapidOCR model warm-up; `docker-compose.yml` one-shot `migrate` service (app/worker wait for it), `hf_cache` volume, `extra_hosts`; `.dockerignore` +2 paths.
- `requirements.txt`: `rapidocr==3.10.0`, `onnxruntime==1.31.1`, `hypothesis==6.170.12`.

**Verified evidence:**
- `pytest -q`: **198 passed** (2 min 13 s).
- Venv stack smoke `scripts/smoke_e2e.py`: **42/42**, incl. a code word that exists only as pixels found by search as `image_derived`. p50 558 ms, p95 743 ms.
- OCR on the 31 simulation PNGs: word recall **134/134**; ~5 s CPU per 900x560 image.
- Live eval `results/2026-10-27_overlap_fix_ocr.json`: 37/38 top-1, MRR 0.980 (unchanged); ACCURACY row added.
- Live FIFO: 8 default-priority tasks started extracting in submit order (8/8).
- `alembic upgrade head` on an empty database: 0001 -> 0003, 5 tables.

**Not verified / stopped:**
- `docker compose build` was **stopped by the coding assistant because the machine ran low on memory** (not a build error; no output reached). Nothing Docker-side is verified yet. The venv API and worker are stopped too (they were shut down for the Docker run); Postgres/Redis/Qdrant containers are up.
- Simulation round trip via `/bridge/export-batch` with OCR in Docker: not run.

**Next steps:**
1. Free memory (close other apps / Docker containers from other projects), then `docker compose up -d --build`; check `docker compose ps -a` shows `rag-migrate` exited 0 and `curl localhost:8000/health`.
2. `.venv/Scripts/python.exe scripts/smoke_e2e.py http://127.0.0.1:8000 --outage`.
3. Simulation on :8001 with `SIM_PUBLIC_BASE_URL=http://host.docker.internal:8001`, `SIM_INGESTION_TARGET_URL=http://localhost:8000/api/v1/documents`, `SIM_INGESTION_API_KEY=default-dev-key`; POST `/bridge/export-batch`; check `select count(*) from chunks where modality='image_derived' and text like '%Text in image:%'`.
4. Then mark 12.2 done in `current_status.md`.

**Open issues:** documents ingested before today keep no-OCR image chunks and the old repeated-sentence windows until deleted and re-ingested (no new collection needed). OCR costs ~5 s CPU per image during ingestion. Earlier open items stand (webhook re-enable endpoint, visualizer auth, experiment F, `missing_vectors` docs).

**Rollback:** `git revert` per change; drop the 3 requirements; revert the Dockerfile/compose hunks and drop the `hf_cache` volume. No schema or collection change.

## Session 2026-10-27: Spec 1a re-audit against the code, 5 gaps fixed, requirements review
**Goal (user's words):** "check the whole document 1a-data ingestion docx file, end goal: to complete the whole project whichever portion is remaining with the requirements (requirements are to be verified if correct, you do the check if those are the best practice and feasible)"

**Done (uncommitted, on top of the 2026-10-22 diff):**
- Read all of `project_details/1a-data-ingestion-rag.docx` (11 requirements, 27 properties, 13 plan tasks) and checked each criterion against the code, not against `current_status.md`. Five claims there were false.
- BUG-010 (5.4): a skipped chunk shifted every later vector. `EmbeddingService._embed_by_position`.
- BUG-012 (3.4, 2.4): every failed attempt marked the task FAILED, even with retries left. Now a retry pending = `queued` + `tasks.error`; FAILED only on the last retry or a `ValueError` (invalid input, no retry).
- BUG-013 (11.5): chunked uploads bypassed the 50MB limit. The middleware is now ASGI and counts bytes.
- BUG-014 (6.5): `index_document` completes only after Qdrant's count matches (`_confirm_indexed`, shared with re-embed).
- BUG-015: `TaskStatusResponse.status` is now queued|processing|completed|failed (design doc), and `stage` is the step.
- Docs: BUGS, DECISIONS (spec departures with verdicts), CONSTRAINTS, FLOW, `current_status.md` (corrected rows, plus a "Requirements review" table and the open plan tasks). `graphify update .` run.

**Evidence:**
- `pytest -q` -> **154 passed** (142 before; 12 new tests, each red first).
- `scripts/smoke_e2e.py` -> **40/40**. p50 701 ms / p95 904 ms, measured while pytest ran in parallel (0.35 s alone on 10-22).
- Live: a 60 MB chunked POST -> 413.
- Live: `docker stop rag-qdrant` mid-ingest -> task `queued`/`queued` with the connection error; `docker start` -> the retry completed. Test doc deleted.

**Running now:** Docker postgres/redis/qdrant; the venv API on :8000 and the Celery worker (`-P solo`) with this session's code (logs in this session's scratchpad: `api.log`, `worker.log`).

**Next steps:**
1. Review and commit.
2. **Needs the user's approval (CONSTRAINTS):** plan task 12.2, Docker Compose end-to-end. Two changes: a CPU-only torch install in `Dockerfile` (BUG-004), and an `alembic upgrade head` step before `app` starts in `docker-compose.yml`. Then `docker compose up --build` + smoke.
3. Proposed, not built:
   - `POST /api/v1/webhooks/{id}/enable` (8.5 "manually re-enabled").
   - Put `/api/v1/visualize/*` behind the key, or a `VISUALIZER_ENABLED` flag (11.6).
   - Delete the unused `extraction.retry_with_backoff`.
4. Carried over: experiment F (stale-first 7/13); re-ingest the documents the sweep lists as `missing_vectors`; dashboard labels (parents vs children, MiniLM text).

**Watch out:** raise `ValueError` in the pipeline only for input that can never succeed; it now skips retries.

**Rollback:** `git restore` (or `git revert` once committed) `src/rag/services/{embedding,indexing}.py`, `src/rag/workers/tasks.py`, `src/rag/api/{auth,ingestion}.py`, `src/rag/models/{schemas,api}.py` and their tests, then restart the API and worker. No schema, data or collection change.

---

## Session 2026-10-22: Sprint 6 complete: webhooks (FEAT-008) + experiment D in production (FEAT-009)
**Goal (user's words):** "using the 1a data ingestion docs file, there are specific checklist and requirements ... see to it, that whole module is completted, sprint 6, and we have a final proper embedding architecture which gives us maximum accuracy"

**Done (uncommitted):**
- Spec gaps closed: Req 8.1-8.6 webhooks (`services/webhook_service.py`, `api/webhooks.py`, `deliver_webhook` task, migration `0003_webhook_secret`), 3.5 completion/failure events, 1.5 batch event (`extract_batch`), `GET /api/v1/documents/{document_id}`. `current_status.md`: 56/56.
- Retrieval = EXP-001's D_full, built in `src/rag`: heading sections -> 512-cl100k parents (overlap 0, Postgres rows) -> 128/16 bge-token children with `title > heading | source | date` header (Qdrant points) -> dense + Qdrant-native BM25 (RRF) -> MiniLM rerank of 10 children -> one result per parent. New collection `corporate_knowledge_bge_small_hybrid_v1`.
- BUG-009 fixed (a new collection 404'd deletes and the sweep; now created at API/worker start). BUG-011 fixed (`smoke_e2e.py` was reading the hardcoded old collection). BUG-010 logged, open.
- `experiments/p_production/run.py`: parity replay of the deployed code on dataset v1.
- Docs: DECISIONS, FEATURES, BUGS, FLOW, ARCHITECTURE, CONSTRAINTS, ACCURACY, EXPERIMENTS (§9 note + run log), current_status.

**Evidence:**
- `pytest -q` -> **142 passed**.
- Replay (144 questions, 445 docs): MRR 0.9405, R@5 97.86, ctx2000 99.2, stale-first 7/13 (D_full 0.9407 / 97.86 / 100 / 7/13).
- Live eval `2026-10-22_hybrid_parent_child_D.json`: top-1 doc **38/38**, top-1 answer 37/38, MRR 0.980 (was 37/38, 0.987). Search p50 ~0.35 s (was 1.66 s).
- `scripts/smoke_e2e.py` **40/40**. Webhooks live: signature verified, a 500 was retried, then 200; events created/completed/deleted.

**Running now:** Docker postgres/redis/qdrant; the venv API on :8000 and the Celery worker (started this session, logs in its scratchpad). Live Postgres is at migration 0003.

**Next steps:**
1. Review and commit (one commit for FEAT-008 and one for FEAT-009 is cleanest, but the files overlap in `models/documents.py` and `workers/tasks.py`).
2. Experiment F (freshness): D's stale-first 7/13 is the one open gate.
3. BUG-010 (embed_texts position loss).
4. Re-ingest the remaining live documents into the new collection (the sweep lists them as `missing_vectors`; only the eval and smoke docs were re-ingested).
5. Dashboard: chunk and embedding cards now show parents vs children (counts differ); labels still mention MiniLM.

**Watch out:** the new collection cannot be filled by `reembed_collection.py` from the old flat collections; re-ingest instead (delete through the API first: content dedup). Old collections are kept as rollback.

**Rollback:** `alembic downgrade -1`, then `git revert`/`git restore` the src/tests changes and delete the new files (`webhook_service.py`, `webhooks.py`, `0003_webhook_secret.py`, the new tests, `experiments/p_production/`). The default collection goes back to `corporate_knowledge_bge_small_en_v1_5` (untouched). Restart API + worker. Docs are git-ignored, so revert them by hand.

---

## Session 2026-10-19 (later): EXP-001 retrieval experiments (FEAT-007)
**Goal (user's words):** "we are going to do experiments, create a different folder named experiements make subfolders and in that perform the following experiments, log the result in the docs as experiment" (plan: five retrieval architectures A-E, question bank, gold schema, metrics, decision criteria).

**Done (new files only, nothing under `src/` or `tests/` changed):**
- `experiments/`: dataset v1 (30 labelled docs + 415 frozen simulation distractors, 144 questions, `gold_v1.json`), harness, one subfolder per experiment (`a_chunk256`, `b_chunk512`, `c_parent_child`, `d_hybrid_contextual`, `e_long_context`) with `run.py` + `results/`, and `compare.py` -> `summary.md`.
- `docs/EXPERIMENTS.md`: pre-registered gates, all 8 deliverables, measured results, stale-first investigation, recommendation. Entries also in DECISIONS, FEATURES (FEAT-007) and an ACCURACY pointer.
- Downloaded `Alibaba-NLP/gte-modernbert-base` into the HF cache (~600 MB) for E.

**Evidence (dataset hash d477ddb3e2df, 10 configs):**
- ctx2000 complete: B0 85.3, A 86.1, B 84.5, C 95.3, **D_full 100**, E 87.6.
- D_full vs B0: dev +17.2 [+9.2, +25.3], test +9.5 [+2.4, +19.0].
- 0 permission leaks.
- **B0 truncates 13/540 chunks** (cl100k sizing vs bge's 512 window).
- E ingestion 1,366 s vs B0 86 s.
- No config passes every gate: D_full fails only stale-first (7/13 vs 3/13).

**Next steps:**
1. The user wants to review E / the results first. Then decide on **experiment F** (freshness: version metadata, family-aware demotion, historical questions; dataset v2). Design in EXPERIMENTS.md §8.
2. Plan #5: size production chunks with the bge tokenizer (fixes the 13 truncated chunks; B shows no accuracy cost).
3. An answering LLM + judge is needed for correctness, groundedness and citation metrics (no key on this machine).

**Watch out:** `experiments/dataset/*_v1*` is frozen. A change alters the hash and `compare.py` refuses to mix runs. `export_distractors.py` refuses to overwrite. `experiments/_indexes/` is git-ignored scratch (~40 MB).

**Rollback:** delete `experiments/` and `docs/EXPERIMENTS.md`. No deployed code, schema, data or collection changed. The earlier session's FEAT-006 diff is still uncommitted, unchanged by this session.

---

## Session 2026-10-19: FEAT-006, accuracy plan #1 + #2
**Goal (user's words):** "implement point 1 and 2 that is scheduled for today, complete that bge improving the accuracy, our main goal is good accuracy without loss of material"

**Done (uncommitted: 7 modified + 2 new files, see FEAT-006):**
- #1: the query instruction is in `EmbeddingService.embed_query`.
- #2: `services/retrieval.py` (dense top 10, then the `cross-encoder/ms-marco-MiniLM-L-6-v2` rerank). Both search endpoints use it.
- Docs: ACCURACY (5 ledger rows + result section), DECISIONS, FEATURES, FLOW, ARCHITECTURE, CONSTRAINTS.

**Evidence:**
- `pytest -q` -> **114 passed**.
- Live eval `results/2026-10-19_bge_prefix_rerank_minilm10.json`: top-1 **37/38** (was 31), top-3 38/38, MRR 0.987.
- Store counts unchanged and consistent: 31 chunks == 31 points, 0 orphans.
- Search p50 **1.66 s** (was ~50 ms).

**Running now:** Docker `rag-postgres`, `rag-redis` and `rag-qdrant` (started this session), plus the venv API on :8000 and the Celery worker (logs in this session's scratchpad).

**Next steps:**
1. Review and commit.
2. Decide on latency: `RERANK_CANDIDATES=5` scored the same on this eval at ~0.5 s per search (less headroom on a bigger corpus).
3. Plan #6, grow the eval: at 37/38 the 38-question set can't tell changes apart.
4. Then #3 heading-aware chunking and #5 tokenizer-sized chunks (the latter also stops the reranker truncating long chunks).
5. Carried over:
   - Dashboard labels still say all-MiniLM-L6-v2 (both HTML copies).
   - Drop the old `corporate_knowledge` collection.

**Watch out:** don't add a relevance-score cutoff. Correct answers score as low as 0.0005 on the reranker scale.

**Rollback:** `git revert` (or `git restore` the 7 files and delete `services/retrieval.py`, `tests/services/test_retrieval.py`), then restart the API. No schema, data or collection change.

---

## Session 2026-10-18 (late): BUG-008, switch to BAAI/bge-small-en-v1.5
**Goal (user's words):** "Fix the RAG retrieval issue caused by all-MiniLM-L6-v2 truncating input ... while retaining the existing 512-token chunking strategy." Full details are in BUG-008 (`docs/BUGS.md`) and DECISIONS.

**Done (uncommitted: 6 tracked files + new `scripts/reembed_collection.py`):**
- Model `BAAI/bge-small-en-v1.5` and new collection `corporate_knowledge_bge_small_en_v1_5` (one collection per model).
- `embedding_model` tag on every point. The truncation warning is in `EmbeddingService`.
- Migration `indexing.reembed_all` + script.
- Live: the migration ran, the old API/worker (another session's, old code) were stopped, and the new-code API on :8000 and worker were started (logs in this session's scratchpad).

**Evidence:**
- `pytest -q` -> **107 passed** (4 of 5 full runs). One flake: `test_visualizer_keys_points_by_postgres_id`, not reproduced in 7 reruns.
- Re-index: 22/22 docs, 31/31 points, 0 foreign-model points. After the eval: 31 points == 31 chunk rows, 0 duplicates, 0 orphans.
- Eval `results/2026-10-18_bge_small_chunk512.json`: **top-1 31/38 vs baseline 32/38** (top-3 35 vs 37, MRR 0.880 vs 0.901). No improvement.
- Every remaining miss has its answer inside the 512 window.
- Offline: adding BGE's query instruction gives 33/38 top-1, 37/38 top-3 (not deployed).

**Watch out:**
- Commit `f4196e5` (test folder move, by the user) swept in this session's in-progress test edits. HEAD's tests need this uncommitted src diff to pass. Commit them together.
- Truncation is reduced, not eliminated. BGE's limit is 512 incl. special tokens (hard positional limit), and cl100k-sized chunks run up to 584 WordPieces live. Overflow is now logged.
- The old collection `corporate_knowledge` is kept as the rollback. Its 10 eval-doc points are stale (the eval re-created those docs with new UUIDs).

**Next steps:** **tomorrow (2026-10-19): implement #1 query instruction, then #2 reranker**, from the improvement plan table in `docs/ACCURACY.md` (each with an eval row). See `docs/ACCURACY.md`. It holds the run ledger, why bge didn't improve accuracy, and the ordered experiments: query instruction (+2 offline), then reranker, heading-aware chunking, hybrid search. Log every eval run there. Also:
- The dashboard still says "all-MiniLM-L6-v2" (`pipeline_visualisation.html` lines 591 and 757, both copies). Fix the labels; the runtime already uses bge.
- Score thresholds tuned for MiniLM are invalid: out-of-corpus scores are now 0.60-0.63.
- Drop the old collection once the model is accepted.

**Rollback:** `git restore`/`git revert` the 6 files and delete `scripts/reembed_collection.py` (or set the env vars `EMBEDDING_MODEL=all-MiniLM-L6-v2 QDRANT_COLLECTION_NAME=corporate_knowledge`), then restart the API and worker. The worker's startup sweep removes the 10 stale eval points, then rerun the eval script. No schema change.

---

## Session 2026-10-18 (later): Architecture review, candidates 1 and 2
**Goal (user's words):** `/improve-codebase-architecture`, "proceed with one and also keep updating the docs folder", then "okay proceed" (candidate 2).

**Done:**
- Architecture review report with 5 candidates (scratchpad `architecture-review-20261018.html`, outside the repo):
  1. indexing module (**done**, committed as `464c7e7`)
  2. one document lifecycle module (**done**, uncommitted)
  3. registration owns the dedup key
  4. seal the vector store seam
  5. typed extraction
- FEAT-004 / BUG-006: `services/indexing.py` is the only pipeline (worker + visualizer). Visualizer point collisions are fixed.
- FEAT-005 / BUG-007: `TaskService` is the only writer of `tasks.stage` and `documents.status`, and moves them together. `index_document` takes a `task_id`. The visualizer creates tasks. The worker's `document_id` kwarg was removed. A DELETE during `extracting`/`transforming` now gets 409.
- Docs: `DECISIONS.md`, `FEATURES.md`, `BUGS.md`, `FLOW.md`, `CONSTRAINTS.md`, `ARCHITECTURE.md`, `GLOSSARY.md`. All `*.md` files and `docs/` are git-ignored, so they are on disk only.

**Evidence (candidate 2):**
- `pytest -q` -> **96 passed**. 11 tests were red first, including the BUG-007 regression.
- Live smoke on :8001 -> **40/40**.
- Live lifecycle run: `documents.status` went queued -> extracting -> chunking -> embedding -> indexing -> completed; DELETE mid-run -> 409; the test doc was cleaned up.

**State left behind:**
- Candidate 2 is uncommitted: 10 modified files (see FEAT-005).
- My :8001 API and worker are stopped.
- The **old uvicorn on :8000 still runs pre-candidate-1 code**. Restart it and start a worker before using tab 6 or the visualizer.
- **Drain the Celery queues before deploying**: old messages carry a `document_id` kwarg the new worker rejects.

**Next steps:**
1. Review the diff and commit.
2. Small follow-up proposed in FEAT-005: `register_document` should return 409 when the same id is re-sent with changed text while its document is in progress (today that starts a racing second task).
3. Webhooks (Req 8): emit from `TaskService.update_stage` on COMPLETED/FAILED.
4. Remaining review candidates 3 to 5 (report in the scratchpad).
5. Carried over: BUG-004 (CPU-only torch in the `Dockerfile` needs approval).

**Open questions (carried over):**
- Should the sweep also run on a beat schedule?
- Should title-only edits update the row?
- Add a migrate step to compose?
- `/visualize/*` has no auth and `allow_origins=["*"]`.
- The `.agents/` copies drift from `.agents/skills`.
- New: make `tasks.document_id` NOT NULL with a migration?

**Rollback:** candidate 2: `git restore` the 10 files (or `git revert` once committed). Candidate 1: `git revert 464c7e7`. No schema or data change in either.

---

## Previous session 2026-10-18 (sprint 6: search, dedup, delete)
**Goal (user's words):** "thoroughly plan how to implement ... the semantic search endpoint ... Sprint 6. Along with that run a thorough test. The whole pipeline should work." Plus: make ponytail, caveman, thermonuclear and improve-codebase-architecture rules apply to all code, and adopt the 15 AI-coding habits.

**Done:**
- `POST /api/v1/search` (`src/rag/api/search.py`, wired in `app.py`; `SearchRequest.query` min_length=1). FEAT-001.
- `tests/test_search.py`: 13 tests. Full suite: **75 passed**.
- Live smoke (`scripts/smoke_e2e.py`, venv API + worker vs Docker postgres/redis/qdrant): **29/29**. p50 51ms, p95 73ms. 503 + `Retry-After: 30` and recovery verified by stopping and starting rag-qdrant.
- BUG-002: shared `QdrantClient` (search p50 1054ms -> 51ms). BUG-003: removed duplicate `chunk_text` from results.
- BUG-001: Qdrant healthcheck fixed in `docker-compose.yml`. Verified healthy after recreate; data intact.
- Rules: `.agents/rules/{thermonuclear,codebase-architecture,working-habits}.md` mirrored to `.agents/`. Skills copied to `.agents/`. ARCHITECTURE.md "Coding standards" section.
- Docs: `ARCHITECTURE.md`, `docs/{HANDOVER,DECISIONS,CONSTRAINTS,FLOW,BUGS,FEATURES}.md`. Status doc Req 7 rows flipped. `graphify update .` run.
- Dashboard tab 6 "Live Pipeline & Search" (`static/live_pipeline.js`), FEAT-002. Headless Chrome checks 15/15 pass, plus the outage run (503, then recovery).
- Search accuracy eval: 28 demo questions with expected answers (scratchpad `eval_search.py`). hit@3 18/18 after cleanup; exact IDs like "INC-9481" embed poorly.
- BUG-005 content dedup:
  - `services/document_service.py`, plus migration `0002` (unique `raw_content_hash`, **applied to the live DB**). Identical text from any source returns 200 `duplicate`.
  - Live data cleaned 27 -> 12 docs (19 chunks == 19 points). Backup is in the scratchpad `backup/` folder.
  - Evidence: pytest 81 passed, smoke 35/35 and a rerun with unchanged counts, browser 13/13.
- FEAT-003 delete in sync:
  - `DELETE /api/v1/documents/{source_type}/{source_document_id}` deletes Qdrant first, then Postgres (cascade).
  - `sweep_orphans` removes vectors whose row was deleted by hand. It runs on worker start and via `scripts/sweep_orphans.py`.
  - The visualizer now keys points by the Postgres UUID, and the 4 legacy documents were re-keyed by the startup sweep.
  - Tab 6 has a Delete button.
  - Evidence: pytest **88 passed**, smoke **43/43**, browser **13/13**. Live totals 12 docs / 19 chunks / 19 points.

**In progress / broken:**
- **Full `docker compose up --build` NOT verified.** App/worker image build failed on a network drop while downloading CUDA torch (BUG-004). Postgres, redis and qdrant containers are up and healthy. The app and worker were run from `.venv` instead.
- Nothing is committed. All changes are uncommitted in the working tree.
- The local API (uvicorn :8000) and Celery worker are left running from `.venv` for manual testing on tab 6. Stop them before `docker compose up` (port 8000 is taken).

**Next steps:**
1. Decide on BUG-004: approve a CPU-only torch install in the `Dockerfile` (cuts the build from GBs to ~200MB), then `docker compose up -d --build` and run `.venv/Scripts/python.exe -I scripts/smoke_e2e.py http://127.0.0.1:8000 --outage`.
2. Review the diff (`git status`, `git diff`) and commit.
3. Next phase: webhook engine (Req 8): `services/webhook_service.py`, `api/webhooks.py`, hooked into the worker's COMPLETED/FAILED steps.

**Before `docker compose` or on another machine:** run `scripts/dedupe_documents.py` (dry run, then `--apply`) and then `alembic upgrade head`. Migration 0002 fails while duplicate hashes exist.

**Open questions:**
- After a manual SQL delete, vectors stay searchable until the next worker start or `scripts/sweep_orphans.py`. Is that acceptable, or should the sweep also run on a Celery beat schedule?
- Is ignoring title-only edits as duplicates acceptable, or should metadata changes update the row?
- `alembic upgrade head` is never run by compose, so a brand-new Postgres volume has no tables. Add a migrate step (Sprint 7)?
- `/api/v1/visualize/*` is unauthenticated and has `allow_origins=["*"]`. Fine for a demo, not for deployment.
- The `.agents/` copies drift from `.agents/skills/` unless both are edited.

**Rollback:** nothing is committed, so `git restore`/`git revert` per file works. Schema: migration 0002 (`alembic downgrade -1`). Data: backups in the scratchpad `backup/` folder (BUG-005). The 8 smoke-test documents are left in place on purpose (the search eval uses them); remove any document with `DELETE /api/v1/documents/{type}/{id}`.

**My understanding (user, one sentence):**
