"""JavaScript and TypeScript on tests/fixtures/javascript and tests/fixtures/typescript.
Every line number below was read from `cat -n` of the fixture files."""

import pytest

from app.analyzer.languages import grammars
from app.analyzer.runner import analyze_project

from .conftest import FIXTURES

pytestmark = pytest.mark.skipif(
    not {"javascript", "typescript", "tsx"} <= grammars.installed(),
    reason="JavaScript/TypeScript grammars not installed; run python -m app.analyzer.languages.setup",
)


@pytest.fixture(scope="module")
def js():
    return analyze_project(FIXTURES / "javascript")


@pytest.fixture(scope="module")
def ts():
    return analyze_project(FIXTURES / "typescript")


def spans(result, kind, concept=None):
    return sorted(
        (f["file"], f["details"].get("qualname", f["name"]), f["start_line"], f["end_line"])
        for f in result["findings"]
        if f["kind"] == kind and (concept is None or f["details"].get("concept") == concept)
    )


def test_js_functions_exact(js):
    assert spans(js, "function") == sorted([
        ("components/App.jsx", "Badge", 4, 4),  # arrow function assigned to a const
        ("components/App.jsx", "App", 6, 15),
        ("components/App.jsx", "Legacy.render", 18, 20),
        ("lib/cart.js", "Store.describe", 5, 7),
        ("lib/cart.js", "Cart.constructor", 13, 18),
        ("lib/cart.js", "Cart.add", 20, 23),
        ("lib/cart.js", "Cart.undo", 25, 27),
        ("lib/cart.js", "Cart.enqueue", 29, 32),
        ("lib/cart.js", "Cart.size", 34, 36),  # getter
        ("lib/cart.js", "Cart.describe", 38, 40),
        ("lib/cart.js", "Cart.items", 42, 44),
        ("lib/cart.js", "sum", 47, 52),
        ("lib/cart.js", "checkout", 54, 65),
        ("lib/cart.js", "checkout.round", 56, 58),  # nested
        ("server.js", "listItems", 8, 10),
    ])
    fns = {f["details"]["qualname"]: f for f in js["findings"] if f["kind"] == "function"}
    assert fns["checkout.round"]["details"]["is_nested"] is True
    assert fns["checkout"]["details"]["is_async"] is True and fns["checkout"]["details"]["await_lines"] == [60]
    assert all(f["details"]["language"] == "javascript" for f in fns.values())
    assert js["summary"]["languages"] == {"javascript": {"label": "JavaScript", "files": 3, "lines": 107, "functions": 15, "classes": 3}}


def test_js_classes_and_oop(js):
    assert spans(js, "class") == sorted([
        ("components/App.jsx", "Legacy", 17, 21),
        ("lib/cart.js", "Store", 4, 8),
        ("lib/cart.js", "Cart", 10, 45),
    ])
    assert spans(js, "oop", "inheritance") == sorted([
        ("components/App.jsx", "Legacy(React.Component)", 17, 21),
        ("lib/cart.js", "Cart(Store)", 10, 45),
    ])
    assert spans(js, "oop", "overriding") == [("lib/cart.js", "Cart.describe", 38, 40)]  # constructor is not an override
    enc = next(f for f in js["findings"] if f["details"].get("concept") == "encapsulation")
    assert [(m["name"], m["how"], m["start_line"]) for m in enc["details"]["members"]] == [
        ("#discount", "private attribute", 11), ("size", "property", 34)]


def test_js_structures_with_usage_roles(js):
    found = sorted((f["file"], f["details"]["concept"], f["name"], f["start_line"], f["details"]["role"])
                   for f in js["findings"] if f["kind"] == "structure")
    assert found == [
        ("lib/cart.js", "dict", "prices", 17, None),
        ("lib/cart.js", "list", "history", 15, "stack"),  # push in add(), pop in undo()
        ("lib/cart.js", "list", "waiting", 16, "queue"),  # push and shift
        ("lib/cart.js", "set", "seen", 55, None),  # only add(): no role
    ]


def test_js_algorithms_components_entry_points(js):
    assert spans(js, "algorithm", "recursion") == [("lib/cart.js", "sum", 47, 52)]
    assert spans(js, "algorithm", "promise") == [("lib/cart.js", "checkout", 54, 65)]
    comps = {f["name"]: f for f in js["findings"] if f["kind"] == "component"}
    assert {n: (f["details"]["concept"], f["start_line"], f["end_line"]) for n, f in comps.items()} == {
        "Badge": ("function_component", 4, 4),
        "App": ("function_component", 6, 15),
        "Legacy": ("class_component", 17, 21),
    }
    assert comps["App"]["details"]["hooks"] == ["useState"] and comps["App"]["details"]["renders"] == ["Badge"]
    routes = {f["name"]: f for f in js["findings"] if f["details"].get("concept") == "route"}
    assert {n: (f["start_line"], f["end_line"]) for n, f in routes.items()} == {"GET /items": (12, 12), "POST /checkout": (14, 17)}
    list_items = next(f for f in js["findings"] if f["kind"] == "function" and f["name"] == "listItems")
    assert routes["GET /items"]["details"]["function_id"] == list_items["id"]
    main = [f for f in js["findings"] if f["details"].get("concept") == "package_main"]
    assert [(f["file"], f["start_line"], f["end_line"]) for f in main] == [("server.js", 1, 19)]
    assert any(c["name"] == "checkout" and c["target"] for c in main[0]["details"]["calls"])


def test_js_calls_imports_health(js):
    fns = {f["details"]["qualname"]: f for f in js["findings"] if f["kind"] == "function"}
    checkout_calls = {c["name"]: c for c in fns["checkout"]["details"]["calls"]}
    assert checkout_calls["round"]["target"] == fns["checkout.round"]["id"] and checkout_calls["round"]["approximate"]
    assert checkout_calls["seen.add"]["target"] is None  # a Set method, not Cart.add
    assert fns["checkout.round"]["details"]["calls"][0] == {"name": "Math.round", "line": 57, "target": None, "approximate": True}
    assert any(c["name"] == "<module>" and c["call_line"] == 15 for c in fns["checkout"]["details"]["callers"])
    imports = [(e["source"], e["target"], e["lines"]) for e in js["graph"]["edges"] if e["kind"] == "imports"]
    assert imports == [("file:server.js", "file:lib/cart.js", [3])]
    assert [lib["name"] for lib in js["external_libraries"]] == ["express", "react"]
    assert all(e.get("approximate") for e in js["graph"]["edges"] if e["kind"] == "calls")
    health = sorted((f["details"]["concept"], f["file"], f["start_line"], f["end_line"]) for f in js["findings"] if f["kind"] == "health")
    assert health == []  # secrets and empty catch blocks are reported by the Security tab now
    moved = sorted((f["test_id"], f["file"], f["start_line"], f["end_line"]) for f in js["security"]["findings"]
                   if f["test_id"] in ("hardcoded_secrets", "error_handling"))
    assert moved == [("error_handling", "lib/cart.js", 63, 64), ("hardcoded_secrets", "lib/cart.js", 2, 2)]


def test_ts_functions_classes_decorators(ts):
    assert spans(ts, "function") == sorted([
        ("Widget.tsx", "Widget", 6, 10),
        ("shapes.ts", "Shape.constructor", 13, 13),
        ("shapes.ts", "Shape.area", 15, 15),  # abstract method signature
        ("shapes.ts", "Shape.draw", 17, 19),
        ("shapes.ts", "Circle.constructor", 23, 25),
        ("shapes.ts", "Circle.area", 27, 30),  # range starts at the @log decorator
        ("shapes.ts", "Square.constructor", 34, 36),
        ("shapes.ts", "Square.area", 38, 40),
        ("shapes.ts", "totalArea", 43, 49),
    ])
    assert spans(ts, "class") == sorted([
        ("shapes.ts", "Drawable", 4, 6),
        ("shapes.ts", "Shape", 8, 20),  # range starts at the @sealed decorator
        ("shapes.ts", "Circle", 22, 31),
        ("shapes.ts", "Square", 33, 41),
    ])
    fns = {f["details"]["qualname"]: f for f in ts["findings"] if f["kind"] == "function"}
    assert fns["Circle.area"]["details"]["decorators"] == ["@log"]
    assert "override" in fns["Circle.area"]["details"]["modifiers"]
    draw = fns["Shape.draw"]["details"]
    assert draw["params"] == [{"name": "scale", "kind": "positional_or_keyword", "annotation": "number", "default": "1"}]
    assert draw["return_annotation"] == "string"
    assert fns["totalArea"]["details"]["exported"] is True
    assert ts["summary"]["languages"] == {"typescript": {"label": "TypeScript", "files": 2, "lines": 59, "functions": 9, "classes": 4}}


def test_ts_oop_structures_components(ts):
    assert spans(ts, "oop", "abstraction") == sorted([("shapes.ts", "Drawable", 4, 6), ("shapes.ts", "Shape", 8, 20)])
    shape = next(f for f in ts["findings"] if f["details"].get("concept") == "inheritance" and f["name"].startswith("Shape"))
    assert shape["details"]["bases"] == [{"name": "Drawable", "relation": "implements", "id": "class:shapes.ts:Drawable:4"}]
    assert spans(ts, "oop", "overriding") == sorted([("shapes.ts", "Circle.area", 27, 30), ("shapes.ts", "Square.area", 38, 40)])
    poly = next(f for f in ts["findings"] if f["details"].get("concept") == "polymorphism")
    assert (poly["name"], poly["start_line"]) == ("Shape.area", 15)
    assert [i["class"] for i in poly["details"]["implementations"]] == ["Circle", "Square"]
    enc = next(f for f in ts["findings"] if f["details"].get("concept") == "encapsulation")
    assert [(m["name"], m["how"], m["start_line"]) for m in enc["details"]["members"]] == [
        ("cache", "private attribute", 10), ("tags", "protected attribute", 11)]
    structs = sorted((f["details"]["concept"], f["name"], f["start_line"]) for f in ts["findings"] if f["kind"] == "structure")
    assert structs == [("dict", "cache", 10), ("list", "tags", 11)]  # Map<..> = new Map() counted once
    comp = next(f for f in ts["findings"] if f["kind"] == "component")
    assert (comp["name"], comp["start_line"], comp["end_line"], comp["details"]["hooks"]) == ("Widget", 6, 10, ["useEffect", "useState"])
    assert spans(ts, "algorithm", "async") == [("shapes.ts", "totalArea", 43, 49)]


def test_mixed_python_and_javascript_project(tmp_path):
    (tmp_path / "tool.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (tmp_path / "web.ts").write_text("export function run(): number {\n  return 1;\n}\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("hi\n", encoding="utf-8")
    result = analyze_project(tmp_path)
    assert {k: v["functions"] for k, v in result["summary"]["languages"].items()} == {"python": 1, "typescript": 1}
    assert [(f["path"], f["language"]) for f in result["files"]] == [("tool.py", "python"), ("web.ts", "typescript")]
    assert result["skipped_files"] == [{"path": "notes.txt", "reason": "Not a supported language"}]
    assert result["summary"]["approximate_calls"] is True


def test_prompt_names_the_code_language(js):
    from app.prompts import build_explain_prompt

    fn = next(f for f in js["findings"] if f["kind"] == "function" and f["name"] == "sum")
    lines = (FIXTURES / "javascript" / "lib" / "cart.js").read_text(encoding="utf-8").splitlines()
    by_id = {f["id"]: f for f in js["findings"]}
    system, user = build_explain_prompt(fn, lines, [], by_id, "beginner", "en")
    assert "Code language: JavaScript. Explain in terms of JavaScript idioms" in user
    assert "Cite only line numbers between 47 and 52" in user and "47 | function sum(values) {" in user


def test_languages_endpoint_and_flow_from_package_main(tmp_path):
    from fastapi.testclient import TestClient

    from app.flow import build_flow
    from app.main import app

    langs = TestClient(app).get("/api/languages").json()["languages"]
    assert {(entry["label"], entry["ready"]) for entry in langs} >= {("Python", True), ("JavaScript", True), ("TypeScript", True)}
    assert next(e for e in langs if e["label"] == "TypeScript")["extensions"] == [".ts", ".tsx", ".mts", ".cts"]

    result = analyze_project(FIXTURES / "javascript")
    main = next(f for f in result["findings"] if f["details"].get("concept") == "package_main")
    flow = build_flow(result, main["id"], 3)
    assert [s["name"] for s in flow["steps"][:3]] == ["server.js (package.json)", "checkout", "checkout.round"]


def test_sample_web_shop_and_no_false_recursion():
    result = analyze_project(FIXTURES.parents[2] / "samples" / "web-shop")
    assert result["parse_errors"] == [] and result["skipped_files"] == []
    assert {k: v["files"] for k, v in result["summary"]["languages"].items()} == {"javascript": 2, "typescript": 2}
    # Catalog.add calls this.seenIds.add(): a Set method, not itself.
    assert spans(result, "algorithm", "recursion") == [("src/catalog.js", "countCategories", 41, 47)]
    roles = {f["name"]: f["details"]["role"] for f in result["findings"] if f["kind"] == "structure"}
    assert (roles["recent"], roles["waiting"], roles["seenIds"]) == ("stack", "queue", "visited set")


def test_export_summary_names_the_languages_found():
    from app.export import _analysis_summary

    result = analyze_project(FIXTURES.parents[2] / "samples" / "web-shop")
    text = _analysis_summary("web-shop", result)
    assert text.startswith("web-shop has 4 source files (2 JavaScript, 2 TypeScript) with ")
    assert "Python" not in text
