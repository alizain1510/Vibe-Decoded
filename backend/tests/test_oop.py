"""OOP detectors on tests/fixtures/concepts/oop_shapes.py. Lines were read from `cat -n`."""

from .conftest import pick, spans

F = "oop_shapes.py"


def test_inheritance(concepts_result):
    found = pick(concepts_result, "oop", "inheritance", F)
    # Shape(ABC) is abstraction, not inheritance of behaviour.
    assert spans(found) == [
        ("Circle(Shape)", 21, 27),
        ("Square(Shape)", 30, 40),
        ("Child(Plain)", 59, 60),
    ]
    circle = found[0]["details"]
    assert circle["bases"][0]["id"] == "class:oop_shapes.py:Shape:5"
    assert circle["evidence"] == "Circle inherits from Shape."


def test_method_overriding(concepts_result):
    found = pick(concepts_result, "oop", "overriding", F)
    assert spans(found) == [
        ("Circle.__init__", 22, 24),
        ("Circle.area", 26, 27),
        ("Square.__init__", 31, 33),
        ("Square.area", 35, 36),
    ]
    area = found[1]["details"]
    assert area["overridden"] == "Shape.area"
    assert (area["overridden_start_line"], area["overridden_end_line"]) == (10, 12)


def test_encapsulation(concepts_result):
    found = pick(concepts_result, "oop", "encapsulation", F)
    assert spans(found) == [("Shape", 5, 18), ("Square", 30, 40)]
    shape_members = [(m["name"], m["how"], m["start_line"], m["end_line"]) for m in found[0]["details"]["members"]]
    assert shape_members == [
        ("_area_cache", "private attribute", 8, 8),
        ("_reset", "private method", 17, 18),
    ]
    square_members = [(m["name"], m["how"], m["start_line"], m["end_line"]) for m in found[1]["details"]["members"]]
    assert square_members == [("perimeter", "property", 38, 40)]


def test_polymorphism(concepts_result):
    found = pick(concepts_result, "oop", "polymorphism", F)
    # Anchored on the base method; __init__ is not counted as polymorphism.
    assert spans(found) == [("Shape.area", 10, 12)]
    impls = [(i["class"], i["start_line"], i["end_line"]) for i in found[0]["details"]["implementations"]]
    assert impls == [("Circle", 26, 27), ("Square", 35, 36)]


def test_abstraction(concepts_result):
    found = pick(concepts_result, "oop", "abstraction", F)
    assert spans(found) == [("Shape", 5, 18)]
    d = found[0]["details"]
    assert d["via"] == ["inherits ABC"]
    assert [(a["name"], a["start_line"], a["end_line"]) for a in d["abstract_methods"]] == [("area", 10, 12)]


def test_composition(concepts_result):
    found = pick(concepts_result, "oop", "composition", F)
    # self.shapes = [] is not composition; Canvas.copy() returning Canvas() is not either.
    assert spans(found) == [("Canvas.origin", 46, 46)]
    assert found[0]["details"]["part"] == "Circle"


def test_dataclass_field_type_is_composition(basic_result):
    found = pick(basic_result, "oop", "composition", "shop.py")
    assert spans(found) == [("Order.product", 75, 75)]
    assert found[0]["details"]["how"] == "declared type"
