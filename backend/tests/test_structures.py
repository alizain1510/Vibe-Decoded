"""Data structure detectors on tests/fixtures/concepts/structures_demo.py. Lines were read from `cat -n`."""

import pytest

from .conftest import pick

F = "structures_demo.py"


def _bound(result):
    return {
        f["name"]: (f["details"]["concept"], f["start_line"], f["end_line"], f["details"]["role"])
        for f in result["findings"]
        if f["kind"] == "structure" and f["file"] == F and f["details"]["concept"] not in ("comprehension", "recursive_class")
    }


EXPECTED = {
    "ROUTES": ("adjacency_graph", 5, 5, "adjacency list"),
    "LIMITS": ("tuple", 6, 6, None),
    "visited": ("set", 10, 10, "visited set"),
    "queue": ("deque", 11, 11, "queue"),
    "order": ("list", 12, 12, None),
    "history": ("list", 24, 24, "stack"),
    "heap": ("heap", 32, 32, "priority queue"),
    "counts": ("counter", 39, 39, "frequency count"),
    "by_letter": ("defaultdict", 40, 40, "grouping"),
    "lengths": ("dict", 43, 43, None),
    "graph": ("adjacency_graph", 48, 48, "adjacency list"),
    "self.cache": ("dict", 72, 72, "cache"),
    "self.items": ("list", 73, 73, None),
}


def test_exact_set_of_bound_structures(concepts_result):
    assert set(_bound(concepts_result)) == set(EXPECTED)


@pytest.mark.parametrize("name,expected", sorted(EXPECTED.items()))
def test_concept_lines_and_role(concepts_result, name, expected):
    assert _bound(concepts_result)[name] == expected


def test_list_as_stack_evidence(concepts_result):
    history = next(f for f in pick(concepts_result, "structure", "list", F) if f["name"] == "history")
    assert "append() pushes and pop() takes the last item" in history["details"]["evidence"]
    assert history["details"]["owner"] == "undo_last"


def test_comprehensions(concepts_result):
    found = pick(concepts_result, "structure", "comprehension", F)
    assert [(f["details"]["form"], f["start_line"], f["end_line"]) for f in found] == [
        ("list comprehension", 35, 35),
        ("dict comprehension", 43, 43),
    ]


def test_recursive_tree_class_and_no_false_positive(concepts_result):
    found = pick(concepts_result, "structure", "recursive_class", F)
    # Point.copy() builds a new Point but does not store it, so Point is not recursive.
    assert [(f["name"], f["start_line"], f["end_line"], f["details"]["role"]) for f in found] == [
        ("TreeNode", 54, 58, "binary tree node")
    ]


def test_cache_named_dict_elsewhere(concepts_result):
    memo = next(f for f in pick(concepts_result, "structure", "dict", "algorithms_demo.py") if f["name"] == "_memo")
    assert (memo["start_line"], memo["details"]["role"]) == (6, "cache")
    seen = next(f for f in pick(concepts_result, "structure", "dict", "algorithms_demo.py") if f["name"] == "seen")
    assert seen["details"]["role"] is None  # name alone does not make a dict a visited set


def test_no_false_graph_or_tree(tmp_path):
    """Regressions found on networkx: a results dict is not a graph; left/right intervals are not a tree."""
    from app.analyzer.runner import analyze_project

    (tmp_path / "m.py").write_text(
        "expected = {0: {0}, 3: {1, 2, 3}}\n"
        "\n"
        "class ConflictPair:\n"
        "    def __init__(self, left, right):\n"
        "        self.left = left\n"
        "        self.right = right\n",
        encoding="utf-8",
    )
    result = analyze_project(tmp_path)
    expected = next(f for f in result["findings"] if f["name"] == "expected")
    assert (expected["details"]["concept"], expected["details"]["role"]) == ("dict", None)
    assert pick(result, "structure", "recursive_class") == []
