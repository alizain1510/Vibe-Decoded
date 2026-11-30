"""Security tests: exact lines on vulnerable fixtures, nothing on safe ones, plus the engine itself.

Fixtures live in tests/fixtures/security/<test>/. Files named safe.* (and the safe/ folders) hold the
fixed versions and must produce no findings for their test.
"""

import io
import json
import os
import zipfile
from functools import lru_cache
from pathlib import Path

import pytest

from app.analyzer.runner import analyze_project
from app.analyzer.security import TESTS, run_tests
from app.analyzer.security import bandit_check, dependencies
from app.analyzer.security.base import SecurityProject, SourceFile, mask
from app.ingest import Limits, extract_zip

SEC = Path(__file__).parent / "fixtures" / "security"
SAMPLE = Path(__file__).resolve().parents[2] / "sample_project"


@lru_cache(maxsize=None)
def report(folder: str) -> dict:
    return analyze_project(SEC / folder if not Path(folder).is_absolute() else Path(folder))["security"]


def found(folder: str, test_id: str, file: str | None = None) -> list[tuple]:
    return [
        (f["file"], f["start_line"], f["end_line"], f["title"])
        for f in report(folder)["findings"]
        if f["test_id"] == test_id and (file is None or f["file"] == file)
    ]


def ordered(items):
    return sorted(items)


# ---- 1 hardcoded secrets ---------------------------------------------------------------------------


def test_secrets_exact_lines_and_confidence():
    got = {(f["file"], f["start_line"]): (f["title"], f["confidence"]) for f in report("secrets")["findings"] if f["test_id"] == "hardcoded_secrets"}
    assert got == {
        ("config.yml", 3): ("Hardcoded secret", "high"),
        ("vulnerable.py", 4): ("Hardcoded secret", "high"),  # long and random
        ("vulnerable.py", 5): ("Password in a connection string", "high"),
        ("vulnerable.py", 6): ("Hardcoded secret", "medium"),  # short, simple password
        ("vulnerable.py", 7): ("Hardcoded secret", "low"),  # "your_api_key_here" is a placeholder
    }


def test_secrets_safe_file_is_clean():
    assert found("secrets", "hardcoded_secrets", "safe.py") == []


def test_secrets_are_masked_everywhere():
    text = json.dumps(report("secrets"))
    for secret in ("q8Zr2Lm9Xv4Tn7Kp1Wc6Hy3B", "Sup3rS3cretPw", "Zx81Kq2Lp0Vm7Rt5Wn4Ty6Ub", "letmein1"):
        assert secret not in text
    line4 = next(f for f in report("secrets")["findings"] if f["file"] == "vulnerable.py" and f["start_line"] == 4)
    assert line4["snippet"] == 'STRIPE_SECRET = "q8Z********"'
    assert mask("abcdefgh") == "abc********"


def test_secrets_token_formats_and_private_keys(tmp_path):
    # Built at runtime so no key-shaped string is committed.
    aws = "AKIA" + "Q" * 4 + "7RT2XLMN4VZ8"
    key = "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIBOgIBAAJBAKj34GkxFhD90vcNLYLInFEX6Ppy1tPf9Cnzj4p4WGeKL\n-----END RSA " + "PRIVATE KEY-----\n"
    (tmp_path / "keys.py").write_text(f'aws_id = "{aws}"\n\nPEM = """\n{key}"""\n', encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_keys.py").write_text('API_TOKEN = "Qm9vbGVhbkNhdHM0NDQ2MTJxd2Vy"\n', encoding="utf-8")
    sec = analyze_project(tmp_path)["security"]
    got = {(f["file"], f["start_line"], f["end_line"]): (f["severity"], f["confidence"]) for f in sec["findings"] if f["test_id"] == "hardcoded_secrets"}
    assert got[("keys.py", 1, 1)] == ("critical", "high")
    assert got[("keys.py", 4, 6)] == ("critical", "high")  # header to footer
    assert got[("tests/test_keys.py", 1, 1)] == ("high", "medium")  # lowered: test file
    assert aws not in json.dumps(sec) and "MIIBOgIBAAJBAKj34" not in json.dumps(sec)


# ---- 2 committed environment files ---------------------------------------------------------------------


def test_env_file_committed():
    findings = [f for f in report("env_files/committed")["findings"] if f["test_id"] == "committed_env_files"]
    assert [(f["file"], f["start_line"], f["end_line"], f["severity"], f["confidence"]) for f in findings] == [(".env", 2, 4, "high", "high")]
    assert "Tr0ub4dor9" not in findings[0]["snippet"] and "STRIPE_API_KEY=sk_********" in findings[0]["snippet"]
    # The empty .env.example template is not reported.


def test_env_file_excluded_by_gitignore_is_not_reported(tmp_path):
    (tmp_path / "app.py").write_text("import os\nTOKEN = os.environ['SECRET_TOKEN']\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET_TOKEN=abc123def456ghi789\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("# local settings\n.env\n", encoding="utf-8")
    assert [f for f in analyze_project(tmp_path)["security"]["findings"] if f["test_id"] == "committed_env_files"] == []


# ---- 3 injection ---------------------------------------------------------------------------------------------


def test_injection_exact_lines():
    assert ordered(found("injection", "injection")) == ordered([
        ("vulnerable.py", 8, 8, "SQL built with an f-string"),
        ("vulnerable.py", 14, 14, "SQL built with concatenation"),  # built on line 12
        ("vulnerable.py", 19, 19, "shell=True with a non-literal command"),
        ("vulnerable.py", 20, 20, "os.system() with a non-literal command"),
        ("vulnerable.py", 24, 24, "eval() on non-literal input"),
        ("server.js", 5, 5, "SQL built with a template string"),
        ("server.js", 9, 9, "exec() with a non-literal command"),
        ("Repo.java", 5, 5, "SQL built with concatenation"),
        ("run.c", 7, 7, "system() with a non-literal command"),
    ])


def test_injection_safe_code_is_clean():
    assert found("injection", "injection", "safe.py") == []
    lines = {(f, s) for f, s, _, _ in found("injection", "injection")}
    assert ("server.js", 13) not in lines and ("Repo.java", 9) not in lines and ("run.c", 11) not in lines


# ---- 4 unsafe deserialization -----------------------------------------------------------------------------------


def test_deserialization_exact_lines():
    assert ordered(found("deserialization", "unsafe_deserialization")) == ordered([
        ("vulnerable.py", 8, 8, "pickle.loads()"),
        ("vulnerable.py", 12, 12, "yaml.load without a safe loader"),
        ("vulnerable.py", 16, 16, "yaml.load without a safe loader"),
        ("Store.java", 5, 5, "new ObjectInputStream()"),
    ])
    assert found("deserialization", "unsafe_deserialization", "safe.py") == []


# ---- 5 weak cryptography ------------------------------------------------------------------------------------------


def test_weak_crypto_exact_lines():
    assert ordered(found("crypto", "weak_crypto")) == ordered([
        ("vulnerable.py", 9, 9, "MD5 used for a password"),
        ("vulnerable.py", 13, 13, "random used for a token"),
        ("vulnerable.py", 17, 17, "AES in ECB mode"),
        ("vulnerable.py", 17, 17, "Hardcoded key"),
        ("vulnerable.py", 22, 22, "DES cipher"),
        ("tokens.js", 4, 4, "Math.random used for a token"),
    ])
    # md5 for a checksum, random.shuffle for a deck, secrets.token_urlsafe: all fine.
    assert found("crypto", "weak_crypto", "safe.py") == []
    key = next(f for f in report("crypto")["findings"] if f["title"] == "Hardcoded key")
    assert "0123456789abcdef" not in key["snippet"]


# ---- 6 insecure configuration -----------------------------------------------------------------------------------------


def test_insecure_config_exact_lines():
    assert ordered(found("insecure_config", "insecure_config")) == ordered([
        ("vulnerable.py", 8, 8, "Hardcoded framework secret key"),
        ("vulnerable.py", 11, 11, "Wildcard CORS with credentials"),
        ("vulnerable.py", 15, 15, "TLS verification turned off"),
        ("vulnerable.py", 19, 19, "Debug mode on a public address"),
        ("server.js", 6, 6, "CORS open to every origin"),
        ("server.js", 7, 7, "TLS verification turned off"),
    ])
    assert found("insecure_config", "insecure_config", "safe.py") == []


# ---- 7 path and file handling -------------------------------------------------------------------------------------------


def test_path_handling_exact_lines():
    assert ordered(found("paths", "path_handling")) == ordered([
        ("vulnerable.py", 12, 12, "flask.send_file() with a path from request data"),
        ("vulnerable.py", 17, 17, "open() with a path from a route parameter"),
        ("vulnerable.py", 23, 23, "tar extraction without a filter"),
        ("server.js", 5, 5, "sendFile() with a request-supplied path"),
        ("server.js", 10, 10, "readFile() with a request-supplied path"),
    ])
    # secure_filename, a resolve + is_relative_to check, filter="data", and sendFile's root option.
    assert found("paths", "path_handling", "safe.py") == []


# ---- 8 client-side web risks ----------------------------------------------------------------------------------------------


def test_client_web_exact_lines():
    assert ordered(found("client_web", "client_web")) == ordered([
        ("app.js", 3, 3, "innerHTML with non-constant HTML"),
        ("app.js", 7, 7, "document.write() with non-constant HTML"),
        ("app.js", 11, 11, "eval() on non-literal input"),
        ("app.js", 15, 15, "Token kept in localStorage"),
        ("Comment.tsx", 4, 4, "dangerouslySetInnerHTML without a sanitizer"),
    ])
    # textContent, a constant innerHTML, a non-secret localStorage key, and DOMPurify.sanitize are fine.
    assert all(line < 18 for f, line, _, _ in found("client_web", "client_web") if f == "app.js")
    assert ("Comment.tsx", 8) not in {(f, s) for f, s, _, _ in found("client_web", "client_web")}


# ---- 9 authentication heuristics ------------------------------------------------------------------------------------------


def test_authentication_exact_lines():
    assert ordered(found("auth", "authentication")) == ordered([
        ("vulnerable.py", 10, 10, "Password stored as plain text"),
        ("vulnerable.py", 15, 15, "Password compared as plain text"),
        ("vulnerable.py", 19, 19, "JWT accepts the none algorithm"),
        ("vulnerable.py", 19, 19, "Weak literal JWT secret"),
        ("vulnerable.py", 22, 25, "DELETE /users/{user_id} has no visible auth"),
    ])
    route = next(f for f in report("auth")["findings"] if f["title"].startswith("DELETE"))
    assert route["confidence"] in ("low", "medium") and "heuristic" in route["explanation"]
    # Hashed storage, check_password_hash, an env key, Depends(require_admin), and comparing two new passwords.
    assert found("auth", "authentication", "safe.py") == []


# ---- 10 error handling --------------------------------------------------------------------------------------------------


def test_error_handling_exact_lines():
    assert ordered(found("error_handling", "error_handling")) == ordered([
        ("vulnerable.py", 16, 16, "Error details sent to the client"),
        ("vulnerable.py", 22, 23, "Exception swallowed"),
        ("vulnerable.py", 27, 27, "Secret written to a log"),
        ("client.js", 4, 4, "Exception swallowed"),
        ("client.js", 8, 8, "Stack trace sent to the client"),
    ])
    assert found("error_handling", "error_handling", "safe.py") == []


# ---- 11 dependencies -----------------------------------------------------------------------------------------------------


def test_unpinned_dependencies_exact_lines():
    assert ordered(found("dependencies/vulnerable", "unpinned_dependencies")) == ordered([
        ("requirements.txt", 2, 2, "flask is not pinned"),
        ("requirements.txt", 3, 3, "requests is not pinned"),
        ("requirements.txt", 5, 5, "Dependency from a URL without a fixed commit"),
        ("web/package.json", 4, 4, "express is not pinned"),
        ("web/package.json", 5, 5, "lodash is not pinned"),  # ^ range with no lock file
    ])
    # Exact pins, and a ^ range next to package-lock.json.
    assert found("dependencies/safe", "unpinned_dependencies") == []


def _osv_status(folder: str) -> dict:
    return next(t for t in report(folder)["tests"] if t["id"] == "known_vulnerabilities")


def test_osv_is_not_run_unless_turned_on():
    status = _osv_status("dependencies/vulnerable")
    assert status["status"] == "not_run" and "SECURITY_OSV_CHECK=1" in status["reason"] and "never code" in status["reason"]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _project(folder: Path) -> SecurityProject:
    from app.analyzer.security import project_from_folder

    return project_from_folder(folder, analyze_project(folder))


def test_osv_sends_only_names_and_versions(monkeypatch):
    monkeypatch.setenv("SECURITY_OSV_CHECK", "1")
    sent = []

    def opener(request, timeout):
        sent.append((json.loads(request.data), timeout, request.full_url))
        return FakeResponse(json.dumps({"results": [{"vulns": [{"id": "GHSA-demo-0001"}]}]}).encode())

    out = dependencies.run_known_vulnerabilities(_project(SEC / "dependencies" / "vulnerable"), opener)
    body, timeout, url = sent[0]
    assert url == "https://api.osv.dev/v1/querybatch" and timeout == dependencies.OSV_TIMEOUT
    assert body == {"queries": [{"package": {"ecosystem": "PyPI", "name": "numpy"}, "version": "1.26.4"},
                                {"package": {"ecosystem": "npm", "name": "react"}, "version": "18.3.1"}]}
    assert [(f["file"], f["start_line"], f["title"]) for f in out] == [("requirements.txt", 4, "numpy 1.26.4 has known vulnerabilities")]


def test_osv_offline_is_not_run(monkeypatch):
    import urllib.error

    monkeypatch.setenv("SECURITY_OSV_CHECK", "1")

    def offline(request, timeout):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(dependencies.urllib.request, "urlopen", offline)  # never reach the real network in tests
    result = run_tests(_project(SEC / "dependencies" / "vulnerable"), [dependencies.TEST_OSV])["tests"][0]
    assert result["status"] == "not_run" and "could not be reached" in result["reason"]


# ---- 12 containers and CI ----------------------------------------------------------------------------------------------------


def test_containers_exact_lines():
    assert ordered(found("containers/vulnerable", "containers_ci")) == ordered([
        ("Dockerfile", 2, 2, "Base image without a fixed tag"),
        ("Dockerfile", 2, 2, "Container runs as root"),
        ("Dockerfile", 3, 3, "Secret in ENV API_TOKEN"),
        ("Dockerfile", 4, 4, "Download piped into a shell"),
        (".github/workflows/ci.yml", 7, 7, "Download piped into a shell"),
    ])
    env = next(f for f in report("containers/vulnerable")["findings"] if f["title"] == "Secret in ENV API_TOKEN")
    assert "tok_9f8e7d6c5b4a" not in env["snippet"]
    # Pinned tags, a build stage reference, USER app, and an ARG without a secret name.
    assert found("containers/safe", "containers_ci") == []


# ---- 13 taint-lite ----------------------------------------------------------------------------------------------------------


def test_taint_exact_lines_and_flow():
    assert ordered(found("taint", "taint_lite")) == ordered([
        ("vulnerable.py", 14, 14, "Untrusted input reaches a SQL query"),
        ("vulnerable.py", 20, 20, "Untrusted input reaches a shell command"),
        ("server.js", 5, 5, "Untrusted input reaches a shell command"),
    ])
    sql = next(f for f in report("taint")["findings"] if f["test_id"] == "taint_lite" and f["start_line"] == 14)
    assert sql["flow"] == {"source_line": 12, "source": "request data from `request.args`", "sink_line": 14, "sink": "sqlite3.connect().execute"}
    assert "Injection" in sql["also_flagged_by"]


def test_taint_sanitizers_and_safe_calls_are_clean():
    # Parameterized SQL, int() on input, an argument list without a shell, parseInt in JS.
    assert found("taint", "taint_lite", "safe.py") == []
    assert ("server.js", 11) not in {(f, s) for f, s, _, _ in found("taint", "taint_lite")}
    # A file read guarded by resolve() + is_relative_to() is not a flow either.
    assert found("paths", "taint_lite", "safe.py") == []


def test_taint_note_states_the_limit():
    taint = next(t for t in report("taint")["tests"] if t["id"] == "taint_lite")
    assert "Intra-function only" in taint["note"]


# ---- the engine --------------------------------------------------------------------------------------------------------------


def test_every_test_is_listed_with_languages_and_status():
    tests = report("injection")["tests"]
    assert [t["id"] for t in tests] == [t.id for t in TESTS]
    assert len(tests) == 14  # 13 tests, with dependency risks split into pinning and OSV.dev
    for t in tests:
        assert t["name"] and t["checks"] and t["languages"] and t["status"] in ("passed", "issues", "not_run")
    assert report("injection")["note"] == "These are static checks. Results can include false positives and cannot find every issue."


def test_findings_have_every_field_and_sort_by_severity_then_confidence():
    findings = report("auth")["findings"] + report("taint")["findings"]
    fields = {"test_id", "test_name", "severity", "confidence", "cwe", "owasp_category", "file", "start_line", "end_line",
              "snippet", "explanation", "why_it_matters", "fix", "safe_example"}
    for f in findings:
        assert fields <= set(f) and all(f[k] not in (None, "") for k in fields)
        assert f["cwe"].startswith("CWE-") and f["owasp_category"].startswith("A0")
        assert 1 <= f["start_line"] <= f["end_line"]
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    conf = {"high": 0, "medium": 1, "low": 2}
    keys = [(order[f["severity"]], conf[f["confidence"]]) for f in report("auth")["findings"]]
    assert keys == sorted(keys)


def test_snippet_is_the_exact_source_lines():
    f = next(f for f in report("injection")["findings"] if f["file"] == "vulnerable.py" and f["start_line"] == 8)
    assert f["snippet"] == '    return conn.execute(f"SELECT * FROM users WHERE name = \'{name}\'")'


def test_a_crashing_test_is_not_run_and_others_still_run():
    from app.analyzer.security.base import TestInfo

    def boom(project):
        raise RuntimeError("bug")

    broken = TestInfo("broken", "Broken", "Nothing", "None", boom)
    out = run_tests(SecurityProject([], [], {}), [broken, TESTS[0]])
    assert out["tests"][0]["status"] == "not_run" and out["tests"][1]["status"] == "passed"


def test_older_uploads_mark_file_based_tests_not_run():
    project = SecurityProject([SourceFile("a.py", "x = 1\n", "python")], [], {"findings": []}, config_checked=False)
    statuses = {t["id"]: t["status"] for t in run_tests(project)["tests"]}
    assert statuses["committed_env_files"] == statuses["unpinned_dependencies"] == statuses["containers_ci"] == "not_run"


def test_upload_keeps_config_files_but_not_as_source(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("proj/app.py", "print('hi')\n")
        zf.writestr("proj/.env", "TOKEN=abc\n")
        zf.writestr("proj/Dockerfile", "FROM python:latest\n")
        zf.writestr("proj/requirements.txt", "flask\n")
        zf.writestr("proj/.github/workflows/ci.yml", "on: push\n")
        zf.writestr("proj/notes.md", "# notes\n")
    skipped: list[str] = []
    written = extract_zip(buf.getvalue(), tmp_path, Limits(5 * 1024 * 1024, 150, 512 * 1024), skipped=skipped)
    assert sorted(written) == [".env", ".github/workflows/ci.yml", "Dockerfile", "app.py", "requirements.txt"]
    assert skipped == ["notes.md"]
    result = analyze_project(tmp_path)
    assert [f["path"] for f in result["files"]] == ["app.py"]  # config files are not source files
    assert sorted(result["security"]["config_files"]) == [".env", ".github/workflows/ci.yml", "Dockerfile", "requirements.txt"]


# ---- Bandit cross-check (optional) --------------------------------------------------------------------------------------------


@pytest.mark.skipif(not bandit_check.importlib.util.find_spec("bandit"), reason="bandit is not installed")
def test_bandit_marks_overlapping_findings(monkeypatch):
    monkeypatch.setenv("SECURITY_BANDIT", "1")
    sec = analyze_project(SEC / "injection")["security"]
    marked = {(f["file"], f["start_line"]) for f in sec["findings"] if "Bandit" in f["also_flagged_by"]}
    assert {("vulnerable.py", 8), ("vulnerable.py", 19), ("vulnerable.py", 20), ("vulnerable.py", 24)} <= marked
    assert sec["bandit"]["results"] >= 4 and sec["bandit"]["matched"] >= 4


def test_bandit_missing_is_skipped_silently(monkeypatch):
    monkeypatch.setenv("SECURITY_BANDIT", "0")
    sec = analyze_project(SEC / "injection")["security"]
    assert sec["bandit"] is None and all("Bandit" not in f["also_flagged_by"] for f in sec["findings"])


# ---- the sample project's intentional examples -----------------------------------------------------------------------------------


def test_sample_project_intentional_examples_are_detected():
    sec = analyze_project(SAMPLE)["security"]
    got = ordered((f["test_id"], f["file"], f["start_line"], f["end_line"]) for f in sec["findings"])
    assert got == ordered([
        ("hardcoded_secrets", "config.py", 10, 10),
        ("committed_env_files", ".env", 2, 3),
        ("injection", "admin.py", 19, 19),
        ("injection", "admin.py", 24, 24),
        ("taint_lite", "admin.py", 19, 19),
        ("path_handling", "admin.py", 30, 30),
        ("unsafe_deserialization", "admin.py", 36, 36),
        ("weak_crypto", "admin.py", 41, 41),
        ("authentication", "admin.py", 46, 46),
        ("insecure_config", "admin.py", 51, 51),
        ("error_handling", "admin.py", 61, 62),
        ("unpinned_dependencies", "requirements-dev.txt", 2, 2),
        ("unpinned_dependencies", "requirements-dev.txt", 3, 3),
        ("containers_ci", "Dockerfile", 2, 2),
        ("containers_ci", "Dockerfile", 2, 2),
    ])
    # Every finding in admin.py sits under an "Intentional" comment block; the original files only have the known secret.
    lines = (SAMPLE / "admin.py").read_text(encoding="utf-8").splitlines()
    for f in sec["findings"]:
        if f["file"] == "admin.py":
            above = lines[: f["start_line"]]
            assert any(line.startswith("# Intentional") for line in above)
    assert {f["file"] for f in sec["findings"]} == {"config.py", ".env", "admin.py", "requirements-dev.txt", "Dockerfile"}
