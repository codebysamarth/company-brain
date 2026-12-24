"""Adversarial live end-to-end test (complements smoke_e2e.py). Needs the API, a worker, Postgres and Qdrant.

    .venv/Scripts/python.exe scripts/harsh_e2e.py [base_url] [--big]

Hostile inputs, races, size limits, SSRF image URLs, search abuse, and team 1-B's contract and token budget.
--big also ingests a ~1.5 MB document (thousands of child points in one document). Exit code 1 on any failure.
"""
import concurrent.futures as cf
import json
import subprocess
import sys
import time
import uuid

import httpx

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8000")
H = {"X-API-Key": "default-dev-key"}
RUN = uuid.uuid4().hex[:8]
c = httpx.Client(base_url=BASE, timeout=120)
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail else ""), flush=True)


def psql(sql: str) -> str:
    return subprocess.run(["docker", "exec", "rag-postgres", "psql", "-U", "postgres", "-d", "rag_db", "-tA", "-c", sql],
                          capture_output=True, encoding="utf-8").stdout.strip()


def submit(st: str, sid: str, content: str, **extra) -> httpx.Response:
    return c.post("/api/v1/documents", headers=H, json={"source_type": st, "source_document_id": sid, "content": content, **extra})


def wait(task_id: str, seconds: float = 900) -> dict:
    deadline = time.time() + seconds
    while time.time() < deadline:
        body = c.get(f"/api/v1/tasks/{task_id}", headers=H).json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(1)
    return body


def ingest(st: str, sid: str, content: str, **extra) -> dict:
    r = submit(st, sid, content, **extra)
    if r.status_code != 202:
        return {"status": f"http {r.status_code}", "error": r.text[:300]}
    return wait(r.json()["task_id"])


def search(**body) -> httpx.Response:
    return c.post("/api/v1/search", headers=H, json=body)


def top_ids(query: str, **kw) -> list[str]:
    return [r["source_metadata"]["source_document_id"] for r in search(query=query, **kw).json()["results"]]


# ---------------------------------------------------------------- auth and validation
check("health", c.get("/health").status_code == 200)
for name, headers in {"no key": {}, "wrong key": {"X-API-Key": "nope"}, "empty key": {"X-API-Key": ""},
                      "other case": {"X-API-Key": "DEFAULT-DEV-KEY"}}.items():
    r = c.post("/api/v1/documents", headers=headers, json={"source_type": "wiki", "source_document_id": "x", "content": "x"})
    check(f"ingest {name} -> 401", r.status_code == 401, str(r.status_code))

bad_bodies = {
    "missing content": {"source_type": "wiki", "source_document_id": "x"},
    "unknown source_type": {"source_type": "sharepoint", "source_document_id": "x", "content": "x"},
    "blank content": {"source_type": "wiki", "source_document_id": "x", "content": " \n\t "},
    "empty id": {"source_type": "wiki", "source_document_id": "", "content": "x"},
    "metadata is a list": {"source_type": "wiki", "source_document_id": "x", "content": "x", "metadata": [1]},
    "bad timestamp": {"source_type": "wiki", "source_document_id": "x", "content": "x", "timestamp": "yesterday"},
    "content is a number": {"source_type": "wiki", "source_document_id": "x", "content": 42},
}
for name, body in bad_bodies.items():
    r = c.post("/api/v1/documents", headers=H, json=body)
    check(f"{name} -> 422", r.status_code == 422, str(r.status_code))
r = c.post("/api/v1/documents", headers={**H, "Content-Type": "application/json"}, content=b"{not json")
check("malformed JSON -> 422", r.status_code == 422, str(r.status_code))
r = c.post("/api/v1/documents", headers={**H, "Content-Type": "application/json"}, content=b"x" * (50 * 1024 * 1024 + 1))
check("51 MB body -> 413", r.status_code == 413, str(r.status_code))
check("unknown task -> 404", c.get("/api/v1/tasks/does-not-exist", headers=H).status_code == 404)
check("unknown document -> 404", c.get("/api/v1/documents/does-not-exist", headers=H).status_code == 404)

# ---------------------------------------------------------------- hostile content
cases = {
    "unicode": ("wiki", f"Unicode {RUN}: 数据库故障转移已完成 ✅ — مرحبا بالعالم — naïve café résumé 🚀 zero​width.", {}),
    "nul byte": ("email", f"NUL byte {RUN}: the payroll export\x00 contains a stray terminator character.", {"title": "nul"}),
    "html email": ("email", f"<html><head><style>.x{{color:red}}</style><script>alert('xss-{RUN}')</script></head>"
                            f"<body><div><p>Quarterly offsite {RUN} moved to Goa.</p><table><tr><td>Day 1</td><td>Talks</td></tr></table>"
                            f"<img src='http://169.254.169.254/latest/meta-data/' alt='metadata probe'></div></body></html>", {}),
    "ssrf images": ("wiki", f"Image probes {RUN}.\n\n![a](file:///etc/passwd)\n\n![b](http://10.0.0.1/admin.png)\n\n"
                            f"![c](http://localhost:6333/collections)\n\n![d](data:text/html;base64,PHNjcmlwdD4=)\n\n![e](data:image/png;base64,!!notbase64!!)", {}),
    "ticket null priority": ("ticketing", f"Printer jam {RUN} on floor 3, paper tray 2.", {"metadata": {"priority": None, "subject": "Hardware"}}),
    "ticket int priority": ("ticketing", f"VPN drops {RUN} every 10 minutes for remote staff.", {"metadata": {"priority": 2, "subject": "Network"}}),
    "bad metadata timestamp": ("messaging", f"Standup {RUN}: deploy freeze starts Friday.", {"metadata": {"timestamp": "not-a-date"}}),
    "only punctuation": ("wiki", f"!!! ??? ... --- {RUN} ;;; ,,,", {}),
    "one giant word": ("wiki", "x" * 20000 + RUN, {}),
    "no sentence breaks": ("wiki", " ".join(f"word{i}" for i in range(6000)) + f" {RUN}", {}),
    "markdown torture": ("wiki", f"# T {RUN}\n\n```python\nprint('hi')\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n> quote\n\n- [ ] todo\n\n**bold** _it_ `code` [link](http://x)\n", {}),
}
docs: dict[str, str] = {}
for name, (st, content, extra) in cases.items():
    sid = f"{RUN}-{name.replace(' ', '-')}"
    status = ingest(st, sid, content, **extra)
    docs[name] = sid
    check(f"ingest {name} -> completed", status["status"] == "completed", f"{status['status']} {status.get('error') or ''}"[:300])

html_chunks = psql(f"select string_agg(text, ' ') from chunks c join documents d on d.id=c.document_id where d.source_document_id='{docs['html email']}'")
check("html: script/style stripped, text kept", "alert(" not in html_chunks and "color:red" not in html_chunks and "Goa" in html_chunks, html_chunks[:160])
ssrf = psql(f"select string_agg(text, ' || ') from chunks c join documents d on d.id=c.document_id where d.source_document_id='{docs['ssrf images']}' and c.modality='image_derived'")
check("ssrf: no image content fetched (no OCR text)", "Text in image" not in ssrf, ssrf[:200])
# bge-small-en and the BM25 tokenizer are English-only: CJK/Arabic text is stored intact but is not searchable by
# those words (a multilingual model would need a new collection). Accented Latin words work.
check("unicode stored intact", "数据库故障转移" in psql(f"select string_agg(text, ' ') from chunks c join documents d on d.id=c.document_id where d.source_document_id='{docs['unicode']}'"))
check("accented latin searchable", docs["unicode"] in top_ids(f"naïve café résumé {RUN}", top_k=5))
check("nul byte doc searchable", docs["nul byte"] in top_ids(f"payroll export stray terminator {RUN}", top_k=5))

# ---------------------------------------------------------------- races
same = f"Race {RUN}: the canteen menu changes on Monday."
with cf.ThreadPoolExecutor(20) as pool:
    codes = list(pool.map(lambda i: submit("messaging", f"{RUN}-race-{i}", same).status_code, range(20)))
check("20 parallel identical texts -> 1 accepted, 19 duplicates", codes.count(202) == 1 and codes.count(200) == 19, str(sorted(codes)))

with cf.ThreadPoolExecutor(10) as pool:
    accepted = list(pool.map(lambda i: submit("email", f"{RUN}-burst-{i}", f"Burst {RUN} message {i}: unique text number {i * 7919}."), range(30)))
check("30 parallel distinct submits -> 30 x 202", all(r.status_code == 202 for r in accepted), str({r.status_code for r in accepted}))
finals = [wait(r.json()["task_id"]) for r in accepted if r.status_code == 202]
check("burst: all 30 completed", all(f["status"] == "completed" for f in finals), str([f["status"] for f in finals if f["status"] != "completed"])[:200])

sid = f"{RUN}-edit-race"
first = submit("wiki", sid, f"Edit race {RUN}: version ONE of the leave policy.").json()
second = submit("wiki", sid, f"Edit race {RUN}: version TWO of the leave policy, approved.").json()
for t in (first, second):
    wait(t["task_id"])
latest = psql(f"select string_agg(text, ' ') from chunks c join documents d on d.id=c.document_id where d.source_document_id='{sid}'")
check("same id re-sent while queued -> the latest text wins", "TWO" in latest and "ONE" not in latest, latest[:120])
check("re-sent id keeps one row", psql(f"select count(*) from documents where source_document_id='{sid}'") == "1")

r = submit("wiki", f"{RUN}-busy", f"Busy {RUN}. " + "Long text to keep the worker busy for a moment. " * 400)
time.sleep(0.5)
d = c.delete(f"/api/v1/documents/wiki/{RUN}-busy", headers=H)
check("delete while ingesting -> 409 (or 200 if still queued/done)", d.status_code in (409, 200), str(d.status_code))
if d.status_code == 409:
    wait(r.json()["task_id"])
    check("delete after completion -> 200", c.delete(f"/api/v1/documents/wiki/{RUN}-busy", headers=H).status_code == 200)
check("delete id with slashes", ingest("wiki", f"{RUN}/folder/page.md", f"Slash id {RUN}: nested path page.")["status"] == "completed"
      and c.delete(f"/api/v1/documents/wiki/{RUN}/folder/page.md", headers=H).status_code == 200)

# ---------------------------------------------------------------- search contract (team 1-B)
email_id = f"{RUN}-bridge-email"
raw_html = "<html><body>" + "<p>Padding paragraph for the raw html copy.</p>" * 400 + "</body></html>"
ingest("email", email_id, f"Vendor contract {RUN}: renewal signed for three years at a fixed rate.",
       metadata={"raw_html": raw_html, "thread_id": "t1", "to": ["a@corp.com"]}, title="Vendor contract")
res = search(query=f"vendor contract renewal {RUN}", top_k=10, filters={"source_type": "email"})
body = res.json()
check("search -> {results, total_count}", res.status_code == 200 and set(body) == {"results", "total_count"} and body["total_count"] == len(body["results"]))
hit = next((x for x in body["results"] if x["source_metadata"]["source_document_id"] == email_id), None)
check("search finds the email", hit is not None)
if hit:
    meta_bytes = len(json.dumps(hit["source_metadata"]))
    check("result metadata is small (no raw_html / image copies)", meta_bytes < 2000, f"{meta_bytes} bytes of source_metadata")
    check("result has every contract field", {"chunk_text", "relevance_score", "document_id", "chunk_index", "total_chunks", "modality", "source_metadata"} <= set(hit))
big = search(query="policy", top_k=10).json()
size = len(json.dumps(big))
check("top_k=10 response fits a 128k-token budget comfortably (< 60 KB)", size < 60_000, f"{size} bytes ~{size // 4} tokens")

check("context 2000 chars accepted", search(query="leave policy", context="w" * 2000).status_code == 200)
check("context 4000 accepted / 4001 -> 422", search(query="x", context="w" * 4000).status_code == 200 and search(query="x", context="w" * 4001).status_code == 422)
check("unknown top-level field -> 422", search(query="x", limit=5).status_code == 422)
check("unknown filter -> 422", search(query="x", filters={"author": "bob"}).status_code == 422)
check("bad filter value -> 422", search(query="x", filters={"source_type": "fax"}).status_code == 422)
check("filters null -> 422 or 200", search(query="x", filters=None).status_code in (200, 422))
check("whitespace-only query -> 422", search(query="   ").status_code == 422, str(search(query="   ").status_code))
check("top_k 100 ok", search(query="policy", top_k=100).status_code == 200)
check("punctuation-only query -> 200", search(query="?!.,;").status_code == 200)
r = search(query="leave policy " * 3000)
check("40 KB query -> 200 (truncated, not a crash)", r.status_code == 200, str(r.status_code))
check("query with NUL -> 200", search(query="payroll\x00export").status_code == 200)
check("date_from > date_to -> 200 empty", search(query="x", filters={"date_from": "2030-01-01T00:00:00Z", "date_to": "2020-01-01T00:00:00Z"}).json()["results"] == [])
check("naive date filter accepted", search(query="x", filters={"date_from": "2020-01-01T00:00:00"}).status_code == 200)
check("unknown document_id -> empty", search(query="x", filters={"document_id": "nope"}).json()["results"] == [])
mod = search(query="image", top_k=20, filters={"modality": "image_derived"}).json()["results"]
check("modality filter", all(x["modality"] == "image_derived" for x in mod), str(len(mod)))
with cf.ThreadPoolExecutor(16) as pool:
    t0 = time.perf_counter()
    statuses = list(pool.map(lambda i: search(query=f"leave policy {i}", top_k=5).status_code, range(48)))
    took = time.perf_counter() - t0
check("48 searches, 16 concurrent -> all 200", set(statuses) == {200}, f"{took:.1f}s total")

# ---------------------------------------------------------------- webhooks (a real receiver on this machine)
if "--webhooks" in sys.argv:
    import hashlib
    import hmac
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    received: list[tuple[str, dict, bool]] = []  # (path, body, signature valid)

    class Hook(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            valid = hmac.compare_digest(self.headers.get("X-Webhook-Signature", ""),
                                        hmac.new(b"hook-secret", raw, hashlib.sha256).hexdigest())
            received.append((self.path, json.loads(raw), valid))
            self.send_response(500 if self.path == "/broken" else 204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Hook)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hook = f"http://127.0.0.1:{server.server_port}"
    events = ["document.created", "document.updated", "document.deleted", "indexing.completed", "indexing.failed"]
    good = c.post("/api/v1/webhooks", headers=H, json={"url": hook + "/ok", "event_types": events, "secret": "hook-secret"}).json()
    bad = c.post("/api/v1/webhooks", headers=H, json={"url": hook + "/broken", "event_types": ["indexing.completed"], "secret": "hook-secret"}).json()
    listed = c.get("/api/v1/webhooks", headers=H).json()
    check("webhook list never returns the secret", "hook-secret" not in json.dumps(listed))
    check("webhook bad url -> 422", c.post("/api/v1/webhooks", headers=H, json={"url": "ftp://x", "event_types": events, "secret": "s"}).status_code == 422)

    sid = f"{RUN}-hooked"
    ingest("wiki", sid, f"Webhook flow {RUN}: version one.")
    ingest("wiki", sid, f"Webhook flow {RUN}: version two.")
    c.delete(f"/api/v1/documents/wiki/{sid}", headers=H)
    time.sleep(5)
    ok_events = [b["event_type"] for p, b, _ in received if p == "/ok"]
    check("events created, completed, updated, completed, deleted in order",
          ok_events == ["document.created", "indexing.completed", "document.updated", "indexing.completed", "document.deleted"], str(ok_events))
    check("every delivery has a valid HMAC-SHA256 signature", received and all(v for _, _, v in received))
    check("payload has document_id, timestamp, processing_status", all({"document_id", "timestamp", "processing_status"} <= set(b) for _, b, _ in received))
    time.sleep(40)  # 1 + 2 + 4 + 8 + 16 s of retries
    broken_attempts = sum(1 for p, _, _ in received if p == "/broken")
    health = {s["subscriber_id"]: s["is_healthy"] for s in c.get("/api/v1/webhooks", headers=H).json()}
    check("failing subscriber retried 5 times then marked unhealthy", broken_attempts == 12 and health.get(bad["subscriber_id"]) is False
          and health.get(good["subscriber_id"]) is True, f"{broken_attempts} attempts for 2 events, healthy={health.get(bad['subscriber_id'])}")
    for s in (good, bad):
        c.delete(f"/api/v1/webhooks/{s['subscriber_id']}", headers=H)
    server.shutdown()

# ---------------------------------------------------------------- big document
if "--big" in sys.argv:
    para = "Section {i}. The retention policy for backup set {i} keeps nightly snapshots for {d} days and weekly ones for {w} weeks; restores need a ticket. "
    text = "\n\n".join(para.format(i=i, d=7 + i % 30, w=4 + i % 12) for i in range(10000))
    t0 = time.perf_counter()
    status = ingest("wiki", f"{RUN}-big", f"Big {RUN}\n\n" + text)
    pts = psql(f"select chunk_count from documents where source_document_id='{RUN}-big'")
    check(f"{len(text) // 1024} KB document -> completed", status["status"] == "completed",
          f"{status['status']} in {time.perf_counter() - t0:.0f}s, {pts} parents; {(status.get('error') or '')[:200]}")
    check("big doc: exact section findable", f"{RUN}-big" in top_ids("backup set 7342 retention snapshots", top_k=5))

failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
for n in failed:
    print("  FAILED:", n)
sys.exit(1 if failed else 0)
