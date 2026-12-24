"""Properties 1-2: extraction."""
from datetime import timezone

from hypothesis import given
from hypothesis import strategies as st

from src.rag.models.schemas import SourceType
from src.rag.services.extraction import SourceExtractor
from tests.properties._support import ids, words

timestamps = st.datetimes(timezones=st.just(timezone.utc))


@given(source=st.sampled_from(SourceType), source_id=ids, author=words, ts=timestamps, top_level=st.booleans())
def test_p1_extraction_preserves_document_metadata(source, source_id, author, ts, top_level):
    """Property 1: source_type, author, timestamp and source_document_id come out identical, whether the client
    sends author/timestamp at the top level (design-doc request) or inside `metadata` (JSON, so ISO strings)."""
    fields = {"author": author, "timestamp": ts.isoformat()}
    payload = {"source_type": source.value, "source_document_id": source_id, "content": "Body text here."}
    payload |= fields if top_level else {"metadata": fields}

    _, meta = SourceExtractor.extract(source, payload)

    assert (meta.source_type, meta.source_document_id, meta.author, meta.timestamp) == (source, source_id, author, ts)


@given(st.lists(st.tuples(st.sampled_from([*SourceType, "fax"]), ids), max_size=20))
def test_p2_batch_completion_counts_add_up(batch):
    """Property 2: succeeded + failed == total for any mix; here an unknown source type is the failure."""
    payloads = [{"source_type": getattr(s, "value", s), "source_document_id": i, "content": "x"} for s, i in batch]

    event = SourceExtractor.extract_batch(payloads).event

    assert event.succeeded + event.failed == event.total == len(batch)
    assert event.failed == sum(s == "fax" for s, _ in batch)
