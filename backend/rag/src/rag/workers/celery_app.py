"""Celery application configuration with multi-priority durable queues."""
from celery import Celery
from kombu import Exchange, Queue

from src.rag.config.settings import settings

celery_app = Celery(
    "rag_pipeline",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["src.rag.workers.tasks"],
)

# Exchange definition
default_exchange = Exchange("rag_exchange", type="direct")

# 3-tier dedicated priority queues
celery_app.conf.task_queues = (
    Queue("high_priority", default_exchange, routing_key="high_priority"),
    Queue("default", default_exchange, routing_key="default"),
    Queue("low_priority", default_exchange, routing_key="low_priority"),
)

celery_app.conf.task_default_queue = "default"
celery_app.conf.task_default_exchange = "rag_exchange"
celery_app.conf.task_default_routing_key = "default"

# Enterprise reliability settings
celery_app.conf.task_acks_late = True
celery_app.conf.worker_prefetch_multiplier = 1
celery_app.conf.task_reject_on_worker_lost = True

# Fail fast when Redis is down (an unreachable broker hung the ingest API for 60 s+), and redeliver a task whose worker
# died mid-run after CELERY_VISIBILITY_TIMEOUT_SECONDS instead of Celery's default hour.
celery_app.conf.broker_transport_options = {
    "visibility_timeout": settings.CELERY_VISIBILITY_TIMEOUT_SECONDS,
    "socket_timeout": 10,
    "socket_connect_timeout": 5,
}
celery_app.conf.task_publish_retry_policy = {"max_retries": 2, "interval_start": 0, "interval_step": 0.5, "interval_max": 1}
# Task status lives in Postgres (TaskService); nothing reads Celery results, and storing them made every publish
# subscribe to the Redis result backend too.
celery_app.conf.task_ignore_result = True

# Task routing
celery_app.conf.task_routes = {
    "src.rag.workers.tasks.process_document_pipeline": {"queue": "default"},
    "process_document_pipeline": {"queue": "default"},
    "src.rag.workers.tasks.sync_sources": {"queue": "low_priority"},
}

# Pull Slack and email into the pipeline on a timer (needs a beat process: `worker -B` in Docker, `celery beat` locally).
celery_app.conf.beat_schedule = {
    "sync-sources": {"task": "src.rag.workers.tasks.sync_sources", "schedule": settings.SOURCE_SYNC_INTERVAL_HOURS * 3600},
}

