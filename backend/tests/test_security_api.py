"""GET /security and POST /security/explain with a fake model: results, masking, validation, fallback, cache."""

import json

import pytest
from fastapi.testclient import TestClient

from app import projects
from app.llm_provider import LLMResult, set_llm
from app.main import app
from app.storage import LocalStorage, get_storage, set_storage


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


def security(client, pid):
    res = client.get(f"/api/projects/{pid}/security")
    assert res.status_code == 200
    return res.json()


def finding(body, test_id, file=None):
    return next(f for f in body["findings"] if f["test_id"] == test_id and (file is None or f["file"] == file))


def test_report_lists_every_test_and_finding(env):
    client, pid = env
    body = security(client, pid)
    assert body["note"] == "These are static checks. Results can include false positives and cannot find every issue."
    assert len(body["tests"]) == 14
    status = {t["id"]: (t["status"], t["issues"]) for t in body["tests"]}
    assert status["injection"] == ("issues", 2)
    assert status["client_web"] == ("passed", 0)
    assert status["known_vulnerabilities"][0] == "not_run"
    assert all(t["checks"] and t["languages"] for t in body["tests"])
    assert len(body["findings"]) == 15 and body["counts"] == {"critical": 0, "high": 10, "medium": 1, "low": 4, "info": 0}
    assert sorted(body["config_files"]) == [".env", "Dockerfile", "requirements-dev.txt"]


def test_config_files_open_in_the_viewer_with_env_values_masked(env):
    client, pid = env
    dotenv = client.get(f"/api/projects/{pid}/files/.env")
    assert dotenv.status_code == 200
    assert "Sh3lfR34d3r" not in dotenv.text and "LIBRARY_DB_PASSWORD=Sh3********" in dotenv.text
    assert len(dotenv.text.splitlines()) == 3  # same lines, so references still match
    docker = client.get(f"/api/projects/{pid}/files/Dockerfile")
    assert docker.status_code == 200 and "FROM python:latest" in docker.text
    # Config files are not counted as analyzed source files.
    assert [f["path"] for f in client.get(f"/api/projects/{pid}/summary").json()["files"]] == [
        "admin.py", "app.py", "config.py", "library.py", "models.py", "search.py", "utils.py"]


GOOD = json.dumps({
    "summary": "find_member pastes the typed name into the SQL text on line 19, so a crafted name changes the query.",
    "step_by_step": [
        {"text": "Pass the name as a parameter instead of formatting it into the string.", "lines": [19, 19]},
        {"text": "Also validate input.", "lines": [90, 91]},  # outside the code shown: dropped
    ],
    "concepts_used": ["SQL injection"],
    "gotchas": ["If only trusted staff run this, the risk is lower, but the fix is still cheap."],
    "fixed_code": 'conn.execute("SELECT * FROM members WHERE name = ?", (name,))',
})


def test_explain_finding_is_validated_and_cached(env):
    client, pid = env
    fake = FakeLLM(GOOD)
    set_llm(fake)
    target = finding(security(client, pid), "injection")
    assert (target["file"], target["start_line"]) == ("admin.py", 19)
    res = client.post(f"/api/projects/{pid}/security/explain", json={"finding_id": target["id"], "level": "beginner", "language": "en"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok" and body["cached"] is False
    assert [s["lines"] for s in body["steps"]] == [[19, 19], None]
    assert [s["verified"] for s in body["steps"]] == [True, False]
    assert body["dropped_citations"] == 1
    assert body["shown_lines"] == [15, 23] and body["checked_range"] == [15, 23]
    assert body["fixed_code"].startswith("conn.execute(")
    assert body["fallback"]["fix"] == target["fix"]
    system, user = fake.calls[0]
    assert "Never write attack payloads" in system and "15 |" in user and "23 |" in user
    again = client.post(f"/api/projects/{pid}/security/explain", json={"finding_id": target["id"]}).json()
    assert again["cached"] is True and len(fake.calls) == 1


def test_secrets_never_reach_the_model(env):
    client, pid = env
    fake = FakeLLM(GOOD)
    set_llm(fake)
    body = security(client, pid)
    for test_id, file in (("hardcoded_secrets", "config.py"), ("committed_env_files", ".env")):
        client.post(f"/api/projects/{pid}/security/explain", json={"finding_id": finding(body, test_id, file)["id"]})
    sent = " ".join(user for _, user in fake.calls)
    assert "lm-live-4f9a2c71e8d04b6a9c3e" not in sent and "Sh3lfR34d3r" not in sent and "lm-live-7c1e9b2d4f6a8e0c" not in sent
    assert 'LIBRARY_API_KEY = "lm-********"' in sent


def test_unavailable_ai_falls_back_to_the_deterministic_text(env):
    client, pid = env
    set_llm(FakeLLM(ok=False))
    target = finding(security(client, pid), "weak_crypto")
    body = client.post(f"/api/projects/{pid}/security/explain", json={"finding_id": target["id"]}).json()
    assert body["status"] == "unavailable"
    assert body["message"] == "AI explanations are unavailable. Showing analysis only."
    assert body["fallback"] == {k: target[k] for k in ("explanation", "why_it_matters", "fix", "safe_example")}


def test_unparseable_answer_is_not_shown(env):
    client, pid = env
    set_llm(FakeLLM("I think it is fine."))
    target = finding(security(client, pid), "weak_crypto")
    body = client.post(f"/api/projects/{pid}/security/explain", json={"finding_id": target["id"]}).json()
    assert body["status"] == "unavailable" and body["reason"] == "unchecked"


def test_unknown_finding_and_project(env):
    client, pid = env
    res = client.post(f"/api/projects/{pid}/security/explain", json={"finding_id": "nope"})
    assert res.status_code == 404 and "Reload the Security tab" in res.json()["detail"]
    assert client.get("/api/projects/zzzzzzzzzzzzzzzz/security").status_code == 404


def test_older_projects_get_results_from_stored_sources(env):
    client, pid = env
    storage = get_storage()
    analysis = storage.load_json(pid, "analysis.json")
    del analysis["security"]
    storage.save_json(pid, "analysis.json", analysis)
    projects.clear_cache()
    body = security(client, pid)
    status = {t["id"]: t["status"] for t in body["tests"]}
    assert status["committed_env_files"] == status["containers_ci"] == status["unpinned_dependencies"] == "not_run"
    assert status["injection"] == "issues"
    assert "security" in storage.load_json(pid, "analysis.json")


def test_docs_export_has_a_security_summary(env):
    client, pid = env
    md = client.get(f"/api/projects/{pid}/export", params={"sections": "security"}).text
    assert "## Security summary" in md
    assert "_These are static checks. Results can include false positives and cannot find every issue._" in md
    assert "13 of 14 static security tests ran; 15 findings in total." in md
    assert "| High | 10 |" in md and "| Low | 4 |" in md
    assert "| Injection | 2 issues |" in md and "| Client-side web risks | Passed |" in md
    assert "| Known vulnerabilities (OSV.dev) | Not run: Turned off." in md
    assert "- **High** (high confidence): SQL built with an f-string in `admin.py` line 19. Injection, CWE-89." in md
    assert "_5 more findings are listed in the Security tab._" in md
    assert "lm-live" not in md and "Sh3lfR34d3r" not in md
