"""Gold-label schema for the experiment question bank.

Evidence is labelled as verbatim quotes, not chunk ids, so one gold set scores every chunking (256, 512, child/parent,
long chunks). A retrieved unit supports an evidence item when it comes from that document and contains every quote of
the item. `validate.py` checks each quote against the cleaned text and records the passage (section) id it falls in.
"""
from dataclasses import dataclass, field

CATEGORIES = ("factual", "context", "thread", "cross_doc", "exact", "table", "conflict", "ambiguous", "distractor",
              "permission", "unanswerable")

_DIFFICULTY = {"factual": "easy", "context": "medium", "thread": "medium", "cross_doc": "hard", "exact": "medium",
               "table": "medium", "conflict": "hard", "ambiguous": "hard", "distractor": "medium", "permission": "medium",
               "unanswerable": "hard"}


@dataclass(frozen=True)
class Evidence:
    """One fact the answer needs: every quote must sit in one retrieved unit of `doc` (source_document_id)."""
    doc: str
    quotes: tuple[str, ...]


def E(doc: str, *quotes: str) -> Evidence:
    return Evidence(doc, quotes)


@dataclass(frozen=True)
class Question:
    qid: str
    text: str
    category: str
    answer: str
    evidence: tuple[Evidence, ...] = ()  # empty = must abstain (not in the corpus, or not visible to `groups`)
    stale: tuple[Evidence, ...] = ()  # outdated or superseded statements that must not win over `evidence`
    groups: tuple[str, ...] = ("all",)  # asking user's access groups; documents carry metadata.acl
    filters: dict = field(default_factory=dict)  # same filter keys as POST /api/v1/search
    difficulty: str = ""

    def __post_init__(self) -> None:
        assert self.category in CATEGORIES, self.category
        if not self.difficulty:
            object.__setattr__(self, "difficulty", _DIFFICULTY[self.category])

    @property
    def answerable(self) -> bool:
        return bool(self.evidence)
