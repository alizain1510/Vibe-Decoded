"""Practice questions and grading with a fake model, the no-model fallback, and Markdown export."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from app import projects
from app.llm_provider import LLMResult, set_llm
from app.main import app
from app.practice import validate_grade, validate_questions
from app.storage import LocalStorage, set_storage


class FakeLLM:
    model_id = "fake"

    def __init__(self, reply=None, ok=True):
        self.reply, self.ok, self.calls = reply, ok, []

    def complete(self, system, user, max_tokens=None):
        self.calls.append((system, user))
        if not self.ok:
            return LLMResult.unavailable("no_credentials")
        text = self.reply(system, user) if callable(self.reply) else self.reply
        return LLMResult(ok=True, text=text, model_id=self.model_id)


@pytest.fixture()
def env(tmp_path):
    set_storage(LocalStorage(tmp_path / "data"))
    projects.clear_cache()
    client = TestClient(app)
    pid = client.post("/api/projects/sample").json()["project_id"]
    findings = client.get(f"/api/projects/{pid}/findings").json()["findings"]
    yield client, pid, findings
    set_llm(None)
    set_storage(None)
    projects.clear_cache()


NODES = [{"id": "function:a.py:f:10", "start_line": 10, "end_line": 20}, {"id": "class:a.py:C:30", "start_line": 30, "end_line": 40}]


def test_validate_questions_drops_unknown_nodes_and_bad_citations():
    raw = json.dumps({"questions": [
        {"node_id": "function:a.py:f:10", "question": "Why loop?", "lines": [12, 14], "answer_points": ["a", "b"]},
        {"node_id": "function:a.py:f:10", "question": "What is returned?", "lines": [99, 100]},  # fabricated lines
        {"node_id": "function:zzz:ghost:1", "question": "Invented node?", "lines": [1, 2]},  # unknown node
        {"node_id": "class:a.py:C:30", "question": "As line 5 shows, what is stored?", "lines": [31, 32]},  # prose cites outside
    ]})
    qs = validate_questions(raw, NODES)
    assert [(q["question"], q["lines"], q["line_source"]) for q in qs] == [
        ("Why loop?", [12, 14], "ai"),
        ("What is returned?", [10, 20], "analysis"),  # falls back to the node's own verified range
        ("As line 5 shows, what is stored?", [30, 40], "analysis"),
    ]
    assert validate_questions("nonsense", NODES) is None


def test_validate_grade_clamps_and_checks_lines():
    g = validate_grade(json.dumps({"score": 140, "verdict": "great", "feedback": "Good.", "missing": ["x"], "lines": [50, 60]}), 10, 20)
    assert g["score"] == 100 and g["verdict"] == "correct" and g["lines"] is None
    g = validate_grade(json.dumps({"score": 55, "verdict": "partly correct", "feedback": "See line 12.", "lines": [12, 13]}), 10, 20)
    assert g["lines"] == [12, 13] and g["feedback_verified"]
    assert validate_grade(json.dumps({"score": "high", "feedback": "x"}), 10, 20) is None
    assert validate_grade("no json", 10, 20) is None


def test_questions_from_model_are_grounded_in_the_module(env):
    client, pid, findings = env

    def reply(system, user):
        ids = re.findall(r'"node_id": "([^"]+)"', user)
        starts = {i: int(i.rsplit(":", 1)[1]) for i in ids}
        return json.dumps({"questions": [
            {"node_id": i, "question": f"Explain {i.split(':')[2]}.", "lines": [starts[i], starts[i]], "answer_points": ["p"]}
            for i in ids
        ] + [{"node_id": ids[0], "question": "Fabricated?", "lines": [900, 901]}]})

    fake = FakeLLM(reply)
    set_llm(fake)
    body = client.post(f"/api/projects/{pid}/practice/questions", json={"module": "library.py"}).json()
    assert body["status"] == "ok" and body["source"] == "ai" and len(body["questions"]) == 5
    library_ranges = {f["id"]: (f["start_line"], f["end_line"]) for f in findings if f["file"] == "library.py"}
    for q in body["questions"]:
        start, end = library_ranges[q["node_id"]]
        assert start <= q["lines"][0] <= q["lines"][1] <= end and q["file"] == "library.py"
    system, user = fake.calls[0]
    assert "Never invent names" in system and re.search(r"19 \| +def add_book\(self", user)
    # Cached: same module and level does not call the model again.
    client.post(f"/api/projects/{pid}/practice/questions", json={"module": "library.py"})
    assert len(fake.calls) == 1


def test_questions_fall_back_to_analysis_without_model(env):
    client, pid, findings = env
    set_llm(FakeLLM(ok=False))
    body = client.post(f"/api/projects/{pid}/practice/questions", json={"module": "search.py"}).json()
    assert body["status"] == "ok" and body["source"] == "analysis"
    assert body["message"] == "AI questions are unavailable, so these questions come from the analysis."
    ranges = {f["id"]: (f["start_line"], f["end_line"]) for f in findings}
    assert body["questions"]
    for q in body["questions"]:
        start, end = ranges[q["node_id"]]
        assert start <= q["lines"][0] <= q["lines"][1] <= end
    assert any("stop calling itself" in q["question"] for q in body["questions"])  # merge_sort recursion

    assert client.post(f"/api/projects/{pid}/practice/questions", json={"module": "nope.py"}).status_code == 404


def test_grading_with_and_without_model(env):
    client, pid, findings = env
    node = next(f for f in findings if f["id"].startswith("function:search.py:merge_sort:"))
    set_llm(FakeLLM(json.dumps({"score": 70, "verdict": "partly correct", "feedback": "You found the split.",
                                "missing": ["The merge step"], "lines": [43, 49]})))
    body = client.post(f"/api/projects/{pid}/practice/grade",
                       json={"node_id": node["id"], "question": "How does it stop?", "answer": "It splits the list."}).json()
    assert body["status"] == "ok" and body["score"] == 70 and body["lines"] == [43, 49]

    set_llm(FakeLLM(ok=False))
    body = client.post(f"/api/projects/{pid}/practice/grade",
                       json={"node_id": node["id"], "question": "Q", "answer": "A"}).json()
    assert body["status"] == "unavailable" and "mark it yourself" in body["message"]
    assert client.post(f"/api/projects/{pid}/practice/grade", json={"node_id": node["id"], "question": "Q", "answer": "  "}).status_code == 400
    assert client.post(f"/api/projects/{pid}/practice/grade", json={"node_id": "nope", "question": "Q", "answer": "A"}).status_code == 404


def test_markdown_export_without_model(env):
    client, pid, findings = env
    set_llm(FakeLLM(ok=False))
    res = client.get(f"/api/projects/{pid}/export", params={"format": "markdown"})
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/markdown")
    assert 'filename="library-manager-docs.md"' in res.headers["content-disposition"]
    md = res.text
    for heading in ("# library-manager", "## How it starts", "## Description for a report", "## Architecture",
                    "## Concepts", "## Line reference appendix"):
        assert heading in md
    assert "library-manager has 7 Python files with 55 functions and 9 classes." in md
    assert "| `Library.add_book` | method | `library.py` | 19-32 |" in md
    assert "- self.history (`library.py` line 16): used as a stack" in md
    # Every line reference in the document points inside its file.
    lines = {f["path"]: f["lines"] for f in client.get(f"/api/projects/{pid}/summary").json()["files"]}
    for file, a, b in re.findall(r"`([\w/.-]+\.py)` lines? (\d+)(?:-(\d+))?", md):
        assert 1 <= int(a) <= int(b or a) <= lines[file], (file, a, b)


def test_export_sections_and_cheatsheet(env):
    client, pid, _ = env
    set_llm(FakeLLM(ok=False))
    md = client.get(f"/api/projects/{pid}/export", params={"sections": "appendix"}).text
    assert md.startswith("# library-manager") and "## Line reference appendix" in md and "## Concepts" not in md
    assert client.get(f"/api/projects/{pid}/export", params={"sections": "bogus"}).status_code == 400
    sheet = client.get(f"/api/projects/{pid}/export", params={"format": "cheatsheet"}).text
    assert sheet.startswith("# library-manager: cheat sheet") and "## Key functions" in sheet
    assert "0 high, 5 medium, and 16 low severity issues" in sheet
    assert client.get(f"/api/projects/{pid}/export", params={"format": "pdf"}).status_code == 422
