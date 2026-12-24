"""Validate the gold labels against the corpus and freeze them as gold_v1.json (questions, passage ids, split, hash).

Every quote must occur in its document's cleaned body and inside one section, and every question needs a known
category. The split is deterministic: within each category every third question goes to the held-out test set.

    .venv/Scripts/python.exe -m experiments.dataset.validate
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

from experiments.dataset.corpus_v1 import VERSION, documents
from experiments.dataset.questions_v1 import questions
from experiments.dataset.schema import Question
from experiments.harness.corpus import Doc, load_corpus

GOLD_PATH = Path(__file__).with_name(f"gold_{VERSION}.json")


def splits(qs: list[Question]) -> dict[str, str]:
    seen: Counter = Counter()
    out = {}
    for q in qs:
        out[q.qid] = "test" if seen[q.category] % 3 == 2 else "dev"
        seen[q.category] += 1
    return out


def dataset_hash() -> str:
    """Changes whenever a document or a label changes; every result file records it."""
    blob = json.dumps([documents(), [repr(q) for q in questions()]], sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def _passage(doc: Doc, quotes: tuple[str, ...]) -> str:
    title_and_body = f"{doc.title}\n{doc.norm.body_text}"
    missing = [q for q in quotes if q not in title_and_body]
    assert not missing, f"{doc.doc_id}: quotes not in the document: {missing}"
    homes = [s.sid for s in doc.sections if all(q in f"{doc.title}\n{s.text}" for q in quotes)]
    assert homes, f"{doc.doc_id}: quotes {quotes} span sections"
    return homes[0]


def main() -> None:
    docs = {d.doc_id: d for d in load_corpus()}
    qs = questions()
    assert len({q.qid for q in qs}) == len(qs), "duplicate qid"
    split = splits(qs)
    gold = []
    for q in qs:
        for ev in (*q.evidence, *q.stale):
            assert ev.doc in docs, f"{q.qid}: unknown doc {ev.doc}"
            assert set(docs[ev.doc].acl) & set(q.groups), f"{q.qid}: evidence doc {ev.doc} not visible to {q.groups}"
        gold.append({
            "qid": q.qid, "question": q.text, "category": q.category, "difficulty": q.difficulty, "split": split[q.qid],
            "answerable": q.answerable, "expected_answer": q.answer, "user_groups": list(q.groups), "filters": q.filters,
            "evidence": [{"doc": e.doc, "passage": _passage(docs[e.doc], e.quotes), "quotes": list(e.quotes)} for e in q.evidence],
            "stale_evidence": [{"doc": e.doc, "passage": _passage(docs[e.doc], e.quotes), "quotes": list(e.quotes)} for e in q.stale],
        })
    out = {"version": VERSION, "dataset_hash": dataset_hash(), "documents": len(docs),
           "passages": sum(len(d.sections) for d in docs.values()), "questions": gold}
    GOLD_PATH.write_text(json.dumps(out, indent=1))
    by_cat = Counter((g["category"], g["split"]) for g in gold)
    print(f"{len(docs)} docs, {out['passages']} passages, {len(gold)} questions, hash {out['dataset_hash']}")
    for cat in sorted({c for c, _ in by_cat}):
        print(f"  {cat:13s} dev {by_cat[(cat, 'dev')]:3d}  test {by_cat[(cat, 'test')]:3d}")
    print(f"wrote {GOLD_PATH}")


if __name__ == "__main__":
    main()
