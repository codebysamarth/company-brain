from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock
import time
from typing import Deque, Dict, Optional

from fastapi import APIRouter, Body, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.rbac import get_current_user, get_permissions_for_role
from backend.app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_token,
    verify_password,
)
from backend.app.db.session import get_db
from backend.app.models.auth import RefreshToken, User
from backend.app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "cb_refresh_token"

_auth_rate_lock = Lock()
_auth_attempts: Dict[str, Deque[float]] = defaultdict(deque)


def reset_auth_rate_limiter() -> None:
    """Clear in-memory sliding-window auth rate limit counters (used by tests)."""
    with _auth_rate_lock:
        _auth_attempts.clear()


def _enforce_auth_rate_limit(request: Request) -> None:
    if not settings.AUTH_RATE_LIMIT_ENABLED:
        return
    client_host = request.client.host if request.client and request.client.host else "unknown"
    now_mono = time.monotonic()
    window = float(settings.AUTH_RATE_LIMIT_WINDOW_SECONDS)
    max_attempts = int(settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS)

    with _auth_rate_lock:
        attempts = _auth_attempts[client_host]
        cutoff = now_mono - window
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if len(attempts) >= max_attempts:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication attempts. Please retry later.",
                headers={"Retry-After": str(settings.AUTH_RATE_LIMIT_WINDOW_SECONDS)},
            )
        attempts.append(now_mono)


def _set_refresh_cookie(response: Response, raw_refresh_token: str) -> None:
    """Attach HttpOnly refresh cookie for same-origin session restoration."""
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        httponly=True,
        secure=bool(settings.COOKIE_SECURE),
        samesite="lax",
        path=f"{settings.API_V1_STR}/auth",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=f"{settings.API_V1_STR}/auth",
        httponly=True,
        samesite="lax",
    )


@router.post("/token", response_model=TokenResponse)
def login_for_access_token(
    request: Request,
    login_data: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    OAuth2 Password Grant authentication endpoint.
    Validates user credentials and issues a JWT access token (15 min) and refresh token (7 days).
    """
    _enforce_auth_rate_limit(request)
    user = db.query(User).filter(User.username == login_data.username).first()
    if not user or not verify_password(login_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    permissions = get_permissions_for_role(user.role, db)
    access_token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions,
    )

    raw_refresh_token = create_refresh_token()
    token_db = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw_refresh_token),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        revoked=False,
    )
    db.add(token_db)
    db.commit()

    _set_refresh_cookie(response, raw_refresh_token)

    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_access_token(
    response: Response,
    refresh_data: Optional[RefreshRequest] = Body(default=None),
    cb_refresh_token: Optional[str] = Cookie(default=None),
    db: Session = Depends(get_db),
):
    """
    Exchange a valid refresh token (body or HttpOnly cookie) for a new JWT access token
    and rotated refresh token.
    """
    candidate_token = (refresh_data.refresh_token if refresh_data else None) or cb_refresh_token
    if not candidate_token:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token was not provided",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_hash_value = hash_token(candidate_token)
    token_record = (
        db.query(RefreshToken)
        .filter(
            RefreshToken.token_hash == token_hash_value,
            RefreshToken.revoked == False,  # noqa: E712
        )
        .first()
    )

    now = datetime.now(timezone.utc)
    expires_at = None
    if token_record:
        expires_at = token_record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        else:
            expires_at = expires_at.astimezone(timezone.utc)

    if not token_record or expires_at is None or expires_at < now:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, revoked, or expired refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.id == token_record.user_id).first()
    if not user:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User associated with token not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Invalidate (rotate) old refresh token
    token_record.revoked = True

    # Issue new token pair
    permissions = get_permissions_for_role(user.role, db)
    new_access_token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions,
    )

    new_raw_refresh_token = create_refresh_token()
    new_token_db = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(new_raw_refresh_token),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        revoked=False,
    )
    db.add(new_token_db)
    db.commit()

    _set_refresh_cookie(response, new_raw_refresh_token)

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_raw_refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/logout")
def logout(
    response: Response,
    logout_data: Optional[LogoutRequest] = None,
    cb_refresh_token: Optional[str] = Cookie(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Revoke refresh token for the current session (from body or cookie)
    or all active user sessions upon logout.
    """
    target_refresh = (logout_data.refresh_token if logout_data else None) or cb_refresh_token
    if target_refresh:
        token_hash_value = hash_token(target_refresh)
        token_record = (
            db.query(RefreshToken)
            .filter(
                RefreshToken.token_hash == token_hash_value,
                RefreshToken.user_id == current_user.id,
            )
            .first()
        )
        if token_record:
            token_record.revoked = True
    else:
        # Revoke all active refresh tokens for the user
        db.query(RefreshToken).filter(
            RefreshToken.user_id == current_user.id,
            RefreshToken.revoked == False,  # noqa: E712
        ).update({"revoked": True})

    db.commit()
    _clear_refresh_cookie(response)
    return {"message": "Successfully logged out and revoked refresh token(s)"}


@router.get("/me", response_model=UserResponse)
def get_current_user_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return currently authenticated user profile including permissions and role.
    """
    permissions = get_permissions_for_role(current_user.role, db)
    return UserResponse(
        id=current_user.id,
        username=current_user.username,
        role=current_user.role,
        permissions=permissions,
        created_at=current_user.created_at,
        updated_at=current_user.updated_at,
    )
