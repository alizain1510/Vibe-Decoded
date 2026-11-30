"""Health checks on tests/fixtures/health_cases. Lines were read from `cat -n` of the fixture files."""

import pytest

from app.analyzer.runner import analyze_project

from .conftest import FIXTURES

ROOT = FIXTURES / "health_cases"


@pytest.fixture(scope="module")
def issues():
    result = analyze_project(ROOT)
    return [f for f in result["findings"] if f["kind"] == "health"], result


def by_check(issues, check):
    return [(f["file"], f["start_line"], f["end_line"], f["details"]["severity"]) for f in issues[0] if f["details"]["concept"] == check]


def test_hardcoded_secrets_moved_to_security(issues):
    # Health no longer lists secrets; the Security tab's "Hardcoded secrets" test reports the same lines.
    # TOKEN_URL (a URL), PASSWORD (from the environment), and a concatenated string are not flagged.
    assert by_check(issues, "hardcoded_secret") == []
    secrets = [f for f in issues[1]["security"]["findings"] if f["test_id"] == "hardcoded_secrets"]
    assert [(f["file"], f["start_line"], f["end_line"]) for f in secrets] == [("messy.py", 7, 7), ("messy.py", 14, 14)]
    assert all("abcd1234" not in f["snippet"] + f["explanation"] for f in secrets)  # the secret itself is never repeated


def test_bare_except(issues):
    assert by_check(issues, "bare_except") == [("messy.py", 33, 34, "medium")]


def test_complexity_over_ten(issues):
    found = [f for f in issues[0] if f["details"]["concept"] == "high_complexity"]
    assert [(f["name"], f["start_line"], f["end_line"], f["details"]["complexity"]) for f in found] == [("classify", 37, 58, 11)]


def test_duplicated_function_body(issues):
    found = [f for f in issues[0] if f["details"]["concept"] == "duplicate_body"]
    assert [(f["name"], f["start_line"], f["end_line"]) for f in found] == [("summed", 68, 72)]
    assert found[0]["details"]["related"][0]["name"] == "total"
    assert (found[0]["details"]["related"][0]["start_line"], found[0]["details"]["related"][0]["end_line"]) == (61, 65)


def test_missing_error_handling(issues):
    # load_safely wraps open() in try/except and is not flagged.
    assert by_check(issues, "missing_error_handling") == [("messy.py", 18, 18, "low")]


def test_unused_imports(issues):
    found = [f for f in issues[0] if f["details"]["concept"] == "unused_import"]
    # os is used, Optional is used inside a string annotation, and pkg/__init__.py re-exports.
    assert [(f["file"], f["start_line"], f["details"]["names"]) for f in found] == [
        ("messy.py", 3, ["json"]),
        ("messy.py", 4, ["system"]),
    ]


def test_long_function(issues):
    assert by_check(issues, "long_function") == [("long.py", 4, 67, "low")]


def test_no_false_unused_functions(issues):
    # Everything is called, referenced by name (CALLBACKS), or re-exported by a package.
    assert by_check(issues, "unused_function") == []


def test_every_issue_is_explained_and_counted(issues):
    for f in issues[0]:
        d = f["details"]
        assert d["title"] and d["explanation"] and d["fix"] and 1 <= f["start_line"] <= f["end_line"]
    assert issues[1]["summary"]["health"] == {"high": 0, "medium": 3, "low": 4}  # secrets and empty catch blocks are reported by the Security tab now


def test_sample_project_issues():
    result = analyze_project(FIXTURES.parents[2] / "sample_project")
    # admin.py holds the intentional security examples (checked in test_security.py); the rest is the original sample.
    got = sorted((f["details"]["concept"], f["file"], f["start_line"]) for f in result["findings"]
                 if f["kind"] == "health" and f["file"] != "admin.py")
    assert got == sorted([
        ("unused_import", "config.py", 3),
        ("unused_function", "config.py", 16),
        ("bare_except", "library.py", 92),
        ("high_complexity", "app.py", 28),
        ("high_complexity", "search.py", 6),
        ("unused_function", "search.py", 53),
        ("duplicate_body", "utils.py", 24),
        ("unused_function", "utils.py", 24),
        ("missing_error_handling", "utils.py", 43),
        ("missing_error_handling", "utils.py", 48),
        ("unused_function", "utils.py", 53),
    ])
