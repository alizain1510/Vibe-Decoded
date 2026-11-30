"""Exact line ranges below were read from `cat -n` of the fixture files, not from the analyzer."""


def test_exact_class_set_and_ranges(classes):
    assert {k: (c["start_line"], c["end_line"]) for k, c in classes.items()} == {
        "shop.py:Product": (42, 60),
        "shop.py:DiscountedProduct": (63, 70),
        "shop.py:Order": (73, 79),  # decorated: starts at @dataclass
    }


def test_bases_and_methods(classes):
    d = classes["shop.py:DiscountedProduct"]["details"]
    assert d["bases"] == ["Product"]
    assert [(m["name"], m["start_line"], m["end_line"]) for m in d["methods"]] == [
        ("__init__", 64, 66),
        ("label", 68, 70),
    ]
    product_methods = classes["shop.py:Product"]["details"]["methods"]
    assert [(m["name"], m["start_line"]) for m in product_methods] == [
        ("__init__", 46),
        ("price", 51),
        ("label", 55),
        ("compare", 58),
    ]


def test_method_ids_match_function_findings(classes, functions):
    for m in classes["shop.py:Product"]["details"]["methods"]:
        assert m["id"] == functions[f"shop.py:Product.{m['name']}"]["id"]


def test_class_and_instance_attributes(classes):
    p = classes["shop.py:Product"]["details"]
    assert p["class_attributes"] == [
        {"name": "category", "line": 43, "annotation": None},
        {"name": "count", "line": 44, "annotation": "int"},
    ]
    assert p["instance_attributes"] == [
        {"name": "name", "line": 47, "method": "__init__"},
        {"name": "_price", "line": 48, "method": "__init__"},
        {"name": "tags", "line": 49, "method": "__init__"},
        {"name": "stock", "line": 49, "method": "__init__"},
    ]
    assert classes["shop.py:DiscountedProduct"]["details"]["instance_attributes"] == [
        {"name": "discount", "line": 66, "method": "__init__"}
    ]


def test_dataclass_and_decorators(classes):
    order = classes["shop.py:Order"]["details"]
    assert order["is_dataclass"] is True
    assert order["decorators"] == ["dataclass"]
    assert order["def_line"] == 74
    assert [a["name"] for a in order["class_attributes"]] == ["product", "quantity"]
    assert classes["shop.py:Product"]["details"]["is_dataclass"] is False
