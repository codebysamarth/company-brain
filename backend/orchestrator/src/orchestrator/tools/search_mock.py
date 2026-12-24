"""Stand-in for Team 1a's Search API (Phase 8).

Serves the Search tool when ``SEARCH_API_MOCK=true`` (offline work and the tests), in the
shape of Team 1a's confirmed contract: ``POST {SEARCH_API_URL}/search`` with ``{"query",
"context", "top_k"?, "filters"?}`` returning ``{"results": [...], "total_count": n}``, each
result carrying ``chunk_text``, ``relevance_score``, ``document_id``, ``source_metadata``,
``chunk_index``, ``total_chunks`` and ``modality``. Results depend only on the query, so
runs are reproducible.
"""
from __future__ import annotations

import hashlib
import uuid

import httpx
import orjson

# The fields of each result in Team 1a's contract.
RESULT_FIELDS = (
    "chunk_text", "relevance_score", "document_id", "source_metadata",
    "chunk_index", "total_chunks", "modality",
)


def _result(query: str, digest: str, rank: int, score: float) -> dict:
    return {
        "chunk_text": (
            f"Internal material relevant to {query}." if rank == 0
            else f"Secondary source mentioning {query}."
        ),
        "relevance_score": score,
        "document_id": str(uuid.UUID(digest[rank * 32:(rank + 1) * 32])),
        "source_metadata": {
            "source_type": "wiki",
            "source_document_id": f"doc-{digest[rank * 8:(rank + 1) * 8]}",
            "author": None,
            "timestamp": None,
            "title": f"Knowledge base entry for '{query}'" if rank == 0
            else f"Related record for '{query}'",
            "extra": {"hierarchy": [], "tags": []},
        },
        "chunk_index": rank,
        "total_chunks": 2,
        "modality": "text",
    }


def mock_results(query: str, top_k: int | None = None) -> list[dict]:
    """Deterministic results for a query: two chunks derived from its text, best first."""
    digest = hashlib.sha256(query.encode()).hexdigest()
    results = [_result(query, digest, 0, 0.92), _result(query, digest, 1, 0.71)]
    return results[:top_k] if top_k else results


def _handle(request: httpx.Request, path: str = "/search") -> httpx.Response:
    if request.method != "POST" or request.url.path.rstrip("/") != path:
        return httpx.Response(404, json={"error": "not found"})
    try:
        body = orjson.loads(request.content)
    except orjson.JSONDecodeError:
        return httpx.Response(400, json={"error": "body must be JSON"})
    query = body.get("query") if isinstance(body, dict) else None
    if not isinstance(query, str) or not query.strip():
        return httpx.Response(400, json={"error": "query is required"})
    top_k = body.get("top_k")
    results = mock_results(query, top_k if isinstance(top_k, int) and top_k > 0 else None)
    return httpx.Response(200, json={"results": results, "total_count": len(results)})


def mock_search_transport(path: str = "/search") -> httpx.MockTransport:
    """An httpx transport answering like Team 1a's Search API, at ``path``."""
    path = "/" + path.strip("/")
    return httpx.MockTransport(lambda request: _handle(request, path))
