"""Java on tests/fixtures/java (CRLF line endings on purpose).
Every line number below was read from `cat -n` of the fixture files."""

import pytest

from app.analyzer.languages import grammars
from app.analyzer.runner import analyze_project

from .conftest import FIXTURES

pytestmark = pytest.mark.skipif(
    "java" not in grammars.installed(),
    reason="Java grammar not installed; run python -m app.analyzer.languages.setup",
)

P = "src/main/java/com/shop/"


@pytest.fixture(scope="module")
def java():
    return analyze_project(FIXTURES / "java")


def spans(result, kind, concept=None):
    return sorted(
        (f["file"].removeprefix(P), f["details"].get("qualname", f["name"]), f["start_line"], f["end_line"])
        for f in result["findings"]
        if f["kind"] == kind and (concept is None or f["details"].get("concept") == concept)
    )


def by_concept(result, concept):
    return sorted((f["file"].removeprefix(P), f["name"], f["start_line"], f["end_line"])
                  for f in result["findings"] if f["details"].get("concept") == concept)


def test_java_files_summary_and_skipped(java):
    assert java["parse_errors"] == []
    assert [f["path"].removeprefix(P) for f in java["files"]] == [
        "App.java", "Inventory.java", "Pricing.java", "ProductController.java", "Shape.java"]
    assert {f["language"] for f in java["files"]} == {"java"}
    assert java["summary"]["languages"] == {"java": {"label": "Java", "files": 5, "lines": 234, "functions": 30, "classes": 9}}
    assert java["skipped_files"] == [{"path": "pom.xml", "reason": "Not a supported language"}]
    assert java["summary"]["approximate_calls"] is True


def test_java_methods_constructors_lambdas_exact(java):
    assert spans(java, "function") == sorted([
        ("App.java", "App.main", 4, 10),
        ("Inventory.java", "Inventory.addItem", 14, 18),
        ("Inventory.java", "Inventory.undoLast", 20, 22),
        ("Inventory.java", "Inventory.order", 24, 26),
        ("Inventory.java", "Inventory.nextOrder", 28, 30),
        ("Inventory.java", "Inventory.sorted", 32, 36),
        ("Inventory.java", "Inventory.find", 38, 40),
        ("Inventory.java", "Inventory.load", 42, 48),
        ("Inventory.java", "Inventory.countDown", 50, 55),
        ("Inventory.java", "Inventory.reachable", 57, 72),
        ("Inventory.java", "Inventory.Entry.Entry", 77, 79),  # constructor of a static nested class
        ("Inventory.java", "Inventory.Entry.label", 81, 83),
        ("Pricing.java", "Pricing.withTax", 7, 13),
        ("Pricing.java", "Pricing.withFee", 15, 21),
        ("Pricing.java", "Pricing.band", 23, 41),
        ("Pricing.java", "Pricing.total", 43, 50),
        ("Pricing.java", "Pricing.total.doubled", 44, 44),  # lambda bound to a local variable
        ("ProductController.java", "ProductController.list", 11, 14),  # annotated: starts at @GetMapping
        ("ProductController.java", "ProductController.stock", 16, 19),
        ("ProductController.java", "ProductController.create", 21, 24),
        ("ProductController.java", "ProductController.reset", 26, 33),
        ("Shape.java", "Shape.area", 5, 5),  # interface method without a body
        ("Shape.java", "Shape.describe", 7, 9),
        ("Shape.java", "BaseShape.BaseShape", 15, 17),
        ("Shape.java", "BaseShape.area", 19, 19),
        ("Shape.java", "BaseShape.describe", 21, 24),  # starts at @Override
        ("Shape.java", "Circle.Circle", 30, 33),
        ("Shape.java", "Circle.area", 35, 38),
        ("Shape.java", "Square.Square", 44, 47),
        ("Shape.java", "Square.area", 49, 52),
    ])
    fns = {f["details"]["qualname"]: f["details"] for f in java["findings"] if f["kind"] == "function"}
    assert fns["Pricing.total.doubled"]["is_nested"] is True and fns["Pricing.total.doubled"]["parent_function"] == "Pricing.total"
    assert fns["BaseShape.describe"]["decorators"] == ["@Override"] and "override" in fns["BaseShape.describe"]["modifiers"]
    assert fns["ProductController.create"]["decorators"] == ['@PostMapping(value = "/{name}")']
    # Annotation arguments are not modifiers: only the real keywords count.
    assert fns["ProductController.reset"]["modifiers"] == ["public"]
    assert fns["BaseShape.area"]["modifiers"] == ["abstract", "public"]
    assert fns["App.main"]["params"] == [{"name": "args", "kind": "positional_or_keyword", "annotation": "String[]", "default": None}]
    assert fns["Inventory.find"]["return_annotation"] == "int"
    assert fns["Pricing.band"]["complexity"] == 12  # 5 cases (not default), if, &&, ||, for, if, ternary
    assert fns["Inventory.reachable"]["complexity"] == 4
    assert all(d["language"] == "java" for d in fns.values())


def test_java_classes_interfaces_and_oop(java):
    assert spans(java, "class") == sorted([
        ("App.java", "App", 3, 11), ("Inventory.java", "Inventory", 5, 85), ("Inventory.java", "Inventory.Entry", 74, 84),
        ("Pricing.java", "Pricing", 6, 51), ("ProductController.java", "ProductController", 6, 34),
        ("Shape.java", "Shape", 4, 10), ("Shape.java", "BaseShape", 12, 25), ("Shape.java", "Circle", 27, 39),
        ("Shape.java", "Square", 41, 53),
    ])
    classes = {f["details"]["qualname"]: f["details"] for f in java["findings"] if f["kind"] == "class"}
    assert classes["Shape"]["type_kind"] == "interface"
    assert (classes["BaseShape"]["interfaces"], classes["BaseShape"]["modifiers"]) == (["Shape"], ["abstract"])
    assert classes["Circle"]["bases"] == ["BaseShape"]
    assert by_concept(java, "inheritance") == [
        ("Shape.java", "BaseShape(Shape)", 12, 25), ("Shape.java", "Circle(BaseShape)", 27, 39),
        ("Shape.java", "Square(BaseShape)", 41, 53)]
    assert by_concept(java, "abstraction") == [("Shape.java", "BaseShape", 12, 25), ("Shape.java", "Shape", 4, 10)]
    assert by_concept(java, "overriding") == [
        ("Shape.java", "BaseShape.area", 19, 19), ("Shape.java", "BaseShape.describe", 21, 24),
        ("Shape.java", "Circle.area", 35, 38), ("Shape.java", "Square.area", 49, 52)]
    assert by_concept(java, "polymorphism") == [("Shape.java", "BaseShape.area", 19, 19)]
    encapsulated = {f["name"]: [m["name"] for m in f["details"]["members"]]
                    for f in java["findings"] if f["details"].get("concept") == "encapsulation"}
    assert encapsulated["Inventory"] == ["API_KEY", "names", "stock", "undo", "orders", "restock"]
    assert encapsulated["Circle"] == ["radius"] and encapsulated["Inventory.Entry"] == ["name"]
    composition = next(f for f in java["findings"] if f["details"].get("concept") == "composition")
    assert (composition["start_line"], composition["details"]["evidence"]) == (
        9, "ProductController has an Inventory in inventory.")


def test_java_collections_with_roles(java):
    found = sorted((f["start_line"], f["name"], f["details"]["concept"], f["details"]["constructor"], f["details"]["role"])
                   for f in java["findings"] if f["kind"] == "structure")
    assert found == [
        (8, "names", "list", "List", None),
        (9, "stock", "dict", "Map", None),
        (10, "undo", "deque", "Deque", "stack"),  # push() and pop()
        (11, "orders", "queue", "Queue", "queue"),  # offer() and poll() on a LinkedList declared as Queue
        (12, "restock", "queue", "PriorityQueue", "priority queue"),
        (33, "copy", "list", "List", None),
        (58, "seen", "set", "Set", "visited set"),  # contains() and add(), named seen
        (59, "todo", "list", "Stack", "stack"),
    ]
    # A collection passed as an argument or named only as a parameter type is not counted.
    assert not any(f["kind"] == "structure" and f["name"] in ("links", "items") for f in java["findings"])


def test_java_entry_points_routes_and_algorithms(java):
    assert by_concept(java, "main_method") == [("App.java", "App.main", 4, 10)]
    routes = sorted((f["name"], f["start_line"], f["end_line"], f["details"]["framework"])
                    for f in java["findings"] if f["details"].get("concept") == "route")
    assert routes == [
        ("DELETE /api/products/reset", 26, 33, "Spring"),
        ("GET /api/products", 11, 14, "Spring"),
        ("GET /api/products/{name}", 16, 19, "Spring"),
        ("POST /api/products/{name}", 21, 24, "Spring"),
    ]
    fn_ids = {f["details"]["qualname"]: f["id"] for f in java["findings"] if f["kind"] == "function"}
    route = next(f for f in java["findings"] if f["name"] == "GET /api/products")
    assert route["details"]["function_id"] == fn_ids["ProductController.list"]
    assert by_concept(java, "recursion") == [("Inventory.java", "Inventory.countDown", 50, 55)]
    assert by_concept(java, "sorting") == [("Inventory.java", "Collections.sort", 34, 34)]
    assert by_concept(java, "searching") == [("Inventory.java", "Collections.binarySearch", 39, 39)]


def test_java_calls_imports_and_health(java):
    fns = {f["details"]["qualname"]: f for f in java["findings"] if f["kind"] == "function"}
    ids = {q: f["id"] for q, f in fns.items()}
    main_calls = {c["name"]: c["target"] for c in fns["App.main"]["details"]["calls"]}
    assert main_calls["inventory.addItem"] == ids["Inventory.addItem"]
    assert main_calls["Circle"] == ids["Circle.Circle"]  # new Circle(...) calls the constructor
    assert main_calls["Inventory.countDown"] == ids["Inventory.countDown"]
    assert main_calls["System.out.println"] is None
    assert main_calls["circle.describe"] is None  # two methods named describe: left unresolved, not guessed
    # names.add() is a List method, never a project method called add.
    assert all(c["target"] is None for c in fns["Inventory.addItem"]["details"]["calls"])
    assert all(c["approximate"] for f in fns.values() for c in f["details"]["calls"])
    callers = fns["Inventory.sorted"]["details"]["callers"]
    assert sorted((c["name"], c["call_line"]) for c in callers) == [
        ("ProductController.list", 13), ("ProductController.stock", 18)]

    assert [(lib["name"], lib["stdlib"]) for lib in java["external_libraries"]] == [
        ("java.util", True), ("org.springframework", False)]

    issues = sorted((f["details"]["concept"], f["file"].removeprefix(P), f["start_line"], f["end_line"])
                    for f in java["findings"] if f["kind"] == "health")
    assert issues == [
        ("duplicate_body", "Pricing.java", 15, 21),
        ("high_complexity", "Pricing.java", 23, 41),
    ]  # secrets and empty catch blocks are reported by the Security tab now
    moved = sorted((f["test_id"], f["file"].removeprefix(P), f["start_line"], f["end_line"]) for f in java["security"]["findings"]
                   if f["test_id"] in ("hardcoded_secrets", "error_handling"))
    assert moved == [
        ("error_handling", "Inventory.java", 45, 46),
        ("error_handling", "ProductController.java", 30, 32),  # only a comment inside
        ("hardcoded_secrets", "Inventory.java", 6, 6),
    ]


def test_java_import_resolution_and_graph(tmp_path):
    from app.analyzer.languages.configs.java import resolve_import

    paths = {"src/com/a/Util.java", "src/com/a/sub/Deep.java", "src/com/b/Main.java"}
    assert resolve_import("com.a.Util", "src/com/b/Main.java", paths) == "src/com/a/Util.java"
    assert resolve_import("com.a.Util.max", "src/com/b/Main.java", paths) == "src/com/a/Util.java"  # import static
    assert resolve_import("com.a.*", "src/com/b/Main.java", paths) == ""  # a project package, not a library
    assert resolve_import("java.util.List", "src/com/b/Main.java", paths) is None

    pkg = tmp_path / "src" / "com" / "a"
    pkg.mkdir(parents=True)
    (pkg / "Util.java").write_text("package com.a;\n\npublic class Util {\n    public static int twice(int x) {\n"
                                   "        return x * 2;\n    }\n}\n", encoding="utf-8")
    main = tmp_path / "src" / "com" / "b"
    main.mkdir(parents=True)
    (main / "Main.java").write_text("package com.b;\n\nimport com.a.Util;\nimport com.a.*;\n\npublic class Main {\n"
                                    "    public static void main(String[] args) {\n        Util.twice(2);\n    }\n}\n",
                                    encoding="utf-8")
    result = analyze_project(tmp_path)
    edges = {(e["kind"], e["source"], e["target"], tuple(e["lines"])) for e in result["graph"]["edges"]}
    assert ("imports", "file:src/com/b/Main.java", "file:src/com/a/Util.java", (3,)) in edges
    assert result["external_libraries"] == []  # com.a.* is the project's own package


def test_java_prompt_and_languages_endpoint(java):
    from fastapi.testclient import TestClient

    from app.flow import build_flow
    from app.main import app
    from app.prompts import build_explain_prompt

    fn = next(f for f in java["findings"] if f["kind"] == "function" and f["details"]["qualname"] == "Inventory.countDown")
    lines = (FIXTURES / "java" / P / "Inventory.java").read_text(encoding="utf-8").splitlines()
    by_id = {f["id"]: f for f in java["findings"]}
    _, user = build_explain_prompt(fn, lines, [], by_id, "beginner", "en")
    assert "Code language: Java. Explain in terms of Java idioms" in user
    assert "Cite only line numbers between 50 and 55" in user and "50 |     static int countDown(int n) {" in user

    langs = TestClient(app).get("/api/languages").json()["languages"]
    assert next(e for e in langs if e["label"] == "Java") == {"label": "Java", "extensions": [".java"], "ready": True}

    main = next(f for f in java["findings"] if f["details"].get("concept") == "main_method")
    flow = build_flow(java, main["details"]["function_id"], 3)
    assert [(s["name"], s["recursive"]) for s in flow["steps"]] == [
        ("App.main", False), ("Inventory.addItem", False), ("Circle.Circle", False),
        ("Inventory.countDown", False), ("Inventory.countDown", True)]  # calls itself: shown once more, not expanded


def test_sample_task_board():
    result = analyze_project(FIXTURES.parents[2] / "samples" / "task-board")
    assert result["parse_errors"] == [] and result["skipped_files"] == []
    assert result["summary"]["languages"]["java"]["files"] == 4
    roles = {f["name"]: f["details"]["role"] for f in result["findings"] if f["kind"] == "structure"}
    assert (roles["incoming"], roles["history"], roles["seenTitles"]) == ("queue", "stack", "visited set")
    overrides = {f["name"]: f["details"]["overridden"] for f in result["findings"] if f["details"].get("concept") == "overriding"}
    assert overrides["Bug.estimateHours"] == "Estimable.estimateHours"  # declared two levels up, through Task
    assert overrides["Task.compareTo"] is None  # Comparable is not in the project
    assert [f["name"] for f in result["findings"] if f["details"].get("concept") == "main_method"] == ["TaskApp.main"]
