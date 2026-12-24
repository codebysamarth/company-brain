"""Workflow graph structure (Phase 6).

A declarative description of a workflow: which agent runs at each node, and which node
follows. The Orchestrator evaluates these edges itself to determine the next node
(Requirement 2.4), which a compiled graph object could not support, and the same
structure is what Phase 7 uses to build the LangGraph StateGraph for each workflow.

Because the description is plain data rather than live objects, it is also the form that
can be stored in the ``workflow_definitions.graph_definition`` column.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from orchestrator.models.agent import AgentRole

# Terminal sentinel, mirroring LangGraph's END.
END = "__end__"

# A router reads an agent's output and returns a branch name.
Router = Callable[[dict[str, Any]], str]


class WorkflowGraphError(ValueError):
    """Raised when a graph is malformed or routing cannot be resolved."""


@dataclass
class WorkflowGraph:
    """Nodes, edges and conditional branches for one workflow.

    ``error_node``, when set, is where the Orchestrator routes a task that fails - the
    error-handling path Requirement 1.5 refers to. A workflow that declares none ends in
    a failed state instead.
    """

    entry_point: str
    nodes: dict[str, AgentRole] = field(default_factory=dict)
    edges: dict[str, str] = field(default_factory=dict)
    conditional_edges: dict[str, tuple[Router, dict[str, str]]] = field(
        default_factory=dict
    )
    error_node: str | None = None

    # ------------------------------------------------------------------ #
    # Structure
    # ------------------------------------------------------------------ #
    def required_roles(self) -> list[AgentRole]:
        """Every agent role this workflow needs, in node order."""
        seen: list[AgentRole] = []
        for role in self.nodes.values():
            if role not in seen:
                seen.append(role)
        return seen

    def role_for(self, node_name: str) -> AgentRole:
        """The role that runs at a node."""
        if node_name not in self.nodes:
            raise WorkflowGraphError(f"Unknown node '{node_name}'")
        return self.nodes[node_name]

    def successors(self, node_name: str) -> list[str]:
        """Every node reachable in one step from this node."""
        if node_name in self.edges:
            return [self.edges[node_name]]
        if node_name in self.conditional_edges:
            return list(self.conditional_edges[node_name][1].values())
        return []

    def loop_back_edges(self) -> set[tuple[str, str]]:
        """Edges that return to a node earlier on the path from the entry point.

        A depth-first walk from the entry point marks an edge as a loop-back when its
        target is still on the current path - e.g. procurement's analysis -> research.
        Forward edges are never loop-backs, however many times they are taken.
        """
        loop_backs: set[tuple[str, str]] = set()
        visited: set[str] = set()
        path: list[str] = []

        def walk(node: str) -> None:
            visited.add(node)
            path.append(node)
            for target in self.successors(node):
                if target in path:
                    loop_backs.add((node, target))
                elif target != END and target not in visited:
                    walk(target)
            path.pop()

        if self.entry_point in self.nodes:
            walk(self.entry_point)
        return loop_backs

    def validate(self) -> None:
        """Check the graph is well formed, raising on the first problem found.

        Every node maps to an agent role and every edge points at another node or the
        terminal sentinel (Property 5).
        """
        if not self.nodes:
            raise WorkflowGraphError("A workflow graph needs at least one node")
        if self.entry_point not in self.nodes:
            raise WorkflowGraphError(
                f"Entry point '{self.entry_point}' is not a node in the graph"
            )
        if self.error_node is not None and self.error_node not in self.nodes:
            raise WorkflowGraphError(
                f"Error node '{self.error_node}' is not a node in the graph"
            )

        for node, role in self.nodes.items():
            if not isinstance(role, AgentRole):
                raise WorkflowGraphError(f"Node '{node}' does not map to an agent role")

        for source, target in self.edges.items():
            self._check_source(source)
            self._check_target(source, target)

        for source, (router, branches) in self.conditional_edges.items():
            self._check_source(source)
            if not callable(router):
                raise WorkflowGraphError(f"Router for '{source}' is not callable")
            if not branches:
                raise WorkflowGraphError(f"Node '{source}' has no branches")
            for target in branches.values():
                self._check_target(source, target)

        overlap = set(self.edges) & set(self.conditional_edges)
        if overlap:
            raise WorkflowGraphError(
                "Nodes have both a direct and a conditional edge, so the next node "
                f"would be ambiguous: {sorted(overlap)}"
            )

    def _check_source(self, source: str) -> None:
        if source not in self.nodes:
            raise WorkflowGraphError(f"Edge source '{source}' is not a node")

    def _check_target(self, source: str, target: str) -> None:
        if target != END and target not in self.nodes:
            raise WorkflowGraphError(
                f"Edge from '{source}' points at '{target}', which is not a node"
            )

    # ------------------------------------------------------------------ #
    # Routing
    # ------------------------------------------------------------------ #
    def next_node(self, current: str, agent_output: dict[str, Any]) -> str:
        """Resolve exactly one successor for a node, or the terminal sentinel.

        Deterministic by construction: a node has either a direct edge or a conditional
        one, never both, and a router's branch must appear in that node's branch map
        (Property 2).
        """
        if current not in self.nodes:
            raise WorkflowGraphError(f"Unknown node '{current}'")

        if current in self.edges:
            return self.edges[current]

        if current in self.conditional_edges:
            router, branches = self.conditional_edges[current]
            branch = router(agent_output)
            if branch not in branches:
                raise WorkflowGraphError(
                    f"Router for '{current}' returned branch '{branch}', which is not "
                    f"one of {sorted(branches)}"
                )
            return branches[branch]

        # No outgoing edge means this node terminates the workflow.
        return END

    def to_dict(self) -> dict[str, Any]:
        """Serialisable description, for storing alongside a workflow definition.

        Routers are behaviour rather than data, so only their branch maps are recorded.
        """
        return {
            "entry_point": self.entry_point,
            "nodes": {name: role.value for name, role in self.nodes.items()},
            "edges": dict(self.edges),
            "conditional_edges": {
                source: dict(branches)
                for source, (_router, branches) in self.conditional_edges.items()
            },
            "error_node": self.error_node,
        }
