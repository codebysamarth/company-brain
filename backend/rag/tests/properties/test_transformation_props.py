"""Properties 3-4: transformation."""
import re

from hypothesis import given
from hypothesis import strategies as st

from src.rag.models.documents import DocumentMetadata, NormalizedDocument
from src.rag.models.schemas import SourceType
from src.rag.services.extraction import SourceExtractor
from src.rag.services.transformation import TransformationService
from tests.properties._support import ids, words


@given(source=st.sampled_from(SourceType), source_id=ids, body=st.lists(words, min_size=1, max_size=40),
       title=st.one_of(st.none(), words))
def test_p3_transformation_yields_a_valid_normalized_document(source, source_id, body, title):
    """Property 3: any extracted document normalizes to non-empty title, body_text and source_reference, with
    metadata, and the result passes schema validation."""
    payload = {"source_type": source.value, "source_document_id": source_id, "content": " ".join(body) + "."}
    if title:
        payload["title"] = title
    text, meta = SourceExtractor.extract(source, payload)

    doc = TransformationService().normalize_document("doc-1", text, meta, f"{source.value}:{source_id}")

    assert doc.title.strip() and doc.body_text.strip() and doc.source_reference and doc.metadata == meta
    NormalizedDocument.model_validate(doc.model_dump())


_WIKI = DocumentMetadata(source_type=SourceType.WIKI, source_document_id="x")


def _html(w: list[str]) -> str:
    return (f"<html><body><div class='x'><h2>{w[0]}</h2><p><b>{w[1]}</b> <i>{w[2]}</i> "
            f"<a href='https://example.test/{w[3]}'>{w[3]}</a></p><ul><li>{w[4]}</li></ul></div></body></html>")


def _markdown(w: list[str]) -> str:
    return (f"# {w[0]}\n\n**{w[1]}** _{w[2]}_ [{w[3]}](https://example.test/{w[3]}) `{w[4]}`\n\n"
            f"- {w[5]}\n> {w[6]}\n")


@given(w=st.lists(words, min_size=7, max_size=7), markup=st.sampled_from([_html, _markdown]))
def test_p4_formatting_artifacts_are_stripped_and_text_kept(w, markup):
    """Property 4: no HTML tag or markdown syntax survives, and every word of the content does."""
    body = TransformationService().normalize_document("d", markup(w), _WIKI, "wiki:x").body_text

    assert not re.search(r"<[^>]+>|\*\*|__|\]\(|`|^\s*#|^\s*[-*>]\s", body, re.MULTILINE), body
    assert all(word in body for word in w[: 5 if markup is _html else 7])
