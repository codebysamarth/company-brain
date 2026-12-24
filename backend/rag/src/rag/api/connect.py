"""Manager onboarding: one link per manager, a four-step checklist (Slack, Notion, Gmail, Jira), one OAuth install each.

The admin creates managers with `POST /api/v1/managers` (API key) and sends each their link, /onboard/{id}. On that page
the manager clicks an app, allows it on the app's own consent screen, and the app sends the browser to
/connect/{provider}/callback, which stores the token on that manager's row and returns them to their page. The id in
the link is the manager's secret; the single-use OAuth state ties a callback to the manager who started it (CSRF).
Managers open the page from outside, so `public_app.py` serves `onboard_router` through the tunnel too.
"""
import html
import logging
from types import ModuleType
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from kombu.exceptions import OperationalError
from sqlalchemy.orm import Session

from src.rag.api.auth import verify_api_key
from src.rag.config.settings import settings
from src.rag.connectors import gmail, jira, notion, slack
from src.rag.db.models import ManagerRecord
from src.rag.db.session import get_db
from src.rag.models.api import ConnectionStatus, ManagerCreateRequest, ManagerStatus
from src.rag.services import connection_service
from src.rag.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Managers"])  # admin, internal app only
onboard_router = APIRouter(include_in_schema=False)  # the manager's page and the OAuth round trip, public

_SYNC_TASK = "src.rag.workers.tasks.sync_sources"  # by name, like webhooks: workers.tasks imports the API's services
# Each module has authorize_url(client_id, redirect_uri, state) and exchange_code(code, redirect_uri, id, secret).
_INSTALLS: dict[str, ModuleType] = {"slack": slack, "notion": notion, "gmail": gmail, "jira": jira}
_APPS = {"slack": ("Slack", "Messages and threads in your channels"),
         "notion": ("Notion", "Pages you share with the integration"),
         "gmail": ("Gmail", "Your inbox, read-only"),
         "jira": ("Jira", "Issues and comments on your sites")}


def _base(request: Request) -> str:
    return settings.PUBLIC_BASE_URL.rstrip("/") or str(request.base_url).rstrip("/")


def _app(provider: str) -> tuple[ModuleType, str, str]:
    """(connector, client id, client secret) from {PROVIDER}_* settings; 404 for unknown sources."""
    if provider not in _INSTALLS:
        raise HTTPException(status_code=404, detail=f"No install for {provider!r}")
    prefix = provider.upper()
    return _INSTALLS[provider], getattr(settings, f"{prefix}_CLIENT_ID"), getattr(settings, f"{prefix}_CLIENT_SECRET")


def _status(manager: ManagerRecord, request: Request) -> ManagerStatus:
    return ManagerStatus(id=manager.id, name=manager.name, email=manager.email, created_at=manager.created_at,
                         link=f"{_base(request)}/onboard/{manager.id}", connections=connection_service.checklist(manager))


@router.post("/api/v1/managers", response_model=ManagerStatus, status_code=201, summary="Create a manager's onboarding link")
def create_manager(body: ManagerCreateRequest, request: Request, api_key: str = Depends(verify_api_key),
                   db: Session = Depends(get_db)) -> ManagerStatus:
    return _status(connection_service.create_manager(db, body.name, body.email), request)


@router.get("/api/v1/managers", response_model=list[ManagerStatus], summary="Managers, their links and checklists")
def list_managers(request: Request, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)) -> list[ManagerStatus]:
    return [_status(m, request) for m in connection_service.list_managers(db)]


@router.delete("/api/v1/managers/{manager_id}", status_code=204, summary="Remove a manager, their link and stored tokens")
def delete_manager(manager_id: str, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)) -> Response:
    if not connection_service.delete_manager(db, manager_id):
        raise HTTPException(status_code=404, detail="Manager not found")
    return Response(status_code=204)


@onboard_router.get("/onboard/{manager_id}", response_class=HTMLResponse)
def onboard(manager_id: str, connected: str = "", failed: str = "", reason: str = "",
            db: Session = Depends(get_db)) -> HTMLResponse:
    manager = connection_service.get_manager(db, manager_id)
    if manager is None:
        return _message("This link is not valid. Ask your admin for a new one.", 404)
    notice = ""
    if connected in _APPS:
        notice = f"{_APPS[connected][0]} is connected."
    elif failed in _APPS:
        notice = f"{_APPS[failed][0]} was not connected ({reason or 'cancelled'}). You can try again."
    return HTMLResponse(_checklist_page(manager, connection_service.checklist(manager), notice))


@onboard_router.get("/onboard/{manager_id}/connect/{provider}")
def connect(manager_id: str, provider: str, request: Request, db: Session = Depends(get_db)) -> Response:
    connector, client_id, client_secret = _app(provider)
    if connection_service.get_manager(db, manager_id) is None:
        return _message("This link is not valid. Ask your admin for a new one.", 404)
    if not (client_id and client_secret):
        return _message(f"{_APPS[provider][0]} is not set up yet. Ask your admin.", 503)
    state = connection_service.begin_install(db, manager_id, provider)
    return RedirectResponse(connector.authorize_url(client_id, f"{_base(request)}/connect/{provider}/callback", state),
                            status_code=307)


@onboard_router.get("/connect/{provider}/callback")
def oauth_callback(provider: str, request: Request, code: str = "", state: str = "", error: str = "",
                   db: Session = Depends(get_db)) -> Response:
    connector, client_id, client_secret = _app(provider)
    manager_id = connection_service.consume_state(db, provider, state)
    if manager_id is None:
        return _message("This sign-in link is invalid or expired. Open your onboarding link and try again.", 400)
    back = f"/onboard/{quote(manager_id)}"
    if error or not code:
        return RedirectResponse(f"{back}?{urlencode({'failed': provider, 'reason': error or 'no code'})}", status_code=303)
    try:
        grant = connector.exchange_code(code, f"{_base(request)}/connect/{provider}/callback", client_id, client_secret)
    except Exception as exc:
        logger.warning("%s code exchange failed for manager %s: %s", provider, manager_id[:6], exc)
        return RedirectResponse(f"{back}?{urlencode({'failed': provider, 'reason': 'the app refused the sign-in'})}", status_code=303)
    connection_service.save_token(db, manager_id, provider, grant.access_token, grant.account, grant.refresh_token, grant.expires_at)
    try:  # this app's first sync now, over its history, not at the next 12-hour tick over 7 days
        # ignore_result: send_task otherwise subscribes to the result store first, which with Redis down retries for a
        # minute and raises RuntimeError instead of OperationalError
        celery_app.send_task(_SYNC_TASK, queue="low_priority", ignore_result=True, kwargs={
            "since_days": settings.SOURCE_FIRST_SYNC_DAYS, "manager_id": manager_id, "provider": provider})
    except OperationalError as exc:
        logger.warning("First %s sync not queued, the scheduled sync will pick it up: %s", provider, exc)
    return RedirectResponse(f"{back}?connected={provider}", status_code=303)


def _message(text: str, status: int) -> HTMLResponse:
    return HTMLResponse(_shell("Connect your apps", f"<p>{html.escape(text)}</p>"), status_code=status)


def _checklist_page(manager: ManagerRecord, steps: list[ConnectionStatus], notice: str) -> str:
    # A connected app whose last sync failed (access revoked, password changed) needs the manager again.
    working = {s.provider: s.connected and not (s.last_sync_result or {}).get("error") for s in steps}
    done = sum(working.values())
    next_up = next((p for p, ok in working.items() if not ok), None)
    rows = []
    for i, s in enumerate(steps, 1):
        name, what = _APPS[s.provider]
        href = f"/onboard/{quote(manager.id)}/connect/{s.provider}"
        primary = " primary" if s.provider == next_up else ""
        if working[s.provider]:
            action = f"<span class=ok>&#10003; Connected{' as ' + html.escape(s.account) if s.account else ''}</span>"
        elif s.connected:
            what = f"{what}. The last sync failed: reconnect to give access again."
            action = f"<a class='btn{primary}' href='{href}'>Reconnect {name}</a>"
        else:
            action = f"<a class='btn{primary}' href='{href}'>Connect {name}</a>"
        rows.append(f"<li class='{'done' if working[s.provider] else ''}'><span class=n>{i}</span>"
                    f"<div><b>{name}</b><small>{what}</small></div>{action}</li>")
    finished = ("<p class=fin>All four apps are connected. Thank you, you're done and can close this page.</p>"
                if done == len(steps) else "")
    body = (f"<h1>Hi {html.escape(manager.name)}</h1>"
            f"<p class=lead>Connect your work apps so the company knowledge search can include them. Each button opens "
            f"the app's own permission page; click Allow and you come back here.</p>"
            f"{f'<p class=note>{html.escape(notice)}</p>' if notice else ''}"
            f"<p class=progress>{done} of {len(steps)} connected</p><ol>{''.join(rows)}</ol>{finished}"
            f"<p class=foot>We only read. Nothing is posted, sent or changed in your apps.</p>")
    return _shell("Connect your apps", body)


def _shell(title: str, body: str) -> str:
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>
:root{{--bg:#f6f7f9;--card:#fff;--fg:#111827;--muted:#6b7280;--line:#e5e7eb;--accent:#2563eb;--ok:#15803d}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1115;--card:#181b21;--fg:#e5e7eb;--muted:#9ca3af;--line:#2a2f37;--accent:#3b82f6;--ok:#4ade80}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:560px;margin:40px auto;padding:0 16px}}h1{{font-size:1.5rem;margin:0 0 8px}}
.lead,.foot,small{{color:var(--muted)}}.foot{{font-size:.85rem}}.progress{{font-weight:600}}
.note{{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--accent);padding:10px 14px;border-radius:8px}}
ol{{list-style:none;padding:0;margin:16px 0}}li{{display:flex;align-items:center;gap:14px;background:var(--card);
border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:10px}}li>div{{flex:1;min-width:0}}
li small{{display:block}}li.done{{border-color:var(--ok)}}.n{{width:28px;height:28px;border-radius:50%;border:1px solid var(--line);
display:grid;place-items:center;font-size:.85rem;flex:none}}li.done .n{{background:var(--ok);border-color:var(--ok);color:var(--card)}}
.btn{{padding:8px 14px;border-radius:8px;border:1px solid var(--line);color:var(--fg);text-decoration:none;white-space:nowrap}}
.btn.primary{{background:var(--accent);border-color:var(--accent);color:#fff}}.ok{{color:var(--ok);font-weight:600;white-space:nowrap}}
.fin{{font-weight:600;color:var(--ok)}}@media (max-width:520px){{li{{flex-wrap:wrap}}li>div{{flex-basis:calc(100% - 50px)}}li>.ok,li>.btn{{margin-left:42px;white-space:normal}}}}
</style></head><body><main>{body}</main></body></html>"""
