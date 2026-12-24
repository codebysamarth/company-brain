"""Document lifecycle: the only writer of task stages and document status.

Every transition moves the task and its document row in one commit, so the delete guard, the dedup retry rule
and the sweep (which all read `documents.status`) always see the stage the worker is actually in.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from src.rag.db.models import DocumentRecord, TaskRecord, utc_now
from src.rag.models.schemas import TaskStage


class TaskService:
    """State machine for one ingestion run of a document, across lifecycle stages."""

    @staticmethod
    def create_task(db: Session, document_id: str) -> TaskRecord:
        doc = db.get(DocumentRecord, document_id)
        if doc is None:
            raise ValueError(f"Document {document_id} not found")
        now_iso = utc_now().isoformat()
        initial_history = [{"stage": TaskStage.QUEUED.value, "timestamp": now_iso, "error": None}]
        task = TaskRecord(
            document_id=document_id,
            stage=TaskStage.QUEUED.value,
            status_history=initial_history,
        )
        db.add(task)
        doc.status = TaskStage.QUEUED.value
        db.commit()
        db.refresh(task)
        return task

    @staticmethod
    def update_stage(
        db: Session,
        task_id: str,
        new_stage: TaskStage,
        error: str | None = None,
    ) -> TaskRecord:
        task = db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
        if not task:
            raise ValueError(f"Task with ID {task_id} not found")

        now_iso = utc_now().isoformat()
        new_entry = {"stage": new_stage.value, "timestamp": now_iso, "error": error}

        # ponytail: reassign list to ensure SQLAlchemy registers mutation on JSON column
        current_history = list(task.status_history or [])
        current_history.append(new_entry)
        task.status_history = current_history
        task.stage = new_stage.value
        task.updated_at = utc_now()
        if error is not None:
            task.error = error
        task.document.status = new_stage.value

        db.commit()
        db.refresh(task)
        return task

    @staticmethod
    def mark_failed(db: Session, task_id: str, error_message: str) -> TaskRecord:
        return TaskService.update_stage(
            db,
            task_id=task_id,
            new_stage=TaskStage.FAILED,
            error=error_message,
        )

    @staticmethod
    def get_task_status(db: Session, task_id: str) -> TaskRecord | None:
        return db.query(TaskRecord).filter(TaskRecord.id == task_id).first()
