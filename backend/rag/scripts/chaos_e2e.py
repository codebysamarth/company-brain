"""Infrastructure chaos test: break one store or the worker mid-flow, then check nothing is lost or stuck.

    .venv/Scripts/python.exe scripts/chaos_e2e.py [base_url]

Needs the API, a worker (started by `WORKER_CMD` below when it has to restart it) and the docker containers
rag-postgres, rag-qdrant and a Redis container (REDIS_CONTAINER, default rag-redis). Takes ~5 minutes.
"""
import os
import subprocess
import sys
import time
import uuid

import httpx

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8000")
REDIS = os.environ.get("REDIS_CONTAINER", "rag-redis")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER_CMD = [os.path.join(ROOT, ".venv", "Scripts", "celery.exe"), "-A", "src.rag.workers.celery_app", "worker", "-l",
              "WARNING", "-Q", "high_priority,default,low_priority", "-P", "solo"]
H = {"X-API-Key": "default-dev-key"}
RUN = uuid.uuid4().hex[:8]
c = httpx.Client(base_url=BASE, timeout=60)
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail else ""), flush=True)


def docker(*args: str) -> None:
    subprocess.run(["docker", *args], capture_output=True)


def wait_healthy(name: str) -> None:
    for _ in range(60):
        out = subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", name], capture_output=True, text=True).stdout.strip()
        if out in ("healthy", ""):  # "" = no healthcheck defined
            return
        time.sleep(1)


def submit(sid: str, content: str, **extra) -> httpx.Response:
    return c.post("/api/v1/documents", headers=H, json={"source_type": "wiki", "source_document_id": sid, "content": content, **extra})


def task(task_id: str) -> dict:
    return c.get(f"/api/v1/tasks/{task_id}", headers=H).json()


def wait(task_id: str, seconds: float = 240) -> dict:
    deadline = time.time() + seconds
    body = task(task_id)
    while time.time() < deadline and body["status"] not in ("completed", "failed"):
        time.sleep(1)
        body = task(task_id)
    return body


def found(query: str, sid: str) -> bool:
    r = c.post("/api/v1/search", headers=H, json={"query": query, "top_k": 5})
    return any(x["source_metadata"]["source_document_id"] == sid for x in r.json()["results"])


def kill_workers() -> None:
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'celery.*src.rag.workers' } | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"], capture_output=True)


def start_worker() -> subprocess.Popen:
    proc = subprocess.Popen(WORKER_CMD, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(12)  # model import + broker connect
    return proc


long_text = " ".join(f"Paragraph {i}: the archive policy keeps cold storage tiers for audit purposes." for i in range(3000))

# 1. Qdrant down while a document is being indexed: the task retries and completes once Qdrant is back.
r = submit(f"{RUN}-qdrant", f"Qdrant chaos {RUN}. " + long_text)
tid = r.json()["task_id"]
while task(tid)["stage"] not in ("chunking", "embedding", "indexing", "completed"):
    time.sleep(0.2)
docker("stop", "rag-qdrant")
time.sleep(8)
mid = task(tid)
docker("start", "rag-qdrant")
wait_healthy("rag-qdrant")
final = wait(tid)
check("qdrant down mid-ingest -> retry queued with reason", mid["status"] in ("queued", "processing") and (mid["status"] != "queued" or bool(mid["error"])), f"{mid['status']}/{mid['stage']}: {(mid['error'] or '')[:80]}")
check("qdrant back -> task completes", final["status"] == "completed", f"{final['status']} {(final['error'] or '')[:120]}")
check("qdrant chaos doc searchable", found(f"Qdrant chaos {RUN} archive policy", f"{RUN}-qdrant"))

# 2. Postgres down: search keeps working (it reads only Qdrant); ingestion fails fast with 5xx, then recovers.
docker("stop", "rag-postgres")
t0 = time.perf_counter()
try:
    r = submit(f"{RUN}-pg", f"Postgres chaos {RUN}: written while the database was down.")
    pg_status = r.status_code
except httpx.HTTPError as exc:
    pg_status = f"error {exc}"
took = time.perf_counter() - t0
s = c.post("/api/v1/search", headers=H, json={"query": "archive policy"}).status_code
docker("start", "rag-postgres")
wait_healthy("rag-postgres")
time.sleep(2)
check("postgres down -> ingest answers 5xx within 15 s", isinstance(pg_status, int) and pg_status >= 500 and took < 15, f"{pg_status} in {took:.1f}s")
check("postgres down -> search still 200", s == 200, str(s))
r = submit(f"{RUN}-pg", f"Postgres chaos {RUN}: written after the database came back.")
check("postgres back -> ingest 202 and completes", r.status_code == 202 and wait(r.json()["task_id"])["status"] == "completed", f"{r.status_code} {r.text[:120]}")

# 3. Broker (Redis) down at submit time: the client gets an error, and the document must not be stuck afterwards.
content = f"Broker chaos {RUN}: the queue was down when this was sent."
docker("stop", REDIS)
t0 = time.perf_counter()
try:
    r = submit(f"{RUN}-redis", content)
    redis_status = r.status_code
except httpx.HTTPError as exc:
    redis_status = f"error {type(exc).__name__}"
took = time.perf_counter() - t0
docker("start", REDIS)
wait_healthy(REDIS)
time.sleep(3)
check("redis down -> ingest answers 5xx within 15 s", isinstance(redis_status, int) and redis_status >= 500 and took < 15, f"{redis_status} in {took:.1f}s")
r = submit(f"{RUN}-redis", content)
ok = r.status_code == 202 and wait(r.json()["task_id"])["status"] == "completed"
check("redis back -> same document re-sent is queued and completes (not 'duplicate' forever)", ok, f"{r.status_code} {r.text[:150]}")

# 4. Worker killed hard mid-task: after a restart the document must finish, or at least be re-sendable.
r = submit(f"{RUN}-crash", f"Worker crash {RUN}. " + long_text)
tid = r.json()["task_id"]
while task(tid)["stage"] not in ("chunking", "embedding", "indexing", "completed"):
    time.sleep(0.2)
kill_workers()
stuck = task(tid)
worker = start_worker()
# Redelivered once the visibility timeout passes (run the worker with CELERY_VISIBILITY_TIMEOUT_SECONDS=60 to test).
t0 = time.perf_counter()
final = wait(tid, int(os.environ.get("CELERY_VISIBILITY_TIMEOUT_SECONDS", "900")) + 180)
check("worker killed mid-task -> redelivered and completed after restart", final["status"] == "completed",
      f"stuck at {stuck['stage']}; then {final['status']}/{final['stage']} after {time.perf_counter() - t0:.0f}s")
check("crashed document searchable", found(f"Worker crash {RUN} archive policy", f"{RUN}-crash"))
d = c.delete(f"/api/v1/documents/wiki/{RUN}-crash", headers=H)
check("crashed document can be deleted afterwards", d.status_code == 200, f"{d.status_code} {d.text[:100]}")

# 5. No worker running: submissions wait in the queue, nothing is lost, FIFO when the worker returns.
kill_workers()
tids = [submit(f"{RUN}-backlog-{i}", f"Backlog {RUN} item {i}: queued while no worker ran.").json()["task_id"] for i in range(10)]
time.sleep(3)
check("no worker -> 10 tasks stay queued", all(task(t)["status"] == "queued" for t in tids))
worker = start_worker()
finals = [wait(t) for t in tids]
check("worker back -> backlog of 10 completes", all(f["status"] == "completed" for f in finals), str([f["status"] for f in finals]))
order = sorted(range(10), key=lambda i: finals[i]["updated_at"])
check("backlog processed in submit order (FIFO)", order == list(range(10)), str(order))

# 6. Priority: with a backlog of default work, a high-priority document is processed ahead of it.
kill_workers()
backlog = [submit(f"{RUN}-prio-{i}", f"Priority backlog {RUN} item {i}.").json()["task_id"] for i in range(8)]
urgent = submit(f"{RUN}-urgent", f"Urgent {RUN}: production is down.", metadata={"priority": "high"}).json()["task_id"]
worker = start_worker()
urgent_done = wait(urgent)["updated_at"]
for t in backlog:
    wait(t)
# by completion time: counting "completed" after polling also counted short items that finished during the poll gap
done_before = sum(task(t)["updated_at"] < urgent_done for t in backlog)
check("high priority overtakes a default backlog of 8", done_before <= 1, f"{done_before} default tasks finished before it")

failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
for n in failed:
    print("  FAILED:", n)
print("(a worker started by this script is left running)")
sys.exit(1 if failed else 0)
