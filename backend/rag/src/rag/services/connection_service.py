"""Managers and their connected apps: the only reader and writer of the `managers` and `connections` tables.

Each manager gets one onboarding link and connects their own Slack, Notion, Gmail and Jira. A connection row holds that
app's OAuth token, the state of an install in progress, and the result of the last sync.
"""
import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from src.rag.db.models import ConnectionRecord, ManagerRecord, utc_now
from src.rag.models.api import ConnectionStatus
from src.rag.models.documents import OAuthGrant

PROVIDERS = ("slack", "notion", "gmail", "jira")  # the manager's checklist, in order
_STATE_TTL = timedelta(minutes=10)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; Postgres returns aware ones."""
    return value.replace(tzinfo=utc_now().tzinfo) if value is not None and value.tzinfo is None else value


def _row(db: Session, manager_id: str, provider: str) -> ConnectionRecord:
    row = db.get(ConnectionRecord, (manager_id, provider))
    if row is None:
        row = ConnectionRecord(manager_id=manager_id, provider=provider)
        db.add(row)
    return row


def create_manager(db: Session, name: str, email: str | None = None) -> ManagerRecord:
    manager = ManagerRecord(name=name.strip(), email=email)
    db.add(manager)
    db.commit()
    return manager


def get_manager(db: Session, manager_id: str) -> ManagerRecord | None:
    return db.get(ManagerRecord, manager_id)


def list_managers(db: Session) -> list[ManagerRecord]:
    return db.query(ManagerRecord).order_by(ManagerRecord.created_at).all()


def delete_manager(db: Session, manager_id: str) -> bool:
    """Removes the manager, their link and stored tokens. Documents already indexed stay."""
    manager = db.get(ManagerRecord, manager_id)
    if manager is None:
        return False
    db.delete(manager)
    db.commit()
    return True


def checklist(manager: ManagerRecord) -> list[ConnectionStatus]:
    rows = {r.provider: r for r in manager.connections}
    steps = []
    for provider in PROVIDERS:
        row = rows.get(provider)
        connected = bool(row and row.access_token)
        steps.append(ConnectionStatus(
            provider=provider, connected=connected, account=row.account if connected else None,
            connected_at=row.connected_at if connected else None,
            last_sync_at=row.last_sync_at if row else None, last_sync_result=row.last_sync_result if row else None,
        ))
    return steps


def begin_install(db: Session, manager_id: str, provider: str) -> str:
    """A fresh single-use state for the provider's OAuth redirect (replaces any earlier unfinished install)."""
    row = _row(db, manager_id, provider)
    row.oauth_state = secrets.token_urlsafe(32)
    row.oauth_state_expires_at = utc_now() + _STATE_TTL
    db.commit()
    return row.oauth_state


def consume_state(db: Session, provider: str, state: str) -> str | None:
    """The manager whose install issued this state, once, if not expired. Blocks forged callbacks (CSRF)."""
    if not state:
        return None
    row = db.query(ConnectionRecord).filter_by(provider=provider, oauth_state=state).one_or_none()
    if row is None:
        return None
    valid = (_aware(row.oauth_state_expires_at) or utc_now()) > utc_now()
    row.oauth_state = row.oauth_state_expires_at = None  # single use, even when expired
    db.commit()
    return row.manager_id if valid else None


def save_token(db: Session, manager_id: str, provider: str, access_token: str, account: str | None = None,
               refresh_token: str | None = None, expires_at: datetime | None = None) -> None:
    """A new install (connected_at moves, an old sync failure is forgotten) or a refreshed token; a refresh that names
    no account keeps the old one."""
    row = _row(db, manager_id, provider)
    if row.access_token is None or account is not None:
        row.account, row.connected_at, row.last_sync_result = account, utc_now(), None
    row.access_token, row.refresh_token, row.expires_at = access_token, refresh_token, expires_at
    db.commit()


def grant(db: Session, manager_id: str, provider: str) -> OAuthGrant | None:
    """The stored token set (None when not connected)."""
    row = db.get(ConnectionRecord, (manager_id, provider))
    if row is None or not row.access_token:
        return None
    return OAuthGrant(access_token=row.access_token, account=row.account, refresh_token=row.refresh_token,
                      expires_at=_aware(row.expires_at))


def connected(db: Session) -> list[tuple[str, str, str]]:
    """(manager id, manager name, provider) of every connected app, for the sync."""
    rows = (db.query(ConnectionRecord.manager_id, ManagerRecord.name, ConnectionRecord.provider)
            .join(ManagerRecord).filter(ConnectionRecord.access_token.isnot(None))
            .order_by(ManagerRecord.created_at, ConnectionRecord.provider).all())
    return [tuple(r) for r in rows]


def record_sync(db: Session, manager_id: str, provider: str, result: dict) -> None:
    row = db.get(ConnectionRecord, (manager_id, provider))
    if row is not None:  # the manager may have been removed while the sync ran
        row.last_sync_at, row.last_sync_result = utc_now(), result
        db.commit()
