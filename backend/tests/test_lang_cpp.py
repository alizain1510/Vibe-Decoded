"""C and C++ on tests/fixtures/c and tests/fixtures/cpp.
Every line number below was read from `cat -n` of the fixture files."""

import pytest

from app.analyzer.languages import grammars
from app.analyzer.runner import analyze_project

from .conftest import FIXTURES

pytestmark = pytest.mark.skipif(
    not {"c", "cpp"} <= grammars.installed(),
    reason="C/C++ grammars not installed; run python -m app.analyzer.languages.setup",
)


@pytest.fixture(scope="module")
def c():
    return analyze_project(FIXTURES / "c")


@pytest.fixture(scope="module")
def cpp():
    return analyze_project(FIXTURES / "cpp")


def spans(result, kind, concept=None):
    return sorted(
        (f["file"], f["details"].get("qualname", f["name"]), f["start_line"], f["end_line"])
        for f in result["findings"]
        if f["kind"] == kind and (concept is None or f["details"].get("concept") == concept)
    )


def by_concept(result, concept):
    return sorted((f["file"], f["name"], f["start_line"], f["end_line"])
                  for f in result["findings"] if f["details"].get("concept") == concept)


def fns(result):
    return {f["details"]["qualname"]: f["details"] for f in result["findings"] if f["kind"] == "function"}


# ---- C --------------------------------------------------------------------------------


def test_c_files_functions_and_structs(c):
    assert c["parse_errors"] == [] and c["skipped_files"] == []
    assert [(f["path"], f["language"]) for f in c["files"]] == [("list.c", "c"), ("list.h", "c"), ("main.c", "c")]
    assert c["summary"]["languages"] == {"c": {"label": "C", "files": 3, "lines": 116, "functions": 9, "classes": 2}}
    # Declarations (`int list_length(const Node *head);`) are not functions; only definitions are.
    assert spans(c, "function") == [
        ("list.c", "compare_ints", 32, 36), ("list.c", "free_list", 24, 30), ("list.c", "list_length", 17, 22),
        ("list.c", "push_front", 7, 15), ("list.c", "sort_values", 38, 40), ("main.c", "grade", 6, 29),
        ("main.c", "main", 47, 57), ("main.c", "sum_scores", 31, 37), ("main.c", "sum_weights", 39, 45),
    ]
    # `struct Node *next;` refers to a type: only the two definitions are structs.
    assert spans(c, "class") == [("list.h", "Node", 4, 7), ("list.h", "Tree", 9, 13)]
    assert {f["details"]["type_kind"] for f in c["findings"] if f["kind"] == "class"} == {"struct"}
    d = fns(c)
    assert d["push_front"]["return_annotation"] == "Node*"
    assert [(p["name"], p["annotation"]) for p in d["compare_ints"]["params"]] == [("a", "void*"), ("b", "void*")]
    assert d["compare_ints"]["modifiers"] == ["static"]
    assert d["grade"]["complexity"] == 11  # if, ||, 5 cases (not default), for, if, &&
    assert all(x["language"] == "c" for x in d.values())


def test_c_structures_memory_and_entry(c):
    assert by_concept(c, "linked_list") == [("list.h", "Node", 4, 7)]
    assert by_concept(c, "tree") == [("list.h", "Tree", 9, 13)]
    node = next(f for f in c["findings"] if f["details"].get("concept") == "linked_list")
    assert node["details"]["evidence"] == "Node is a linked list node: next points to another Node."
    assert [(f["name"], f["start_line"], f["details"]["role"]) for f in c["findings"]
            if f["details"].get("concept") == "list"] == [("scores", 48, None)]
    memory = {f["name"]: f["details"]["uses"] for f in c["findings"] if f["details"].get("concept") == "manual_memory"}
    assert memory == {"push_front": {"malloc": [8]}, "free_list": {"free": [27]}}
    assert by_concept(c, "main_function") == [("main.c", "main.c main", 47, 57)]
    assert by_concept(c, "recursion") == [("list.c", "list_length", 17, 22)]
    assert by_concept(c, "sorting") == [("list.c", "qsort", 39, 39)]


def test_c_calls_includes_and_health(c):
    d = fns(c)
    ids = {f["details"]["qualname"]: f["id"] for f in c["findings"] if f["kind"] == "function"}
    calls = {x["name"]: x["target"] for x in d["main"]["calls"]}
    assert calls["push_front"] == ids["push_front"] and calls["grade"] == ids["grade"]
    assert calls["printf"] is None
    edges = {(e["source"], e["target"]) for e in c["graph"]["edges"] if e["kind"] == "imports"}
    assert edges == {("file:list.c", "file:list.h"), ("file:main.c", "file:list.h")}
    assert [(lib["name"], lib["stdlib"]) for lib in c["external_libraries"]] == [
        ("stdio.h", True), ("stdlib.h", True), ("string.h", True)]
    issues = sorted((f["details"]["concept"], f["file"], f["start_line"], f["end_line"])
                    for f in c["findings"] if f["kind"] == "health")
    assert issues == [
        ("duplicate_body", "main.c", 39, 45),
        ("high_complexity", "main.c", 6, 29),
    ]  # secrets and empty catch blocks are reported by the Security tab now
    assert [(f["test_id"], f["file"], f["start_line"]) for f in c["security"]["findings"]] == [("hardcoded_secrets", "list.c", 5)]


# ---- C++ ------------------------------------------------------------------------------


def test_cpp_functions_methods_and_lambdas(cpp):
    assert cpp["parse_errors"] == [] and cpp["skipped_files"] == []
    assert cpp["summary"]["languages"] == {"cpp": {"label": "C++", "files": 3, "lines": 151, "functions": 15, "classes": 4}}
    assert spans(cpp, "function") == sorted([
        ("main.cpp", "fib", 15, 26),  # starts at [[nodiscard]] on its own line
        ("main.cpp", "countReachable", 28, 47),
        ("main.cpp", "totalArea", 49, 55),
        ("main.cpp", "main", 59, 86),
        ("main.cpp", "main.twice", 69, 71),  # lambda bound to a local name: nested
        ("shapes.cpp", "Circle.Circle", 5, 5),  # defined outside the class, in another file
        ("shapes.cpp", "Circle.area", 7, 9),
        ("shapes.hpp", "Shape.area", 10, 10),  # pure virtual: the abstract method
        ("shapes.hpp", "Shape.name", 11, 11),
        ("shapes.hpp", "Circle.name", 21, 21),
        ("shapes.hpp", "Square.area", 29, 29),
        ("shapes.hpp", "Stack.push", 35, 35),
        ("shapes.hpp", "Stack.pop", 36, 40),
        ("shapes.hpp", "Stack.empty", 41, 41),
        ("shapes.hpp", "largest", 47, 56),  # starts at template <typename T>
    ])
    d = fns(cpp)
    assert d["fib"]["decorators"] == ["[[nodiscard]]"]
    assert d["main.twice"]["is_nested"] is True and d["main.twice"]["parent_function"] == "main"
    assert (d["Circle.area"]["is_method"], d["Circle.area"]["parent_class"]) == (True, "Circle")
    # override comes from the declaration inside the class (shapes.hpp line 20).
    assert "override" in d["Circle.area"]["modifiers"]
    assert d["Shape.area"]["modifiers"] == ["abstract", "virtual"]
    assert [(p["name"], p["annotation"]) for p in d["fib"]["params"]] == [
        ("n", "int"), ("memo", "std::unordered_map<int, long>&")]
    assert d["Stack.push"]["params"][0]["annotation"] == "T&"


def test_cpp_classes_oop_and_templates(cpp):
    assert spans(cpp, "class") == [
        ("shapes.hpp", "Circle", 17, 25), ("shapes.hpp", "Shape", 7, 15), ("shapes.hpp", "Square", 27, 30),
        ("shapes.hpp", "Stack", 32, 45)]
    kinds = {f["name"]: f["details"]["type_kind"] for f in cpp["findings"] if f["kind"] == "class"}
    assert kinds == {"Shape": "class", "Circle": "class", "Square": "struct", "Stack": "class"}
    assert by_concept(cpp, "inheritance") == [
        ("shapes.hpp", "Circle(Shape)", 17, 25), ("shapes.hpp", "Square(Shape)", 27, 30)]
    assert by_concept(cpp, "abstraction") == [("shapes.hpp", "Shape", 7, 15)]
    # Circle.area is defined in shapes.cpp, so its overriding finding cites shapes.cpp.
    assert by_concept(cpp, "overriding") == [
        ("shapes.cpp", "Circle.area", 7, 9), ("shapes.hpp", "Circle.name", 21, 21), ("shapes.hpp", "Square.area", 29, 29)]
    overridden = {f["name"]: f["details"]["overridden"] for f in cpp["findings"] if f["details"].get("concept") == "overriding"}
    assert overridden["Circle.area"] == "Shape.area"
    assert by_concept(cpp, "polymorphism") == [("shapes.hpp", "Shape.area", 10, 10)]
    members = {f["name"]: [m["name"] for m in f["details"]["members"]]
               for f in cpp["findings"] if f["details"].get("concept") == "encapsulation"}
    # protected: and private: sections; struct members are public by default.
    assert members == {"Shape": ["id_"], "Circle": ["radius_"], "Stack": ["items_"]}
    assert by_concept(cpp, "template") == [("shapes.hpp", "Stack", 32, 45), ("shapes.hpp", "largest", 47, 56)]


def test_cpp_stl_memory_entry_and_health(cpp):
    found = sorted((f["file"], f["start_line"], f["name"], f["details"]["concept"], f["details"]["constructor"], f["details"]["role"])
                   for f in cpp["findings"] if f["kind"] == "structure")
    assert found == [
        ("main.cpp", 29, "visited", "set", "set", "visited set"),  # insert() and count()
        ("main.cpp", 30, "pending", "queue", "queue", "queue"),
        ("main.cpp", 60, "scores", "list", "vector", None),
        ("main.cpp", 65, "shapes", "list", "vector", None),
        ("main.cpp", 66, "best", "queue", "priority_queue", "priority queue"),
        ("main.cpp", 74, "memo", "dict", "unordered_map", None),
        ("shapes.hpp", 44, "items_", "list", "vector", "stack"),  # push_back() and pop_back()
    ]
    # Stack<int> is the project's own template, not std::stack.
    assert not any(f["kind"] == "structure" and f["name"] == "history" for f in cpp["findings"])
    memory = {f["name"]: f["details"]["uses"] for f in cpp["findings"] if f["details"].get("concept") == "manual_memory"}
    assert memory == {"main": {"new": [64, 65], "delete": [84]}}
    assert by_concept(cpp, "main_function") == [("main.cpp", "main.cpp main", 59, 86)]
    assert by_concept(cpp, "recursion") == [("main.cpp", "fib", 15, 26)]
    assert by_concept(cpp, "sorting") == [("main.cpp", "std::sort", 61, 61)]
    assert by_concept(cpp, "searching") == [("main.cpp", "std::binary_search", 62, 62)]

    d = fns(cpp)
    ids = {f["details"]["qualname"]: f["id"] for f in cpp["findings"] if f["kind"] == "function"}
    calls = {x["name"]: x["target"] for x in d["main"]["calls"]}
    assert calls["Circle"] == ids["Circle.Circle"]  # new Circle(2.0)
    assert calls["shop::fib"] == ids["fib"] and calls["twice"] == ids["main.twice"]
    assert calls["std::sort"] is None
    edges = {(e["source"], e["target"]) for e in cpp["graph"]["edges"] if e["kind"] == "imports"}
    assert edges == {("file:main.cpp", "file:shapes.hpp"), ("file:shapes.cpp", "file:shapes.hpp")}
    assert all(lib["stdlib"] for lib in cpp["external_libraries"])
    issues = sorted((f["details"]["concept"], f["file"], f["start_line"], f["end_line"])
                    for f in cpp["findings"] if f["kind"] == "health")
    assert issues == []  # secrets and empty catch blocks are reported by the Security tab now
    assert sorted((f["test_id"], f["file"], f["start_line"], f["end_line"]) for f in cpp["security"]["findings"]) == [
        ("error_handling", "main.cpp", 79, 80), ("hardcoded_secrets", "main.cpp", 13, 13)]


# ---- edge cases -----------------------------------------------------------------------


def test_header_language_follows_the_project(tmp_path):
    (tmp_path / "util.h").write_text("int twice(int x);\n", encoding="utf-8")
    (tmp_path / "util.c").write_text('#include "util.h"\n\nint twice(int x) {\n    return 2 * x;\n}\n', encoding="utf-8")
    assert {f["path"]: f["language"] for f in analyze_project(tmp_path)["files"]} == {"util.c": "c", "util.h": "c"}
    (tmp_path / "app.cpp").write_text('#include "util.h"\n\nint main() {\n    return twice(2);\n}\n', encoding="utf-8")
    langs = {f["path"]: f["language"] for f in analyze_project(tmp_path)["files"]}
    assert langs == {"app.cpp": "cpp", "util.c": "c", "util.h": "cpp"}  # a C++ project's header is C++


def test_namespace_function_outside_namespace_and_char_buffers(tmp_path):
    (tmp_path / "a.cpp").write_text(
        "namespace shop {\nint fib(int n);\n}\n\n"
        "int shop::fib(int n) {\n    return n < 2 ? n : shop::fib(n - 1) + shop::fib(n - 2);\n}\n\n"
        "int main() {\n    char name[32] = \"x\";\n    int counts[4] = {0};\n    return shop::fib(5) + counts[0] + name[0];\n}\n",
        encoding="utf-8",
    )
    result = analyze_project(tmp_path)
    d = fns(result)
    # shop is a namespace, not a class: shop::fib stays a plain function.
    assert (d["shop.fib"]["is_method"], d["shop.fib"]["parent_class"]) == (False, None)
    assert by_concept(result, "recursion") == [("a.cpp", "shop.fib", 5, 7)]
    # `char name[32]` is a string buffer; `int counts[4]` is an array.
    assert [f["name"] for f in result["findings"] if f["kind"] == "structure"] == ["counts"]


def test_cpp_prompt_and_languages_endpoint(cpp):
    from fastapi.testclient import TestClient

    from app.flow import build_flow
    from app.main import app
    from app.prompts import build_explain_prompt

    fn = next(f for f in cpp["findings"] if f["kind"] == "function" and f["details"]["qualname"] == "fib")
    lines = (FIXTURES / "cpp" / "main.cpp").read_text(encoding="utf-8").splitlines()
    by_id = {f["id"]: f for f in cpp["findings"]}
    _, user = build_explain_prompt(fn, lines, [], by_id, "beginner", "en")
    assert "Code language: C++. Explain in terms of C++ idioms" in user
    assert "Cite only line numbers between 15 and 26" in user and "15 | [[nodiscard]]" in user

    langs = {e["label"]: e for e in TestClient(app).get("/api/languages").json()["languages"]}
    assert langs["C"] == {"label": "C", "extensions": [".c", ".h"], "ready": True}
    assert langs["C++"]["extensions"] == [".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"] and langs["C++"]["ready"]

    main = next(f for f in cpp["findings"] if f["details"].get("concept") == "main_function")
    flow = build_flow(cpp, main["details"]["function_id"], 2)
    names = [s["name"] for s in flow["steps"]]
    assert names[0] == "main" and {"Circle.Circle", "main.twice", "totalArea", "fib"} <= set(names)


def test_export_names_the_language(c):
    from app.export import section_description

    text = "\n".join(section_description("lists", c))
    assert "lists is a C project of 3 source files and 116 lines" in text
    assert "linked list" in text and "manual memory management" in text


def test_sample_library_cpp():
    result = analyze_project(FIXTURES.parents[2] / "samples" / "library-cpp")
    assert result["parse_errors"] == [] and result["skipped_files"] == []
    assert {k: v["files"] for k, v in result["summary"]["languages"].items()} == {"cpp": 4, "c": 1}
    d = fns(result)
    ids = {f["details"]["qualname"]: f["id"] for f in result["findings"] if f["kind"] == "function"}
    calls = {x["name"]: x["target"] for x in d["Book.describe"]["calls"]}
    assert calls["Item::describe"] == ids["Item.describe"]  # the qualifier picks the base class version
    assert calls["isbn_valid"] == ids["isbn_valid"]  # C++ calling the C file
    # A method declaration returning a vector (`catalogue() const;`) is not a data structure.
    assert sorted(f["name"] for f in result["findings"] if f["kind"] == "structure") == ["items_", "loans_", "titles", "waiting_"]
    assert by_concept(result, "polymorphism") == [("include/library.hpp", "Item.loanDays", 15, 15)]
