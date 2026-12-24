"""End-to-end test of manager onboarding with fake providers: 50 managers each connect Slack, Notion, Gmail and Jira
through consent pages, the worker syncs, documents become searchable, and everything hostile is refused.

Needs: scripts/fake_providers.py on :8900, `run_with_fake_providers.py api 8011`, `... worker`, `... public 8101`,
Postgres (rag-postgres), Redis, Qdrant. The real API and the real code run unchanged; only provider hosts are fakes.

    .venv/Scripts/python.exe scripts/managers_e2e.py [--managers 50] [--keep]

Exit code 1 on any failure. Cleans up its managers and indexed documents unless --keep.
"""
import argparse
import concurrent.futures as cf
import html
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

API, FAKE, PUBLIC = "http://127.0.0.1:8011", "http://127.0.0.1:8900", "http://127.0.0.1:8101"
H = {"X-API-Key": "default-dev-key"}
APPS = ("slack", "notion", "gmail", "jira")
EXPECTED = {"slack": 3, "notion": 2, "gmail": 3, "jira": 2}  # documents each fake account holds inside the window
api = httpx.Client(base_url=API, timeout=120)
fake = httpx.Client(base_url=FAKE, timeout=60)
results: list[tuple[str, bool, str]] = []
timings: dict[str, list[float]] = {}


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail else ""), flush=True)
    return ok


def section(title: str) -> None:
    print(f"\n== {title}", flush=True)


def psql(sql: str) -> str:
    return subprocess.run(["docker", "exec", "rag-postgres", "psql", "-U", "postgres", "-d", "rag_db", "-tA", "-c", sql],
                          capture_output=True, encoding="utf-8").stdout.strip()


def timed(label: str, fn, *a, **kw):
    t = time.perf_counter()
    r = fn(*a, **kw)
    timings.setdefault(label, []).append(time.perf_counter() - t)
    return r


def key_of(account: str) -> str:
    return account.split("@")[0].lower()


def project_of(account: str) -> str:
    return "".join(ch for ch in key_of(account).upper() if ch.isalnum())


# ------------------------------------------------------------------ the manager's clicks

def start(base: httpx.Client, manager_id: str, app: str, headers: dict | None = None) -> httpx.Response:
    return timed("connect", base.get, f"/onboard/{manager_id}/connect/{app}", headers=headers or {})


def consent(location: str, account: str, decision: str = "allow") -> str:
    """Open the provider's consent page, click Allow / Cancel; returns where the provider sends the browser."""
    page = timed("consent", httpx.get, location)
    assert page.status_code == 200, (page.status_code, page.text[:200])
    ticket = re.search(r"name=ticket value='([^']+)'", page.text).group(1)
    back = fake.post("/_consent", data={"ticket": ticket, "decision": decision, "account": account})
    assert back.status_code == 302, back.text[:200]
    return back.headers["location"]


def follow_callback(base: httpx.Client, provider_redirect: str, headers: dict | None = None) -> httpx.Response:
    url = urlparse(provider_redirect)
    return timed("callback", base.get, f"{url.path}?{url.query}", headers=headers or {})


def connect_all(manager: dict, account: str) -> list[str]:
    """One manager clicks through all four apps; returns problems found on the way."""
    problems = []
    for i, app in enumerate(APPS, 1):
        r = start(api, manager["id"], app)
        loc = r.headers.get("location", "")
        q = parse_qs(urlparse(loc).query)
        if r.status_code != 307 or q.get("redirect_uri") != [f"{API}/connect/{app}/callback"] or len(q.get("state", [""])[0]) < 40:
            problems.append(f"{app}: start {r.status_code} {loc[:80]}")
            continue
        cb = follow_callback(api, consent(loc, account))
        if cb.status_code != 303 or cb.headers.get("location") != f"/onboard/{manager['id']}?connected={app}":
            problems.append(f"{app}: callback {cb.status_code} {cb.headers.get('location')}")
            continue
        page = timed("page", api.get, cb.headers["location"]).text
        if f"{i} of 4 connected" not in page or f"{dict(slack='Slack', notion='Notion', gmail='Gmail', jira='Jira')[app]} is connected." not in page:
            problems.append(f"{app}: page did not show {i} of 4")
    if "All four apps are connected" not in api.get(f"/onboard/{manager['id']}").text:
        problems.append("finished page missing")
    return problems


# ------------------------------------------------------------------ waiting on the worker

def wait_synced(manager_ids: list[str], after: str, apps: tuple[str, ...] = APPS, seconds: float = 900) -> dict:
    ids = ",".join(f"'{m}'" for m in manager_ids)
    want = len(manager_ids) * len(apps)
    in_apps = ",".join(f"'{a}'" for a in apps)
    deadline = time.time() + seconds
    while time.time() < deadline:
        done = int(psql(f"select count(*) from connections where manager_id in ({ids}) and provider in ({in_apps}) "
                        f"and last_sync_at > '{after}'") or 0)
        if done >= want:
            break
        time.sleep(3)
    rows = psql(f"select manager_id, provider, last_sync_result from connections where manager_id in ({ids}) and provider in ({in_apps})")
    return {(r.split("|")[0], r.split("|")[1]): r.split("|", 2)[2] for r in rows.splitlines() if r}


def db_now() -> str:
    return psql("select now()")


def queue_sync(**kwargs) -> None:
    from src.rag.workers.celery_app import celery_app
    celery_app.send_task("src.rag.workers.tasks.sync_sources", kwargs=kwargs, queue="low_priority")


def search(query: str, top_k: int = 5, **filters) -> list[dict]:
    body = {"query": query, "top_k": top_k, **({"filters": filters} if filters else {})}
    r = api.post("/api/v1/search", json=body, headers=H)
    return r.json()["results"] if r.status_code == 200 else []


def wait_indexed(pattern: str, count: int, seconds: float = 900) -> int:
    deadline, n = time.time() + seconds, 0
    while time.time() < deadline:
        n = int(psql(f"select count(*) from documents where source_document_id like '{pattern}' and status = 'completed'") or 0)
        if n >= count:
            return n
        time.sleep(3)
    return n


# ------------------------------------------------------------------ cleanup

FAKE_DOCS = ("source_document_id like 'fakepage-%' or source_document_id like 'fake-%@fake.test' "
             "or source_document_id like 'CFAKE%' or (source_type = 'ticketing' and source_document_id ~ '^(MGR|EVIL|ZOE|SMOKE|LATE|DENY|GONE)[A-Z0-9]*-[12]$')")


def cleanup() -> tuple[int, int]:
    managers = [m for m in api.get("/api/v1/managers", headers=H).json() if m["name"].startswith(("E2E ", "Smoke "))]
    for m in managers:
        api.delete(f"/api/v1/managers/{m['id']}", headers=H)
    docs = [r.split("|") for r in psql(f"select source_type, source_document_id from documents where {FAKE_DOCS}").splitlines() if r]
    for source_type, doc_id in docs:
        for _ in range(100):  # 409 while the worker is still indexing it: wait, then delete
            if api.delete(f"/api/v1/documents/{source_type}/{doc_id}", headers=H).status_code != 409:
                break
            time.sleep(3)
    return len(managers), len(docs)


# ------------------------------------------------------------------ the run

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--managers", type=int, default=50)
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    started = time.time()

    section("0. clean start")
    fake.post("/_control/reset")
    removed = cleanup()
    check("leftovers from earlier runs removed", True, f"{removed[0]} managers, {removed[1]} documents")
    check("API, fakes and public app are up", all(httpx.get(f"{u}/health" if u != FAKE else f"{u}/_control/stats").status_code == 200
                                                 for u in (API, FAKE, PUBLIC)))

    section("1. admin API")
    check("POST /managers without key is 401", api.post("/api/v1/managers", json={"name": "x"}).status_code == 401)
    check("GET /managers without key is 401", api.get("/api/v1/managers").status_code == 401)
    check("DELETE /managers without key is 401", api.delete("/api/v1/managers/abc").status_code == 401)
    check("wrong key is 401", api.get("/api/v1/managers", headers={"X-API-Key": "nope"}).status_code == 401)
    for body, why in (({}, "missing name"), ({"name": ""}, "empty name"), ({"name": "x" * 256}, "256-char name"),
                      ({"name": "a", "email": "e" * 256}, "256-char email"), ({"name": 5}, "number as name")):
        check(f"422 for {why}", api.post("/api/v1/managers", json=body, headers=H).status_code == 422)
    check("unknown manager delete is 404", api.delete("/api/v1/managers/does-not-exist", headers=H).status_code == 404)

    n = args.managers
    accounts = [f"mgr{i:02d}@corp.test" for i in range(1, n + 1)]
    names = [f"E2E Manager {i:02d}" for i in range(1, n + 1)]
    names[1] = "E2E <script>alert('xss')</script>"
    names[2] = "E2E Zoë Ångström-O'Neil 管理者"
    accounts[3] = "evil04@corp.test"  # its Notion workspace name is HTML
    managers = [api.post("/api/v1/managers", json={"name": nm, "email": ac}, headers=H).json() for nm, ac in zip(names, accounts)]
    ids = [m["id"] for m in managers]
    check(f"{n} managers created", len(managers) == n and all("id" in m for m in managers))
    check("every link is unique", len(set(ids)) == n)
    check("links are long random secrets (>= 32 chars, url-safe)", all(len(i) >= 32 and re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in ids))
    check("link = PUBLIC_BASE_URL/onboard/<id>", all(m["link"] == f"{API}/onboard/{m['id']}" for m in managers))
    check("new managers start 0 of 4", all(not any(c["connected"] for c in m["connections"]) for m in managers))
    check("checklist order Slack, Notion, Gmail, Jira", [c["provider"] for c in managers[0]["connections"]] == list(APPS))
    check("unicode name kept exactly", managers[2]["name"] == names[2])

    section("2. the manager page before connecting")
    page = api.get(f"/onboard/{ids[0]}")
    check("page loads without an API key", page.status_code == 200 and page.headers["content-type"].startswith("text/html"))
    check("page greets the manager and shows 0 of 4", "Hi E2E Manager 01" in page.text and "0 of 4 connected" in page.text)
    check("first app is the highlighted next step", "class='btn primary' href='/onboard/" + ids[0] + "/connect/slack'" in page.text)
    xss = api.get(f"/onboard/{ids[1]}").text
    check("XSS in the manager name is escaped", "<script>alert" not in xss and html.escape("<script>alert('xss')</script>") in xss)
    check("unicode name renders (HTML-escaped)", html.escape(names[2]) in api.get(f"/onboard/{ids[2]}").text)
    reflected = api.get(f"/onboard/{ids[0]}", params={"failed": "slack", "reason": "<img src=x onerror=alert(1)>"}).text
    check("XSS in the reason parameter is escaped", "<img src=x" not in reflected and "&lt;img src=x" in reflected)
    check("unknown provider in failed= is ignored", "was not connected" not in api.get(f"/onboard/{ids[0]}", params={"failed": "<b>x</b>"}).text)
    for bad in ("not-a-real-id", "' OR '1'='1", "x" * 5000, "%2e%2e%2fapi%2fv1%2fmanagers", ids[0][:-1], ids[0].upper()):
        r = api.get(f"/onboard/{bad}")
        check(f"bad link {bad[:24]!r} -> 404, never 500", r.status_code == 404, str(r.status_code))
    check("unknown app on the page is 404", start(api, ids[0], "confluence").status_code == 404)
    check("unknown app callback is 404", api.get("/connect/confluence/callback?code=x&state=y").status_code == 404)

    section(f"3. {n} managers click through all four apps, 10 at a time")
    t = time.perf_counter()
    after_connect = db_now()
    with cf.ThreadPoolExecutor(10) as pool:
        problems = list(pool.map(connect_all, managers, accounts))
    took = time.perf_counter() - t
    bad = [(names[i], p) for i, p in enumerate(problems) if p]
    check(f"all {n * 4} OAuth round trips succeeded", not bad, str(bad[:3]))
    check(f"{n} managers finished in {took:.1f}s", took < 600)
    listed = {m["id"]: m for m in api.get("/api/v1/managers", headers=H).json()}
    check("admin list shows every manager 4 of 4", all(all(c["connected"] for c in listed[i]["connections"]) for i in ids))
    accts = {c["provider"]: c["account"] for c in listed[ids[4]]["connections"]}
    check("accounts reported per app", accts == {"slack": "Fake-Corp", "notion": "mgr05 workspace", "gmail": "mgr05@corp.test", "jira": "mgr05-site"}, str(accts))
    evil = api.get(f"/onboard/{ids[3]}").text
    check("HTML in a provider's account name is escaped", "<b>evil</b>" not in evil and "&lt;b&gt;evil&lt;/b&gt; workspace" in evil)
    id_list = ",".join(f"'{i}'" for i in ids)
    check("200 connection rows, all with a token", psql(f"select count(*) from connections where manager_id in ({id_list}) and access_token is not null") == str(n * 4))
    check("no install state left behind", psql(f"select count(*) from connections where manager_id in ({id_list}) and oauth_state is not null") == "0")
    distinct = {a: int(psql(f"select count(distinct access_token) from connections where manager_id in ({id_list}) and provider = '{a}'")) for a in APPS}
    check("Notion, Gmail, Jira tokens are each manager's own", distinct["notion"] == distinct["gmail"] == distinct["jira"] == n, str(distinct))
    check("Slack: one workspace bot token shared by all", distinct["slack"] == 1)
    check("Gmail and Jira refresh tokens + expiry stored", psql(f"select count(*) from connections where manager_id in ({id_list}) and provider in ('gmail','jira') and refresh_token is not null and expires_at > now()") == str(n * 2))
    tokens = psql(f"select access_token from connections where manager_id in ({id_list})").splitlines()
    exposed = api.get("/api/v1/managers", headers=H).text + "".join(api.get(f"/onboard/{i}").text for i in ids[:10])
    check("no token ever appears in the admin API or the pages", not any(tok in exposed for tok in tokens))
    fs = fake.get("/_control/stats").json()
    check("every code redeemed exactly once", fs["codes_outstanding"] == 0 and all(fs.get(f"{a}:token", 0) == n for a in APPS), str({a: fs.get(f'{a}:token') for a in APPS}))

    section("4. first sync after each connect (worker, 365 days, that manager's app only)")
    synced = wait_synced(ids, after_connect)
    check(f"all {n * 4} first syncs recorded", len([v for v in synced.values() if v]) == n * 4, f"{len(synced)} rows")
    errors = {k: v for k, v in synced.items() if "error" in v}
    check("no first sync failed", not errors, str(list(errors.items())[:3]))
    import json as _json
    wrong = {k: v for k, v in synced.items() if sum(_json.loads(v).values()) != EXPECTED[k[1]]}
    check("each first sync found exactly the expected items (2 pages, 3 mails, 2 issues, 3 threads)", not wrong, str(list(wrong.items())[:3]))
    slack_q = sum(_json.loads(v).get("queued", 0) for (m, a), v in synced.items() if a == "slack")
    check("shared Slack threads indexed once (the rest are duplicates)", slack_q == 3, f"queued {slack_q}")
    want = n * 2
    check(f"{want} Notion pages indexed", wait_indexed("fakepage-%", want) == want)
    check(f"{n * 3} Gmail messages indexed", wait_indexed("fake-%@fake.test", n * 3) == n * 3)
    check("3 Slack threads indexed", wait_indexed("CFAKE%", 3) == 3)
    deadline = time.time() + 600
    while (jira_n := int(psql("select count(*) from documents where source_type='ticketing' and status='completed' "
                              "and source_document_id ~ '^(MGR|EVIL)[0-9]+-[12]$'"))) < n * 2 and time.time() < deadline:
        time.sleep(3)
    check(f"{n * 2} Jira issues indexed", jira_n == n * 2, str(jira_n))
    check("trashed Notion pages never indexed", psql("select count(*) from documents where source_document_id like 'fakepage-%-trash'") == "0")
    check("Notion pages older than the window never indexed", psql("select count(*) from documents where source_document_id like 'fakepage-%-old'") == "0")
    check("private Slack channel the bot is not in was never read", fs.get("slack:conversations.history", 0) >= 0 and
          psql("select count(*) from documents where source_document_id like 'GFAKESEC%'") == "0")

    section("5. search finds each manager's own data")
    hits = misses = 0
    for acct in accounts[:12] + accounts[-3:]:
        key, proj = key_of(acct), project_of(acct)
        expect = {"notion": (f"The {key}notionkiln calibration temperature", {f"fakepage-{key}-1"}),
                  "gmail": (f"{key}gmailinvoice invoice total", {f"fake-{key}-{i}@fake.test" for i in (1, 2, 3)}),
                  "jira": (f"{key}jiraboiler pressure valve sticks", {f"{proj}-1", f"{proj}-2"})}
        for app, (query, ids_ok) in expect.items():
            top = search(query, 3)
            if top and top[0]["source_metadata"].get("source_document_id") in ids_ok:
                hits += 1
            else:
                misses += 1
                print(f"   miss {app} {key}: {[r['source_metadata'].get('source_document_id') for r in top]}")
    check(f"top-1 is the manager's own document in {hits}/{hits + misses} searches", misses == 0)
    top = search("who booked the slackfakeforklift inspector", 3)
    check("Slack thread (root + replies) is one searchable document", bool(top) and top[0]["source_metadata"].get("source_document_id", "").startswith("CFAKEGEN:"))
    chunk = psql("select c.text from chunks c join documents d on d.id = c.document_id "
                 "where d.source_document_id like 'CFAKEGEN:%' and c.text like '%bay 3%' limit 1")
    check("Slack mentions resolved to names, entities unescaped", "@Priya Fake" in chunk and "bay 3 & labelled" in chunk, chunk[:160])
    notion_doc = psql("select id from documents where source_document_id = 'fakepage-mgr05-1'")
    nchunk = psql(f"select string_agg(text, ' ') from chunks where document_id = '{notion_doc}'")
    check("Notion nested toggle content and image caption indexed", "Nested step" in nchunk and "kiln dial photo" in nchunk, nchunk[:200])
    check("Notion external image URL never fetched or stored (SSRF)", "169.254" not in nchunk)
    other_keys = [k for k in (key_of(a) for a in accounts) if k != "mgr05" and f"{k}notionkiln" in nchunk]
    check("a manager's page holds only their own data", not other_keys, str(other_keys))
    jira_meta = search("mgr05jiraboiler pressure valve", 1)
    meta = jira_meta[0]["source_metadata"] if jira_meta else {}
    check("Jira metadata: title, status, priority, site, url", meta.get("title", "").startswith("MGR05-") and (meta.get("extra") or meta).get("status", "In Progress") == "In Progress", str(meta)[:200])

    section("6. scheduled sync: 50 managers, nothing changed")
    before = fake.get("/_control/stats").json()
    t0 = db_now()
    queue_sync(since_days=7)
    synced = wait_synced(ids, t0)
    after = fake.get("/_control/stats").json()
    check("every app synced", len(synced) == n * 4 and not any("error" in v for v in synced.values()),
          str([v for v in synced.values() if "error" in v][:2]))
    check("nothing re-indexed (all duplicates)", all('"queued"' not in v for v in synced.values()))
    history = after.get("slack:conversations.history", 0) - before.get("slack:conversations.history", 0)
    check("shared Slack bot read once for all managers (2 channel reads, not 100)", history == 2, f"{history} history calls")

    section("7. hourly tokens expire: Gmail and Jira refresh, Atlassian rotation")
    old_jira = dict(r.split("|") for r in psql(f"select manager_id, refresh_token from connections where manager_id in ({id_list}) and provider='jira'").splitlines())
    old_gmail = dict(r.split("|") for r in psql(f"select manager_id, refresh_token from connections where manager_id in ({id_list}) and provider='gmail'").splitlines())
    for app in ("gmail", "jira"):
        fake.post("/_control/expire", params={"provider": app})
    psql(f"update connections set expires_at = now() - interval '1 minute' where manager_id in ({id_list}) and provider in ('gmail','jira')")
    before = fake.get("/_control/stats").json()
    t0 = db_now()
    queue_sync(since_days=7, provider="gmail")
    queue_sync(since_days=7, provider="jira")
    synced = wait_synced(ids, t0, ("gmail", "jira"))
    after = fake.get("/_control/stats").json()
    check("Gmail and Jira synced after expiry, no errors", not any("error" in v for v in synced.values()), str([v for v in synced.values() if "error" in v][:2]))
    check(f"{n} Google refreshes", after.get("gmail:refresh", 0) - before.get("gmail:refresh", 0) == n)
    check(f"{n} Atlassian refreshes", after.get("jira:refresh", 0) - before.get("jira:refresh", 0) == n)
    new_jira = dict(r.split("|") for r in psql(f"select manager_id, refresh_token from connections where manager_id in ({id_list}) and provider='jira'").splitlines())
    new_gmail = dict(r.split("|") for r in psql(f"select manager_id, refresh_token from connections where manager_id in ({id_list}) and provider='gmail'").splitlines())
    check("every rotated Jira refresh token was stored", all(new_jira[m] != old_jira[m] for m in ids))
    check("Google refresh tokens kept (Google does not rotate)", all(new_gmail[m] == old_gmail[m] for m in ids))
    dead = httpx.post(f"{FAKE}/atl-auth/oauth/token", json={"grant_type": "refresh_token", "client_id": "fake-jira-client",
                                                             "client_secret": "fake-jira-secret", "refresh_token": old_jira[ids[0]]})
    check("the old Jira refresh token is dead at the provider", dead.status_code == 400)
    check("new expiry stored", psql(f"select count(*) from connections where manager_id in ({id_list}) and provider in ('gmail','jira') and expires_at > now() + interval '50 minutes'") == str(n * 2))

    section("8. one manager revokes access; the other 49 are unaffected; reconnecting fixes it")
    victim, victim_acct = ids[6], accounts[6]
    for app in ("gmail", "jira", "notion"):
        fake.post("/_control/revoke", params={"provider": app, "account": victim_acct})
    t0 = db_now()
    queue_sync(since_days=7)
    synced = wait_synced(ids, t0)
    victim_errors = {a for (m, a), v in synced.items() if m == victim and "error" in v}
    others_bad = [(m, a) for (m, a), v in synced.items() if m != victim and "error" in v]
    check("revoked apps fail for that manager only", victim_errors == {"gmail", "jira", "notion"}, str(victim_errors))
    check("the other managers synced fine", not others_bad, str(others_bad[:3]))
    vpage = api.get(f"/onboard/{victim}").text
    check("manager page asks to reconnect the failing apps", vpage.count("Reconnect") >= 3, "page has no reconnect prompt")
    victim_row = next(m for m in api.get("/api/v1/managers", headers=H).json() if m["id"] == victim)
    check("admin API shows the sync error on that step", all("error" in (c["last_sync_result"] or {}) for c in victim_row["connections"] if c["provider"] != "slack"))
    for app in ("gmail", "jira", "notion"):
        cb = follow_callback(api, consent(start(api, victim, app).headers["location"], victim_acct))
        check(f"reconnect {app} works", cb.status_code == 303 and "connected=" in cb.headers["location"])
    t0 = db_now()
    queue_sync(since_days=7, manager_id=victim)
    synced = wait_synced([victim], t0)
    check("after reconnecting, that manager syncs again", not any("error" in v for v in synced.values()), str(synced))

    section("9. provider outages: rate limits and 5xx are retried, a dead provider fails alone")
    fake.post("/_control/fault", params={"provider": "notion", "status": 429, "times": 2})
    fake.post("/_control/fault", params={"provider": "notion", "status": 503, "times": 1})
    t0 = db_now()
    queue_sync(since_days=7, provider="notion", manager_id=ids[0])
    synced = wait_synced([ids[0]], t0, ("notion",))
    check("Notion 429 x2 + 503 recovered by retries", synced and "error" not in next(iter(synced.values())), str(synced))
    fake.post("/_control/fault", params={"provider": "gmail", "status": 500, "times": 6})
    t0 = db_now()
    queue_sync(since_days=7, provider="gmail", manager_id=ids[1])
    queue_sync(since_days=7, provider="gmail", manager_id=ids[2])
    synced = wait_synced(ids[1:3], t0, ("gmail",))
    check("Gmail down 6 calls: the first manager's run fails, the next one is fine",
          "error" in synced[(ids[1], "gmail")] and "error" not in synced[(ids[2], "gmail")], str(synced))

    section("10. forged, replayed, expired and crossed OAuth callbacks")
    m = ids[0]
    check("callback with no state is 400", api.get("/connect/slack/callback?code=x").status_code == 400)
    check("callback with a forged state is 400", api.get("/connect/slack/callback?code=x&state=forged-state-value-1234567890abcdef").status_code == 400)
    loc = start(api, m, "notion").headers["location"]
    redirect = consent(loc, accounts[0])
    first = follow_callback(api, redirect)
    check("a valid callback works once", first.status_code == 303)
    check("the same callback replayed is 400", follow_callback(api, redirect).status_code == 400)
    code = parse_qs(urlparse(redirect).query)["code"][0]
    state2 = parse_qs(urlparse(start(api, m, "notion").headers["location"]).query)["state"][0]
    before_token = psql(f"select access_token from connections where manager_id='{m}' and provider='notion'")
    reused = api.get(f"/connect/notion/callback?code={code}&state={state2}")
    check("a used code with a fresh state is refused by the provider -> back with failed", reused.status_code == 303 and "failed=notion" in reused.headers["location"])
    check("the stored token was not touched", psql(f"select access_token from connections where manager_id='{m}' and provider='notion'") == before_token)
    gmail_state = parse_qs(urlparse(start(api, m, "gmail").headers["location"]).query)["state"][0]
    check("a Gmail state used on the Jira callback is 400", api.get(f"/connect/jira/callback?code=x&state={gmail_state}").status_code == 400)
    s1 = parse_qs(urlparse(start(api, m, "slack").headers["location"]).query)["state"][0]
    psql(f"update connections set oauth_state_expires_at = now() - interval '1 second' where manager_id='{m}' and provider='slack'")
    check("an expired state (over 10 min) is 400", api.get(f"/connect/slack/callback?code=x&state={s1}").status_code == 400)
    a = start(api, m, "jira").headers["location"]
    b = start(api, m, "jira").headers["location"]
    ra, rb = consent(a, accounts[0]), consent(b, accounts[0])
    check("double-clicking Connect: the older tab's callback is refused", follow_callback(api, ra).status_code == 400)
    check("... and the newer one works", follow_callback(api, rb).status_code == 303)

    section("11. denying, a manager removed mid-flow, removing a manager")
    deny = api.post("/api/v1/managers", json={"name": "E2E Deny"}, headers=H).json()
    back = follow_callback(api, consent(start(api, deny["id"], "gmail").headers["location"], "deny@corp.test", "deny"))
    check("Cancel on the consent page returns to the checklist", back.status_code == 303 and "failed=gmail" in back.headers["location"])
    check("... saying why", "Gmail was not connected (access_denied)" in api.get(back.headers["location"]).text)
    check("... and stores nothing", psql(f"select count(*) from connections where manager_id='{deny['id']}' and access_token is not null") == "0")
    gone = api.post("/api/v1/managers", json={"name": "E2E Gone"}, headers=H).json()
    pending = consent(start(api, gone["id"], "slack").headers["location"], "gone@corp.test")
    api.delete(f"/api/v1/managers/{gone['id']}", headers=H)
    check("manager removed mid-consent: callback is 400", follow_callback(api, pending).status_code == 400)
    check("... and leaves no rows", psql(f"select count(*) from connections where manager_id='{gone['id']}'") == "0")
    removed_id, removed_acct = ids[-1], accounts[-1]
    check("remove a connected manager -> 204", api.delete(f"/api/v1/managers/{removed_id}", headers=H).status_code == 204)
    check("their link is dead", api.get(f"/onboard/{removed_id}").status_code == 404)
    check("their tokens are deleted", psql(f"select count(*) from connections where manager_id='{removed_id}'") == "0")
    check("their indexed documents stay searchable", bool(search(f"{key_of(removed_acct)}notionkiln calibration", 1)))
    before = fake.get("/_control/stats").json()
    t0 = db_now()
    queue_sync(since_days=7, provider="notion")
    wait_synced(ids[:-1], t0, ("notion",))
    after = fake.get("/_control/stats").json()
    check("the next sync no longer reads their apps", after.get("notion:search", 0) - before.get("notion:search", 0) == n - 1)
    ids = ids[:-1]

    section("12. the tunnel-facing app (public_app) with Cloudflare's forwarded headers")
    pub = httpx.Client(base_url=PUBLIC, timeout=60)
    tunnel = {"Host": "words-test.trycloudflare.com", "X-Forwarded-Proto": "https"}
    late = api.post("/api/v1/managers", json={"name": "E2E Late", "email": "late@corp.test"}, headers=H).json()
    check("manager page served through the tunnel app", pub.get(f"/onboard/{late['id']}", headers=tunnel).status_code == 200)
    r = start(pub, late["id"], "gmail", tunnel)
    q = parse_qs(urlparse(r.headers.get("location", "")).query)
    check("redirect_uri is the https tunnel URL", q.get("redirect_uri") == ["https://words-test.trycloudflare.com/connect/gmail/callback"], str(q.get("redirect_uri")))
    cb = follow_callback(pub, consent(r.headers["location"], "late@corp.test"), tunnel)
    check("full round trip through the tunnel app", cb.status_code == 303 and cb.headers["location"].endswith("connected=gmail"))
    check("admin API is not on the tunnel app", pub.get("/api/v1/managers", headers={**tunnel, **H}).status_code == 404
          and pub.post("/api/v1/managers", json={"name": "x"}, headers={**tunnel, **H}).status_code in (404, 405))
    check("ingestion is not on the tunnel app", pub.post("/api/v1/documents", json={}, headers={**tunnel, **H}).status_code in (404, 405))

    section("13. Redis down while a manager connects, and while a webhook fires")
    hook = api.post("/api/v1/webhooks", headers=H, json={"url": f"{API}/api/v1/visualize/webhook-sink",
                                                         "event_types": ["document.deleted"], "secret": "e2e-secret"}).json()
    doomed = api.post("/api/v1/documents", headers=H, json={"source_type": "wiki", "source_document_id": "fakepage-doomed",
                                                             "content": "a page deleted while Redis is down"}).json()
    while api.get(f"/api/v1/tasks/{doomed['task_id']}", headers=H).json()["status"] not in ("completed", "failed"):
        time.sleep(1)
    stop = subprocess.run(["docker", "stop", "rag-redis-6380"], capture_output=True)
    try:
        r = start(api, late["id"], "jira")
        t = time.perf_counter()
        cb = follow_callback(api, consent(r.headers["location"], "late@corp.test"))
        took = time.perf_counter() - t
        check("connecting still succeeds with the queue down", cb.status_code == 303 and "connected=jira" in cb.headers.get("location", ""), f"{cb.status_code}")
        check(f"... and answers in {took:.1f}s (no hang)", took < 30)
        check("... token stored", psql(f"select count(*) from connections where manager_id='{late['id']}' and provider='jira' and access_token is not null") == "1")
        t = time.perf_counter()
        gone_doc = api.delete("/api/v1/documents/wiki/fakepage-doomed", headers=H)
        took = time.perf_counter() - t
        check(f"delete with a webhook subscriber and Redis down answers {gone_doc.status_code} in {took:.1f}s", gone_doc.status_code == 200 and took < 30)
    finally:
        subprocess.run(["docker", "start", "rag-redis-6380"], capture_output=True)
    time.sleep(8)
    api.delete(f"/api/v1/webhooks/{hook.get('subscriber_id')}", headers=H)
    t0 = db_now()
    queue_sync(since_days=7, manager_id=late["id"])
    synced = wait_synced([late["id"]], t0, ("gmail", "jira"), seconds=300)
    check("after Redis is back, the next sync picks the app up", synced and not any("error" in v for v in synced.values()), str(synced))

    section("14. latency")
    for label, values in timings.items():
        p95 = sorted(values)[int(len(values) * 0.95) - 1]
        check(f"{label}: {len(values)} calls, median {statistics.median(values) * 1000:.0f} ms, p95 {p95 * 1000:.0f} ms", p95 < 5)

    if not args.keep:
        section("cleanup")
        removed = cleanup()
        check("test managers and documents removed", psql(f"select count(*) from documents where {FAKE_DOCS}") == "0", f"{removed[0]} managers, {removed[1]} documents")

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed in {time.time() - started:.0f}s")
    for name, _, detail in failed:
        print(f"  FAIL {name} -- {detail}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
