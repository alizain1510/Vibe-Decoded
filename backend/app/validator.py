"""Check an LLM explanation against the analyzer's facts before anything reaches the screen.

- The model output is parsed defensively (code fences, extra prose, wrong types).
- Every cited line range must lie inside the node's start_line..end_line. A citation that does
  not is dropped and its step is marked unverified. Unverified steps never get a line chip.
- Line numbers mentioned in the prose itself are checked too; a step (or summary) that mentions
  a line outside the node is marked unverified.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

MAX_STEPS = 12
MAX_ITEMS = 8
MAX_TEXT = 1200
MAX_ITEM_TEXT = 300

# "line 12", "lines 12-18", "lines 12 to 18", "L12", "line 12–18"
LINE_MENTION = re.compile(r"\b(?:lines?|L)\s*(\d{1,6})(?:\s*(?:-|–|—|to|se)\s*(\d{1,6}))?", re.IGNORECASE)


@dataclass
class Step:
    text: str
    lines: list[int] | None  # [start, end] only when verified
    verified: bool
    note: str | None = None  # why a citation was removed


@dataclass
class ValidatedExplanation:
    summary: str
    summary_verified: bool
    steps: list[Step]
    concepts_used: list[str]
    gotchas: list[str]
    dropped_citations: int = 0
    checked_range: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_json(text: str) -> dict[str, Any] | None:
    """The first JSON object in the text, tolerating ```json fences and surrounding prose."""
    if not isinstance(text, str):
        return None
    cleaned = re.sub(r"```(?:json)?", "", text, flags=re.IGNORECASE)
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", cleaned):
        try:
            obj, _ = decoder.raw_decode(cleaned[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def parse_citation(value: Any) -> tuple[int, int] | None:
    """Accept [a, b], [a], a, "a-b", or "a". Anything else is not a citation."""
    if value is None:
        return None
    if isinstance(value, str):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-|–|to)\s*(\d+)\s*|\s*(\d+)\s*", value)
        if not m:
            return None
        if m.group(3):
            n = int(m.group(3))
            return n, n
        return int(m.group(1)), int(m.group(2))
    if isinstance(value, (list, tuple)):
        if len(value) == 0 or len(value) > 2:
            return None
        a = _as_int(value[0])
        b = _as_int(value[-1])
        return (a, b) if a is not None and b is not None else None
    n = _as_int(value)
    return (n, n) if n is not None else None


def mentions_outside(text: str, start: int, end: int) -> bool:
    for m in LINE_MENTION.finditer(text):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if not (start <= a <= end and start <= b <= end):
            return True
    return False


def _clean_text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value[:limit] if value else None


def _clean_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        text = _clean_text(item, MAX_ITEM_TEXT)
        if text and text not in out:
            out.append(text)
    return out[:MAX_ITEMS]


NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}
COUNT_CLAIM = re.compile(
    r"\b(\d{1,6}|" + "|".join(NUMBER_WORDS) + r")\s+(?:python\s+|source\s+|top-level\s+|separate\s+)?"
    r"(files?|modules?|functions?|methods?|classes|class)\b",
    re.IGNORECASE,
)
COUNT_KEYS = {"file": "files", "module": "files", "function": "functions", "method": "methods", "class": "classes"}


def wrong_counts(sentence: str, totals: dict[str, int]) -> list[str]:
    """Count claims ("6 files", "forty-seven functions" excluded) that do not match the analysis."""
    wrong = []
    for m in COUNT_CLAIM.finditer(sentence):
        raw_n = m.group(1).lower()
        n = NUMBER_WORDS.get(raw_n) if not raw_n.isdigit() else int(raw_n)
        word = m.group(2).lower()
        noun = "class" if word in ("class", "classes") else word[:-1] if word.endswith("s") else word
        key = COUNT_KEYS.get(noun)
        if key and key in totals and n != totals[key]:
            wrong.append(m.group(0))
    return wrong


@dataclass
class KeyPart:
    text: str
    file: str | None
    lines: list[int] | None
    verified: bool
    note: str | None = None


@dataclass
class ValidatedOverview:
    summary: str
    removed_sentences: list[str]
    key_parts: list[KeyPart]
    dropped_citations: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_overview(
    raw: str, totals: dict[str, int], ranges: dict[str, list[tuple[int, int]]]
) -> ValidatedOverview | None:
    """Check a project overview.

    Sentences that state a count different from the analysis are removed. A key part keeps its
    chip only if its file exists and its lines lie inside a real function or class range there.
    """
    data = extract_json(raw)
    if data is None:
        return None
    summary = _clean_text(data.get("summary"), MAX_TEXT * 2)
    if not summary:
        return None
    kept, removed = [], []
    for sentence in re.split(r"(?<=[.!?])\s+", summary):
        (removed if wrong_counts(sentence, totals) else kept).append(sentence)
    if not kept:
        return None

    parts: list[KeyPart] = []
    dropped = 0
    raw_parts = data.get("key_parts")
    for item in raw_parts if isinstance(raw_parts, list) else []:
        if not isinstance(item, dict):
            continue
        text = _clean_text(item.get("text"), MAX_TEXT)
        if not text:
            continue
        if wrong_counts(text, totals):
            dropped += 1
            continue
        file = item.get("file") if isinstance(item.get("file"), str) else None
        cited = parse_citation(item.get("lines"))
        if file in ranges and cited and any(s <= cited[0] <= cited[1] <= e for s, e in ranges[file]):
            parts.append(KeyPart(text, file, [cited[0], cited[1]], True))
        else:
            if file is not None or cited is not None:
                dropped += 1
            parts.append(KeyPart(text, None, None, False, "Its line reference did not match the code, so it was removed."))
        if len(parts) >= MAX_ITEMS:
            break
    return ValidatedOverview(" ".join(kept), removed, parts, dropped)


def validate_explanation(raw: str, start_line: int, end_line: int) -> ValidatedExplanation | None:
    """Return a checked explanation, or None when the output has no usable summary."""
    data = extract_json(raw)
    if data is None:
        return None
    summary = _clean_text(data.get("summary"), MAX_TEXT)
    if not summary:
        return None

    steps: list[Step] = []
    dropped = 0
    raw_steps = data.get("step_by_step")
    for item in raw_steps if isinstance(raw_steps, list) else []:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        text = _clean_text(item.get("text"), MAX_TEXT)
        if not text:
            continue
        cited = parse_citation(item.get("lines"))
        if cited is None:
            steps.append(Step(text, None, False, "No line reference was given for this step."))
        else:
            a, b = cited
            inside = start_line <= a <= b <= end_line
            if not inside:
                dropped += 1
                steps.append(Step(text, None, False, "A line reference outside this code was removed."))
            elif mentions_outside(text, start_line, end_line):
                dropped += 1
                steps.append(Step(text, None, False, "The text mentions a line outside this code."))
            else:
                steps.append(Step(text, [a, b], True))
        if len(steps) >= MAX_STEPS:
            break

    return ValidatedExplanation(
        summary=summary,
        summary_verified=not mentions_outside(summary, start_line, end_line),
        steps=steps,
        concepts_used=_clean_list(data.get("concepts_used")),
        gotchas=_clean_list(data.get("gotchas")),
        dropped_citations=dropped,
        checked_range=[start_line, end_line],
    )


# ---- file purpose ------------------------------------------------------------------------

FILE_NAME = re.compile(r"(?<![\w`])[\w./-]+\.(?:py|pyi|js|jsx|mjs|cjs|ts|tsx|java|c|h|cc|cpp|cxx|hpp|hh|hxx)\b")
NOT_FILES = {"node.js", "react.js", "vue.js", "next.js", "express.js", "nuxt.js", "d3.js", "three.js", "chart.js"}
BACKTICKED = re.compile(r"`([^`\n]{1,120})`")
MAX_DESCRIPTION_SENTENCES = 3


@dataclass
class ValidatedFilePurpose:
    purpose: str
    description: str
    connections: str
    removed_sentences: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def validate_file_purpose(
    raw: str,
    facts_text: str,
    files: set[str],
    ranges: list[tuple[int, int]],
    counts: dict[str, set[int]],
) -> ValidatedFilePurpose | None:
    """Check a file purpose against the facts it was written from.

    A sentence is removed when it names a file that is not in the project, puts in backticks a
    name that is not in the facts, cites a line outside every range in the facts, or states a
    count that differs from the analysis. Returns None when no purpose sentence survives.
    """
    data = extract_json(raw)
    if data is None:
        return None
    basenames = {f.rsplit("/", 1)[-1] for f in files}
    removed = 0

    def ok(sentence: str) -> bool:
        for m in LINE_MENTION.finditer(sentence):
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) else a
            if not any(s <= a <= b <= e for s, e in ranges):
                return False
        for m in FILE_NAME.finditer(sentence):
            token = m.group(0).strip("./")
            if token.lower() not in NOT_FILES and token not in files and token not in basenames:
                return False
        for m in BACKTICKED.finditer(sentence):
            name = m.group(1).strip()
            if name not in facts_text and name not in files and name not in basenames:
                return False
        for m in COUNT_CLAIM.finditer(sentence):
            raw_n = m.group(1).lower()
            n = int(raw_n) if raw_n.isdigit() else NUMBER_WORDS.get(raw_n)
            word = m.group(2).lower()
            noun = "class" if word in ("class", "classes") else word[:-1] if word.endswith("s") else word
            if noun in counts and n not in counts[noun]:
                return False
        return True

    def keep(value: Any, limit: int) -> str:
        nonlocal removed
        text = _clean_text(value, MAX_TEXT)
        if not text:
            return ""
        kept = []
        for sentence in _sentences(text):
            if ok(sentence):
                kept.append(sentence)
            else:
                removed += 1
        return " ".join(kept[:limit])

    purpose = keep(data.get("purpose"), 1)
    if not purpose:
        return None
    return ValidatedFilePurpose(
        purpose=purpose,
        description=keep(data.get("description"), MAX_DESCRIPTION_SENTENCES),
        connections=keep(data.get("connections"), 2),
        removed_sentences=removed,
    )
