"""Step 1: language adapter layer. Registry, Python adapter parity, skipping, and the generic
tree-sitter extractor driven by a test-only JavaScript config (the real JS/TS config is separate).
Line numbers were read from `cat -n` of tests/fixtures/generic_js/sample.js."""

import io
import shutil
import zipfile
from pathlib import Path

import pytest

from app.analyzer.languages import grammars
from app.analyzer.languages.base import LineMap
from app.analyzer.languages.python_adapter import PythonAdapter
from app.analyzer.languages.registry import build_registry, discover, set_registry
from app.analyzer.languages.treesitter import LanguageConfig
from app.analyzer.runner import analyze_project
from app.ingest import Limits, extract_zip

from .conftest import BASIC, FIXTURES

GENERIC = FIXTURES / "generic_js"

needs_js = pytest.mark.skipif(
    "javascript" not in grammars.installed(),
    reason="JavaScript grammar not installed; run python -m app.analyzer.languages.setup",
)

TEST_JS = LanguageConfig(
    name="testjs",
    label="TestJS",
    extensions=(".js",),
    grammar="javascript",
    function_nodes=frozenset({"function_declaration", "arrow_function", "function_expression"}),
    method_nodes=frozenset({"method_definition"}),
    class_nodes=frozenset({"class_declaration"}),
    call_nodes=frozenset({"call_expression"}),
    import_nodes=frozenset({"import_statement"}),
    branch_nodes=frozenset({"if_statement", "for_statement", "for_in_statement", "while_statement",
                            "do_statement", "ternary_expression", "catch_clause", "switch_case"}),
    boolean_nodes=frozenset({"binary_expression"}),
    catch_nodes=frozenset({"catch_clause"}),
    string_nodes=frozenset({"string"}),
    field_nodes=frozenset({"field_definition"}),
    assignment_nodes={"variable_declarator": ("name",), "assignment_expression": ("left",), "pair": ("key",)},
    parameter_fields=("parameters", "parameter"),
    base_nodes={"class_heritage": "extends"},
    structure_nodes=frozenset({"new_expression"}),
    data_structures={"Map": ("dict", None), "Set": ("set", None)},
)


@pytest.fixture()
def js_registry():
    registry = build_registry([TEST_JS])
    set_registry(registry)
    yield registry
    set_registry(None)


# ---- line mapping ------------------------------------------------------------------------


def test_line_map_matches_python_and_code_viewer_rules():
    data = b"a\r\nb\rc\nd"
    lm = LineMap(data)
    assert [lm.line(data.index(ch)) for ch in b"abcd"] == [1, 2, 3, 4]
    assert lm.line_count == 4
    assert LineMap(b"x\n").line_count == 1 and LineMap(b"").line_count == 0
    assert lm.span(0, 4) == (1, 2)  # "a\r\nb" spans lines 1-2


# ---- python adapter parity ------------------------------------------------------------------


def test_python_adapter_is_the_unchanged_ast_pipeline():
    result = analyze_project(BASIC)
    direct = PythonAdapter().analyze(BASIC.resolve())
    assert {f.id for f in direct.findings} == {f["id"] for f in result["findings"]}
    assert all(f["details"]["language"] == "python" for f in result["findings"])
    assert set(result["findings"][0]) == {"id", "kind", "name", "file", "start_line", "end_line", "details"}
    assert result["summary"]["languages"] == {
        "python": {"label": "Python", "files": 2, "lines": 98, "functions": 16, "classes": 3}
    }
    assert all(f["language"] == "python" for f in result["files"])


def test_unsupported_files_are_listed_as_skipped_never_errors(tmp_path):
    (tmp_path / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("x\n", encoding="utf-8")
    result = analyze_project(tmp_path)
    assert result["parse_errors"] == []
    assert result["skipped_files"] == [
        {"path": "README.md", "reason": "Not a supported language"},
        {"path": "logo.png", "reason": "Not a supported language"},
    ]
    assert "node_modules" in result["skipped_dirs"]


def test_missing_grammar_skips_with_setup_hint_and_never_downloads(tmp_path, monkeypatch):
    def no_download(*_a, **_k):
        raise AssertionError("analysis must never download grammars")

    monkeypatch.setattr(grammars, "download", no_download)
    ghost = LanguageConfig(name="ghost", label="Ghost", extensions=(".ghost",), grammar="not_a_real_grammar_xyz")
    set_registry(build_registry([ghost]))
    try:
        (tmp_path / "a.ghost").write_text("whatever\n", encoding="utf-8")
        (tmp_path / "b.py").write_text("x = 1\n", encoding="utf-8")
        result = analyze_project(tmp_path)
    finally:
        set_registry(None)
    assert [f["path"] for f in result["files"]] == ["b.py"]
    assert result["skipped_files"] == [{
        "path": "a.ghost",
        "reason": "The Ghost grammar is not installed. Run: python -m app.analyzer.languages.setup",
    }]


# ---- generic extractor ----------------------------------------------------------------------


def _by(result, kind):
    return {f["details"]["qualname"]: f for f in result["findings"] if f["kind"] == kind}


@needs_js
def test_generic_functions_and_classes_exact_lines(js_registry, tmp_path):
    shutil.copy(GENERIC / "sample.js", tmp_path / "sample.js")
    (tmp_path / "util.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    result = analyze_project(tmp_path)
    fns = _by(result, "function")
    js = {q: (f["start_line"], f["end_line"]) for q, f in fns.items() if f["details"]["language"] == "testjs"}
    assert js == {
        "Shape.area": (9, 11),
        "Shape.describe": (13, 15),
        "double": (18, 18),
        "outer": (20, 28),
        "outer.inner": (21, 23),
        "grade": (30, 40),
        "total": (42, 48),
        "amount": (50, 56),
        "countdown": (58, 61),
    }
    assert fns["Shape.area"]["details"]["is_method"] and fns["Shape.area"]["details"]["parent_class"] == "Shape"
    assert fns["outer.inner"]["details"]["is_nested"] and fns["outer.inner"]["details"]["parent_function"] == "outer"
    assert [p["name"] for p in fns["Shape.describe"]["details"]["params"]] == ["label"]
    classes = _by(result, "class")
    assert (classes["Shape"]["start_line"], classes["Shape"]["end_line"]) == (6, 16)
    assert classes["Shape"]["details"]["bases"] == ["Base"]
    assert result["summary"]["languages"]["testjs"] == {"label": "TestJS", "files": 1, "lines": 61, "functions": 9, "classes": 1}
    assert result["summary"]["languages"]["python"]["functions"] == 1  # mixed project
    assert result["summary"]["approximate_calls"] is True


@needs_js
def test_generic_complexity_calls_and_concepts(js_registry, tmp_path):
    shutil.copy(GENERIC / "sample.js", tmp_path / "sample.js")
    result = analyze_project(tmp_path)
    fns = _by(result, "function")
    assert fns["grade"]["details"]["complexity"] == 12  # 6 if, for, while, ternary, &&, ||, +1
    assert fns["countdown"]["details"]["complexity"] == 2
    call = next(c for c in fns["outer"]["details"]["calls"] if c["name"] == "inner")
    assert call == {"name": "inner", "line": 25, "target": fns["outer.inner"]["id"], "approximate": True}
    assert fns["Shape.describe"]["details"]["calls"] == [{"name": "format", "line": 14, "target": None, "approximate": True}]
    concepts = {(f["kind"], f["details"]["concept"], f["start_line"], f["end_line"]) for f in result["findings"]
                if f["kind"] in ("oop", "algorithm")}
    assert ("oop", "inheritance", 6, 16) in concepts
    assert ("oop", "encapsulation", 6, 16) in concepts
    assert ("algorithm", "recursion", 58, 61) in concepts
    enc = next(f for f in result["findings"] if f["details"].get("concept") == "encapsulation")
    assert [(m["name"], m["how"], m["start_line"]) for m in enc["details"]["members"]] == [
        ("#cache", "private attribute", 7), ("area", "property", 9)]
    edge = next(e for e in result["graph"]["edges"] if e["kind"] == "calls")
    assert edge["approximate"] is True


@needs_js
def test_generic_health_checks(js_registry, tmp_path):
    shutil.copy(GENERIC / "sample.js", tmp_path / "sample.js")
    result = analyze_project(tmp_path)
    health = sorted((f["details"]["concept"], f["start_line"], f["end_line"], f["details"]["severity"])
                    for f in result["findings"] if f["kind"] == "health")
    assert health == [
        ("duplicate_body", 50, 56, "medium"),
        ("high_complexity", 30, 40, "medium"),
    ]  # secrets and empty catch blocks are reported by the Security tab now
    moved = sorted((f["test_id"], f["start_line"], f["end_line"]) for f in result["security"]["findings"]
                   if f["test_id"] in ("hardcoded_secrets", "error_handling"))
    assert moved == [("error_handling", 26, 27), ("hardcoded_secrets", 4, 4)]
    dup = next(f for f in result["findings"] if f["details"].get("concept") == "duplicate_body")
    assert (dup["details"]["related"][0]["name"], dup["details"]["related"][0]["start_line"]) == ("total", 42)


@needs_js
def test_generic_structures_and_lone_cr_line_endings(js_registry, tmp_path):
    (tmp_path / "s.js").write_bytes(b"function a() {}\rconst seen = new Set();\rconst byId = new Map();\rfunction b() {}\r")
    result = analyze_project(tmp_path)
    fns = _by(result, "function")
    assert (fns["a"]["start_line"], fns["b"]["start_line"]) == (1, 4)  # tree-sitter rows would say 1 and 1
    structs = sorted((f["details"]["concept"], f["name"], f["start_line"]) for f in result["findings"] if f["kind"] == "structure")
    assert structs == [("dict", "byId", 3), ("set", "seen", 2)]
    assert result["files"][0]["lines"] == 4


@needs_js
def test_upload_keeps_registered_languages_and_lists_the_rest(js_registry, tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("proj/app.py", "x = 1\n")
        zf.writestr("proj/web/main.js", "function f() {}\n")
        zf.writestr("proj/README.md", "# readme\n")
    dropped: list[str] = []
    limits = Limits(max_upload_bytes=5 * 1024 * 1024, max_files=150, max_file_bytes=512 * 1024)
    assert extract_zip(buf.getvalue(), tmp_path, limits, skipped=dropped) == ["app.py", "web/main.js"]
    assert dropped == ["README.md"]


def test_discovery_routes_by_extension(js_registry, tmp_path):
    for name in ("a.py", "b.js", "c.JS", "d.txt"):
        (tmp_path / name).write_text("x\n", encoding="utf-8")
    found = discover(tmp_path, js_registry)
    assert found.by_adapter == {"python": ["a.py"], "testjs": ["b.js", "c.JS"]}
    assert [s["path"] for s in found.skipped_files] == ["d.txt"]
