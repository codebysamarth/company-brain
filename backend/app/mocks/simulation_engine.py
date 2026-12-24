import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Callable, Awaitable
from fastapi import WebSocket
from pydantic import BaseModel

class WorkflowInstance(BaseModel):
    id: str
    workflow_type: str
    status: str  # pending | running | completed | failed | cancelled
    created_at: str
    updated_at: str
    input_parameters: Dict[str, Any]
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

class AgentEvent(BaseModel):
    event_id: str
    event_type: str  # agent_started | agent_completed | tool_invoked | tool_result_received | state_transitioned | workflow_completed | workflow_failed
    workflow_id: str
    agent_role: str
    timestamp: str
    payload: Dict[str, Any]

class SimulationEngine:
    """
    In-memory simulation engine for Team 1b's Execution & Monitoring APIs.
    Simulates multi-agent reasoning loops, background state transitions,
    real-time WebSocket broadcasting, and event replay.
    """

    def __init__(self):
        self.workflows: Dict[str, WorkflowInstance] = {}
        self.events: Dict[str, List[AgentEvent]] = {}
        self.active_connections: Dict[str, Dict[WebSocket, Optional[Callable[[Dict[str, Any]], Awaitable[None]]]]] = {}
        self.running_tasks: Dict[str, asyncio.Task] = {}

    def get_or_create_workflow(self, workflow_type: str, input_params: Dict[str, Any]) -> WorkflowInstance:
        wf_id = f"wf-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc).isoformat()
        instance = WorkflowInstance(
            id=wf_id,
            workflow_type=workflow_type,
            status="running",
            created_at=now,
            updated_at=now,
            input_parameters=input_params,
            output=None,
            error=None
        )
        self.workflows[wf_id] = instance
        self.events[wf_id] = []
        return instance

    async def register_connection(
        self,
        workflow_id: str,
        websocket: WebSocket,
        sender: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
    ):
        if workflow_id not in self.active_connections:
            self.active_connections[workflow_id] = {}
        self.active_connections[workflow_id][websocket] = sender

    def remove_connection(self, workflow_id: str, websocket: WebSocket):
        if workflow_id in self.active_connections:
            self.active_connections[workflow_id].pop(websocket, None)
            if not self.active_connections[workflow_id]:
                del self.active_connections[workflow_id]

    def unregister_connection(self, workflow_id: str, websocket: WebSocket):
        self.remove_connection(workflow_id, websocket)

    async def broadcast_event(self, workflow_id: str, event: AgentEvent):
        # Store event in history
        if workflow_id not in self.events:
            self.events[workflow_id] = []
        self.events[workflow_id].append(event)

        # Broadcast to active WebSockets
        if workflow_id in self.active_connections:
            dead_connections = []
            payload = event.model_dump()
            message_text: Optional[str] = None
            for ws, sender in list(self.active_connections[workflow_id].items()):
                try:
                    if sender is not None:
                        await sender(payload)
                    else:
                        if message_text is None:
                            message_text = json.dumps(payload)
                        await ws.send_text(message_text)
                except Exception:
                    dead_connections.append(ws)

            for dead_ws in dead_connections:
                self.remove_connection(workflow_id, dead_ws)

    def get_events_since(self, workflow_id: str, last_event_id: Optional[str] = None) -> List[AgentEvent]:
        history = self.events.get(workflow_id, [])
        if not last_event_id or last_event_id.startswith("evt-snap-"):
            return list(history)

        for idx, ev in enumerate(history):
            if ev.event_id == last_event_id:
                return list(history[idx + 1 :])
        return list(history)

    async def cancel_workflow(self, workflow_id: str) -> Optional[WorkflowInstance]:
        instance = self.workflows.get(workflow_id)
        if not instance:
            return None

        # Cancel running background task if active
        if workflow_id in self.running_tasks:
            task = self.running_tasks[workflow_id]
            if not task.done():
                task.cancel()
            del self.running_tasks[workflow_id]

        now = datetime.now(timezone.utc).isoformat()
        instance.status = "cancelled"
        instance.updated_at = now

        # Emit cancellation event
        cancel_event = AgentEvent(
            event_id=f"evt-{uuid.uuid4().hex[:6]}",
            event_type="workflow_failed",
            workflow_id=workflow_id,
            agent_role="Orchestrator",
            timestamp=now,
            payload={
                "error": "Workflow cancelled by operator",
                "status": "CANCELLED"
            }
        )
        await self.broadcast_event(workflow_id, cancel_event)
        return instance

    async def fail_workflow(self, workflow_id: str, reason: str = "Simulated execution failure") -> Optional[WorkflowInstance]:
        instance = self.workflows.get(workflow_id)
        if not instance:
            return None

        if workflow_id in self.running_tasks:
            task = self.running_tasks[workflow_id]
            if not task.done():
                task.cancel()
            del self.running_tasks[workflow_id]

        now = datetime.now(timezone.utc).isoformat()
        instance.status = "failed"
        instance.error = reason
        instance.updated_at = now

        fail_event = AgentEvent(
            event_id=f"evt-{uuid.uuid4().hex[:6]}",
            event_type="workflow_failed",
            workflow_id=workflow_id,
            agent_role="Orchestrator",
            timestamp=now,
            payload={"error": reason, "status": "FAILED"}
        )
        await self.broadcast_event(workflow_id, fail_event)
        return instance

    async def resume_workflow(self, workflow_id: str) -> Optional[WorkflowInstance]:
        instance = self.workflows.get(workflow_id)
        if not instance:
            return None
        now = datetime.now(timezone.utc).isoformat()
        instance.status = "running"
        instance.error = None
        instance.updated_at = now
        self.start_background_simulation(workflow_id, delay_between_steps=0.1)
        return instance

    async def restart_workflow(self, workflow_id: str) -> Optional[WorkflowInstance]:
        existing = self.workflows.get(workflow_id)
        if not existing:
            return None
        new_instance = self.get_or_create_workflow(
            workflow_type=existing.workflow_type,
            input_params=dict(existing.input_parameters),
        )
        self.start_background_simulation(new_instance.id, delay_between_steps=0.1)
        return new_instance

    def start_background_simulation(self, workflow_id: str, delay_between_steps: float = 0.15):
        """Spawns an async task simulating realistic multi-agent workflow steps."""
        task = asyncio.create_task(self._run_simulation_steps(workflow_id, delay_between_steps))
        self.running_tasks[workflow_id] = task

    async def _run_simulation_steps(self, workflow_id: str, delay: float):
        try:
            now = lambda: datetime.now(timezone.utc).isoformat()

            # --- Agent 1: RiskAssessmentSpecialist ---
            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="agent_started",
                workflow_id=workflow_id,
                agent_role="RiskAssessmentSpecialist",
                timestamp=now(),
                payload={"agent_id": "agent-risk-01", "iteration": 1}
            ))

            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="tool_invoked",
                workflow_id=workflow_id,
                agent_role="RiskAssessmentSpecialist",
                timestamp=now(),
                payload={
                    "tool_name": "query_risk_matrix",
                    "input_parameters": {"scope": "governance_audit", "threshold": 12}
                }
            ))

            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="tool_result_received",
                workflow_id=workflow_id,
                agent_role="RiskAssessmentSpecialist",
                timestamp=now(),
                payload={
                    "tool_name": "query_risk_matrix",
                    "output": {"identified_risks": 3, "highest_severity": "high"},
                    "duration_ms": 185
                }
            ))

            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="agent_completed",
                workflow_id=workflow_id,
                agent_role="RiskAssessmentSpecialist",
                timestamp=now(),
                payload={
                    "agent_id": "agent-risk-01",
                    "output_summary": "Evaluated 3 risk items and calculated 5x5 matrix placements.",
                    "iterations_total": 1
                }
            ))

            # --- State Transition ---
            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="state_transitioned",
                workflow_id=workflow_id,
                agent_role="Orchestrator",
                timestamp=now(),
                payload={"from_state": "risk_assessment", "to_state": "vendor_evaluation"}
            ))

            # --- Agent 2: VendorEvaluationSpecialist ---
            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="agent_started",
                workflow_id=workflow_id,
                agent_role="VendorEvaluationSpecialist",
                timestamp=now(),
                payload={"agent_id": "agent-vendor-02", "iteration": 1}
            ))

            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="tool_invoked",
                workflow_id=workflow_id,
                agent_role="VendorEvaluationSpecialist",
                timestamp=now(),
                payload={
                    "tool_name": "calculate_weighted_vendor_score",
                    "input_parameters": {"compliance": 90, "cost": 85, "technical": 95, "reliability": 80}
                }
            ))

            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="tool_result_received",
                workflow_id=workflow_id,
                agent_role="VendorEvaluationSpecialist",
                timestamp=now(),
                payload={
                    "tool_name": "calculate_weighted_vendor_score",
                    "output": {"weighted_total": 87.5, "passed": True},
                    "duration_ms": 140
                }
            ))

            await asyncio.sleep(delay)
            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="agent_completed",
                workflow_id=workflow_id,
                agent_role="VendorEvaluationSpecialist",
                timestamp=now(),
                payload={
                    "agent_id": "agent-vendor-02",
                    "output_summary": "Vendor achieved weighted score of 87.5/100, meeting threshold.",
                    "iterations_total": 1
                }
            ))

            # --- Final Workflow Completion ---
            await asyncio.sleep(delay)
            now_iso = now()
            final_output = {
                "status": "SUCCESS",
                "risk_score_summary": {"high_risks": 1, "medium_risks": 2},
                "vendor_evaluation": {"weighted_score": 87.5, "verdict": "APPROVED"}
            }

            await self.broadcast_event(workflow_id, AgentEvent(
                event_id=f"evt-{uuid.uuid4().hex[:6]}",
                event_type="workflow_completed",
                workflow_id=workflow_id,
                agent_role="Orchestrator",
                timestamp=now_iso,
                payload={"final_output": final_output}
            ))

            # Update workflow instance state
            if workflow_id in self.workflows:
                self.workflows[workflow_id].status = "completed"
                self.workflows[workflow_id].updated_at = now_iso
                self.workflows[workflow_id].output = final_output

        except asyncio.CancelledError:
            # Workflow was cancelled; gracefully handled
            pass
        finally:
            if workflow_id in self.running_tasks:
                del self.running_tasks[workflow_id]

# Singleton simulation engine instance
simulation_engine = SimulationEngine()
