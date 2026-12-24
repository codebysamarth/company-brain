"""Search API client (Phase 8).

Wraps Team 1a's unified Search API as a tool every specialized agent can call
(Requirement 6): queries are forwarded with the workflow's context summary, failures are
retried with exponential backoff, and results are cached in the Context Store so the
same query is not sent twice within a workflow.

Three points where the design document's sample differs from its own requirements,
resolved here in favour of the requirements:

* Requirement 6.3 and Property 19 call for retrying "up to 3 times", and the timeout
  table lists backoff waits of 1 s, 2 s and 4 s - one call plus three retries. The
  sample's ``stop_after_attempt(3)`` would allow only two retries.
* The sample keys the cache with Python's ``hash()``, which is salted per process, so a
  cached result could never be found again after a restart. A SHA-256 of the query (and
  its filters, which change the results) is used instead.
* When every attempt fails, the agent receives a structured, non-retryable error
  (Requirement 3.3) rather than an exception: the retries have already been spent.
"""
from __future__ import annotations

import asyncio
import hashlib
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

import httpx
import orjson
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from orchestrator.config import settings
from orchestrator.context.store import summarize_context
from orchestrator.models.tool import ToolCategory, ToolDefinition, ToolError
from orchestrator.tools.registry import ERROR_UNAVAILABLE, ToolRegistry

# The tool definition given in the design document's interface section, verbatim.
SEARCH_TOOL = ToolDefinition(
    name="search_api",
    description="Query Team 1a's unified search API",
    category=ToolCategory.SEARCH,
    input_schema={
        "type": "object",
        "properties": {"query": {"type": "string"}, "filters": {"type": "object"}},
        "required": ["query"],
    },
    output_schema={
        "type": "object",
        "properties": {
            "results": {"type": "array"},
            "total_count": {"type": "integer"},
        },
    },
    retryable=True,
)

# A failed call is retried for transport errors, error status codes and malformed bodies.
RETRY_ON = (httpx.HTTPError, ValueError)

Sleep = Callable[[float], Awaitable[None]]


def query_hash(query: str, filters: dict | None = None) -> str:
    """Stable cache key for a query: identical across processes and restarts."""
    canonical = orjson.dumps(
        {"query": query, "filters": filters or {}}, option=orjson.OPT_SORT_KEYS
    )
    return hashlib.sha256(canonical).hexdigest()


def _describe(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


class SearchAPIClient:
    """Retrying, caching client for Team 1a's Search API."""

    def __init__(
        self,
        base_url: str | None = None,
        context_store=None,
        http_client: httpx.AsyncClient | None = None,
        api_key: str | None = None,
        sleep: Sleep | None = None,
        max_retries: int | None = None,
        path: str | None = None,
        auth_header: str | None = None,
    ) -> None:
        self.base_url = (base_url or settings.search_api_url).rstrip("/")
        self.path = "/" + (path if path is not None else settings.search_api_path).strip("/")
        self.context_store = context_store
        self.max_retries = (
            max_retries if max_retries is not None else settings.search_max_retries
        )
        self.client = http_client or httpx.AsyncClient(
            timeout=settings.search_timeout_seconds
        )
        key = api_key if api_key is not None else settings.search_api_key
        header = (auth_header or settings.search_api_auth_header).strip()
        if not key:
            self._headers = {}
        elif header.lower() == "authorization":
            self._headers = {header: f"Bearer {key}"}
        else:
            self._headers = {header: key}
        # Injectable so the backoff schedule is observable without real waiting.
        self._sleep = sleep or asyncio.sleep

    @property
    def max_attempts(self) -> int:
        return 1 + self.max_retries

    async def search(
        self,
        query: str,
        workflow_id: str | None = None,
        context_summary: str = "",
        filters: dict | None = None,
    ) -> Any | ToolError:
        """Return results for a query, from the workflow's cache when available.

        Forwards the query with the workflow's context summary (Requirement 6.4), retries
        a failure with exponential backoff (6.3), and caches what comes back (6.5).
        A failure is never cached, so a later call tries the API again.
        """
        key = query_hash(query, filters)
        cache = self.context_store if workflow_id and self.context_store else None
        if cache is not None:
            cached = await cache.get_cached_search(workflow_id, key)
            if cached is not None:
                return cached

        body: dict[str, Any] = {"query": query, "context": context_summary}
        if settings.search_top_k:
            body["top_k"] = settings.search_top_k
        if filters:
            body["filters"] = filters

        try:
            result = await self._post_with_retry(body)
        except RETRY_ON as exc:
            return ToolError(
                error_type=ERROR_UNAVAILABLE,
                message=(
                    f"Search API failed after {self.max_attempts} attempts: "
                    f"{_describe(exc)}"
                ),
                retryable=False,
            )

        if cache is not None:
            await cache.cache_search_result(workflow_id, key, result)
        return result

    async def _post_with_retry(self, body: dict) -> Any:
        """POST to the search path; waits of 1 s, 2 s, 4 s between the four attempts."""
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self.max_attempts),
            wait=wait_exponential(multiplier=1, min=1, max=10),
            retry=retry_if_exception_type(RETRY_ON),
            sleep=self._sleep,
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                response = await self.client.post(
                    f"{self.base_url}{self.path}", json=body, headers=self._headers
                )
                response.raise_for_status()
                return response.json()
        raise AssertionError("unreachable: tenacity either returns or re-raises")

    async def handle(
        self,
        query: str,
        filters: dict | None = None,
        tool_context: dict | None = None,
    ) -> Any | ToolError:
        """Tool Registry handler: the agent supplies the query, the loop the context."""
        invocation = tool_context or {}
        return await self.search(
            query,
            workflow_id=invocation.get("workflow_id"),
            context_summary=summarize_context(invocation.get("context") or {}),
            filters=filters,
        )

    async def aclose(self) -> None:
        await self.client.aclose()


def register_search_tool(registry: ToolRegistry, client: SearchAPIClient) -> None:
    """Register the Search API with no role scope: every agent may use it (6.1)."""
    registry.register(SEARCH_TOOL, handler=client.handle)


def build_search_client(context_store=None, **overrides) -> SearchAPIClient:
    """The client the configuration asks for: Team 1a's service, or the local stand-in."""
    if settings.search_api_mock and "http_client" not in overrides:
        from orchestrator.tools.search_mock import mock_search_transport

        # The full request path: SEARCH_API_URL may carry a prefix such as /api/v1.
        base_path = urlsplit(overrides.get("base_url") or settings.search_api_url).path
        path = base_path.rstrip("/") + "/" + overrides.get("path", settings.search_api_path).strip("/")
        overrides["http_client"] = httpx.AsyncClient(transport=mock_search_transport(path))
    return SearchAPIClient(context_store=context_store, **overrides)
