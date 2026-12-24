"""Unified semantic search endpoint (Sprint 6, Requirement 7)."""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from qdrant_client.http.exceptions import ApiException

from src.rag.api.auth import verify_api_key
from src.rag.models.api import SearchRequest, SearchResponse
from src.rag.services import retrieval

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Search"])

@router.post(
    "/search",
    response_model=SearchResponse,
    summary="Semantic search over indexed chunks",
)
def search(request: SearchRequest, api_key: str = Depends(verify_api_key)) -> SearchResponse:
    """Filtered dense search, reranked by a cross-encoder; 503 + Retry-After if Qdrant is unavailable."""
    try:
        results = retrieval.search(request.query, top_k=request.top_k, filters=request.filters.model_dump(exclude_none=True))
    except ApiException as exc:
        # ApiException covers unreachable/timeout (ResponseHandlingException) and server errors such as a missing collection.
        logger.warning("Qdrant unavailable for search: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Vector store unavailable, retry shortly",
            headers={"Retry-After": "30"},
        ) from exc
    return SearchResponse(results=results, total_count=len(results))
