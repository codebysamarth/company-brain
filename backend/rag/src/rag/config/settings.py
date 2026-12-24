"""Configuration settings for Enterprise RAG Data Ingestion Pipeline."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or defaults."""

    # Redis & Celery
    REDIS_URL: str = "redis://127.0.0.1:6379/0"
    # A task whose worker died mid-run (acks_late) is redelivered after this long. Must exceed the longest single
    # run (a 1.4 MB document took 93 s on CPU) or a slow task gets a second, parallel run.
    CELERY_VISIBILITY_TIMEOUT_SECONDS: int = 900

    # PostgreSQL Database
    POSTGRES_DSN: str = "postgresql+psycopg2://postgres:postgrespassword@127.0.0.1:5432/rag_db"

    # Qdrant Vector DB
    QDRANT_HOST: str = "127.0.0.1"
    QDRANT_PORT: int = 6333
    # One collection per embedding model: vectors from two models are both 384-dim, so Qdrant would accept a mix and
    # cosine scores between them would be meaningless. Change both together, then run scripts/reembed_collection.py.
    # Hybrid layout (named dense vector + BM25 sparse vector, child-chunk points) is incompatible with the earlier
    # single-vector collections, hence its own name.
    QDRANT_COLLECTION_NAME: str = "corporate_knowledge_bge_small_hybrid_v1"

    # Embedding & Chunking Configuration
    # 512-token window incl. [CLS]/[SEP]; all-MiniLM-L6-v2 cut 512-token chunks at 256 (BUG-008).
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    # Parent chunks (the chunk rows search returns): section windows of CHUNK_SIZE cl100k tokens. Children (what is
    # embedded and matched): CHILD_CHUNK_SIZE/OVERLAP tokens of the embedding model's own tokenizer, so none is
    # truncated. Experiment D, docs/EXPERIMENTS.md: context completeness 85.3 -> 100 on 144 questions.
    CHUNK_SIZE: int = 512
    CHUNK_OVERLAP: int = 50  # ponytail: flat-chunk overlap; production parents use 0 (as measured), kept for experiments' B0
    CHILD_CHUNK_SIZE: int = 128
    CHILD_CHUNK_OVERLAP: int = 16

    # Search: a cross-encoder re-scores the best RERANK_CANDIDATES fused child chunks. Eval top-1 31 -> 37/38
    # (docs/ACCURACY.md). bge-reranker-base scored the same at ~7x the CPU time. Rerank cost is linear in candidates
    # and in their length; 128-token children cost about a quarter of what 512-token chunks did.
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    RERANK_CANDIDATES: int = 10
    # Children fetched per retriever (dense and BM25) before reciprocal rank fusion. BM25 is the largest single gain
    # in experiment D (exact ids like INC-9481, cross-document and look-alike questions).
    HYBRID_CANDIDATES: int = 30

    # Image analysis (OCR, services/image_analysis.py). Image URLs are submitter-controlled, so only these hosts are
    # fetched (SSRF guard). The defaults cover local dev and the simulation behind Docker; list real media hosts here.
    IMAGE_FETCH_ALLOWED_HOSTS: list[str] = ["localhost", "127.0.0.1", "host.docker.internal"]
    IMAGE_MAX_BYTES: int = 10 * 1024 * 1024
    IMAGE_FETCH_TIMEOUT_SECONDS: float = 10.0
    OCR_MIN_CONFIDENCE: float = 0.5  # RapidOCR line score; lower lines are mostly noise (icons, bullets)

    # API Security & Limits
    API_KEYS: list[str] = ["default-dev-key"]
    MAX_PAYLOAD_SIZE_BYTES: int = 50 * 1024 * 1024  # 50MB payload limit (Requirement 11.5)

    # Source connectors (src/rag/connectors, run by scripts/sync_sources.py). A source with no credentials is skipped.
    SLACK_BOT_TOKEN: str = ""  # xoxb-...; scopes channels:history, groups:history, channels:read, users:read, files:read
    SLACK_CHANNELS: list[str] = []  # channel ids; empty = every public channel (joined) + private ones it is invited to
    SLACK_API_BASE: str = "https://slack.com/api"
    # Manager onboarding links (api/connect.py). PUBLIC_BASE_URL is the https address managers open (the tunnel or a
    # domain): links are {PUBLIC_BASE_URL}/onboard/<id> and every app's redirect URL is
    # {PUBLIC_BASE_URL}/connect/<slack|notion|gmail|jira>/callback. Empty = the address the request came in on (local).
    PUBLIC_BASE_URL: str = ""
    # One OAuth app per source, registered once by the admin; managers only click Allow.
    SLACK_CLIENT_ID: str = ""
    SLACK_CLIENT_SECRET: str = ""
    NOTION_CLIENT_ID: str = ""  # public integration at notion.so/my-integrations
    NOTION_CLIENT_SECRET: str = ""
    JIRA_CLIENT_ID: str = ""  # OAuth 2.0 (3LO) app at developer.atlassian.com, sharing enabled
    JIRA_CLIENT_SECRET: str = ""
    GMAIL_CLIENT_ID: str = ""  # Google Cloud OAuth client of type Web, Gmail API enabled
    GMAIL_CLIENT_SECRET: str = ""
    IMAP_HOST: str = ""  # other mail providers (Outlook ...); a connected Gmail (GMAIL_*) is used instead when present
    IMAP_PORT: int = 993
    IMAP_USER: str = ""
    IMAP_PASSWORD: str = ""
    IMAP_FOLDER: str = "INBOX"
    # Scheduled sync (Celery beat, connectors/sync.py). Each run re-reads SOURCE_SYNC_SINCE_DAYS, which must exceed the
    # interval; unchanged items come back as duplicates. A reply to a thread whose first message is older is missed.
    SOURCE_SYNC_INTERVAL_HOURS: float = 12
    SOURCE_SYNC_SINCE_DAYS: int = 7
    SOURCE_FIRST_SYNC_DAYS: int = 365  # the sync started right after connecting a source reads its existing history
    SOURCE_SYNC_API_URL: str = "http://127.0.0.1:8000"  # the ingestion API as the worker reaches it (Docker: http://app:8000)

    # Webhook Defaults
    WEBHOOK_MAX_RETRIES: int = 5
    WEBHOOK_TIMEOUT_SECONDS: float = 10.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
