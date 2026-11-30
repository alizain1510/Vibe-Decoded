import json
import subprocess
import sys
from pathlib import Path

from .conftest import BASIC


def test_totals(basic_result):
    totals = basic_result["summary"]["totals"]
    assert totals["files"] == 2
    assert totals["lines"] == 83 + 15
    assert totals["parse_errors"] == 1
    assert totals["functions"] == 16
    assert totals["methods"] == 7
    assert totals["async_functions"] == 1
    assert totals["nested_functions"] == 2
    assert totals["classes"] == 3
    assert totals["dataclasses"] == 1


def test_per_file(basic_result):
    per_file = {k: {"lines": v["lines"], "function": v["function"], "class": v["class"]} for k, v in basic_result["summary"]["per_file"].items()}
    assert per_file == {
        "helpers.py": {"lines": 15, "function": 4, "class": 0},
        "shop.py": {"lines": 83, "function": 12, "class": 3},
    }


def test_every_finding_has_location(basic_result):
    for f in basic_result["findings"]:
        assert f["file"] and 1 <= f["start_line"] <= f["end_line"]
        assert set(f) == {"id", "kind", "name", "file", "start_line", "end_line", "details"}
    ids = [f["id"] for f in basic_result["findings"]]
    assert len(ids) == len(set(ids))


def test_cli_prints_json_summary():
    backend = Path(__file__).resolve().parents[1]
    out = subprocess.run(
        [sys.executable, "-m", "app.analyzer", str(BASIC), "--summary"],
        cwd=backend,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(out.stdout)
    assert data["summary"]["totals"]["functions"] == 16
    assert data["parse_errors"][0]["file"] == "broken.py"
