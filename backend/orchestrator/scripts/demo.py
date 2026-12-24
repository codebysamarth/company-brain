"""End-to-end demo: run the assembled service and watch a workflow from start to finish.

    python scripts/demo.py          (or: make demo / .\\tasks.ps1 demo)

Starts the real application on a free local port against the configured PostgreSQL and
Redis (see .env; run `alembic upgrade head` first), creates a procurement justification
workflow through the Execution API with the first configured API key, prints the events
streamed over the Monitoring WebSocket, then prints the justification report.
"""
from __future__ import annotations

import asyncio
import json
import socket
import sys

import httpx
import uvicorn
from websockets.asyncio.client import connect

from orchestrator.app import create_app
from orchestrator.config import settings

WORKFLOW = "procurement_justification"
PARAMETERS = {"item": "GPU cluster", "amount_usd": 48000}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def describe(event: dict) -> str:
    payload = event["payload"]
    details = ", ".join(
        f"{key}={payload[key]}"
        for key in ("node", "agent_role", "from_node", "to_node", "tool_name", "reason")
        if key in payload
    )
    return f"  {event['timestamp'][11:23]}  {event['event_type']:<22} {details}"


async def main() -> int:
    if not settings.api_keys:
        print("No API key configured: set API_KEYS in .env", file=sys.stderr)
        return 1
    api_key = settings.api_keys[0]
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(
        create_app(), host="127.0.0.1", port=port, lifespan="on", log_level="warning",
    ))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        if serving.done():
            print("The service did not start - are PostgreSQL and Redis running?",
                  file=sys.stderr)
            return 1
        await asyncio.sleep(0.05)

    try:
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}", headers={"X-API-Key": api_key}
        ) as client:
            health = (await client.get("/health")).json()
            print(f"Service up on port {port}: {health}")

            created = (await client.post(
                "/workflows", json={"workflow_type": WORKFLOW, "input_parameters": PARAMETERS}
            )).json()
            workflow_id = created["workflow_id"]
            print(f"Created {WORKFLOW} {workflow_id} ({created['status']})")

            async with connect(
                f"ws://127.0.0.1:{port}/ws/workflows/{workflow_id}",
                additional_headers={"X-API-Key": api_key},
            ) as ws:
                state = json.loads(await ws.recv())
                print(f"Initial state: {state['status']} at {state['current_node']}")
                # Ask for everything from the start, in case the run is already under way.
                await ws.send(json.dumps({"last_event_id": "from-the-start"}))
                document = None
                while True:
                    event = json.loads(await asyncio.wait_for(ws.recv(), timeout=30))
                    print(describe(event))
                    if event["event_type"] == "workflow_completed":
                        document = event["payload"]["output_document"]
                        break
                    if event["event_type"] == "workflow_failed":
                        break

            final = (await client.get(f"/workflows/{workflow_id}")).json()
            print(f"Final status: {final['status']} after {final['step_count']} steps")
            if document is not None:
                print("Justification report:")
                print(json.dumps(document, indent=2))
            return 0 if final["status"] == "completed" else 1
    finally:
        server.should_exit = True
        await serving


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
