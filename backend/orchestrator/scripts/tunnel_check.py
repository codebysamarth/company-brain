"""Pre-flight check for integration over a Cloudflare Tunnel.

    python scripts/tunnel_check.py https://<name>.trycloudflare.com
    python scripts/tunnel_check.py <url> --workflow    # also run a workflow end to end
    python scripts/tunnel_check.py <url> --search      # also probe Team 1a's Search API

Calls the service through its public URL exactly as Teams 1a and 1c will: the health
check, the Execution API with and without the API key, and the Monitoring WebSocket
(``wss://``, key as a query parameter). ``--workflow`` creates a procurement justification
workflow and follows it on the WebSocket until it finishes. ``--search`` sends one test
query to the configured SEARCH_API_URL / SEARCH_API_PATH with the configured key and
header, and reports the response's shape. The API key defaults to the first in API_KEYS.
Exits 0 when every check passes, 1 otherwise.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from orchestrator.config import secret_warnings, settings
from orchestrator.tools import SearchAPIClient
from orchestrator.tools.search_mock import RESULT_FIELDS

TIMEOUT = 30.0


class Report:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.failures += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
        return ok


def ws_url(base: str) -> str:
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):]
    return "ws://" + base[len("http://"):]


async def check_service(base: str, api_key: str, report: Report) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=TIMEOUT) as http:
        response = await http.get("/health")
        report.check("GET /health", response.status_code == 200,
                     f"{response.status_code} {response.text[:120]}")

        response = await http.get("/workflows", params={"limit": 1})
        report.check("Execution API refuses a request without a key",
                     response.status_code == 401, str(response.status_code))

        response = await http.get("/workflows", params={"limit": 1},
                                  headers={"X-API-Key": api_key})
        report.check("Execution API accepts the key (X-API-Key)",
                     response.status_code == 200, str(response.status_code))

    socket = f"{ws_url(base)}/ws/workflows/{uuid.uuid4()}"
    try:
        async with connect(f"{socket}?api_key=wrong-key", open_timeout=TIMEOUT):
            refused = False
    except InvalidStatus as exc:
        refused = exc.response.status_code == 403
    report.check("WebSocket refuses a wrong key", refused)

    code = None
    try:
        async with connect(f"{socket}?api_key={api_key}", open_timeout=TIMEOUT) as ws:
            await asyncio.wait_for(ws.recv(), TIMEOUT)
    except ConnectionClosed as exc:
        code = exc.rcvd.code if exc.rcvd else None
    except (InvalidStatus, OSError, asyncio.TimeoutError) as exc:
        report.check("WebSocket upgrade through the tunnel", False, type(exc).__name__)
        return
    report.check("WebSocket upgrade through the tunnel (?api_key=)", code == 4404,
                 f"close code {code} for an unknown workflow")


async def check_workflow(base: str, api_key: str, report: Report) -> None:
    headers = {"X-API-Key": api_key}
    async with httpx.AsyncClient(base_url=base, headers=headers, timeout=TIMEOUT) as http:
        response = await http.post("/workflows", json={
            "workflow_type": "procurement_justification",
            "input_parameters": {"item": "Tunnel check", "amount_usd": 1000},
        })
        if not report.check("POST /workflows", response.status_code == 200,
                            str(response.status_code)):
            return
        workflow_id = response.json()["workflow_id"]

        events: list[str] = []
        async with connect(f"{ws_url(base)}/ws/workflows/{workflow_id}?api_key={api_key}",
                           open_timeout=TIMEOUT) as ws:
            first = json.loads(await asyncio.wait_for(ws.recv(), TIMEOUT))
            report.check("WebSocket sends the current state first",
                         first.get("workflow_id") == workflow_id and "status" in first)
            # Already finished (very fast run): its events are replayed from the start.
            if first.get("status") != "running":
                await ws.send(json.dumps({"last_event_id": None}))
            while not events or events[-1] not in ("workflow_completed", "workflow_failed"):
                event = json.loads(await asyncio.wait_for(ws.recv(), 150))
                events.append(event.get("event_type"))
        report.check("Workflow events streamed to completion",
                     "workflow_completed" in events, f"{len(events)} events, last {events[-1:]}")

        response = await http.get(f"/workflows/{workflow_id}")
        report.check("GET /workflows/{id} reports completed",
                     response.json().get("status") == "completed", response.json().get("status"))


async def check_search(report: Report) -> None:
    client = SearchAPIClient()
    print(f"  probing {client.base_url}{client.path} "
          f"(header: {settings.search_api_auth_header}, key {'set' if settings.search_api_key else 'not set'})")
    try:
        response = await client.client.post(
            f"{client.base_url}{client.path}",
            json={"query": "vendor pricing", "context": "", "top_k": 1},
            headers=client._headers,
        )
    except httpx.HTTPError as exc:
        report.check("Search API reachable", False, f"{type(exc).__name__}: {exc}")
        return
    finally:
        await client.aclose()
    if not report.check("Search API answers 200", response.status_code == 200,
                        f"{response.status_code} {response.text[:200]}"):
        return
    try:
        body = response.json()
    except ValueError:
        report.check("Search API returns JSON", False, response.text[:200])
        return
    keys = sorted(body) if isinstance(body, dict) else type(body).__name__
    report.check("Search API returns a 'results' list",
                 isinstance(body, dict) and isinstance(body.get("results"), list),
                 f"top-level keys: {keys}")
    results = body.get("results") if isinstance(body, dict) else None
    if isinstance(results, list) and results and isinstance(results[0], dict):
        print(f"  first result keys: {sorted(results[0])}")
        missing = [field for field in RESULT_FIELDS if field not in results[0]]
        report.check("Results carry the agreed fields", not missing,
                     f"missing: {missing}" if missing else f"{len(results)} result(s)")


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("url", help="public URL of this service, e.g. https://x.trycloudflare.com")
    parser.add_argument("--api-key", help="key to use (default: first of API_KEYS)")
    parser.add_argument("--workflow", action="store_true", help="also run a workflow end to end")
    parser.add_argument("--search", action="store_true", help="also probe Team 1a's Search API")
    args = parser.parse_args()

    base = args.url.rstrip("/")
    if not base.startswith(("http://", "https://")):
        parser.error("url must start with http:// or https://")
    api_key = args.api_key or (settings.api_keys[0] if settings.api_keys else "")
    if not api_key:
        parser.error("no API key: pass --api-key or set API_KEYS in .env")

    report = Report()
    print("Local configuration")
    warnings = secret_warnings(settings)
    report.check("Credentials safe to expose", not warnings, "; ".join(warnings))
    print(f"Service at {base}")
    try:
        await check_service(base, api_key, report)
        if args.workflow:
            await check_workflow(base, api_key, report)
    except (httpx.HTTPError, OSError, asyncio.TimeoutError) as exc:
        report.check("Service reachable", False, f"{type(exc).__name__}: {exc}")
    if args.search:
        print("Team 1a Search API")
        await check_search(report)

    print("All checks passed" if not report.failures else f"{report.failures} check(s) failed")
    return 0 if not report.failures else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
