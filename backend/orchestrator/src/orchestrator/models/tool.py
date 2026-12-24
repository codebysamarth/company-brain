"""Tool domain models (Phase 2).

Defines what the Tool Registry (Phase 3) stores and what it returns when an
invocation fails (Requirement 3).
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ToolCategory(str, Enum):
    """Tool categories the Orchestrator supports (Requirement 3.4)."""

    SEARCH = "search"
    DATABASE = "database"
    DOCUMENT_GENERATION = "document_generation"
    EXTERNAL_API = "external_api"


class ToolDefinition(BaseModel):
    """A function-calling specification available to specialized agents.

    Property 9 requires name, description, input_schema and output_schema to be
    present on every registered tool. The schemas are JSON Schema documents; inputs
    are validated against ``input_schema`` before a tool is executed (Requirement 3.2).
    """

    name: str
    description: str
    category: ToolCategory
    input_schema: dict = Field(default_factory=dict)
    output_schema: dict = Field(default_factory=dict)
    retryable: bool = True


class ToolError(BaseModel):
    """Structured error returned to an agent when an invocation fails.

    Property 11 requires exactly these three fields, all non-empty. Validation
    failures are never retryable; execution failures follow the tool's own
    ``retryable`` flag (Requirement 3.3).
    """

    error_type: str
    message: str
    retryable: bool
