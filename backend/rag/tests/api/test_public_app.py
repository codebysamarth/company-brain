"""The app the Cloudflare tunnel exposes to team 1-B: search and health only, everything else 404."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.rag.api.public_app import app
from src.rag.config.settings import settings

HEADERS = {"X-API-Key": settings.API_KEYS[0]}


@pytest.fixture
def client():
    with patch("src.rag.api.search.retrieval.search", return_value=[]), TestClient(app) as c:
        yield c


def test_search_is_served_behind_the_api_key(client):
    resp = client.post("/api/v1/search", json={"query": "q"}, headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"results": [], "total_count": 0}
    assert client.post("/api/v1/search", json={"query": "q"}).status_code == 401


def test_health(client):
    assert client.get("/health").json() == {"status": "healthy"}


@pytest.mark.parametrize("method,path", [
    ("post", "/api/v1/documents"),
    ("delete", "/api/v1/documents/wiki/x"),
    ("get", "/api/v1/tasks/x"),
    ("get", "/api/v1/visualize/stats"),
    ("post", "/api/v1/visualize/search"),
    ("get", "/api/v1/webhooks"),
    ("get", "/docs"),
    ("get", "/openapi.json"),
    ("get", "/"),
    ("get", "/static/pipeline_visualisation.html"),
])
def test_nothing_else_is_reachable(client, method, path):
    assert getattr(client, method)(path, headers=HEADERS).status_code == 404
