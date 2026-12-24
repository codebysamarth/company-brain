"""TaskService: the document lifecycle. Every transition moves the task and its document row together."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.rag.db.models import Base, DocumentRecord
from src.rag.models.schemas import TaskStage
from src.rag.services.task_service import TaskService


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def doc(db_session):
    row = DocumentRecord(source_type="email", source_document_id="doc-123", raw_content_hash="h", status=TaskStage.COMPLETED.value)
    db_session.add(row)
    db_session.commit()
    return row


def test_create_task(db_session, doc):
    task = TaskService.create_task(db_session, document_id=doc.id)
    assert task.id is not None
    assert task.document_id == doc.id
    assert task.stage == TaskStage.QUEUED.value
    assert len(task.status_history) == 1
    assert task.status_history[0]["stage"] == TaskStage.QUEUED.value
    assert "timestamp" in task.status_history[0]
    assert doc.status == TaskStage.QUEUED.value  # a re-ingest resets the document too


def test_update_stage_transitions(db_session, doc):
    task = TaskService.create_task(db_session, document_id=doc.id)

    # Transition to EXTRACTING
    task = TaskService.update_stage(db_session, task.id, TaskStage.EXTRACTING)
    assert task.stage == TaskStage.EXTRACTING.value
    assert len(task.status_history) == 2
    assert task.status_history[1]["stage"] == TaskStage.EXTRACTING.value
    assert doc.status == TaskStage.EXTRACTING.value

    # Transition to COMPLETED
    task = TaskService.update_stage(db_session, task.id, TaskStage.COMPLETED)
    assert task.stage == TaskStage.COMPLETED.value
    assert len(task.status_history) == 3
    assert doc.status == TaskStage.COMPLETED.value


def test_every_stage_reaches_the_document(db_session, doc):
    task = TaskService.create_task(db_session, document_id=doc.id)
    for stage in TaskStage:
        TaskService.update_stage(db_session, task.id, stage)
        db_session.expire_all()
        assert db_session.get(DocumentRecord, doc.id).status == stage.value


def test_mark_failed(db_session, doc):
    task = TaskService.create_task(db_session, document_id=doc.id)
    task = TaskService.mark_failed(db_session, task.id, "Extraction timeout from upstream source")
    assert task.stage == TaskStage.FAILED.value
    assert task.error == "Extraction timeout from upstream source"
    assert len(task.status_history) == 2
    assert task.status_history[1]["stage"] == TaskStage.FAILED.value
    assert task.status_history[1]["error"] == "Extraction timeout from upstream source"
    assert doc.status == TaskStage.FAILED.value


def test_get_task_status(db_session, doc):
    task = TaskService.create_task(db_session, document_id=doc.id)
    fetched = TaskService.get_task_status(db_session, task.id)
    assert fetched is not None
    assert fetched.id == task.id
    assert fetched.document_id == doc.id
