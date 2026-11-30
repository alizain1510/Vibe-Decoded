import os
from pathlib import Path

import pytest

from app.analyzer.runner import analyze_project

# Bandit is an optional cross-check that takes seconds per run; its own tests turn it back on.
os.environ.setdefault("SECURITY_BANDIT", "0")

FIXTURES = Path(__file__).parent / "fixtures"

# Fixture projects are inputs to the analyzer, never test modules (file_roles has a test_*.py on purpose).
collect_ignore_glob = ["fixtures/*"]
BASIC = FIXTURES / "basic_project"


@pytest.fixture(scope="session")
def basic_result():
    return analyze_project(BASIC)


@pytest.fixture(scope="session")
def functions(basic_result):
    """Function findings keyed by 'file:qualname'."""
    return {
        f"{f['file']}:{f['details']['qualname']}": f
        for f in basic_result["findings"]
        if f["kind"] == "function"
    }


@pytest.fixture(scope="session")
def classes(basic_result):
    return {
        f"{f['file']}:{f['details']['qualname']}": f
        for f in basic_result["findings"]
        if f["kind"] == "class"
    }


CONCEPTS = FIXTURES / "concepts"


@pytest.fixture(scope="session")
def concepts_result():
    return analyze_project(CONCEPTS)


def pick(result, kind: str, concept: str, file: str | None = None) -> list[dict]:
    """Concept findings of one kind and concept, in source order."""
    return [
        f for f in result["findings"]
        if f["kind"] == kind and f["details"].get("concept") == concept and (file is None or f["file"] == file)
    ]


def spans(findings: list[dict]) -> list[tuple[str, int, int]]:
    return [(f["name"], f["start_line"], f["end_line"]) for f in findings]


def write_tree(root: Path, files: dict[str, str]) -> Path:
    """Create files under root from a {relative_path: content} map."""
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root
