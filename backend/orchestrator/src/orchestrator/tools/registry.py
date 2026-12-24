"""Tool Registry (Phase 3).

The single gate through which specialized agents reach external capabilities
(Requirement 3). Every invocation is validated against the tool's JSON Schema before
the implementation is touched, and every failure comes back as a structured ToolError
rather than an exception.

Two details the design document leaves open are resolved here without changing the
documented ToolDefinition model:

* The document's ``invoke()`` body is elided, and ToolDefinition carries no field for
  an implementation. Implementations are therefore supplied as an optional handler at
  registration time and held in a map beside the definitions.
* The document's ``list_tools_for_agent()`` body is elided, and ToolDefinition carries
  no roles field. Availability is likewise an optional argument at registration; a tool
  registered without roles is available to every agent, which is what Requirement 6.1
  asks for the Search tool.
"""
from __future__ import annotations

import inspect
from typing import Any, Awaitable, Callable, Iterable

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from orchestrator.models.agent import AgentRole
from orchestrator.models.tool import ToolDefinition, ToolError

# The four error_type values named in the design document's ToolError definition.
ERROR_VALIDATION = "validation_error"
ERROR_TIMEOUT = "timeout"
ERROR_EXECUTION = "execution_error"
ERROR_UNAVAILABLE = "unavailable"

# A tool implementation. May be sync or async; invoke() awaits only when needed.
ToolHandler = Callable[..., Any | Awaitable[Any]]


def _accepts_tool_context(handler: ToolHandler) -> bool:
    """Whether a handler names a ``tool_context`` parameter (not just ``**kwargs``)."""
    try:
        return "tool_context" in inspect.signature(handler).parameters
    except (TypeError, ValueError):
        return False


class ToolRegistry:
    """Holds every tool available to agents, with schema validation on invocation."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self._handlers: dict[str, ToolHandler] = {}
        self._roles: dict[str, set[AgentRole]] = {}
        self._validators: dict[str, Draft202012Validator] = {}

    # ------------------------------------------------------------------ #
    # Registration
    # ------------------------------------------------------------------ #
    def register(
        self,
        tool: ToolDefinition,
        handler: ToolHandler | None = None,
        roles: Iterable[AgentRole] | None = None,
    ) -> None:
        """Register a tool, immediately available to agents (Requirement 3.5).

        ``roles`` restricts the tool to those agent roles; omitting it makes the tool
        available to every agent. Registering an existing name replaces the definition,
        handler, role scope and cached validator together.

        Raises ValueError if ``input_schema`` is not a legal JSON Schema, so a broken
        schema is caught at registration rather than on first invocation.
        """
        try:
            Draft202012Validator.check_schema(tool.input_schema)
        except SchemaError as exc:
            raise ValueError(
                f"Tool '{tool.name}' has an invalid input_schema: {exc.message}"
            ) from exc

        self._tools[tool.name] = tool
        self._validators[tool.name] = Draft202012Validator(tool.input_schema)

        # Replace rather than merge, so re-registration fully supersedes the old entry.
        self._handlers.pop(tool.name, None)
        if handler is not None:
            self._handlers[tool.name] = handler

        self._roles.pop(tool.name, None)
        if roles is not None:
            self._roles[tool.name] = set(roles)

    def unregister(self, tool_name: str) -> bool:
        """Remove a tool and everything registered alongside it."""
        if tool_name not in self._tools:
            return False
        for store in (self._tools, self._handlers, self._roles, self._validators):
            store.pop(tool_name, None)
        return True

    # ------------------------------------------------------------------ #
    # Lookup
    # ------------------------------------------------------------------ #
    def get(self, tool_name: str) -> ToolDefinition | None:
        """Return the tool definition, or None if it is not registered."""
        return self._tools.get(tool_name)

    def list_tools(self) -> list[ToolDefinition]:
        """Every registered tool definition."""
        return list(self._tools.values())

    def list_tools_for_agent(self, agent_role: AgentRole) -> list[ToolDefinition]:
        """Tools this agent may use: those scoped to its role, plus unscoped tools.

        Phase 5 builds each agent's system prompt from this, so a role must never see
        another agent's tools (Property 17).
        """
        return [
            tool
            for name, tool in self._tools.items()
            if name not in self._roles or agent_role in self._roles[name]
        ]

    def __contains__(self, tool_name: object) -> bool:
        return tool_name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    # ------------------------------------------------------------------ #
    # Validation and invocation
    # ------------------------------------------------------------------ #
    def validate_input(self, tool_name: str, input_params: dict) -> bool:
        """Validate input against the tool's registered JSON Schema.

        Returns False for an unknown tool instead of raising, so callers get a
        structured answer rather than a KeyError.
        """
        validator = self._validators.get(tool_name)
        if validator is None:
            return False
        return validator.is_valid(input_params)

    async def invoke(
        self,
        tool_name: str,
        input_params: dict,
        tool_context: dict | None = None,
    ) -> dict | ToolError:
        """Validate the input, execute the tool, and return its result or a ToolError.

        Validation happens before the handler is touched at all, so a malformed call
        can never produce a side effect (Requirement 3.2 / Property 10).

        ``tool_context`` describes the invocation (which workflow and step it serves).
        It is not part of the validated input, and reaches only handlers that declare
        a ``tool_context`` parameter - always the caller's value, never the agent's.
        """
        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolError(
                error_type=ERROR_UNAVAILABLE,
                message=f"Tool '{tool_name}' is not registered",
                retryable=False,
            )

        if not self.validate_input(tool_name, input_params):
            return ToolError(
                error_type=ERROR_VALIDATION,
                message="Input parameters do not match schema",
                retryable=False,
            )

        handler = self._handlers.get(tool_name)
        if handler is None:
            return ToolError(
                error_type=ERROR_UNAVAILABLE,
                message=f"Tool '{tool_name}' has no registered implementation",
                retryable=False,
            )

        kwargs = dict(input_params)
        if _accepts_tool_context(handler):
            kwargs["tool_context"] = tool_context
        try:
            result = handler(**kwargs)
            if inspect.isawaitable(result):
                result = await result
        except Exception as exc:  # noqa: BLE001 - surfaced as a structured error
            # Retryability follows the tool's own configuration, per the document's
            # error-handling table.
            return ToolError(
                error_type=ERROR_EXECUTION,
                message=f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__,
                retryable=tool.retryable,
            )

        return result
