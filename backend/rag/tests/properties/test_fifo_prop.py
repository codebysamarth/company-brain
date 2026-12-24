"""Property 27: FIFO within a priority level.

Tasks are published through the real app (routing, queues, exchange) onto an in-memory kombu broker and consumed
the way the worker does (one unacked message at a time: prefetch 1, late ack), so each queue must hand them back
in publish order. Redis lists, the production broker, keep the same order.
"""
from hypothesis import given
from hypothesis import strategies as st
from kombu import Connection, Producer

from src.rag.workers.celery_app import celery_app
from src.rag.workers.tasks import process_document_pipeline

_QUEUES = ["high_priority", "default", "low_priority"]


@given(st.lists(st.sampled_from(_QUEUES), min_size=1, max_size=40))
def test_p27_each_priority_queue_is_consumed_in_enqueue_order(queues):
    assert celery_app.conf.worker_prefetch_multiplier == 1 and celery_app.conf.task_acks_late is True
    sent: dict[str, list[str]] = {q: [] for q in _QUEUES}
    with Connection("memory://") as conn:
        producer = Producer(conn)
        for n, queue in enumerate(queues):
            # ignore_result: no subscription on the Redis result backend, so the test needs no live service
            process_document_pipeline.apply_async(kwargs={"task_id": f"t{n}", "raw_payload": {}}, queue=queue,
                                                  producer=producer, ignore_result=True)
            sent[queue].append(f"t{n}")
        for queue, expected in sent.items():
            consumer = conn.SimpleQueue(celery_app.amqp.queues[queue])
            got = []
            for _ in expected:
                message = consumer.get(timeout=1)
                got.append(message.payload[1]["task_id"])
                message.ack()
            consumer.close()
            assert got == expected
