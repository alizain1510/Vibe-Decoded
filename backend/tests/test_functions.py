"""Exact line ranges below were read from `cat -n` of the fixture files, not from the analyzer."""

import pytest

EXPECTED_RANGES = {
    "shop.py:add_tax": (10, 12),
    "shop.py:fib": (15, 20),  # decorated: range starts at the first decorator
    "shop.py:make_counter": (23, 31),
    "shop.py:make_counter.increment": (26, 29),  # nested
    "shop.py:fetch_total": (34, 39),  # async
    "shop.py:Product.__init__": (46, 49),
    "shop.py:Product.price": (51, 53),  # @property
    "shop.py:Product.label": (55, 56),
    "shop.py:Product.compare": (58, 60),  # @staticmethod
    "shop.py:DiscountedProduct.__init__": (64, 66),
    "shop.py:DiscountedProduct.label": (68, 70),
    "shop.py:Order.total": (78, 79),
    "helpers.py:format_price": (4, 5),
    "helpers.py:log": (8, 11),
    "helpers.py:log.wrapper": (9, 10),
    "helpers.py:unused_helper": (14, 15),
}


def test_exact_function_set(functions):
    assert set(functions) == set(EXPECTED_RANGES)
    assert len(functions) == 16


@pytest.mark.parametrize("key,expected", sorted(EXPECTED_RANGES.items()))
def test_exact_line_ranges(functions, key, expected):
    f = functions[key]
    assert (f["start_line"], f["end_line"]) == expected
    assert f["details"]["size_lines"] == expected[1] - expected[0] + 1


def test_decorated_function(functions):
    fib = functions["shop.py:fib"]
    assert fib["start_line"] == 15
    assert fib["details"]["def_line"] == 17
    assert fib["details"]["decorators"] == ["functools.lru_cache(maxsize=None)", "log"]


def test_nested_function(functions):
    inc = functions["shop.py:make_counter.increment"]
    assert inc["details"]["is_nested"] is True
    assert inc["details"]["parent_function"] == "make_counter"
    assert inc["details"]["is_method"] is False
    assert functions["shop.py:make_counter"]["details"]["is_nested"] is False


def test_methods_and_async_flags(functions):
    assert functions["shop.py:Product.label"]["details"]["is_method"] is True
    assert functions["shop.py:Product.label"]["details"]["parent_class"] == "Product"
    assert functions["shop.py:fetch_total"]["details"]["is_async"] is True
    assert functions["shop.py:add_tax"]["details"]["is_async"] is False


def test_params_defaults_and_annotations(functions):
    add_tax = functions["shop.py:add_tax"]["details"]
    assert add_tax["params"] == [
        {"name": "amount", "kind": "positional_or_keyword", "annotation": "float", "default": None},
        {"name": "rate", "kind": "positional_or_keyword", "annotation": "float", "default": "TAX_RATE"},
    ]
    assert add_tax["return_annotation"] == "float"

    counter = functions["shop.py:make_counter"]["details"]["params"]
    assert [(p["name"], p["kind"], p["default"]) for p in counter] == [
        ("start", "positional_or_keyword", "0"),
        ("step", "keyword_only", "1"),
    ]
    fetch = functions["shop.py:fetch_total"]["details"]["params"]
    assert [(p["name"], p["kind"]) for p in fetch] == [
        ("cart", "positional_or_keyword"),
        ("items", "var_positional"),
        ("options", "var_keyword"),
    ]


def test_docstring_presence(functions):
    assert functions["shop.py:add_tax"]["details"]["has_docstring"] is True
    assert functions["shop.py:fib"]["details"]["has_docstring"] is False


def test_cyclomatic_complexity(functions):
    assert functions["shop.py:add_tax"]["details"]["complexity"] == 1
    assert functions["shop.py:fib"]["details"]["complexity"] == 2
    assert functions["shop.py:fetch_total"]["details"]["complexity"] == 3  # for + if
    # Nested functions are measured on their own, not folded into the parent.
    assert functions["shop.py:make_counter"]["details"]["complexity"] == 1


def _callers(functions, key):
    return [(c["name"], c["call_line"]) for c in functions[key]["details"]["callers"]]


def test_callers_within_file(functions):
    assert _callers(functions, "shop.py:add_tax") == [("fetch_total", 39), ("Product.price", 53)]


def test_recursive_call_is_its_own_caller_once_per_line(functions):
    assert _callers(functions, "shop.py:fib") == [("fib", 20)]


def test_callers_across_files_via_from_import(functions):
    assert _callers(functions, "helpers.py:format_price") == [("Product.label", 56)]
    caller = functions["helpers.py:format_price"]["details"]["callers"][0]
    assert (caller["file"], caller["start_line"], caller["end_line"]) == ("shop.py", 55, 56)


def test_super_and_constructor_calls_resolve_to_init(functions):
    assert _callers(functions, "shop.py:Product.__init__") == [
        ("DiscountedProduct.__init__", 65),
        ("<module>", 83),
    ]
    assert _callers(functions, "shop.py:Product.label") == [("DiscountedProduct.label", 69)]


def test_unresolved_or_unused_have_no_callers(functions):
    assert _callers(functions, "helpers.py:unused_helper") == []
    assert _callers(functions, "helpers.py:log") == []  # used as a decorator, not called


def test_calls_made_carry_lines_and_targets(functions):
    calls = functions["shop.py:fetch_total"]["details"]["calls"]
    assert calls == [{"name": "add_tax", "line": 39, "target": functions["shop.py:add_tax"]["id"]}]
    wrapper_calls = functions["helpers.py:log.wrapper"]["details"]["calls"]
    assert wrapper_calls == [{"name": "func", "line": 10, "target": None}]
