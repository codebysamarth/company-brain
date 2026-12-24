"""Authentication for the Execution API (Phase 9, Requirement 7.5).

Every endpoint requires either an API key in the ``X-API-Key`` header, checked against
the configured allow-list, or a JWT bearer token signed with the configured secret.
Anything else is rejected with 401. Kept to one dependency so that every current and
future endpoint is protected the same way.
"""
from __future__ import annotations

import hmac
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from orchestrator.config import settings

JWT_ALGORITHMS = ["HS256"]

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)


def _is_allowed_key(candidate: str) -> bool:
    """Constant-time comparison against every configured key."""
    return any(
        hmac.compare_digest(candidate.encode(), key.encode()) for key in settings.api_keys
    )


def check_credentials(
    api_key: str | None, bearer_token: str | None
) -> dict[str, Any] | None:
    """The authenticated identity for a valid API key or JWT, or None.

    A JWT must verify against ``JWT_SECRET``; its expiry is enforced when it carries one.
    Shared by the Execution API and the Monitoring WebSocket.
    """
    if api_key is not None and _is_allowed_key(api_key):
        return {"method": "api_key"}

    if bearer_token is not None:
        try:
            claims = jwt.decode(bearer_token, settings.jwt_secret, algorithms=JWT_ALGORITHMS)
        except jwt.PyJWTError:
            return None
        return {"method": "jwt", "claims": claims}
    return None


async def verify_authentication(
    api_key: str | None = Depends(api_key_header),
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    """Accept a valid API key or JWT; reject the request with 401 otherwise."""
    identity = check_credentials(api_key, bearer.credentials if bearer else None)
    if identity is not None:
        return identity

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid API key or bearer token is required",
        headers={"WWW-Authenticate": "Bearer"},
    )
