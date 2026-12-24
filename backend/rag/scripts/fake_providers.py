"""Local stand-ins for Slack, Notion, Google (Gmail) and Atlassian (Jira): consent pages, OAuth token endpoints and the
data APIs the connectors call, strict the way the real ones are. Test only (scripts/managers_e2e.py).

    .venv/Scripts/python.exe -m uvicorn scripts.fake_providers:app --port 8900

Strictness copied from the real providers: unknown client_id or unregistered redirect_uri -> error page, codes are
single use and bound to client + redirect_uri, wrong client secret -> invalid_client, APIs need a live Bearer token,
Google/Atlassian access tokens expire, Atlassian rotates refresh tokens (the old one dies). One Slack workspace
("Fake-Corp") answers every install with the same bot token, like real Slack. Each account (e.g. mgr07@corp.test) has
its own Notion pages, Gmail messages and Jira issues carrying unique words: <key>notionkiln, <key>gmailinvoice,
<key>jiraboiler. /_control/* lets the test expire, revoke, break and count.
"""
import base64
import html
import os
import secrets
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

app = FastAPI(title="Fake providers")

PROVIDERS = ("slack", "notion", "gmail", "jira")
CLIENTS = {p: (f"fake-{p}-client", f"fake-{p}-secret") for p in PROVIDERS}
REDIRECT_BASES = os.environ.get("FAKE_REDIRECT_BASES", "http://127.0.0.1:8011").split(",")
SCOPES = {"slack": {"channels:history", "channels:read", "channels:join", "groups:history", "groups:read", "files:read", "users:read"},
          "gmail": {"https://www.googleapis.com/auth/gmail.readonly"},
          "jira": {"read:jira-work", "read:jira-user", "offline_access"}, "notion": set()}
SLACK_BOT = "xoxb-fake-corp-bot"

pending: dict[str, dict] = {}  # consent ticket -> authorize request
codes: dict[str, dict] = {}  # code -> {provider, client_id, redirect_uri, account, expires}
access: dict[str, dict] = {}  # access token -> {provider, account, expires}
refresh_tokens: dict[str, dict] = {}  # refresh token -> {provider, account}
revoked: set[tuple[str, str]] = set()
faults: dict[str, list[int]] = {}  # provider -> status codes to answer next (429 / 500), one per call
stats: Counter = Counter()


def _now() -> float:
    return time.time()


def _key(account: str) -> str:
    return account.split("@")[0].lower()


_BOOT = datetime.now(timezone.utc)  # fixed, like real data: re-reading an unchanged item gives identical content


def _iso(days_ago: float) -> str:
    return (_BOOT - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


# ------------------------------------------------------------------ consent pages (what the manager's browser sees)

def _consent(provider: str, request: Request, client_id: str, redirect_uri: str, state: str, scope: str = "") -> HTMLResponse:
    stats[(provider, "authorize")] += 1
    if client_id != CLIENTS[provider][0]:
        return HTMLResponse(f"<h1>{provider}: invalid client_id</h1>", 400)
    if redirect_uri not in [f"{b}/connect/{provider}/callback" for b in REDIRECT_BASES]:
        return HTMLResponse(f"<h1>{provider}: redirect_uri did not match any registered URL</h1>", 400)
    asked = set(scope.replace(",", " ").split())
    if asked != SCOPES[provider] and provider != "notion":
        return HTMLResponse(f"<h1>{provider}: unexpected scopes {sorted(asked)}</h1>", 400)
    ticket = secrets.token_urlsafe(12)
    pending[ticket] = {"provider": provider, "client_id": client_id, "redirect_uri": redirect_uri, "state": state,
                       "query": dict(request.query_params)}
    return HTMLResponse(
        f"<!doctype html><title>Fake {provider} consent</title><h1>Fake {provider.capitalize()}</h1>"
        f"<p>The app <b>Company knowledge search</b> wants to read: {html.escape(', '.join(sorted(asked)) or 'pages you pick')}</p>"
        f"<form action='/_consent' method=post><input type=hidden name=ticket value='{ticket}'>"
        f"<label>Signed in as <input name=account value='mgr01@corp.test'></label>"
        f"<button name=decision value=allow id=allow>Allow</button> <button name=decision value=deny id=deny>Cancel</button></form>")


@app.get("/slack/oauth/v2/authorize")
def slack_authorize(request: Request, client_id: str = "", redirect_uri: str = "", state: str = "", scope: str = ""):
    return _consent("slack", request, client_id, redirect_uri, state, scope)


@app.get("/notion/v1/oauth/authorize")
def notion_authorize(request: Request, client_id: str = "", redirect_uri: str = "", state: str = "", owner: str = ""):
    if owner != "user":
        return HTMLResponse("<h1>notion: owner must be user</h1>", 400)
    return _consent("notion", request, client_id, redirect_uri, state)


@app.get("/google-accounts/o/oauth2/v2/auth")
def google_authorize(request: Request, client_id: str = "", redirect_uri: str = "", state: str = "", scope: str = "",
                     access_type: str = "", prompt: str = ""):
    if access_type != "offline" or prompt != "consent":
        return HTMLResponse("<h1>google: no refresh token would be issued</h1>", 400)
    return _consent("gmail", request, client_id, redirect_uri, state, scope)


@app.get("/atl-auth/authorize")
def atlassian_authorize(request: Request, client_id: str = "", redirect_uri: str = "", state: str = "", scope: str = "",
                        audience: str = ""):
    if audience != "api.atlassian.com":
        return HTMLResponse("<h1>atlassian: bad audience</h1>", 400)
    return _consent("jira", request, client_id, redirect_uri, state, scope)


@app.api_route("/_consent", methods=["GET", "POST"])
async def consent_decision(request: Request):
    form = dict(await request.form()) if request.method == "POST" else dict(request.query_params)
    req = pending.pop(form.get("ticket", ""), None)
    if req is None:
        return HTMLResponse("<h1>consent expired</h1>", 400)
    if form.get("decision") != "allow":
        return RedirectResponse(f"{req['redirect_uri']}?{urlencode({'error': 'access_denied', 'state': req['state']})}", 302)
    code = secrets.token_urlsafe(16)
    codes[code] = {**req, "account": form.get("account") or "mgr01@corp.test", "expires": _now() + 600}
    revoked.discard((req["provider"], codes[code]["account"]))  # consenting again restores access, as on the real sites
    return RedirectResponse(f"{req['redirect_uri']}?{urlencode({'code': code, 'state': req['state']})}", 302)


# ------------------------------------------------------------------ token endpoints

def _redeem(provider: str, code: str, client_id: str, client_secret: str, redirect_uri: str) -> dict | str:
    """The code's grant, or the OAuth error name. A code works once, for its own client and redirect_uri."""
    if (client_id, client_secret) != CLIENTS[provider]:
        return "invalid_client"
    grant = codes.pop(code, None)
    if grant is None or grant["provider"] != provider or grant["expires"] < _now():
        return "invalid_grant"
    if grant["client_id"] != client_id or grant["redirect_uri"] != redirect_uri:
        return "redirect_uri_mismatch"
    return grant


def _issue(provider: str, account: str, lifetime: int | None, with_refresh: bool) -> dict:
    token = secrets.token_urlsafe(24)
    access[token] = {"provider": provider, "account": account, "expires": _now() + lifetime if lifetime else None}
    body = {"access_token": token, "token_type": "Bearer"}
    if lifetime:
        body["expires_in"] = lifetime
    if with_refresh:
        rt = secrets.token_urlsafe(24)
        refresh_tokens[rt] = {"provider": provider, "account": account}
        body["refresh_token"] = rt
    return body


@app.post("/slack/api/oauth.v2.access")
def slack_token(code: str = Form(""), redirect_uri: str = Form(""), client_id: str = Form(""), client_secret: str = Form("")):
    stats[("slack", "token")] += 1
    grant = _redeem("slack", code, client_id, client_secret, redirect_uri)
    if isinstance(grant, str):
        return {"ok": False, "error": grant}
    access[SLACK_BOT] = {"provider": "slack", "account": "workspace", "expires": None}  # one bot per workspace
    return {"ok": True, "access_token": SLACK_BOT, "token_type": "bot", "team": {"id": "TFAKE", "name": "Fake-Corp"}}


@app.post("/notion/v1/oauth/token")
async def notion_token(request: Request):
    stats[("notion", "token")] += 1
    try:
        client_id, client_secret = base64.b64decode(request.headers.get("authorization", "")[6:]).decode().split(":", 1)
    except ValueError:
        return JSONResponse({"error": "invalid_client"}, 401)
    body = await request.json()
    grant = _redeem("notion", body.get("code", ""), client_id, client_secret, body.get("redirect_uri", ""))
    if isinstance(grant, str):
        return JSONResponse({"error": grant}, 400)
    key = _key(grant["account"])
    workspace = "<b>evil</b> workspace" if "evil" in key else f"{key} workspace"
    return {**_issue("notion", grant["account"], None, False), "workspace_name": workspace, "owner": {"type": "user"}}


def _refresh(provider: str, refresh_token: str, client_id: str, client_secret: str, rotate: bool, lifetime: int):
    if (client_id, client_secret) != CLIENTS[provider]:
        return JSONResponse({"error": "invalid_client"}, 401)
    held = refresh_tokens.get(refresh_token)
    if held is None or held["provider"] != provider or (provider, held["account"]) in revoked:
        return JSONResponse({"error": "invalid_grant", "error_description": "refresh token revoked or unknown"}, 400)
    stats[(provider, "refresh")] += 1
    if rotate:  # Atlassian: the old refresh token stops working
        del refresh_tokens[refresh_token]
    body = _issue(provider, held["account"], lifetime, rotate)
    return body


@app.post("/google-oauth/token")
def google_token(grant_type: str = Form(""), code: str = Form(""), client_id: str = Form(""), client_secret: str = Form(""),
                 redirect_uri: str = Form(""), refresh_token: str = Form("")):
    stats[("gmail", "token")] += 1
    if grant_type == "refresh_token":
        return _refresh("gmail", refresh_token, client_id, client_secret, rotate=False, lifetime=3600)
    grant = _redeem("gmail", code, client_id, client_secret, redirect_uri)
    if isinstance(grant, str):
        return JSONResponse({"error": grant}, 400)
    return _issue("gmail", grant["account"], 3600, True)


@app.post("/atl-auth/oauth/token")
async def atlassian_token(request: Request):
    stats[("jira", "token")] += 1
    body = await request.json()
    if body.get("grant_type") == "refresh_token":
        return _refresh("jira", body.get("refresh_token", ""), body.get("client_id", ""), body.get("client_secret", ""),
                        rotate=True, lifetime=3600)
    grant = _redeem("jira", body.get("code", ""), body.get("client_id", ""), body.get("client_secret", ""), body.get("redirect_uri", ""))
    if isinstance(grant, str):
        return JSONResponse({"error": grant}, 403)
    return _issue("jira", grant["account"], 3600, True)


# ------------------------------------------------------------------ data APIs

def _caller(provider: str, request: Request) -> str | JSONResponse:
    """The account behind the Bearer token, or the provider's own 401 / injected fault."""
    if faults.get(provider):
        status = faults[provider].pop(0)
        headers = {"Retry-After": "1"} if status == 429 else {}
        return JSONResponse({"message": "injected fault"}, status, headers=headers)
    token = request.headers.get("authorization", "")[7:]
    held = access.get(token)
    if held is None or held["provider"] != provider or (provider, held["account"]) in revoked:
        return JSONResponse({"message": "invalid or revoked token", "code": "unauthorized"}, 401)
    if held["expires"] and held["expires"] < _now():
        return JSONResponse({"message": "token expired", "code": "unauthorized"}, 401)
    return held["account"]


# Slack: one workspace, two public channels (one the bot is not in yet), one private channel the bot was never invited to.
_SLACK_CHANNELS = [{"id": "CFAKEGEN", "name": "general", "is_private": False, "is_member": False},
                   {"id": "CFAKEOPS", "name": "ops", "is_private": False, "is_member": True},
                   {"id": "GFAKESEC", "name": "secret-hr", "is_private": True, "is_member": False}]
_joined: set[str] = set()


def _slack_ts(hours_ago: float) -> str:
    return f"{time.time() - hours_ago * 3600:.6f}"


_T0 = {"root": _slack_ts(30), "r1": _slack_ts(29), "r2": _slack_ts(28), "solo": _slack_ts(5), "ops": _slack_ts(10),
       "old": f"{time.time() - 400 * 86400:.6f}"}


@app.get("/slack/api/{method}")
def slack_api(method: str, request: Request):
    stats[("slack", method)] += 1
    who = _caller("slack", request)
    if isinstance(who, JSONResponse):
        return {"ok": False, "error": "invalid_auth"} if who.status_code == 401 else who
    q = request.query_params
    if method == "conversations.list":
        return {"ok": True, "channels": [{**c, "is_member": c["is_member"] or c["id"] in _joined} for c in _SLACK_CHANNELS]}
    if method == "conversations.join":
        if q.get("channel") == "GFAKESEC":
            return {"ok": False, "error": "method_not_supported_for_channel_type"}
        _joined.add(q.get("channel"))
        return {"ok": True}
    if method == "conversations.history":
        channel = q.get("channel")
        if channel == "GFAKESEC" or (channel == "CFAKEGEN" and channel not in _joined):
            return {"ok": False, "error": "not_in_channel"}
        oldest = float(q.get("oldest") or 0)
        msgs = {"CFAKEGEN": [
            {"ts": _T0["root"], "user": "UFAKE1", "text": "Forklift slackfakeforklift inspection is due Friday", "reply_count": 2, "thread_ts": _T0["root"]},
            {"ts": _T0["solo"], "user": "UFAKE2", "text": "<@UFAKE1> the slackfakeforklift battery charger is in bay 3 &amp; labelled"},
            {"ts": _T0["old"], "user": "UFAKE2", "text": "ancient message that must stay outside the window"},
            {"ts": _T0["solo"] + "1", "subtype": "channel_join", "user": "UBOT", "text": "joined"}],
            "CFAKEOPS": [{"ts": _T0["ops"], "user": "UFAKE2", "text": "Ops standup: slackfakeconveyor belt 4 replaced"}]}[channel]
        return {"ok": True, "messages": [m for m in msgs if float(m["ts"]) >= oldest], "has_more": False}
    if method == "conversations.replies":
        return {"ok": True, "messages": [
            {"ts": _T0["root"], "user": "UFAKE1", "text": "Forklift slackfakeforklift inspection is due Friday", "thread_ts": _T0["root"]},
            {"ts": _T0["r1"], "user": "UFAKE2", "text": "Booked the slackfakeforklift inspector for 10am", "thread_ts": _T0["root"]},
            {"ts": _T0["r2"], "user": "UFAKE1", "text": "Thanks, confirmed", "thread_ts": _T0["root"]}]}
    if method == "users.info":
        names = {"UFAKE1": "Priya Fake", "UFAKE2": "Arjun Fake"}
        return {"ok": True, "user": {"id": q.get("user"), "real_name": names.get(q.get("user"), "Someone")}}
    return {"ok": False, "error": "unknown_method"}


def _notion_pages(key: str) -> list[dict]:
    def page(pid: str, title: str, edited_days: float, **extra) -> dict:
        return {"object": "page", "id": pid, "last_edited_time": _iso(edited_days), "url": f"https://notion.so/{pid}",
                "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}}, **extra}
    return [page(f"fakepage-{key}-1", f"{key} kiln SOP", 1), page(f"fakepage-{key}-2", f"{key} shift handover", 2),
            page(f"fakepage-{key}-trash", f"{key} deleted draft", 3, in_trash=True),
            page(f"fakepage-{key}-old", f"{key} old page", 500)]


@app.post("/notion/v1/search")
async def notion_search(request: Request):
    stats[("notion", "search")] += 1
    who = _caller("notion", request)
    if isinstance(who, JSONResponse):
        return who
    return {"object": "list", "results": _notion_pages(_key(who)), "has_more": False, "next_cursor": None}


def _rt(text: str) -> list[dict]:
    return [{"plain_text": text}]


@app.get("/notion/v1/blocks/{block_id}/children")
def notion_blocks(block_id: str, request: Request):
    stats[("notion", "blocks")] += 1
    who = _caller("notion", request)
    if isinstance(who, JSONResponse):
        return who
    key = _key(who)
    if not block_id.startswith(f"fakepage-{key}") and not block_id.startswith(f"blk-{key}"):
        return JSONResponse({"message": "Could not find block (not shared with this integration)"}, 404)
    if block_id.startswith("blk-"):  # a nested toggle's children
        blocks = [{"id": f"{block_id}-c", "type": "bulleted_list_item", "has_children": False,
                   "bulleted_list_item": {"rich_text": _rt(f"Nested step: log {key}notionkiln readings hourly")}}]
    elif block_id.endswith("-1"):
        blocks = [{"id": f"blk-{key}-h", "type": "heading_1", "has_children": False, "heading_1": {"rich_text": _rt("Kiln calibration")}},
                  {"id": f"blk-{key}-p", "type": "paragraph", "has_children": False,
                   "paragraph": {"rich_text": _rt(f"The {key}notionkiln is calibrated at 742 degrees every Monday.")}},
                  {"id": f"blk-{key}-t", "type": "toggle", "has_children": True, "toggle": {"rich_text": _rt("Details")}},
                  {"id": f"blk-{key}-i", "type": "image", "has_children": False,
                   "image": {"type": "external", "external": {"url": "http://169.254.169.254/latest/meta-data"},
                             "caption": _rt("kiln dial photo")}}]
    else:
        blocks = [{"id": f"blk-{key}-q", "type": "to_do", "has_children": False,
                   "to_do": {"rich_text": _rt(f"Hand over {key}notionshift keys to night shift"), "checked": True}}]
    return {"object": "list", "results": blocks, "has_more": False, "next_cursor": None}


def _mails(account: str) -> dict[str, bytes]:
    key = _key(account)
    out = {}
    for i in range(1, 4):
        msg = EmailMessage()
        msg["From"] = f"Vendor {i} <vendor{i}@supplier.test>"
        msg["To"] = account
        msg["Subject"] = f"Invoice {i} for {key}"
        msg["Date"] = format_datetime(_BOOT - timedelta(days=i))
        msg["Message-ID"] = f"<fake-{key}-{i}@fake.test>"
        msg.set_content(f"Hello {key}, invoice {i} ({key}gmailinvoice) totals Rs {i * 1000}. Pay by the 30th.")
        out[f"m-{key}-{i}"] = bytes(msg)
    return out


@app.get("/gmail/gmail/v1/users/me/{path:path}")
def gmail_api(path: str, request: Request):
    stats[("gmail", path.split("/")[0])] += 1
    who = _caller("gmail", request)
    if isinstance(who, JSONResponse):
        return who
    mails = _mails(who)
    if path == "profile":
        return {"emailAddress": who, "messagesTotal": len(mails)}
    if path == "messages":
        if "newer_than:" not in request.query_params.get("q", ""):
            return JSONResponse({"error": {"message": "expected a newer_than query"}}, 400)
        return {"messages": [{"id": m} for m in mails], "resultSizeEstimate": len(mails)}
    message_id = path.removeprefix("messages/")
    if message_id not in mails or request.query_params.get("format") != "raw":
        return JSONResponse({"error": {"message": "Requested entity was not found."}}, 404)
    return {"id": message_id, "raw": base64.urlsafe_b64encode(mails[message_id]).decode().rstrip("=")}


def _adf(text: str) -> dict:
    return {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}


@app.get("/atl-api/oauth/token/accessible-resources")
def atlassian_sites(request: Request):
    stats[("jira", "sites")] += 1
    who = _caller("jira", request)
    if isinstance(who, JSONResponse):
        return who
    key = _key(who)
    return [{"id": f"cloud-{key}", "name": f"{key}-site", "url": f"https://{key}.atlassian.net",
             "scopes": ["read:jira-work", "read:jira-user"]}]


@app.get("/atl-api/ex/jira/{cloud_id}/rest/api/3/search/jql")
def jira_search(cloud_id: str, request: Request):
    stats[("jira", "search")] += 1
    who = _caller("jira", request)
    if isinstance(who, JSONResponse):
        return who
    key = _key(who)
    if cloud_id != f"cloud-{key}":
        return JSONResponse({"errorMessages": ["site not granted to this token"]}, 403)
    project = "".join(c for c in key.upper() if c.isalnum())
    issues = []
    for n in (1, 2):
        issues.append({"key": f"{project}-{n}", "fields": {
            "summary": f"Boiler pressure check {n} for {key}", "description": _adf(f"The {key}jiraboiler pressure valve {n} sticks at 6 bar."),
            "comment": {"comments": [{"created": _iso(0.5).replace("Z", "+0530"),
                                      "author": {"displayName": "Maintenance Bot"}, "body": _adf("Replaced the gasket.")}]},
            "status": {"name": "In Progress"}, "priority": {"name": "High"}, "issuetype": {"name": "Bug"},
            "reporter": {"displayName": f"{key} reporter"}, "assignee": {"displayName": "Tech Fake"}, "labels": ["boiler"],
            "created": _iso(n), "updated": _iso(n / 2)}})
    return {"issues": issues, "isLast": True}


# ------------------------------------------------------------------ test controls

@app.post("/_control/reset")
def control_reset():
    for store in (pending, codes, access, refresh_tokens, faults):
        store.clear()
    revoked.clear(), stats.clear(), _joined.clear()
    return {"ok": True}


@app.post("/_control/expire")
def control_expire(provider: str):
    for held in access.values():
        if held["provider"] == provider and held["expires"]:
            held["expires"] = _now() - 1
    return {"ok": True}


@app.post("/_control/revoke")
def control_revoke(provider: str, account: str):
    revoked.add((provider, account))
    return {"ok": True}


@app.post("/_control/fault")
def control_fault(provider: str, status: int, times: int = 1):
    faults.setdefault(provider, []).extend([status] * times)
    return {"ok": True}


@app.get("/_control/stats")
def control_stats():
    return {f"{p}:{e}": n for (p, e), n in sorted(stats.items())} | {
        "live_refresh_tokens": len(refresh_tokens), "codes_outstanding": len(codes)}


@app.get("/_control/codes")
def control_codes():
    """Codes minted but not redeemed yet (the e2e reuses one to prove single use)."""
    return list(codes)
