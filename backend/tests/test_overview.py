"""Project overview: grounded facts, count checking, key-part citations, and fallback."""

import json

import pytest
from fastapi.testclient import TestClient

from app import projects
from app.llm_provider import LLMResult, set_llm
from app.main import app
from app.storage import LocalStorage, set_storage
from app.validator import validate_overview, wrong_counts

TOTALS = {"files": 6, "functions": 47, "methods": 31, "classes": 9}


def test_wrong_counts_are_detected_in_digits_and_words():
    assert wrong_counts("It has 6 files and 9 classes.", TOTALS) == []
    assert wrong_counts("It has seven files.", TOTALS) == ["seven files"]
    assert wrong_counts("Across 50 functions and 1 class.", TOTALS) == ["50 functions", "1 class"]
    assert wrong_counts("31 methods live in 6 Python files.", TOTALS) == []
    assert wrong_counts("Line 12 of the file.", TOTALS) == []


def test_sentences_with_wrong_counts_are_removed_and_citations_checked():
    raw = json.dumps({
        "summary": "A library manager. It has 7 files. Members borrow books.",
        "key_parts": [
            {"text": "The Library class holds the catalog.", "file": "library.py", "lines": [10, 93]},
            {"text": "Invented helper.", "file": "library.py", "lines": [200, 210]},
            {"text": "A file that does not exist.", "file": "nope.py", "lines": [1, 2]},
            {"text": "It defines 12 classes.", "file": "models.py", "lines": [7, 16]},
        ],
    })
    ranges = {"library.py": [(10, 93), (19, 32)], "models.py": [(7, 16)]}
    checked = validate_overview(raw, TOTALS, ranges)
    assert checked.summary == "A library manager. Members borrow books."
    assert checked.removed_sentences == ["It has 7 files."]
    assert [(p.file, p.lines, p.verified) for p in checked.key_parts] == [
        ("library.py", [10, 93], True),
        (None, None, False),
        (None, None, False),
    ]
    assert checked.dropped_citations == 3


def test_unusable_overview_returns_none():
    assert validate_overview("no json", TOTALS, {}) is None
    assert validate_overview(json.dumps({"summary": "It has 99 files."}), TOTALS, {}) is None


class FakeLLM:
    model_id = "fake"

    def __init__(self, text=None, ok=True):
        self.text, self.ok, self.calls = text, ok, []

    def complete(self, system, user, max_tokens=None):
        self.calls.append((system, user))
        if not self.ok:
            return LLMResult.unavailable("no_credentials")
        return LLMResult(ok=True, text=self.text, model_id=self.model_id)


@pytest.fixture()
def env(tmp_path):
    set_storage(LocalStorage(tmp_path / "data"))
    projects.clear_cache()
    client = TestClient(app)
    pid = client.post("/api/projects/sample").json()["project_id"]
    yield client, pid
    set_llm(None)
    set_storage(None)
    projects.clear_cache()


def test_overview_endpoint_grounds_validates_and_caches(env):
    client, pid = env
    fake = FakeLLM(json.dumps({
        "summary": "library-manager is a command-line library system with 6 files and 47 functions. It tracks loans.",
        "key_parts": [{"text": "main parses the command line.", "file": "app.py", "lines": [53, 63]}],
    }))
    set_llm(fake)
    url = f"/api/projects/{pid}/explain"
    body = client.post(url, json={"node_id": "project"}).json()
    assert body["status"] == "ok" and body["cached"] is False
    assert body["key_parts"][0]["lines"] == [53, 63] and body["key_parts"][0]["verified"]
    system, user = fake.calls[0]
    assert "Never invent file names" in system
    assert '"functions": 47' in user and '"app.py"' in user and '"main_block"' in user
    assert client.post(url, json={"node_id": "project"}).json()["cached"] is True
    assert len(fake.calls) == 1


def test_overview_without_model_falls_back(env):
    client, pid = env
    set_llm(FakeLLM(ok=False))
    body = client.post(f"/api/projects/{pid}/explain", json={"node_id": "project"}).json()
    assert body["status"] == "unavailable"
    assert body["message"] == "AI explanations are unavailable. Showing analysis only."
