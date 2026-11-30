"""Algorithm detectors on tests/fixtures/concepts/algorithms_demo.py. Lines were read from `cat -n`."""

from .conftest import pick, spans

F = "algorithms_demo.py"


def test_direct_recursion(concepts_result):
    found = pick(concepts_result, "algorithm", "recursion", F)
    assert spans(found) == [("fact", 9, 12), ("ways", 15, 17), ("slow_fib", 20, 25)]
    assert [f["details"]["call_lines"] for f in found] == [[12], [17], [23]]


def test_memoization(concepts_result):
    found = pick(concepts_result, "algorithm", "memoization", F)
    # index_words checks and fills a dict it creates itself: not a cache.
    assert spans(found) == [("ways", 15, 17), ("slow_fib", 20, 25)]
    assert found[0]["details"]["technique"] == "functools.lru_cache(maxsize=None)"
    manual = found[1]["details"]
    assert (manual["cache"], manual["check_line"], manual["store_line"]) == ("_memo", 21, 24)


def test_sorting(concepts_result):
    found = pick(concepts_result, "algorithm", "sorting", F)
    assert [(f["details"]["method"], f["start_line"], f["end_line"]) for f in found] == [
        ("sorted()", 37, 37),
        (".sort()", 38, 38),
    ]
    assert (found[0]["details"]["key"], found[0]["details"]["reverse"]) == ("len", True)


def test_searching(concepts_result):
    found = pick(concepts_result, "algorithm", "searching", F)
    assert [(f["details"]["technique"], f["start_line"], f["end_line"]) for f in found] == [
        ("binary search (loop)", 44, 51),
        ("binary search (bisect)", 52, 52),
    ]
    assert found[0]["details"]["mid_line"] == 45


def test_generators(concepts_result):
    found = pick(concepts_result, "algorithm", "generator", F)
    assert spans(found) == [("countdown", 55, 58), ("opened", 73, 76)]
    assert [f["details"]["yield_lines"] for f in found] == [[57], [76]]


def test_decorators_applied_and_defined(concepts_result):
    found = pick(concepts_result, "algorithm", "decorator", F)
    applied = [(f["name"], f["start_line"], f["end_line"]) for f in found if f["details"]["form"] == "applied"]
    assert applied == [
        ("@functools.lru_cache(maxsize=None)", 15, 15),
        ("@functools.wraps(func)", 62, 62),
        ("@timed", 68, 68),
        ("@contextmanager", 73, 73),
    ]
    defined = [(f["name"], f["start_line"], f["end_line"]) for f in found if f["details"]["form"] == "defined"]
    assert defined == [("timed", 61, 65)]
    timed_use = next(f for f in found if f["name"] == "@timed")
    assert timed_use["details"]["decorator_id"] == "function:algorithms_demo.py:timed:61"


def test_context_managers(concepts_result):
    found = pick(concepts_result, "algorithm", "context_manager", F)
    assert [(f["details"]["form"], f["start_line"], f["end_line"]) for f in found] == [
        ("defined", 73, 76),
        ("used", 75, 76),
        ("used", 81, 82),
    ]
    assert found[2]["details"]["is_async"] is True


def test_async_await(concepts_result):
    found = pick(concepts_result, "algorithm", "async", F)
    assert spans(found) == [("load", 79, 83)]
    d = found[0]["details"]
    assert (d["await_lines"], d["async_with_lines"]) == ([80, 82], [81])
