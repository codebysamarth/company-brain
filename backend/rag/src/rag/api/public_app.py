"""The only app the Cloudflare tunnel may expose: search and health (team 1-B), and the managers' onboarding pages.

A quick tunnel cannot filter paths, so the public surface is whatever this file mounts. Ingestion, delete, webhooks
and the unauthenticated visualizer stay on the internal app (`app.py`, :8000). Run it with its own API_KEYS.
"""
from fastapi import FastAPI

from src.rag.api.app import health_check, lifespan
from src.rag.api.auth import PayloadSizeLimitMiddleware
from src.rag.api.connect import onboard_router
from src.rag.api.search import router as search_router

app = FastAPI(
    title="Enterprise RAG Search API",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(PayloadSizeLimitMiddleware, max_payload_bytes=64 * 1024)  # a search body is a few KB (context <= 4000)
app.include_router(search_router)
app.add_api_route("/health", health_check, methods=["GET"], tags=["Monitoring"])
# Managers open their onboarding link from outside, and Slack only redirects to https: both come through the tunnel.
# A manager's page needs the secret id in their link; the OAuth callback needs a state that page issued.
app.include_router(onboard_router)
