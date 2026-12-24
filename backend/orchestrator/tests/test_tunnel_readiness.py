"""Readiness for integration over a Cloudflare Tunnel.

Configuration added so the service can be exposed to Teams 1a and 1c: CORS for browser
clients, the interactive docs switch, the Search API path and key header, the search time
budget, the unsafe-credential warning, and ``scripts/tunnel_check.py`` - run here against
the real application served by uvicorn (standing in for the tunnel URL).

The CORS and docs tests need no datastore (neither touches the lifespan); the
``tunnel_check`` tests use the integration fixtures and are skipped like them.
"""
import importlib.util
import logging
from pathlib import Path

import httpx
import orjson
import pytest
from hypothesis import given, settings as hyp_settings
from hypothesis import strategies as st

from orchestrator.app import create_app
from orchestrator.config import Settings, secret_warnings, settings
from orchestrator.tools import SearchAPIClient, build_search_client, mock_search_transport
from orchestrator.tools.search_mock import RESULT_FIELDS, mock_results
from test_integration import API_KEY, env, serve  # noqa: F401 - shared fixtures

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = "https://team-1c.example.com"


def load_tunnel_check():
    spec = importlib.util.spec_from_file_location("tunnel_check", ROOT / "scripts" / "tunnel_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def asgi_client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


# --------------------------------------------------------------------------- #
# CORS
# --------------------------------------------------------------------------- #
def preflight(origin: str) -> dict:
    return {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "x-api-key,content-type",
    }


@pytest.mark.asyncio
async def test_cors_allows_a_configured_origin(monkeypatch) -> None:
    monkeypatch.setattr(settings, "cors_allow_origins", [FRONTEND])
    async with asgi_client(create_app()) as client:
        response = await client.options("/workflows", headers=preflight(FRONTEND))
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == FRONTEND
        allowed = response.headers["access-control-allow-headers"].lower()
        assert "x-api-key" in allowed and "content-type" in allowed
        assert "access-control-allow-credentials" not in response.headers

        # A simple request carries the header too (and still needs its key).
        response = await client.get("/workflows", headers={"Origin": FRONTEND})
        assert response.status_code == 401
        assert response.headers["access-control-allow-origin"] == FRONTEND


@pytest.mark.asyncio
async def test_cors_refuses_other_origins(monkeypatch) -> None:
    monkeypatch.setattr(settings, "cors_allow_origins", [FRONTEND])
    async with asgi_client(create_app()) as client:
        response = await client.options("/workflows", headers=preflight("https://evil.example"))
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers


@pytest.mark.asyncio
async def test_no_cors_headers_by_default() -> None:
    assert Settings(_env_file=None).cors_allow_origins == []
    async with asgi_client(create_app()) as client:
        response = await client.get("/workflows", headers={"Origin": FRONTEND})
        assert response.status_code == 401
        assert "access-control-allow-origin" not in response.headers


def test_cors_origins_are_read_as_a_comma_separated_list(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", f" {FRONTEND} , http://localhost:5173,")
    assert Settings(_env_file=None).cors_allow_origins == [FRONTEND, "http://localhost:5173"]


# --------------------------------------------------------------------------- #
# Interactive docs
# --------------------------------------------------------------------------- #
DOC_PATHS = ["/docs", "/redoc", "/openapi.json"]


@pytest.mark.asyncio
async def test_docs_are_hidden_by_default() -> None:
    assert Settings(_env_file=None).api_docs_enabled is False
    async with asgi_client(create_app()) as client:
        for path in DOC_PATHS:
            assert (await client.get(path)).status_code == 404, path


@pytest.mark.asyncio
async def test_docs_are_served_when_enabled(monkeypatch) -> None:
    monkeypatch.setattr(settings, "api_docs_enabled", True)
    async with asgi_client(create_app()) as client:
        for path in DOC_PATHS:
            assert (await client.get(path)).status_code == 200, path
        paths = (await client.get("/openapi.json")).json()["paths"]
        assert "/workflows" in paths and "/health" in paths


# --------------------------------------------------------------------------- #
# Search API connection
# --------------------------------------------------------------------------- #
class Recorder:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json={"results": [], "total_count": 0})


def recording_client(**kwargs) -> tuple[SearchAPIClient, Recorder]:
    recorder = Recorder()
    client = SearchAPIClient(
        base_url="https://team-1a.trycloudflare.com/",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(recorder.handle)),
        **kwargs,
    )
    return client, recorder


@pytest.mark.asyncio
async def test_search_defaults_are_unchanged() -> None:
    client, api = recording_client(api_key="k" * 20)
    await client.search("q")
    assert str(api.requests[0].url) == "https://team-1a.trycloudflare.com/search"
    assert api.requests[0].headers["authorization"] == "Bearer " + "k" * 20


@pytest.mark.parametrize("path", ["/api/v1/search", "api/v1/search", "/api/v1/search/"])
@pytest.mark.asyncio
async def test_search_path_is_configurable(path: str) -> None:
    client, api = recording_client(path=path)
    await client.search("q")
    assert api.requests[0].url.path == "/api/v1/search"


@pytest.mark.asyncio
async def test_search_path_comes_from_the_configuration(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_api_path", "/v2/query")
    client, api = recording_client()
    await client.search("q")
    assert api.requests[0].url.path == "/v2/query"


@pytest.mark.asyncio
async def test_a_custom_header_carries_the_raw_key(monkeypatch) -> None:
    client, api = recording_client(api_key="team-1a-key", auth_header="X-API-Key")
    await client.search("q")
    assert api.requests[0].headers["x-api-key"] == "team-1a-key"
    assert "authorization" not in api.requests[0].headers

    monkeypatch.setattr(settings, "search_api_auth_header", "X-Search-Key")
    client, api = recording_client(api_key="team-1a-key")
    await client.search("q")
    assert api.requests[0].headers["x-search-key"] == "team-1a-key"

    client, api = recording_client(api_key="", auth_header="X-API-Key")
    await client.search("q")
    assert "x-api-key" not in api.requests[0].headers


@pytest.mark.asyncio
async def test_the_mock_follows_the_configured_path(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_api_mock", True)
    monkeypatch.setattr(settings, "search_api_path", "/api/search")
    client = build_search_client()
    try:
        result = await client.search("vendor pricing")
        assert result["total_count"] == 2
    finally:
        await client.aclose()

    async with httpx.AsyncClient(transport=mock_search_transport("/api/search")) as raw:
        assert (await raw.post("http://m/search", json={"query": "q"})).status_code == 404
        assert (await raw.post("http://m/api/search", json={"query": "q"})).status_code == 200


@pytest.mark.asyncio
async def test_the_mock_answers_under_a_url_prefix(monkeypatch) -> None:
    """SEARCH_API_URL may carry a prefix (Team 1a's is .../api/v1); the mock follows it."""
    monkeypatch.setattr(settings, "search_api_url", "https://team-1a.trycloudflare.com/api/v1/")
    client = build_search_client()
    try:
        assert (await client.search("vendor pricing"))["total_count"] == 2
    finally:
        await client.aclose()


def test_search_retries_fit_inside_the_agent_time_limit() -> None:
    """Four attempts at the timeout, plus the 1 + 2 + 4 s backoff, finish within 120 s."""
    defaults = Settings(_env_file=None)
    backoff = sum(min(2 ** n, 10) for n in range(defaults.search_max_retries))
    worst_case = (1 + defaults.search_max_retries) * defaults.search_timeout_seconds + backoff
    assert backoff == 7
    assert worst_case < defaults.agent_task_timeout_seconds
    assert SearchAPIClient(base_url="http://x").client.timeout.read == defaults.search_timeout_seconds


# --------------------------------------------------------------------------- #
# Unsafe credentials
# --------------------------------------------------------------------------- #
STRONG_KEY = "Zq7v1X0bUe9mPpWc3sRk2LhN"
STRONG_SECRET = "s" * 40


def configured(**values) -> Settings:
    return Settings(_env_file=None, **{"api_keys": [STRONG_KEY], "jwt_secret": STRONG_SECRET, **values})


def test_strong_credentials_raise_no_warning() -> None:
    assert secret_warnings(configured()) == []


@pytest.mark.parametrize("values, expected", [
    ({"api_keys": ["dev-key-1"]}, "API key #1 is a published example value"),
    ({"api_keys": [STRONG_KEY, "dev-key-2"]}, "API key #2 is a published example value"),
    ({"api_keys": ["short-key"]}, "API key #1 is shorter than 16 characters"),
    ({"jwt_secret": "change-me-in-production"}, "JWT_SECRET is the published example value"),
    ({"jwt_secret": "x" * 31}, "JWT_SECRET is shorter than 32 characters"),
])
def test_unsafe_credentials_are_named(values: dict, expected: str) -> None:
    assert secret_warnings(configured(**values)) == [expected]


@given(key=st.text(min_size=16, max_size=40).filter(lambda k: k not in {"dev-key-1", "dev-key-2"}),
       secret=st.text(min_size=32, max_size=80).filter(lambda s: s != "change-me-in-production"))
@hyp_settings(max_examples=50)
def test_long_enough_non_example_credentials_are_accepted(key: str, secret: str) -> None:
    assert secret_warnings(configured(api_keys=[key], jwt_secret=secret)) == []


def test_the_defaults_are_reported_as_unsafe() -> None:
    assert len(secret_warnings(Settings(_env_file=None))) == 2


@pytest.mark.asyncio
async def test_start_up_warns_about_unsafe_credentials(monkeypatch, caplog) -> None:
    """Logged before anything else starts, and start-up is not blocked by it."""
    monkeypatch.setattr(settings, "api_keys", ["dev-key-1"])
    monkeypatch.setattr(settings, "jwt_secret", STRONG_SECRET)
    monkeypatch.setattr(settings, "database_url", "postgresql+asyncpg://u:p@127.0.0.1:1/none")
    app = create_app()
    with caplog.at_level(logging.WARNING, logger="orchestrator"):
        with pytest.raises(OSError):  # the (unreachable) datastore, not the warning
            async with app.router.lifespan_context(app):
                pass
    warnings = [r.getMessage() for r in caplog.records if r.name == "orchestrator"]
    assert warnings == [
        "Unsafe credentials: API key #1 is a published example value"
        " - do not expose this service publicly"
    ]


# --------------------------------------------------------------------------- #
# scripts/tunnel_check.py against the real service
# --------------------------------------------------------------------------- #
def test_ws_url_follows_the_scheme() -> None:
    check = load_tunnel_check()
    assert check.ws_url("https://a.trycloudflare.com") == "wss://a.trycloudflare.com"
    assert check.ws_url("http://127.0.0.1:8000") == "ws://127.0.0.1:8000"


@pytest.mark.asyncio
async def test_tunnel_check_passes_against_the_running_service(serve, capsys) -> None:
    server = await serve()
    check = load_tunnel_check()
    report = check.Report()
    await check.check_service(server.http, API_KEY, report)
    await check.check_workflow(server.http, API_KEY, report)
    output = capsys.readouterr().out
    assert report.failures == 0, output
    assert output.count("[PASS]") == 9


@pytest.mark.asyncio
async def test_tunnel_check_fails_with_a_wrong_key(serve, capsys) -> None:
    server = await serve()
    check = load_tunnel_check()
    report = check.Report()
    await check.check_service(server.http, "not-the-key", report)
    output = capsys.readouterr().out
    assert "[FAIL] Execution API accepts the key" in output
    assert "[FAIL] WebSocket upgrade through the tunnel" in output
    assert report.failures == 2


@pytest.mark.asyncio
async def test_tunnel_check_reports_the_search_response_shape(monkeypatch, capsys) -> None:
    check = load_tunnel_check()
    answers = iter([
        httpx.Response(200, json={"results": mock_results("q", 1), "total_count": 1}),
        httpx.Response(401, json={"error": "bad key"}),
        httpx.Response(200, json={"items": []}),
        httpx.Response(200, json={"results": [{"chunk_text": "t", "document_id": "d"}],
                                  "total_count": 1}),
    ])
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return next(answers)

    monkeypatch.setattr(settings, "search_api_url", "https://team-1a.trycloudflare.com")
    monkeypatch.setattr(settings, "search_api_key", "team-1a-key")
    monkeypatch.setattr(check, "SearchAPIClient", lambda: SearchAPIClient(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))

    report = check.Report()
    await check.check_search(report)
    assert report.failures == 0
    output = capsys.readouterr().out
    assert f"first result keys: {sorted(RESULT_FIELDS)}" in output
    assert "[PASS] Results carry the agreed fields" in output
    assert seen[0].headers["authorization"] == "Bearer team-1a-key"
    assert orjson.loads(seen[0].content)["query"] == "vendor pricing"

    report = check.Report()
    await check.check_search(report)
    assert report.failures == 1 and "[FAIL] Search API answers 200 - 401" in capsys.readouterr().out

    report = check.Report()
    await check.check_search(report)
    assert report.failures == 1 and "top-level keys: ['items']" in capsys.readouterr().out

    report = check.Report()
    await check.check_search(report)
    output = capsys.readouterr().out
    assert report.failures == 1
    assert "[FAIL] Results carry the agreed fields - missing: ['relevance_score'" in output


@pytest.mark.asyncio
async def test_the_mock_answers_in_team_1a_shape() -> None:
    """Team 1a's confirmed result fields, best result first, top_k honoured."""
    async with httpx.AsyncClient(transport=mock_search_transport()) as raw:
        body = (await raw.post("http://m/search", json={"query": "q", "context": ""})).json()
        assert body["total_count"] == len(body["results"]) == 2
        for result in body["results"]:
            assert tuple(result) == RESULT_FIELDS
            assert set(result["source_metadata"]) == {
                "source_type", "source_document_id", "author", "timestamp", "title", "extra"}
        assert body["results"][0]["relevance_score"] > body["results"][1]["relevance_score"]

        body = (await raw.post("http://m/search", json={"query": "q", "top_k": 1})).json()
        assert body["total_count"] == len(body["results"]) == 1


@pytest.mark.asyncio
async def test_top_k_is_sent_only_when_configured(monkeypatch) -> None:
    client, api = recording_client()
    await client.search("q")
    assert "top_k" not in orjson.loads(api.requests[0].content)

    monkeypatch.setattr(settings, "search_top_k", 3)
    client, api = recording_client()
    await client.search("q")
    assert orjson.loads(api.requests[0].content)["top_k"] == 3
