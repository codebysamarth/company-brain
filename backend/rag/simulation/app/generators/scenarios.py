"""
Content scenario packs.

Rather than pure Faker gibberish, every generated document is drawn from a
named "scenario" with real, semantically coherent sentences. This matters
because the thing being tested downstream is a *semantic search* pipeline —
random word salad would make it impossible to sanity-check that search
actually returns relevant chunks. About half the scenarios are about the
"Company Brain" RAG project itself (dogfooding), the rest are generic
corporate chatter, so there's genuine topic diversity to filter/search over.
"""
from __future__ import annotations

import random

Scenario = dict  # {"topic", "tags", "sentences": [...]}

SCENARIOS: list[Scenario] = [
    {
        "topic": "RAG ingestion pipeline throughput",
        "tags": ["rag", "ingestion", "performance"],
        "sentences": [
            "The Celery workers are falling behind during the nightly batch ingest, average queue depth hit 4,200 tasks last night.",
            "We think the embedding stage is the bottleneck — batches of 32 chunks against all-MiniLM-L6-v2 are taking ~1.8s on the current worker pool.",
            "Proposal: scale celery-worker replicas from 3 to 6 and see if queue depth recovers before the next 24h drain.",
            "Also worth checking whether Qdrant upserts are being confirmed synchronously before the task is marked completed — that could be adding latency per document.",
            "Chunking looks fine, sentence-boundary splitting is holding at ~512 tokens with 50 token overlap as configured.",
        ],
    },
    {
        "topic": "Qdrant collection re-indexing",
        "tags": ["qdrant", "vector-store", "indexing"],
        "sentences": [
            "Re-ingestion for document set acme-wiki-042 didn't clean up the old points before writing the new ones, so search was returning duplicate stale chunks.",
            "Root cause: the delete-before-insert step in VectorStoreService.store_embeddings was catching the 404 from Qdrant and silently swallowing it instead of retrying.",
            "Fix has been merged — re-ingestion now confirms the delete count before proceeding to upsert.",
            "Payload indices on metadata.source_type, document_id and metadata.timestamp are rebuilding now, should be done within the hour.",
        ],
    },
    {
        "topic": "Webhook delivery failures",
        "tags": ["webhooks", "reliability"],
        "sentences": [
            "Team 1c reported they stopped receiving indexing.completed events around 02:00 UTC.",
            "Checked webhook_delivery_logs — five consecutive failures against their endpoint, subscriber got auto-marked unhealthy per the retry policy.",
            "Their endpoint was returning 500s during a deploy window, all good on our end. HMAC signatures verified correctly once they came back up.",
            "We should probably surface unhealthy-subscriber state on the dashboard so this doesn't need a database query to notice next time.",
        ],
    },
    {
        "topic": "Multi-modal extraction for screenshots",
        "tags": ["multimodal", "images", "extraction"],
        "sentences": [
            "Support tickets frequently include screenshots with no caption at all, just a pasted image and one line of text.",
            "For those we're relying entirely on alt-text and surrounding context to make the image content searchable — worth reviewing whether that's producing decent embeddings.",
            "Proposal: when alt-text is empty, fall back to the ticket subject plus the two sentences immediately before the image reference as surrounding_context.",
            "This should be enough signal for the image-derived chunk without needing real OCR or a vision model in the MVP.",
        ],
    },
    {
        "topic": "API key rotation",
        "tags": ["security", "auth"],
        "sentences": [
            "Quarterly API key rotation for the ingestion and search endpoints is due this Friday.",
            "Please update any scripts or scheduled jobs that call POST /api/v1/documents or /api/v1/search with the new X-API-Key value before Friday 5pm.",
            "Old keys will return 401 starting Monday; there's a one-week grace period where both keys work.",
        ],
    },
    {
        "topic": "Sprint planning — Team 1a",
        "tags": ["planning", "sprint"],
        "sentences": [
            "This sprint we're closing out the chunking engine property tests and starting the embedding pipeline fault-tolerance work.",
            "Stretch goal: get the Docker Compose orchestration finalized so Team 1b can spin up the whole stack locally without hand-holding.",
            "Carrying over the webhook retry-exhaustion property test from last sprint, wasn't blocked on anything, just ran out of time.",
        ],
    },
    {
        "topic": "Customer-reported search relevance issue",
        "tags": ["support", "search-quality"],
        "sentences": [
            "Customer says searching for 'refund policy' returns mostly unrelated onboarding docs instead of the actual policy page.",
            "Looked into it — the wiki page in question was ingested three weeks ago but the content hash didn't change on a recent edit, so it never got re-embedded.",
            "This points at a gap in how we detect 'meaningfully changed' vs 'same hash' for wiki-sourced documents specifically.",
            "Filed as a bug against the deduplication logic, not a ranking problem.",
        ],
    },
    {
        "topic": "Incident: Postgres connection pool exhaustion",
        "tags": ["incident", "postgres", "reliability"],
        "sentences": [
            "Ingestion API started returning 500s at 14:12 UTC — connection pool to the metadata store was exhausted.",
            "Turned out a long-running migration was holding a lock on the tasks table while normal traffic kept opening new connections.",
            "Mitigated by killing the migration and restarting the API pods; pool recovered within two minutes.",
            "Follow-up: run future migrations during the low-traffic window and add pool-utilization alerting.",
        ],
    },
    {
        "topic": "Vendor invoice / expense approval",
        "tags": ["finance", "admin"],
        "sentences": [
            "Please approve the attached invoice from the cloud provider for last month's Qdrant Cloud usage.",
            "Total came in slightly over budget due to the extra replica we spun up during the incident last week.",
            "Approved on my end, forwarding to finance for payment processing.",
        ],
    },
    {
        "topic": "Onboarding checklist for new hire",
        "tags": ["hr", "onboarding"],
        "sentences": [
            "Welcome aboard! Here's the checklist for your first week: VPN access, repo access for src/rag, and a walkthrough of the ETL pipeline architecture.",
            "Your buddy for the first two weeks will help you get the local docker-compose stack running end to end.",
            "Let HR know if your laptop hasn't arrived by Wednesday.",
        ],
    },
    {
        "topic": "Feature request: filtered search by department",
        "tags": ["feature-request", "search"],
        "sentences": [
            "Several teams have asked for the search API to support filtering by department in addition to source_type and date range.",
            "Would need a metadata.department field added at ingestion time — doable, but touches the DocumentMetadata schema and the Qdrant payload index config.",
            "Adding to the backlog, not urgent for this sprint.",
        ],
    },
    {
        "topic": "Weekly standup notes",
        "tags": ["standup", "status-update"],
        "sentences": [
            "Yesterday: finished the sentence-boundary chunking tests, all green.",
            "Today: starting on the embedding batch fault-tolerance path — need to simulate a partial batch failure.",
            "Blockers: none, though I could use a second reviewer on the Qdrant re-ingestion PR.",
        ],
    },
    {
        "topic": "Data retention policy question",
        "tags": ["compliance", "policy"],
        "sentences": [
            "Legal is asking how long we retain raw ingested email content versus just the embeddings and chunk text.",
            "Current answer: raw source content isn't persisted after transformation, only the normalized body_text and chunk records live in Postgres/Qdrant.",
            "We should document this clearly since it'll come up again during the SOC 2 review.",
        ],
    },
    {
        "topic": "Design review: image caption fallback",
        "tags": ["design-review", "multimodal"],
        "sentences": [
            "Reviewed the proposal for handling images with missing alt-text — agreed on the surrounding-context fallback approach.",
            "One addition: tag these image-derived chunks with a confidence flag so downstream consumers know the caption was synthesized, not author-provided.",
            "Ship it behind a feature flag first so we can compare retrieval quality before and after.",
        ],
    },
    {
        "topic": "Bug: duplicate documents after retry",
        "tags": ["bug", "deduplication"],
        "sentences": [
            "Noticed a handful of documents ingested twice under different UUIDs despite having the same source_type + source_document_id.",
            "Looks like the uniqueness constraint check happens before the transaction commits from a retried task, creating a race under concurrent retries.",
            "Reproducible locally by firing two POST /api/v1/documents with the same source_document_id within a few ms of each other.",
        ],
    },
]


def random_scenario() -> Scenario:
    return random.choice(SCENARIOS)


def scenario_paragraph(scenario: Scenario, min_sentences: int = 2, max_sentences: int = 5) -> str:
    sentences = scenario["sentences"][:]
    random.shuffle(sentences)
    k = min(len(sentences), random.randint(min_sentences, max_sentences))
    return " ".join(sentences[:k])
