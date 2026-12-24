"""The traceability matrix (docs/traceability.md) stays complete and accurate.

Every acceptance criterion and correctness property of the requirements document must be
listed, each with at least one test, and every test named must exist.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = (ROOT / "docs" / "traceability.md").read_text(encoding="utf-8")

# Acceptance criteria per requirement in the requirements document.
CRITERIA_PER_REQUIREMENT = {1: 5, 2: 5, 3: 5, 4: 5, 5: 5, 6: 5, 7: 6, 8: 6, 9: 5, 10: 5}
REFERENCE = re.compile(r"`(tests/test_[a-z_]+\.py)::(test_[a-z0-9_]+)`")


def rows(first_cell: str) -> dict[str, str]:
    pattern = re.compile(rf"^\| ({first_cell}) \|(.*)$", re.MULTILINE)
    return {m.group(1): m.group(2) for m in pattern.finditer(MATRIX)}


def test_every_acceptance_criterion_is_traced_to_a_test() -> None:
    criteria = rows(r"\d+\.\d+")
    expected = {f"{r}.{c}" for r, n in CRITERIA_PER_REQUIREMENT.items() for c in range(1, n + 1)}
    assert set(criteria) == expected
    assert all(REFERENCE.search(rest) for rest in criteria.values())


def test_every_correctness_property_is_traced_to_a_test() -> None:
    properties = rows(r"P\d+")
    assert set(properties) == {f"P{n}" for n in range(1, 36)}
    assert all(REFERENCE.search(rest) for rest in properties.values())


def test_every_referenced_test_exists() -> None:
    references = REFERENCE.findall(MATRIX)
    assert references
    defined: dict[str, set[str]] = {}
    for path, name in references:
        if path not in defined:
            tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
            defined[path] = {
                node.name for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
        assert name in defined[path], f"{path}::{name} does not exist"
