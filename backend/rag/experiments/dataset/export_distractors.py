"""One-off: freeze the simulation's generated email / Slack / ticket records as distractors_v1.json.

The records are converted by the simulation's own bridge normalizer (the DocumentSubmissionRequest shape the API
ingests). They hold no gold evidence; they make retrieval realistic (hundreds of off-topic enterprise documents).
Reads the repo-root simulation.db; writes nothing to it. Already run; rerunning on a grown simulation.db would change
the corpus, so it refuses to overwrite.

    .venv/Scripts/python.exe -m experiments.dataset.export_distractors
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("distractors_v1.json")


def main() -> None:
    assert not OUT.exists(), f"{OUT} is frozen; write distractors_v2.json instead"
    sys.path.insert(0, str(ROOT / "simulation"))
    from app.bridge import _SOURCE_TABLES  # noqa: E402  (simulation's own package, needs the path above)
    from app.database import SessionLocal  # noqa: E402

    db = SessionLocal()
    try:
        docs = [to_doc(row).model_dump(mode="json") for model, to_doc in _SOURCE_TABLES.values() for row in db.query(model).all()]
    finally:
        db.close()
    OUT.write_text(json.dumps(docs, indent=0))
    print(f"wrote {len(docs)} distractors to {OUT}")


if __name__ == "__main__":
    main()
