"""Agent Registry (Phase 6).

Holds the specialized agents available to the Orchestrator, keyed by role. Routing
matches a workflow node's role to the agent registered under that role (Requirement 1.1),
and instantiation is rejected when a workflow needs a role nobody has registered
(Requirement 2.3).
"""
from __future__ import annotations

from typing import Iterable

from orchestrator.models.agent import AgentRole


class AgentRegistry:
    """Registry of specialized agents, one per role."""

    def __init__(self) -> None:
        self._agents: dict[AgentRole, object] = {}

    def register(self, role: AgentRole, agent: object) -> None:
        """Register an agent under a role, replacing any previous holder."""
        self._agents[AgentRole(role)] = agent

    def get(self, role: AgentRole) -> object | None:
        """Return the agent registered for a role, or None."""
        return self._agents.get(AgentRole(role))

    def is_registered(self, role: AgentRole) -> bool:
        return AgentRole(role) in self._agents

    def validate_roles(self, roles: Iterable[AgentRole]) -> list[AgentRole]:
        """Return the roles that are not registered.

        An empty list means every required role is available, which is what
        instantiation checks before creating a workflow instance (Property 7).
        """
        return [AgentRole(r) for r in roles if not self.is_registered(r)]

    def registered_roles(self) -> list[AgentRole]:
        return list(self._agents)

    def __contains__(self, role: object) -> bool:
        try:
            return AgentRole(role) in self._agents
        except ValueError:
            return False

    def __len__(self) -> int:
        return len(self._agents)
