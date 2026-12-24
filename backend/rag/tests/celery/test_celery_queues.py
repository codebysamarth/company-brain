"""Unit tests for Celery app configuration and priority queues."""
import pytest
from kombu import Queue

from src.rag.config.settings import settings
from src.rag.workers.celery_app import celery_app


def test_celery_app_initialization():
    assert celery_app.main == "rag_pipeline"
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert celery_app.conf.task_reject_on_worker_lost is True


def test_celery_priority_queues_defined():
    queue_names = [q.name for q in celery_app.conf.task_queues]
    assert "high_priority" in queue_names
    assert "default" in queue_names
    assert "low_priority" in queue_names


def test_celery_task_routes():
    routes = celery_app.conf.task_routes
    assert routes is not None
    # Verify priority queue routing mapping
    assert "src.rag.workers.tasks.process_document_pipeline" in routes


def test_broker_calls_fail_fast_and_crashed_tasks_come_back():
    """A dead broker must not hang the API (chaos test: 60 s+), and a task held by a killed worker is redelivered
    after the visibility timeout, not Celery's default hour."""
    options = celery_app.conf.broker_transport_options
    assert options["socket_timeout"] <= 10 and options["socket_connect_timeout"] <= 5
    assert options["visibility_timeout"] == settings.CELERY_VISIBILITY_TIMEOUT_SECONDS <= 900
    assert celery_app.conf.task_ignore_result is True  # status lives in Postgres; nothing reads Celery results


def test_source_sync_is_scheduled_on_the_low_priority_queue():
    entry = celery_app.conf.beat_schedule["sync-sources"]
    assert entry["task"] == "src.rag.workers.tasks.sync_sources"
    assert entry["schedule"] == settings.SOURCE_SYNC_INTERVAL_HOURS * 3600
    assert celery_app.conf.task_routes[entry["task"]] == {"queue": "low_priority"}  # never delays ingestion


def test_scheduled_sync_task_runs_the_connector_sync_with_settings():
    from unittest.mock import patch

    from src.rag.workers import tasks

    with patch("src.rag.connectors.sync.sync", return_value={"slack": {"queued": 2}}) as run:
        assert tasks.sync_sources.run() == {"slack": {"queued": 2}}
    run.assert_called_once_with(settings.SOURCE_SYNC_API_URL, settings.API_KEYS[0], settings.SOURCE_SYNC_SINCE_DAYS,
                                manager_id=None, providers=None)


def test_first_sync_after_connecting_can_look_back_further():
    from unittest.mock import patch

    from src.rag.workers import tasks

    with patch("src.rag.connectors.sync.sync", return_value={}) as run:
        tasks.sync_sources.run(since_days=365)
    run.assert_called_once_with(settings.SOURCE_SYNC_API_URL, settings.API_KEYS[0], 365, manager_id=None, providers=None)
