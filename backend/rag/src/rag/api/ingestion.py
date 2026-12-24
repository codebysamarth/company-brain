"""Document Ingestion and Task Status API endpoints (Sprint 5)."""
import logging
from fastapi import APIRouter, Depends, HTTPException, Response, status
from kombu.exceptions import OperationalError
from qdrant_client.http.exceptions import ApiException
from sqlalchemy.orm import Session

from src.rag.api.auth import verify_api_key
from src.rag.db.models import DocumentRecord
from src.rag.db.session import get_db
from src.rag.models.api import (
    DocumentAcceptedResponse,
    DocumentDeletedResponse,
    DocumentDuplicateResponse,
    DocumentResponse,
    DocumentSubmissionRequest,
    TaskStatusResponse,
)
from src.rag.models.schemas import SourceType, TaskStage
from src.rag.services.document_service import DocumentBusyError, delete_document, find_document, register_document
from src.rag.services.task_service import TaskService
from src.rag.services.transformation import TransformationService
from src.rag.services.vector_store import QdrantVectorStore
from src.rag.workers.tasks import process_document_pipeline

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Ingestion & Tasks"])


@router.post(
    "/documents",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit document for asynchronous RAG ingestion",
)
def submit_document(
    request: DocumentSubmissionRequest,
    response: Response,
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db),
) -> DocumentAcceptedResponse | DocumentDuplicateResponse:
    """Ingest document asynchronously: validates payload, deduplicates by content hash, and enqueues Celery task."""
    content_hash = TransformationService().content_hash(request.content)

    # 1. Deduplication (Requirements 9.2, 11.2): same id re-ingests, same text anywhere is a duplicate
    doc, is_duplicate = register_document(
        db, request.source_type, request.source_document_id, request.title or request.metadata.get("title"),
        content_hash
    )
    if is_duplicate:
        response.status_code = status.HTTP_200_OK
        return DocumentDuplicateResponse(
            document_id=doc.id, duplicate_of=f"{doc.source_type}:{doc.source_document_id}"
        )

    # 2. Initialize TaskRecord state machine
    task = TaskService.create_task(db, document_id=doc.id)

    # 3. Determine priority queue (high_priority vs default)
    is_high_priority = (
        request.metadata.get("priority") == "high"
        or request.metadata.get("is_high_priority") is True
    )
    target_queue = "high_priority" if is_high_priority else "default"

    # 4. Dispatch Celery task. If the queue is down, nothing will run this task: fail it so a re-send is a retry,
    # not a duplicate of a document that never gets processed.
    try:
        process_document_pipeline.apply_async(
            kwargs={"task_id": task.id, "raw_payload": request.model_dump(mode="json")},
            queue=target_queue,
        )
    except OperationalError as exc:
        logger.warning("Task queue unavailable for %s: %s", task.id, exc)
        TaskService.mark_failed(db, task.id, f"task queue unavailable: {exc}")
        raise HTTPException(status_code=503, detail="Task queue unavailable, retry shortly", headers={"Retry-After": "30"}) from exc

    return DocumentAcceptedResponse(task_id=task.id, status_url=f"/api/v1/tasks/{task.id}")


@router.delete(
    "/documents/{source_type}/{source_document_id:path}",  # :path so ids like "folder/doc.md" work
    response_model=DocumentDeletedResponse,
    summary="Delete a document from Qdrant and PostgreSQL together",
)
def remove_document(
    source_type: SourceType,
    source_document_id: str,
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db),
) -> DocumentDeletedResponse:
    """404 unknown, 409 while the pipeline is writing it, 503 + Retry-After if Qdrant is down (Postgres untouched)."""
    doc = find_document(db, source_type, source_document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Document {source_type.value}:{source_document_id} not found")
    doc_id = doc.id
    try:
        chunks, points = delete_document(db, QdrantVectorStore(), doc)
    except DocumentBusyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{exc}; retry after it completes or fails") from exc
    except ApiException as exc:
        logger.warning("Qdrant unavailable for delete: %s", exc)
        raise HTTPException(status_code=503, detail="Vector store unavailable, retry shortly", headers={"Retry-After": "30"}) from exc
    return DocumentDeletedResponse(
        document_id=doc_id, source=f"{source_type.value}:{source_document_id}", chunks_deleted=chunks, points_deleted=points
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Get a document's metadata record",
)
def get_document(
    document_id: str,
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Source reference, processing timestamps, chunk count and current status (Req 9.1)."""
    doc = db.get(DocumentRecord, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Document {document_id} not found")
    return DocumentResponse(
        document_id=doc.id, source_type=doc.source_type, source_document_id=doc.source_document_id, title=doc.title,
        status=doc.status, chunk_count=doc.chunk_count, created_at=doc.created_at, updated_at=doc.updated_at,
    )


@router.get(
    "/tasks/{task_id}",
    response_model=TaskStatusResponse,
    summary="Poll status of an asynchronous ingestion task",
)
def get_task_status(
    task_id: str,
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db),
) -> TaskStatusResponse:
    """Retrieve current lifecycle stage, history trail, and error message if failed."""
    task = TaskService.get_task_status(db, task_id=task_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task with ID {task_id} not found",
        )

    stage_enum = TaskStage(task.stage) if task.stage in TaskStage._value2member_map_ else TaskStage.QUEUED

    return TaskStatusResponse(
        task_id=task.id,
        document_id=task.document_id,
        status=stage_enum.status,
        stage=stage_enum,
        error=task.error,
        status_url=f"/api/v1/tasks/{task.id}",
        created_at=task.created_at,
        updated_at=task.updated_at,
    )
