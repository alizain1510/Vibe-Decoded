"""The validator keeps only line citations that fall inside the explained node."""

import json

import pytest

from app.validator import extract_json, mentions_outside, parse_citation, validate_explanation

START, END = 19, 32  # Library.add_book in the sample project


def reply(steps, summary="Adds a book to the catalog.", **extra):
    return json.dumps({"summary": summary, "step_by_step": steps, "concepts_used": ["dictionary"], "gotchas": [], **extra})


def test_rejects_a_fabricated_line_citation():
    raw = reply([
        {"text": "Checks the ISBN first.", "lines": [20, 21]},
        {"text": "Writes the catalog to disk.", "lines": [120, 138]},  # fabricated: outside 19-32
    ])
    checked = validate_explanation(raw, START, END)
    good, fabricated = checked.steps
    assert good.verified is True and good.lines == [20, 21]
    assert fabricated.verified is False
    assert fabricated.lines is None  # never shown as a chip
    assert "removed" in fabricated.note
    assert checked.dropped_citations == 1


@pytest.mark.parametrize(
    "lines",
    [[18, 20], [31, 33], [0, 5], [-3, 20], [25, 22], [True, 20], [1000], "40-45"],
)
def test_out_of_range_or_malformed_citations_are_dropped(lines):
    checked = validate_explanation(reply([{"text": "A step.", "lines": lines}]), START, END)
    assert checked.steps[0].lines is None and checked.steps[0].verified is False


@pytest.mark.parametrize(
    "lines,expected",
    [([19, 32], [19, 32]), ([25], [25, 25]), (25, [25, 25]), ("22-24", [22, 24]), ("27", [27, 27]), ([20.0, 21.0], [20, 21])],
)
def test_valid_citation_forms_are_normalised(lines, expected):
    checked = validate_explanation(reply([{"text": "A step.", "lines": lines}]), START, END)
    assert checked.steps[0].lines == expected and checked.steps[0].verified


def test_missing_citation_is_unverified_without_a_chip():
    checked = validate_explanation(reply([{"text": "No lines here."}, "a bare string step"]), START, END)
    assert [s.verified for s in checked.steps] == [False, False]
    assert all(s.lines is None for s in checked.steps)
    assert checked.dropped_citations == 0


def test_line_numbers_mentioned_in_prose_are_checked():
    raw = reply(
        [{"text": "As line 99 shows, the record is saved.", "lines": [27, 29]}],
        summary="It validates on line 20 and saves on lines 120-138.",
    )
    checked = validate_explanation(raw, START, END)
    assert checked.steps[0].verified is False and checked.steps[0].lines is None
    assert checked.summary_verified is False
    assert mentions_outside("see lines 20 to 25", START, END) is False
    assert mentions_outside("line 20 se 40 tak", START, END) is True  # Roman Urdu range


def test_parses_fenced_json_with_surrounding_prose():
    raw = 'Here you go:\n```json\n{"summary": "S.", "step_by_step": [{"text": "T", "lines": [20, 20]}]}\n```\nThanks'
    checked = validate_explanation(raw, START, END)
    assert checked.summary == "S." and checked.steps[0].lines == [20, 20]


@pytest.mark.parametrize("raw", ["not json at all", "", '{"step_by_step": []}', '{"summary": ""}', "[1, 2]", '{"summary": 5}'])
def test_unusable_output_returns_none(raw):
    assert validate_explanation(raw, START, END) is None


def test_wrong_types_are_cleaned_and_capped():
    raw = json.dumps({
        "summary": "  Spaced   out  ",
        "step_by_step": [{"text": f"s{i}", "lines": [20, 20]} for i in range(30)] + [5, None],
        "concepts_used": ["dict", "dict", 3, "loop"],
        "gotchas": "not a list",
    })
    checked = validate_explanation(raw, START, END)
    assert checked.summary == "Spaced out"
    assert len(checked.steps) == 12
    assert checked.concepts_used == ["dict", "loop"]
    assert checked.gotchas == []


def test_helpers():
    assert extract_json('x {"a": 1} y') == {"a": 1}
    assert parse_citation([3, 4]) == (3, 4) and parse_citation(None) is None and parse_citation([1, 2, 3]) is None
