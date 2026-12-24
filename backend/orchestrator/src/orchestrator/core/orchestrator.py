"""Orchestrator Core (Phase 6).

The central coordinator: it creates workflow instances, routes each task to the agent
whose role matches the node, passes the accumulated context along, enforces the
120-second task limit, evaluates conditional transitions, and persists state at every
step (Requirements 1 and 2).

Two points where the design document is silent, resolved here:

* Its constructor omits the agent loop engine, even though agents can only run through
  that loop. The engine is accepted as a dependency, defaulting to a fresh one.
* Requirement 1.5 refers to "the configured error-handling path" without defining it.
  A workflow may declare an error node and is routed there on failure; a workflow that
  declares none ends in a failed state. Either way the task is marked failed.

Conditional loop-backs are bounded: each may be taken at most twice (the limit agreed
with the company, as repeated research/analysis cycles are resource-intensive), after
which the workflow ends failed with its state intact, so it can be resumed or restarted.
A per-workflow step ceiling (the execution runbook's Phase 7 guard) remains as a backstop.

For the Execution API (Phase 9) the Orchestrator also drives a workflow to its end in the
background, cancels a running one, and - as agreed with the company, beyond Requirement 7 -
lets a failed workflow be resumed from where it stopped or restarted as a new instance.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from orchestrator.agents.loop_engine import AgentLoopEngine
from orchestrator.config import settings
from orchestrator.core.graph import END, WorkflowGraph, WorkflowGraphError
from orchestrator.models.agent import AgentExecutionStatus, TaskPayload
from orchestrator.models.events import MonitoringEvent, MonitoringEventType
from orchestrator.models.workflow import (
    WorkflowDefinition,
    WorkflowListFilter,
    WorkflowState,
    WorkflowStatus,
)

# Redis key for the transition lock, from the document's key schema.
LOCK_KEY = "lock:{workflow_id}"
LOCK_TIMEOUT_SECONDS = 30


TERMINAL_STATUSES = (
    WorkflowStatus.CANCELLED.value,
    WorkflowStatus.COMPLETED.value,
    WorkflowStatus.FAILED.value,
)


class WorkflowValidationError(ValueError):
    """Raised when a workflow cannot be instantiated, so no instance is created."""


class WorkflowNotFoundError(LookupError):
    """Raised when no workflow instance exists with the given id."""


class WorkflowStateError(ValueError):
    """Raised when a lifecycle action does not apply to the workflow's current status."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Orchestrator:
    """Coordinates workflow lifecycle, agent routing and state transitions."""

    def __init__(
        self,
        agent_registry,
        tool_registry=None,
        context_store=None,
        state_persister=None,
        event_emitter=None,
        bottleneck_detector=None,
        loop_engine: AgentLoopEngine | None = None,
        redis_client=None,
        task_timeout_seconds: float | None = None,
        document_builders=None,
        max_workflow_steps: int | None = None,
        max_workflow_loops: int | None = None,
    ) -> None:
        self.agent_registry = agent_registry
        self.tool_registry = tool_registry
        self.context_store = context_store
        self.state_persister = state_persister
        self.event_emitter = event_emitter
        self.bottleneck_detector = bottleneck_detector
        self.loop_engine = loop_engine or AgentLoopEngine(
            tool_registry=tool_registry, event_emitter=event_emitter
        )
        self.redis_client = redis_client
        # Injectable so the timeout path is exercisable without waiting two minutes.
        self.task_timeout_seconds = (
            task_timeout_seconds
            if task_timeout_seconds is not None
            else settings.agent_task_timeout_seconds
        )
        # Times each conditional loop-back (e.g. analysis -> research) may be taken
        # before the workflow stops; two, as agreed with the company.
        self.max_workflow_loops = (
            max_workflow_loops
            if max_workflow_loops is not None
            else settings.workflow_max_loops
        )
        # Total node executions a workflow may make - a backstop behind the loop limit.
        self.max_workflow_steps = (
            max_workflow_steps
            if max_workflow_steps is not None
            else settings.workflow_max_steps
        )
        # Maps a workflow type to the callable that assembles its output document.
        self.document_builders = document_builders or {}
        self.workflow_definitions: dict[tuple[str, str], WorkflowDefinition] = {}
        # Workflows currently being driven in the background, by id.
        self.active_runs: dict[str, asyncio.Task] = {}

    # ------------------------------------------------------------------ #
    # Definitions
    # ------------------------------------------------------------------ #
    def register_workflow_definition(self, definition: WorkflowDefinition) -> None:
        """Register a workflow definition under its type and version.

        Earlier versions are kept, so an in-progress instance continues on the version
        it started with (Requirement 2.5).
        """
        self.workflow_definitions[(definition.workflow_type, definition.version)] = (
            definition
        )

    def get_definition(
        self, workflow_type: str, version: str | None = None
    ) -> WorkflowDefinition:
        """Return a specific version, or the most recently registered one."""
        if version is not None:
            key = (workflow_type, version)
            if key not in self.workflow_definitions:
                raise WorkflowValidationError(
                    f"No definition for workflow '{workflow_type}' version '{version}'"
                )
            return self.workflow_definitions[key]

        matches = [
            d for (wtype, _v), d in self.workflow_definitions.items()
            if wtype == workflow_type
        ]
        if not matches:
            raise WorkflowValidationError(
                f"No definition registered for workflow '{workflow_type}'"
            )
        return matches[-1]

    @staticmethod
    def _graph_of(definition: WorkflowDefinition) -> WorkflowGraph:
        graph = definition.graph
        if not isinstance(graph, WorkflowGraph):
            raise WorkflowValidationError(
                f"Workflow '{definition.workflow_type}' does not carry a workflow graph"
            )
        return graph

    # ------------------------------------------------------------------ #
    # Instantiation
    # ------------------------------------------------------------------ #
    async def instantiate_workflow(
        self,
        workflow_type: str,
        input_params: dict,
        workflow_id: str | None = None,
    ) -> str:
        """Validate the workflow, create the instance and persist its initial state.

        Every required agent role is checked **before** anything is written, so a
        failed validation leaves no workflow instance behind (Property 7).
        """
        definition = self.get_definition(workflow_type)
        graph = self._graph_of(definition)
        graph.validate()

        required = definition.required_agent_roles or [
            r.value for r in graph.required_roles()
        ]
        missing = self.agent_registry.validate_roles(required)
        if missing:
            raise WorkflowValidationError(
                f"Workflow '{workflow_type}' requires agent roles that are not "
                f"registered: {sorted(r.value for r in missing)}"
            )

        workflow_id = workflow_id or str(uuid4())
        timestamp = _now()
        state: WorkflowState = {
            "workflow_id": workflow_id,
            "workflow_type": workflow_type,
            # Recorded on the instance so it stays on this version for its lifetime.
            "workflow_version": definition.version,
            "current_node": graph.entry_point,
            "status": WorkflowStatus.RUNNING.value,
            "context": {},
            "agent_outputs": {},
            "step_count": 0,
            "created_at": timestamp,
            "updated_at": timestamp,
        }

        if self.state_persister is not None:
            await self.state_persister.create(state, input_params)

        return workflow_id

    # ------------------------------------------------------------------ #
    # Node execution
    # ------------------------------------------------------------------ #
    async def execute_node(
        self, workflow_id: str, node_name: str, state: WorkflowState
    ) -> WorkflowState:
        """Run one node: route to its agent with context, under the task time limit.

        On overrun the task is marked failed and the workflow follows its error path
        (Requirement 1.5 / Property 4).
        """
        definition = self.get_definition(state["workflow_type"], state["workflow_version"])
        graph = self._graph_of(definition)
        role = graph.role_for(node_name)

        agent = self.agent_registry.get(role)
        if agent is None:
            raise WorkflowValidationError(
                f"No agent registered for role '{role.value}' at node '{node_name}'"
            )

        context = await self._load_context(workflow_id)
        payload = TaskPayload(
            workflow_id=workflow_id,
            step_id=node_name,
            task_type=state["workflow_type"],
            agent_role=role,
            input_data=state.get("agent_outputs", {}),
            # Every context entry present at routing time (Property 3).
            context=context,
            input_parameters=await self._load_input_parameters(workflow_id),
        )

        await self._emit(
            MonitoringEventType.AGENT_STARTED,
            workflow_id,
            {"agent_role": role.value, "node": node_name},
        )

        # The role's limit, raised by bottleneck detection if it has been persistently slow.
        timeout = self._timeout_for(role)
        started = time.perf_counter()
        task = asyncio.ensure_future(self.loop_engine.run(agent, payload))
        try:
            output = await asyncio.wait_for(task, timeout=timeout)
        except (asyncio.TimeoutError, TimeoutError):
            # Cancel cleanly so the agent coroutine cannot outlive the task.
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            await self._record_execution(workflow_id, role, payload.task_type, started)
            return await self._handle_task_failure(
                workflow_id, node_name, state, graph, role,
                reason=f"Agent exceeded the {timeout} second limit",
            )
        finished = time.perf_counter()

        new_state = dict(state)
        new_state["current_node"] = node_name
        new_state["agent_outputs"] = {
            **state.get("agent_outputs", {}),
            node_name: output.result,
        }
        new_state["step_count"] = state.get("step_count", 0) + 1
        new_state["updated_at"] = _now()

        if self.context_store is not None:
            await self.context_store.store_agent_output(
                workflow_id, node_name, output.result
            )

        await self._save(new_state)
        await self._emit(
            MonitoringEventType.AGENT_COMPLETED,
            workflow_id,
            {
                "agent_role": role.value,
                "node": node_name,
                "status": output.status.value,
                "iterations": output.iterations,
            },
        )
        await self._record_execution(
            workflow_id, role, payload.task_type, started, finished,
            output.token_usage, output.tool_call_count,
        )
        return new_state  # type: ignore[return-value]

    def _timeout_for(self, role) -> float:
        if self.bottleneck_detector is None:
            return self.task_timeout_seconds
        return self.bottleneck_detector.timeout_for(role.value, self.task_timeout_seconds)

    async def _record_execution(
        self,
        workflow_id: str,
        role,
        task_type: str,
        started: float,
        finished: float | None = None,
        token_usage: int = 0,
        tool_call_count: int = 0,
    ) -> None:
        """Hand an invocation's metrics to bottleneck detection (Requirements 10.1, 10.4)."""
        if self.bottleneck_detector is None:
            return
        await self.bottleneck_detector.record_execution(
            workflow_id=workflow_id,
            agent_role=role.value,
            task_type=task_type,
            duration_ms=((finished or time.perf_counter()) - started) * 1000,
            token_usage=token_usage,
            tool_call_count=tool_call_count,
        )

    async def _handle_task_failure(
        self,
        workflow_id: str,
        node_name: str,
        state: WorkflowState,
        graph: WorkflowGraph,
        role,
        reason: str,
    ) -> WorkflowState:
        """Mark the task failed and follow the workflow's error path."""
        new_state = dict(state)
        new_state["updated_at"] = _now()
        new_state["agent_outputs"] = {
            **state.get("agent_outputs", {}),
            node_name: {
                "status": AgentExecutionStatus.TIMEOUT.value,
                "error": reason,
            },
        }

        if graph.error_node is not None:
            # The configured error-handling path for this workflow.
            new_state["current_node"] = graph.error_node
            new_state["status"] = WorkflowStatus.RUNNING.value
        else:
            new_state["current_node"] = node_name
            new_state["status"] = WorkflowStatus.FAILED.value

        await self._save(new_state)
        await self._emit(
            MonitoringEventType.WORKFLOW_FAILED
            if graph.error_node is None
            else MonitoringEventType.STATE_TRANSITIONED,
            workflow_id,
            {
                "agent_role": getattr(role, "value", str(role)),
                "node": node_name,
                "reason": reason,
                "next_node": new_state["current_node"],
            },
        )
        return new_state  # type: ignore[return-value]

    # ------------------------------------------------------------------ #
    # Transitions
    # ------------------------------------------------------------------ #
    async def transition_state(
        self,
        workflow_id: str,
        current_state: WorkflowState,
        agent_output: dict,
    ) -> WorkflowState:
        """Evaluate the current node's edges, persist the result and emit the event.

        Exactly one successor is produced, or the workflow terminates (Property 2).
        State is persisted before the event is emitted, so a crash can never announce a
        transition that was not stored. The transition's own duration travels on its
        event, which is how each state transition's execution time is tracked (Req 10.1).
        """
        started = time.perf_counter()
        lock = await self._acquire_lock(workflow_id)
        try:
            definition = self.get_definition(
                current_state["workflow_type"], current_state["workflow_version"]
            )
            graph = self._graph_of(definition)
            current_node = current_state["current_node"]

            if current_state["status"] in TERMINAL_STATUSES:
                # A finished workflow makes no further transitions.
                return current_state

            # The stored state is authoritative: a workflow cancelled through the API
            # while this run held an older copy must not move again (Property 24).
            stored = await self._load(workflow_id)
            if stored is not None and stored["status"] in TERMINAL_STATUSES:
                return stored

            next_node = graph.next_node(current_node, agent_output)

            new_state = dict(current_state)
            new_state["updated_at"] = _now()

            step_count = current_state.get("step_count", 0)
            if next_node != END and step_count >= self.max_workflow_steps:
                # The step ceiling is reached before the workflow could finish.
                return await self._fail_transition(
                    workflow_id,
                    new_state,
                    {
                        "from_node": current_node,
                        "reason": (
                            f"Workflow exceeded the {self.max_workflow_steps} "
                            "step limit"
                        ),
                        "step_count": step_count,
                    },
                )

            # Count transitions along the graph's loop-back edges (e.g. analysis ->
            # research); forward edges never count, however often they are taken.
            if (current_node, next_node) in graph.loop_back_edges():
                edge = f"{current_node}->{next_node}"
                context = dict(current_state.get("context") or {})
                loop_counts = dict(context.get("loop_counts", {}))
                taken = loop_counts.get(edge, 0)
                if taken >= self.max_workflow_loops:
                    # State is kept as it stands, so the run can later be resumed or
                    # restarted at the customer's choice.
                    return await self._fail_transition(
                        workflow_id,
                        new_state,
                        {
                            "from_node": current_node,
                            "to_node": next_node,
                            "loop_count": taken,
                            "reason": (
                                f"Loop limit reached: {edge} already taken "
                                f"{taken} times (limit {self.max_workflow_loops})"
                            ),
                        },
                    )
                loop_counts[edge] = taken + 1
                context["loop_counts"] = loop_counts
                new_state["context"] = context

            if next_node == END:
                new_state["current_node"] = current_node
                new_state["status"] = WorkflowStatus.COMPLETED.value
            else:
                new_state["current_node"] = next_node

            await self._save(new_state)

            if next_node == END:
                document = await self._produce_output_document(workflow_id, new_state)
                await self._emit(
                    MonitoringEventType.WORKFLOW_COMPLETED,
                    workflow_id,
                    {
                        "from_node": current_node,
                        "output_document": document,
                        "duration_ms": (time.perf_counter() - started) * 1000,
                    },
                )
                if self.context_store is not None:
                    await self.context_store.mark_workflow_complete(workflow_id)
            else:
                await self._emit(
                    MonitoringEventType.STATE_TRANSITIONED,
                    workflow_id,
                    {
                        "from_node": current_node,
                        "to_node": next_node,
                        "duration_ms": (time.perf_counter() - started) * 1000,
                    },
                )
            return new_state  # type: ignore[return-value]
        finally:
            await self._release_lock(lock)

    # ------------------------------------------------------------------ #
    # Lifecycle driven by the Execution API (Phase 9)
    # ------------------------------------------------------------------ #
    def start_workflow(self, workflow_id: str) -> asyncio.Task:
        """Drive a persisted workflow in the background.

        The caller answers as soon as the initial state is stored, which is what keeps
        workflow creation inside its 2-second budget (Requirement 7.3).
        """
        task = asyncio.create_task(self.run_workflow(workflow_id))
        self.active_runs[workflow_id] = task
        task.add_done_callback(lambda done: self._forget_run(workflow_id, done))
        return task

    def _forget_run(self, workflow_id: str, task: asyncio.Task) -> None:
        if self.active_runs.get(workflow_id) is task:
            del self.active_runs[workflow_id]

    async def run_workflow(self, workflow_id: str) -> WorkflowState | None:
        """Execute nodes and transitions until the workflow stops running."""
        state = await self._load(workflow_id)
        try:
            while state is not None and state["status"] == WorkflowStatus.RUNNING.value:
                node = state["current_node"]
                state = await self.execute_node(workflow_id, node, state)
                if (
                    state["status"] != WorkflowStatus.RUNNING.value
                    or state["current_node"] != node
                ):
                    # Failed, or routed to the workflow's error node: run that next.
                    continue
                state = await self.transition_state(
                    workflow_id, state, state["agent_outputs"].get(node, {})
                )
        except Exception as exc:  # noqa: BLE001 - a run must never be left "running"
            return await self._fail_run(workflow_id, exc)
        return state

    async def _fail_run(self, workflow_id: str, exc: Exception) -> WorkflowState | None:
        state = await self._load(workflow_id)
        if state is None or state["status"] != WorkflowStatus.RUNNING.value:
            return state
        new_state = dict(state)
        new_state["updated_at"] = _now()
        return await self._fail_transition(
            workflow_id,
            new_state,
            {
                "from_node": state["current_node"],
                "reason": f"Unexpected error: {type(exc).__name__}: {exc}",
            },
        )

    async def cancel_workflow(self, workflow_id: str) -> WorkflowState:
        """Stop a running workflow and mark it cancelled (Requirement 7.4).

        The background run is stopped first, so nothing it does afterwards can be
        persisted; the cancelled state is then written under the transition lock.
        """
        self._require_status(await self._require(workflow_id), WorkflowStatus.RUNNING)

        task = self.active_runs.get(workflow_id)
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

        lock = await self._acquire_lock(workflow_id)
        try:
            state = await self._require(workflow_id)
            self._require_status(state, WorkflowStatus.RUNNING)
            new_state = dict(state)
            new_state["status"] = WorkflowStatus.CANCELLED.value
            new_state["updated_at"] = _now()
            await self._save(new_state)
            await self._emit(
                MonitoringEventType.STATE_TRANSITIONED,
                workflow_id,
                {"from_node": state["current_node"], "status": new_state["status"]},
            )
        finally:
            await self._release_lock(lock)

        # Context is retained for 30 days once a workflow is cancelled (Req 4.4).
        if self.context_store is not None:
            await self.context_store.mark_workflow_complete(workflow_id)
        return new_state  # type: ignore[return-value]

    async def resume_workflow(self, workflow_id: str) -> WorkflowState:
        """Continue a failed workflow from the step where it stopped.

        The customer's choice agreed with the company for stalled workflows. Loop counts
        start afresh, so a run stopped at the loop limit gets its two loop-backs again;
        the step ceiling still applies to the run as a whole.
        """
        lock = await self._acquire_lock(workflow_id)
        try:
            state = await self._require(workflow_id)
            self._require_status(state, WorkflowStatus.FAILED)
            context = dict(state.get("context") or {})
            context.pop("loop_counts", None)
            new_state = dict(state)
            new_state["context"] = context
            new_state["status"] = WorkflowStatus.RUNNING.value
            new_state["updated_at"] = _now()
            await self._save(new_state)
            await self._emit(
                MonitoringEventType.STATE_TRANSITIONED,
                workflow_id,
                {
                    "from_node": state["current_node"],
                    "status": new_state["status"],
                    "resumed": True,
                },
            )
        finally:
            await self._release_lock(lock)

        self.start_workflow(workflow_id)
        return new_state  # type: ignore[return-value]

    async def restart_workflow(self, workflow_id: str) -> str:
        """Start a failed workflow over as a new instance with the same inputs.

        The other half of the agreed resume-or-restart choice. The failed instance is
        left as it is; the new one runs the current definition from its entry point.
        """
        state = await self._require(workflow_id)
        self._require_status(state, WorkflowStatus.FAILED)
        input_params = await self.state_persister.load_input_parameters(workflow_id)
        new_id = await self.instantiate_workflow(state["workflow_type"], input_params or {})
        self.start_workflow(new_id)
        return new_id

    async def fail_interrupted_workflows(self) -> list[str]:
        """At start-up, mark workflows left running by a previous process as failed.

        Nothing drives them any more, so they would otherwise show as running forever.
        Marked failed with their state intact, they can be resumed from the step where
        they stopped, or restarted, at the customer's choice (Requirement 2.2, agreed).
        """
        if self.state_persister is None:
            return []
        handled: list[str] = []
        while True:
            rows = await self.state_persister.list_workflows(
                WorkflowListFilter(status=WorkflowStatus.RUNNING), limit=100, offset=0
            )
            pending = [
                row["workflow_id"] for row in rows
                if row["workflow_id"] not in handled
                and row["workflow_id"] not in self.active_runs
            ]
            if not pending:
                return handled
            for workflow_id in pending:
                handled.append(workflow_id)
                lock = await self._acquire_lock(workflow_id)
                try:
                    state = await self._load(workflow_id)
                    if state is None or state["status"] != WorkflowStatus.RUNNING.value:
                        continue
                    new_state = dict(state)
                    new_state["updated_at"] = _now()
                    await self._fail_transition(
                        workflow_id,
                        new_state,
                        {
                            "from_node": state["current_node"],
                            "reason": "Interrupted by a service restart",
                        },
                    )
                finally:
                    await self._release_lock(lock)

    async def _require(self, workflow_id: str) -> WorkflowState:
        state = await self._load(workflow_id)
        if state is None:
            raise WorkflowNotFoundError(f"No workflow instance '{workflow_id}'")
        return state

    @staticmethod
    def _require_status(state: WorkflowState, expected: WorkflowStatus) -> None:
        if state["status"] != expected.value:
            raise WorkflowStateError(
                f"Workflow '{state['workflow_id']}' is {state['status']}; "
                f"this action needs it to be {expected.value}"
            )

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    async def _load(self, workflow_id: str) -> WorkflowState | None:
        if self.state_persister is None:
            return None
        return await self.state_persister.load(workflow_id)

    async def _fail_transition(
        self, workflow_id: str, new_state: dict, payload: dict
    ) -> WorkflowState:
        """End the workflow failed: persist first, then announce it."""
        new_state["status"] = WorkflowStatus.FAILED.value
        await self._save(new_state)
        await self._emit(MonitoringEventType.WORKFLOW_FAILED, workflow_id, payload)
        return new_state  # type: ignore[return-value]

    async def _produce_output_document(
        self, workflow_id: str, state: WorkflowState
    ) -> dict[str, Any] | None:
        """Assemble and store the document a completed workflow produces.

        Requirement 9.5: each workflow type yields a structured document appropriate to
        it. The builder for a type knows how to map that workflow's agent outputs onto
        its schema.
        """
        builder = self.document_builders.get(state["workflow_type"])
        if builder is None:
            return None

        document = builder(state.get("agent_outputs", {}))
        if self.state_persister is not None:
            await self.state_persister.save_output_document(workflow_id, document)
        return document

    async def _load_input_parameters(self, workflow_id: str) -> dict[str, Any]:
        if self.state_persister is None:
            return {}
        params = await self.state_persister.load_input_parameters(workflow_id)
        return params if isinstance(params, dict) else {}

    async def _load_context(self, workflow_id: str) -> dict[str, Any]:
        if self.context_store is None:
            return {}
        return await self.context_store.get_context(workflow_id)

    async def _save(self, state: WorkflowState) -> None:
        if self.state_persister is not None:
            await self.state_persister.save(state)

    async def _emit(
        self, event_type: MonitoringEventType, workflow_id: str, payload: dict
    ) -> None:
        if self.event_emitter is None:
            return
        await self.event_emitter.emit(
            MonitoringEvent(
                event_type=event_type, workflow_id=workflow_id, payload=payload
            )
        )

    async def _acquire_lock(self, workflow_id: str):
        """Take the transition lock when Redis is available.

        Guards against two transitions racing on the same workflow, the strategy the
        document names for a workflow state conflict.
        """
        if self.redis_client is None:
            return None
        lock = self.redis_client.lock(
            LOCK_KEY.format(workflow_id=workflow_id),
            timeout=LOCK_TIMEOUT_SECONDS,
        )
        await lock.acquire()
        return lock

    @staticmethod
    async def _release_lock(lock) -> None:
        if lock is None:
            return
        try:
            await lock.release()
        except Exception:  # noqa: BLE001 - a lapsed lock is not an error here
            pass
