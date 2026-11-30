"""POST /file-purpose with a fake model: validation, fallback, caching, summary, and export."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import projects
from app.explain import UNAVAILABLE_MESSAGE
from app.llm_provider import LLMResult, set_llm
from app.main import app
from app.storage import LocalStorage, get_storage, set_storage
from app.validator import validate_file_purpose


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
    yield client, pid
    set_llm(None)
    set_storage(None)
    projects.clear_cache()


GOOD = json.dumps({
    "purpose": "`library.py` holds the `Library` class that manages books, members, and loans.",
    "description": (
        "The `Library` class starts at line 10. `Library.borrow` lends a copy to a member (lines 39-54). "
        "It also keeps an `inventory.py` cache."  # invented file: removed
    ),
    "connections": "It uses `config.py`, `models.py`, and `utils.py`, and `app.py` uses it. It is called from line 500.",  # bad line
})


def purpose(client, pid, path="library.py", **extra):
    return client.post(f"/api/projects/{pid}/file-purpose", json={"path": path, **extra})


def test_summary_includes_file_roles(env):
    client, pid = env
    info = client.get(f"/api/projects/{pid}/summary").json()["file_info"]
    assert info["app.py"]["role"] == "entry_point"
    assert info["library.py"]["purpose"].startswith("Defines 1 class (Library) with 9 methods.")


def test_file_purpose_is_validated(env):
    client, pid = env
    fake = FakeLLM(GOOD)
    set_llm(fake)
    res = purpose(client, pid)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok" and body["cached"] is False
    assert body["purpose"] == "`library.py` holds the `Library` class that manages books, members, and loans."
    assert body["description"] == "The `Library` class starts at line 10. `Library.borrow` lends a copy to a member (lines 39-54)."
    assert body["connections"] == "It uses `config.py`, `models.py`, and `utils.py`, and `app.py` uses it."
    assert body["removed_sentences"] == 2
    assert body["role_label"] == "General"
    # The prompt carries facts only: the role, definitions with lines, and linked file names.
    system, user = fake.calls[0]
    assert "Never invent file names" in system
    assert '"used_by": ["app.py"]' in user and '"name": "Library", "lines": [10, 93]' in user
    assert "def add_book" not in user  # no source code is sent


def test_file_purpose_is_cached_by_file_level_and_language(env):
    client, pid = env
    fake = FakeLLM(GOOD)
    set_llm(fake)
    purpose(client, pid)
    again = purpose(client, pid).json()
    assert again["cached"] is True and len(fake.calls) == 1
    purpose(client, pid, level="exam")
    purpose(client, pid, language="roman_urdu")
    assert len(fake.calls) == 3


def test_unavailable_falls_back_to_analysis(env):
    client, pid = env
    set_llm(FakeLLM(ok=False))
    body = purpose(client, pid, path="models.py").json()
    assert body["status"] == "unavailable"
    assert body["message"] == UNAVAILABLE_MESSAGE == "AI explanations are unavailable. Showing analysis only."
    assert body["fallback_purpose"] == (
        "Defines 8 classes (Person, Member, Librarian and 5 more) with 22 methods. Used by app.py and library.py."
    )


def test_invented_purpose_is_not_shown(env):
    client, pid = env
    set_llm(FakeLLM(json.dumps({"purpose": "It talks to `payments.py` through `StripeClient`.", "description": "", "connections": ""})))
    body = purpose(client, pid).json()
    assert body["status"] == "unavailable" and body["reason"] == "unchecked"
    assert body["fallback_purpose"].startswith("Defines 1 class (Library)")


def test_unknown_file_is_404(env):
    client, pid = env
    res = purpose(client, pid, path="nope.py")
    assert res.status_code == 404 and "Pick a file from the project tree" in res.json()["detail"]


def test_export_has_files_table_and_purpose_lines(env):
    client, pid = env
    set_llm(FakeLLM(GOOD))
    purpose(client, pid)  # library.py now has a checked AI purpose in the cache
    md = client.get(f"/api/projects/{pid}/export", params={"sections": "files"}).text
    assert "## Files" in md
    assert "| File | Role | Lines | Functions | Classes |" in md
    assert "| `app.py` | Entry point | 67 | 4 | 0 |" in md
    assert "| `models.py` | Data models | 107 | 22 | 8 |" in md
    assert "- `library.py` (general): `library.py` holds the `Library` class that manages books, members, and loans." in md
    assert "- `utils.py` (utilities): Defines 8 functions. Used by app.py and library.py." in md
    assert "1 purpose line was written by AI" in md


def test_old_analysis_gets_file_roles_lazily(env):
    client, pid = env
    storage = get_storage()
    analysis = storage.load_json(pid, "analysis.json")
    del analysis["file_info"]
    storage.save_json(pid, "analysis.json", analysis)
    projects.clear_cache()
    info = client.get(f"/api/projects/{pid}/summary").json()["file_info"]
    assert info["config.py"]["role"] == "config"
    assert "file_info" in storage.load_json(pid, "analysis.json")


def test_validator_rules():
    facts = '{"file": "a.py", "classes": [{"name": "Cart", "lines": [3, 9]}]}'
    files = {"a.py", "pkg/b.py"}
    counts = {"class": {1}, "function": {2, 4}, "method": {2}}
    raw = json.dumps({
        "purpose": "Defines the `Cart` class used by `b.py`.",
        "description": "It has 1 class. It has 3 classes. Line 4 adds items. Line 12 saves. It runs on Node.js.",
        "connections": "It relies on `Basket`.",
    })
    out = validate_file_purpose(raw, facts, files, [(3, 9)], counts)
    assert out.purpose == "Defines the `Cart` class used by `b.py`."
    assert out.description == "It has 1 class. Line 4 adds items. It runs on Node.js."
    assert out.connections == ""
    assert out.removed_sentences == 3
    assert validate_file_purpose("not json", facts, files, [], counts) is None
