from typing import Any, Dict, Literal, Optional
import httpx
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.core.config import settings
from backend.app.core.rbac import require_permissions
from backend.app.models.auth import User
from backend.app.services.team_adapters import extract_error_detail, redact_secret_text

router = APIRouter(tags=["Team 1a Knowledge Search & Integration Health"])


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: Optional[Literal["email", "messaging", "ticketing", "wiki"]] = None
    modality: Optional[Literal["text", "image_derived"]] = None
    document_id: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    filters: Optional[SearchFilters] = None

    @field_validator("query")
    @classmethod
    def reject_blank_query(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Search query cannot be empty or whitespace-only")
        return trimmed


@router.post("/search")
async def search_knowledge_base(
    req: SearchRequest,
    current_user: User = Depends(require_permissions("workflows:view")),
):
    """Proxy authenticated search requests to Team 1a Search API."""
    if not settings.SEARCH_API_URL or not settings.TEAM_A_API_KEY:
        err = extract_error_detail(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Team 1a Search API is not configured (missing SEARCH_API_URL or TEAM_A_API_KEY).",
        )
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=err)

    url = f"{settings.SEARCH_API_URL.rstrip('/')}/search"
    headers = {
        "Content-Type": "application/json",
        "X-API-Key": settings.TEAM_A_API_KEY,
    }

    payload: Dict[str, Any] = {"query": req.query, "top_k": req.top_k}
    if req.filters:
        filters_dict = req.filters.model_dump(exclude_none=True)
        if filters_dict:
            payload["filters"] = filters_dict

    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            resp = await client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content=extract_error_detail(status.HTTP_502_BAD_GATEWAY, redact_secret_text(str(exc))),
            )

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except Exception:
            body = redact_secret_text(resp.text)
        return JSONResponse(
            status_code=resp.status_code,
            content=extract_error_detail(resp.status_code, body),
        )

    return resp.json()


@router.get("/integrations/health")
async def check_integrations_health():
    """Check connectivity to Team 1a Search API and Team 1b Execution API without exposing credentials."""
    results: Dict[str, Any] = {
        "team_1c": {"status": "healthy"},
        "team_1a": {
            "configured": bool(settings.SEARCH_API_URL and settings.TEAM_A_API_KEY),
            "url": settings.SEARCH_API_URL or None,
            "status": "unconfigured" if not settings.SEARCH_API_URL else "unknown",
        },
        "team_1b": {
            "configured": bool(settings.TEAM_B_URL and settings.TEAM_B_API_KEY)
            if settings.USE_LIVE_TEAM_B
            else True,
            "url": settings.TEAM_B_URL or None,
            "status": "mock_mode" if not settings.USE_LIVE_TEAM_B else ("unconfigured" if not settings.TEAM_B_URL else "unknown"),
            "live_enabled": settings.USE_LIVE_TEAM_B,
        },
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        if settings.SEARCH_API_URL:
            team_a_root = settings.SEARCH_API_URL.rstrip("/")
            if team_a_root.endswith("/api/v1"):
                team_a_root = team_a_root[: -len("/api/v1")]
            try:
                ra = await client.get(f"{team_a_root}/health")
                results["team_1a"]["status_code"] = ra.status_code
                results["team_1a"]["status"] = "healthy" if ra.status_code == 200 else "degraded"
                results["team_1a"]["detail"] = (
                    ra.json()
                    if ra.headers.get("content-type", "").startswith("application/json")
                    else ra.text
                )
            except Exception as exc:
                results["team_1a"]["status"] = "unreachable"
                results["team_1a"]["error"] = redact_secret_text(str(exc))

        if settings.USE_LIVE_TEAM_B and settings.TEAM_B_URL:
            try:
                rb = await client.get(f"{settings.TEAM_B_URL.rstrip('/')}/health")
                results["team_1b"]["status_code"] = rb.status_code
                results["team_1b"]["status"] = "healthy" if rb.status_code == 200 else "degraded"
                results["team_1b"]["detail"] = (
                    rb.json()
                    if rb.headers.get("content-type", "").startswith("application/json")
                    else rb.text
                )
            except Exception as exc:
                results["team_1b"]["status"] = "unreachable"
                results["team_1b"]["error"] = redact_secret_text(str(exc))

    return results
