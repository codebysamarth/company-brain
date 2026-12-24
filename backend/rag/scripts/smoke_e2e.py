"""Live end-to-end smoke test: ingest -> poll -> verify stores -> search. Usage: smoke.py [base_url]"""
import base64
import io
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.rag.config.settings import settings  # noqa: E402
from src.rag.services.transformation import TransformationService  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
H = {"X-API-Key": "default-dev-key"}
RUN = str(int(time.time()))
COLLECTION = f"http://localhost:6333/collections/{settings.QDRANT_COLLECTION_NAME}"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail else ""), flush=True)


def psql(sql: str) -> str:
    return subprocess.run(
        ["docker", "exec", "rag-postgres", "psql", "-U", "postgres", "-d", "rag_db", "-tA", "-c", sql],
        capture_output=True, text=True,
    ).stdout.strip()


def qdrant_points() -> int:
    return httpx.get(COLLECTION).json()["result"]["points_count"]


def qdrant_doc_points(document_id: str) -> int:
    return httpx.post(f"{COLLECTION}/points/count", json={
        "filter": {"must": [{"key": "document_id", "match": {"value": document_id}}]}, "exact": True}).json()["result"]["count"]


def drop_stored_copy(content: str) -> None:
    """Texts are stored once (content-hash dedup), so a re-run deletes the previous run's copy via the API to exercise the full pipeline."""
    row = psql(f"select source_type || '/' || source_document_id from documents where raw_content_hash='{TransformationService().content_hash(content)}'")
    if row:
        r = c.delete(f"/api/v1/documents/{row}", headers=H)
        assert r.status_code == 200, r.text


def ingest_and_wait(source_id: str, content: str) -> str:
    """Submit, wait for the worker, return the Postgres document id."""
    tid = c.post("/api/v1/documents", headers=H, json={"source_type": "email", "source_document_id": source_id, "content": content}).json()["task_id"]
    while c.get(f"/api/v1/tasks/{tid}", headers=H).json()["status"] not in ("completed", "failed"):
        time.sleep(1)
    return psql(f"select id from documents where source_document_id='{source_id}'")


BUDGET_V2 = "Budget update: the marketing spend increase was rejected and headcount is frozen."


DOCS = [
    ("email", "db-outage", "PostgreSQL replication lag spiked after the failover and the database team is investigating the primary node.", "2026-09-01T10:00:00Z", {"author": "dba@corp.com", "title": "DB outage"}),
    ("email", "budget", "Quarterly budget review: finance approved the marketing spend increase for the next fiscal quarter.", "2026-06-01T10:00:00Z", {"author": "cfo@corp.com", "title": "Budget"}),
    ("messaging", "picnic", "Reminder: the annual company picnic is Saturday in the park, with games, music and catered lunch.", "2026-07-15T10:00:00Z", {"author": "hr@corp.com", "title": "Picnic"}),
    ("messaging", "deploy", "Kubernetes deployment rollback completed; the new container image failed its readiness probe in staging.", "2026-09-10T10:00:00Z", {"author": "sre@corp.com", "title": "Rollback"}),
    ("ticketing", "login-bug", "Users cannot log in with single sign-on; the OAuth callback returns an invalid token error after the identity provider upgrade.", "2026-08-20T10:00:00Z", {"author": "support@corp.com", "title": "SSO bug"}),
    ("ticketing", "invoice", "Customer invoice PDF shows the wrong tax amount for orders shipped to Canada; billing needs to correct the rate.", "2026-05-05T10:00:00Z", {"author": "billing@corp.com", "title": "Invoice tax", "priority": "high"}),
    ("wiki", "onboarding", "New employee onboarding guide: request a laptop, set up two-factor authentication, and meet your buddy on day one.", "2026-03-01T10:00:00Z", {"author": "people@corp.com", "title": "Onboarding"}),
    ("wiki", "security", "Security policy: rotate API keys every ninety days and never commit credentials to the source repository.", "2026-04-01T10:00:00Z", {"author": "sec@corp.com", "title": "Security policy"}),
]

c = httpx.Client(base_url=BASE, timeout=60)

check("health", c.get("/health").json() == {"status": "healthy"})
check("ingest requires api key", c.post("/api/v1/documents", json={}).status_code == 401)

for content in [d[2] for d in DOCS] + [BUDGET_V2]:
    drop_stored_copy(content)
pts_before = qdrant_points()
tasks: dict[str, str] = {}
t_submit = time.perf_counter()
for st, sid, content, ts, meta in DOCS:
    r = c.post("/api/v1/documents", headers=H, json={"source_type": st, "source_document_id": f"{RUN}-{sid}", "content": content, "metadata": {**meta, "timestamp": ts}})
    assert r.status_code == 202, r.text
    tasks[f"{RUN}-{sid}"] = r.json()["task_id"]
check("8 documents accepted (202)", len(tasks) == 8, f"{(time.perf_counter() - t_submit) * 1000:.0f}ms total submit")

deadline = time.time() + 240
status = {}
while time.time() < deadline:
    status = {k: c.get(f"/api/v1/tasks/{t}", headers=H).json()["status"] for k, t in tasks.items()}
    if all(s in ("completed", "failed") for s in status.values()):
        break
    time.sleep(2)
check("all tasks completed", all(s == "completed" for s in status.values()), str(status) if any(s != "completed" for s in status.values()) else "")

hist = psql(f"select status_history::text from tasks where id='{tasks[f'{RUN}-db-outage']}'")
import json
stages = [e["stage"] for e in json.loads(hist)]
check("7-stage task history in order", stages == ["queued", "extracting", "transforming", "chunking", "embedding", "indexing", "completed"], str(stages))

doc_ids = psql(f"select count(*) from documents where source_document_id like '{RUN}-%'")
chunk_n = int(psql(f"select count(*) from chunks c join documents d on d.id=c.document_id where d.source_document_id like '{RUN}-%'"))
check("postgres documents == 8", doc_ids == "8", doc_ids)
run_points = qdrant_points() - pts_before  # child chunks: one or more per parent chunk row
check("qdrant child points >= postgres parent chunks", run_points >= chunk_n > 0, f"qdrant +{run_points}, pg chunks {chunk_n}")

# re-ingestion replaces, not duplicates
sid = f"{RUN}-budget"
budget_points = qdrant_doc_points(psql(f"select id from documents where source_document_id='{sid}'"))
r = c.post("/api/v1/documents", headers=H, json={"source_type": "email", "source_document_id": sid, "content": BUDGET_V2, "metadata": {"title": "Budget v2", "timestamp": "2026-06-02T10:00:00Z"}})
tid = r.json()["task_id"]
while c.get(f"/api/v1/tasks/{tid}", headers=H).json()["status"] not in ("completed", "failed"):
    time.sleep(2)
check("re-ingest keeps 1 document row", psql(f"select count(*) from documents where source_document_id='{sid}'") == "1")
check("re-ingest replaced chunks", psql(f"select count(*) from chunks c join documents d on d.id=c.document_id where d.source_document_id='{sid}'") == "1")
run_points += qdrant_doc_points(psql(f"select id from documents where source_document_id='{sid}'")) - budget_points
check("re-ingest replaced the document's points", qdrant_points() - pts_before == run_points, f"{qdrant_points() - pts_before} vs {run_points}")

# content-hash dedup: identical text under a new id, or another source type, is stored once
for st, new_id in (("email", f"{RUN}-copy"), ("wiki", f"{RUN}-copy-wiki")):
    r = c.post("/api/v1/documents", headers=H, json={"source_type": st, "source_document_id": new_id, "content": DOCS[0][2]})
    check(f"same text as {st} -> 200 duplicate", r.status_code == 200 and r.json().get("duplicate_of") == f"email:{RUN}-db-outage", f"{r.status_code} {r.text[:120]}")
r = c.post("/api/v1/documents", headers=H, json={"source_type": "email", "source_document_id": f"{RUN}-db-outage", "content": f"  {DOCS[0][2]}\n\n"})
check("unchanged re-send (whitespace only) -> 200 duplicate", r.status_code == 200, str(r.status_code))
check("duplicates added no rows", psql(f"select count(*) from documents where source_document_id like '{RUN}-%'") == "8")
check("duplicates added no points", qdrant_points() - pts_before == run_points, f"{qdrant_points() - pts_before} vs {run_points}")
check("db has no duplicate hashes", psql("select count(*) - count(distinct raw_content_hash) from documents") == "0")

# delete keeps both stores in sync: Qdrant first, then the Postgres row (chunks + tasks cascade)
del_id = ingest_and_wait(f"{RUN}-delete-me", f"Temporary note {RUN}: the cafeteria closes early on Friday for maintenance.")
pts = qdrant_doc_points(del_id)
r = c.delete(f"/api/v1/documents/email/{RUN}-delete-me", headers=H)
check("DELETE -> 200 with counts", r.status_code == 200 and r.json()["points_deleted"] == pts > 0, r.text[:160])
check("delete removed postgres row, chunks, tasks", psql(f"select (select count(*) from documents where id='{del_id}') + (select count(*) from chunks where document_id='{del_id}') + (select count(*) from tasks where document_id='{del_id}')") == "0")
check("delete removed qdrant points", qdrant_doc_points(del_id) == 0)
check("second DELETE -> 404", c.delete(f"/api/v1/documents/email/{RUN}-delete-me", headers=H).status_code == 404)
check("DELETE without key -> 401", c.delete(f"/api/v1/documents/email/{RUN}-db-outage").status_code == 401)

# a row deleted by hand in SQL leaves orphan vectors until the sweep (also run on every worker start)
man_id = ingest_and_wait(f"{RUN}-manual", f"Temporary note {RUN}: parking level B is closed for repainting next week.")
psql(f"delete from documents where id='{man_id}'")
check("manual SQL delete leaves orphan points", qdrant_doc_points(man_id) > 0)
sweep = subprocess.run([sys.executable, str(Path(__file__).with_name("sweep_orphans.py"))], capture_output=True, text=True)
check("sweep removes the orphans", sweep.returncode == 0 and qdrant_doc_points(man_id) == 0, sweep.stdout.splitlines()[0] if sweep.stdout else sweep.stderr[-200:])
check("stores in sync after deletes", qdrant_points() - pts_before == run_points, f"{qdrant_points() - pts_before} vs {run_points}")

def search(**body):
    return c.post("/api/v1/search", headers=H, json=body)

def top(q, **kw):
    return search(query=q, **kw).json()["results"]

expect = {
    "why is the database replicating slowly": "db-outage",
    "company party in the park": "picnic",
    "kubernetes container rollback": "deploy",
    "single sign on token error": "login-bug",
    "how often should we rotate credentials": "security",
}
for q, sid_ in expect.items():
    res = top(q)
    check(f"search '{q}' -> {sid_}", bool(res) and res[0]["source_metadata"]["source_document_id"] == f"{RUN}-{sid_}", res[0]["source_metadata"]["source_document_id"] if res else "no results")

res = top("budget headcount marketing")
check("re-ingested content is what's searchable", any("headcount is frozen" in r["chunk_text"] for r in res) and not any("approved the marketing spend" in r["chunk_text"] for r in res))
check("source_type filter", all(r["source_metadata"]["source_type"] == "wiki" for r in top("policy", filters={"source_type": "wiki"})) and len(top("policy", filters={"source_type": "wiki"})) > 0)
dr = top("anything", filters={"date_from": "2026-09-01T00:00:00Z", "date_to": "2026-09-30T00:00:00Z"}, top_k=50)
check("date range filter (Sep 2026 -> db-outage, deploy)", {r["source_metadata"]["source_document_id"] for r in dr if r["source_metadata"]["source_document_id"].startswith(RUN)} == {f"{RUN}-db-outage", f"{RUN}-deploy"}, str(len(dr)))
pg_id = psql(f"select id from documents where source_document_id='{RUN}-db-outage'")
dres = top("anything", filters={"document_id": pg_id}, top_k=50)
check("document_id filter", len(dres) >= 1 and all(r["document_id"] == pg_id for r in dres), f"{len(dres)} results")
check("top_k=1 caps", len(top("anything", top_k=1)) == 1)
check("top_k=0 -> 422", search(query="x", top_k=0).status_code == 422)
check("top_k=101 -> 422", search(query="x", top_k=101).status_code == 422)
check("empty query -> 422", search(query="").status_code == 422)
check("search no key -> 401", c.post("/api/v1/search", json={"query": "x"}).status_code == 401)
check("no chunk_text duplicate in metadata", "chunk_text" not in (top("database")[0]["source_metadata"].get("extra") or {}))

def png_data_uri(text: str) -> str:
    img = Image.new("RGB", (640, 120), "white")
    ImageDraw.Draw(img).text((20, 30), text, fill="black", font=ImageFont.load_default(size=48))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# Image analysis (Req 10.1): the code word exists only as pixels, so finding it proves OCR -> chunk -> search.
code = f"MARIGOLD {RUN[-5:]}"
img_id = ingest_and_wait(f"{RUN}-whiteboard", f"Architecture review notes, run {RUN}.\n\n![whiteboard photo]({png_data_uri(code)})")
img_chunk = psql(f"select text from chunks where document_id='{img_id}' and modality='image_derived'")
check("image text read by OCR into an image_derived chunk", all(w in img_chunk for w in code.split()) and "base64" not in img_chunk, img_chunk[:120])
hits = top(code, top_k=3)
check("search finds the text written on the image", any(r["document_id"] == img_id and r["modality"] == "image_derived" for r in hits),
      str([(r["source_metadata"]["source_document_id"], r["modality"]) for r in hits]))

lat = []
for i in range(20):
    t = time.perf_counter()
    search(query=f"database replication lag {i}")
    lat.append((time.perf_counter() - t) * 1000)
p50, p95 = statistics.median(lat), sorted(lat)[int(len(lat) * 0.95) - 1]
check("latency p95 < 2000ms", p95 < 2000, f"p50={p50:.0f}ms p95={p95:.0f}ms max={max(lat):.0f}ms")

if "--outage" in sys.argv:
    subprocess.run(["docker", "stop", "rag-qdrant"], capture_output=True)
    r = search(query="database")
    check("qdrant down -> 503", r.status_code == 503, str(r.status_code))
    check("503 has Retry-After: 30", r.headers.get("retry-after") == "30", str(r.headers.get("retry-after")))
    subprocess.run(["docker", "start", "rag-qdrant"], capture_output=True)
    for _ in range(30):
        if search(query="database").status_code == 200:
            break
        time.sleep(2)
    check("search recovers after qdrant restart", search(query="database").status_code == 200)

failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
