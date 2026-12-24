"""
Lightweight API-key auth, mirroring the X-API-Key convention the real
Ingestion_Service uses (Requirement 11.6 / auth.py in the design doc), so
anything that talks to the real pipeline is already speaking the right
protocol when it talks to this sandbox.

The dashboard's own static assets and read-only source APIs are left open
(this is a sandbox, not a production system) — only the control-plane and
bridge (money) endpoints require the key. See DESIGN_REASONING.md.
"""
from __future__ import annotations

from fastapi import Header, HTTPException

from app.config import settings


async def require_api_key(x_api_key: str | None = Header(default=None)) -> str:
    if not x_api_key or x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key")
    return x_api_key
