"""Tool registry and Search API client (Phases 3, 8)."""

from orchestrator.tools.registry import (
    ERROR_EXECUTION,
    ERROR_TIMEOUT,
    ERROR_UNAVAILABLE,
    ERROR_VALIDATION,
    ToolHandler,
    ToolRegistry,
)
from orchestrator.tools.search_client import (
    SEARCH_TOOL,
    SearchAPIClient,
    build_search_client,
    query_hash,
    register_search_tool,
)
from orchestrator.tools.search_mock import mock_search_transport

__all__ = [
    "ERROR_EXECUTION",
    "ERROR_TIMEOUT",
    "ERROR_UNAVAILABLE",
    "ERROR_VALIDATION",
    "SEARCH_TOOL",
    "SearchAPIClient",
    "ToolHandler",
    "ToolRegistry",
    "build_search_client",
    "mock_search_transport",
    "query_hash",
    "register_search_tool",
]
