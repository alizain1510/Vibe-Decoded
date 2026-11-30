"""Import graph, call graph, and external libraries."""

from app.analyzer.runner import analyze_project

from .conftest import write_tree


def _edges(result, kind):
    return sorted((e["source"], e["target"], tuple(e["lines"])) for e in result["graph"]["edges"] if e["kind"] == kind)


def test_import_edges_and_external_libraries(basic_result):
    assert _edges(basic_result, "imports") == [("file:shop.py", "file:helpers.py", (5,))]
    libs = [(lib["name"], lib["stdlib"]) for lib in basic_result["external_libraries"]]
    assert libs == [("dataclasses", True), ("functools", True)]


def test_call_edges_include_cross_file_and_module_level(basic_result):
    calls = _edges(basic_result, "calls")
    assert ("function:shop.py:Product.label:55", "function:helpers.py:format_price:4", (56,)) in calls
    assert ("function:shop.py:fib:15", "function:shop.py:fib:15", (20,)) in calls
    assert ("file:shop.py", "function:shop.py:Product.__init__:46", (83,)) in calls


def test_inherits_edges_and_containment(basic_result):
    assert _edges(basic_result, "inherits") == [
        ("class:shop.py:DiscountedProduct:63", "class:shop.py:Product:42", (63,))
    ]
    nodes = {n["id"]: n for n in basic_result["graph"]["nodes"]}
    assert nodes["function:shop.py:Product.label:55"]["parent"] == "class:shop.py:Product:42"
    assert nodes["function:shop.py:make_counter.increment:26"]["parent"] == "function:shop.py:make_counter:23"
    assert nodes["class:shop.py:Product:42"]["parent"] == "file:shop.py"
    assert nodes["file:shop.py"]["end_line"] == 83


def test_third_party_libraries(concepts_result):
    libs = {lib["name"]: lib["stdlib"] for lib in concepts_result["external_libraries"]}
    assert libs["fastapi"] is False and libs["flask"] is False and libs["click"] is False
    assert libs["argparse"] is True and libs["heapq"] is True
    assert concepts_result["summary"]["totals"]["external_libraries"] == 3


def test_stdlib_name_is_not_matched_to_unrelated_project_file(tmp_path):
    """`import json` in app.py must not resolve to utils/json.py."""
    root = write_tree(tmp_path, {"app.py": "import json\n", "utils/json.py": "x = 1\n"})
    result = analyze_project(root)
    assert _edges(result, "imports") == []
    assert [lib["name"] for lib in result["external_libraries"]] == ["json"]


def test_package_imports_produce_file_edges(tmp_path):
    root = write_tree(
        tmp_path,
        {
            "repo-main/pkg/__init__.py": "from .core import run\n",
            "repo-main/pkg/core.py": "from . import util\nfrom .util import slug\n",
            "repo-main/pkg/util.py": "def slug():\n    pass\n",
            "repo-main/main.py": "import pkg.core\nfrom pkg import util\n",
        },
    )
    edges = _edges(analyze_project(root), "imports")
    assert edges == [
        ("file:repo-main/main.py", "file:repo-main/pkg/core.py", (1,)),
        ("file:repo-main/main.py", "file:repo-main/pkg/util.py", (2,)),
        ("file:repo-main/pkg/__init__.py", "file:repo-main/pkg/core.py", (1,)),
        ("file:repo-main/pkg/core.py", "file:repo-main/pkg/util.py", (1, 2)),
    ]
