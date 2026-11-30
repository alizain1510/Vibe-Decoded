"""POST /explain with a fake model: grounding, validation, caching, and graceful fallback."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import projects
from app.llm_provider import LLMResult, set_llm
from app.main import app
from app.prompts import build_explain_prompt
from app.storage import LocalStorage, set_storage

SAMPLE = Path(__file__).resolve().parents[2] / "sample_project"


class FakeLLM:
    model_id = "fake-model"

    def __init__(self, text=None, ok=True, reason=None):
        self.text, self.ok, self.reason = text, ok, reason
        self.calls = []

    def complete(self, system, user, max_tokens=None):
        self.calls.append((system, user))
        if not self.ok:
            return LLMResult.unavailable(self.reason or "no_credentials", model_id=self.model_id)
        return LLMResult(ok=True, text=self.text, model_id=self.model_id)


@pytest.fixture()
def env(tmp_path):
    set_storage(LocalStorage(tmp_path / "data"))
    projects.clear_cache()
    client = TestClient(app)
    pid = client.post("/api/projects/sample").json()["project_id"]
    findings = client.get(f"/api/projects/{pid}/findings").json()["findings"]
    add_book = next(f for f in findings if f["id"].startswith("function:library.py:Library.add_book:"))
    yield client, pid, add_book, findings
    set_llm(None)
    set_storage(None)
    projects.clear_cache()


GOOD = json.dumps({
    "summary": "add_book validates the ISBN, then stores a record keyed by ISBN.",
    "step_by_step": [
        {"text": "Rejects an invalid ISBN.", "lines": [20, 21]},
        {"text": "Increases copies when the ISBN exists.", "lines": [23, 25]},
        {"text": "Saves the catalog to disk.", "lines": [88, 93]},  # outside add_book: must be dropped
    ],
    "concepts_used": ["dictionary", "validation"],
    "gotchas": ["A duplicate ISBN only updates copies."],
})


def test_explain_validates_and_drops_fabricated_citation(env):
    client, pid, node, _ = env
    fake = FakeLLM(GOOD)
    set_llm(fake)
    res = client.post(f"/api/projects/{pid}/explain", json={"node_id": node["id"], "level": "exam", "language": "en"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok" and body["cached"] is False
    assert (body["start_line"], body["end_line"]) == (19, 32)
    assert [s["lines"] for s in body["steps"]] == [[20, 21], [23, 25], None]
    assert [s["verified"] for s in body["steps"]] == [True, True, False]
    assert body["dropped_citations"] == 1


def test_prompt_is_grounded_with_numbered_source(env):
    client, pid, node, _ = env
    fake = FakeLLM(GOOD)
    set_llm(fake)
    client.post(f"/api/projects/{pid}/explain", json={"node_id": node["id"], "level": "beginner", "language": "roman_urdu"})
    system, user = fake.calls[0]
    assert "Never invent line numbers" in system
    sample_lines = (SAMPLE / "library.py").read_text(encoding="utf-8").splitlines()
    assert f"19 | {sample_lines[18]}" in user and f"32 | {sample_lines[31]}" in user
    assert "33 |" not in user and "18 |" not in user  # only the node's own lines
    assert "Cite only line numbers between 19 and 32" in user
    assert "Roman Urdu" in user and "first-year student" in user
    assert '"name": "Library.add_book"' in user


def test_cache_by_node_level_and_language(env):
    client, pid, node, _ = env
    fake = FakeLLM(GOOD)
    set_llm(fake)
    url = f"/api/projects/{pid}/explain"
    first = client.post(url, json={"node_id": node["id"], "level": "beginner", "language": "en"}).json()
    second = client.post(url, json={"node_id": node["id"], "level": "beginner", "language": "en"}).json()
    assert first["cached"] is False and second["cached"] is True and len(fake.calls) == 1
    assert second["steps"] == first["steps"]
    client.post(url, json={"node_id": node["id"], "level": "interviewer", "language": "en"})
    client.post(url, json={"node_id": node["id"], "level": "beginner", "language": "roman_urdu"})
    assert len(fake.calls) == 3


def test_unavailable_model_degrades_gracefully(env):
    client, pid, node, _ = env
    set_llm(FakeLLM(ok=False, reason="no_credentials"))
    res = client.post(f"/api/projects/{pid}/explain", json={"node_id": node["id"]})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "unavailable"
    assert body["message"] == "AI explanations are unavailable. Showing analysis only."
    # Analysis endpoints keep working without the model.
    assert client.get(f"/api/projects/{pid}/summary").status_code == 200


def test_unparseable_answer_is_not_shown_or_cached(env):
    client, pid, node, _ = env
    fake = FakeLLM("Sure! This function adds a book.")
    set_llm(fake)
    url = f"/api/projects/{pid}/explain"
    body = client.post(url, json={"node_id": node["id"]}).json()
    assert body["status"] == "unavailable" and body["reason"] == "unchecked"
    client.post(url, json={"node_id": node["id"]})
    assert len(fake.calls) == 2  # failures are not cached


def test_classes_can_be_explained_and_bad_requests_rejected(env):
    client, pid, _, findings = env
    cls = next(f for f in findings if f["kind"] == "class" and f["name"] == "Category")
    set_llm(FakeLLM(json.dumps({"summary": "A tree of categories.", "step_by_step": [{"text": "Children list.", "lines": [88, 88]}]})))
    body = client.post(f"/api/projects/{pid}/explain", json={"node_id": cls["id"]}).json()
    assert body["status"] == "ok" and body["steps"][0]["lines"] == [88, 88]

    concept = next(f for f in findings if f["kind"] == "structure")
    assert client.post(f"/api/projects/{pid}/explain", json={"node_id": concept["id"]}).status_code == 404
    assert client.post(f"/api/projects/{pid}/explain", json={"node_id": "nope"}).status_code == 404
    assert client.post(f"/api/projects/{pid}/explain", json={"node_id": cls["id"], "level": "expert"}).status_code == 422
    assert client.post("/api/projects/ffffffffffffffff/explain", json={"node_id": cls["id"]}).status_code == 404


def test_long_nodes_are_truncated_in_the_prompt():
    node = {
        "id": "function:big.py:big:1", "kind": "function", "file": "big.py", "start_line": 1, "end_line": 400,
        "details": {"qualname": "big", "is_method": False, "is_async": False, "params": [], "return_annotation": None,
                    "decorators": [], "complexity": 1, "calls": [], "callers": []},
    }
    lines = [f"x{i} = {i}" for i in range(400)]
    _, user = build_explain_prompt(node, lines, [], {}, "beginner", "en")
    assert "220 | x219 = 219" in user and "221 |" not in user and "truncated" in user
    assert "between 1 and 220" in user
