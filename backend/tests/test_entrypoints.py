"""Entry point detectors on tests/fixtures/concepts/entry_app.py. Lines were read from `cat -n`."""

from .conftest import pick

F = "entry_app.py"


def test_main_block(concepts_result):
    found = pick(concepts_result, "entry_point", "main_block", F)
    assert [(f["start_line"], f["end_line"]) for f in found] == [(43, 44)]
    assert found[0]["details"]["calls"] == [
        {"name": "main", "line": 44, "target": "function:entry_app.py:main:38"}
    ]


def test_fastapi_and_flask_routes(concepts_result):
    found = pick(concepts_result, "entry_point", "route", F)
    assert [
        (f["name"], f["start_line"], f["end_line"], f["details"]["framework"]) for f in found
    ] == [
        ("GET /items/{item_id}", 12, 14, "FastAPI"),
        ("POST /login", 17, 19, "Flask"),
    ]


def test_click_and_argparse(concepts_result):
    found = pick(concepts_result, "entry_point", "cli", F)
    assert [(f["name"], f["start_line"], f["end_line"]) for f in found] == [
        ("click group cli", 22, 24),
        ("click command sync", 27, 29),
        ("argparse in parse_args", 33, 33),
    ]
    assert found[2]["details"]["options"] == ["--verbose"]


def test_route_needs_app_or_path(tmp_path):
    """A `.get()` decorator on something that is not a web app and has no '/path' is not a route."""
    from app.analyzer.runner import analyze_project

    (tmp_path / "m.py").write_text(
        "cache = {}\n\n@cache.get('key')\ndef f():\n    pass\n", encoding="utf-8"
    )
    result = analyze_project(tmp_path)
    assert pick(result, "entry_point", "route") == []
