"""Grounded prompt templates.

The model receives the analyzer's facts for ONE function or class plus that node's source with
the real line number in front of every line. It writes plain-language narrative only; every
fact and line number it may use is in the input.
"""

from __future__ import annotations

import json
from typing import Any

PROMPT_VERSION = "explain-v1"
MAX_SOURCE_LINES = 220

LEVELS: dict[str, str] = {
    "beginner": (
        "The reader is a first-year student. Use short sentences and everyday words. "
        "Explain any Python feature you mention in a few words."
    ),
    "exam": (
        "The reader is preparing for a university exam or viva. Be precise, name the concepts "
        "(for example recursion, dictionary lookup, inheritance), and mention time complexity "
        "only when it is clear from the code."
    ),
    "interviewer": (
        "The reader is answering a technical interviewer. Focus on design decisions, trade-offs, "
        "edge cases, and what could break. Stay concise."
    ),
}
LEVEL_LABELS = {"beginner": "Beginner", "exam": "Exam-ready", "interviewer": "Interviewer"}

LANGUAGES: dict[str, str] = {
    "en": "Write in English.",
    "roman_urdu": (
        "Write in Roman Urdu (Urdu written with English letters, as used in chat in Pakistan). "
        "Keep code names, Python keywords, and technical terms such as 'function', 'dictionary', "
        "and 'loop' in English."
    ),
}
LANGUAGE_LABELS = {"en": "English", "roman_urdu": "Roman Urdu"}

CODE_LANGUAGES: dict[str, tuple[str, str]] = {
    "python": ("Python", "Python idioms such as list comprehensions, duck typing, and context managers"),
    "javascript": ("JavaScript", "JavaScript idioms such as closures, callbacks, promises, async/await, and modules"),
    "typescript": ("TypeScript", "TypeScript idioms such as types, interfaces, generics, and access modifiers"),
    "java": ("Java", "Java idioms such as classes and interfaces, access modifiers, generics, the Collections "
             "framework, checked exceptions, and annotations"),
    "c": ("C", "C idioms such as pointers, structs, arrays, header files, and manual memory with malloc and free"),
    "cpp": ("C++", "C++ idioms such as classes, references and pointers, virtual functions, templates, the STL, "
            "RAII, and new and delete"),
}


def code_language(language_id: str | None) -> str:
    """A line telling the model which programming language this is and to use its idioms."""
    label, idioms = CODE_LANGUAGES.get(language_id or "python", (str(language_id).title(), "that language's idioms"))
    return f"Code language: {label}. Explain in terms of {idioms}."


SYSTEM = """You explain source code to a student, tied to exact lines.

Rules:
1. Explain the purpose and the logic in plain language.
2. When you refer to behavior, cite the line numbers shown at the start of each code line. Use ONLY those numbers.
3. Never invent line numbers, counts, function names, or facts. Use the facts block as the source of truth.
4. If something is unclear from the code shown, say you are not sure instead of guessing.
5. Reply with ONE JSON object and nothing else, in exactly this shape:
{"summary": "2-4 sentences", "step_by_step": [{"text": "one step", "lines": [start, end]}], "concepts_used": ["short name"], "gotchas": ["one sentence"]}
6. step_by_step has 2 to 8 steps in the order the code runs. "lines" is [first, last] of the lines that step describes, both within the code shown.
7. concepts_used lists at most 6 programming concepts the code really uses. gotchas lists at most 3 real risks or edge cases, or is empty."""


def number_lines(lines: list[str], first_line: int) -> str:
    """Prefix each line with its real line number, e.g. '  42 | def add(self):'."""
    width = len(str(first_line + len(lines) - 1))
    return "\n".join(f"{first_line + i:>{width}} | {line}" for i, line in enumerate(lines))


def _function_facts(node: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    d = node["details"]
    calls = []
    for c in d["calls"]:
        target = by_id.get(c["target"]) if c["target"] else None
        calls.append({"line": c["line"], "calls": c["name"], "defined_in_project": bool(target)})
    return {
        "kind": "method" if d["is_method"] else "function",
        "name": d["qualname"],
        "async": d["is_async"],
        "parameters": [
            {k: p[k] for k in ("name", "annotation", "default") if p[k] is not None} for p in d["params"]
        ],
        "returns": d["return_annotation"],
        "decorators": d["decorators"],
        "cyclomatic_complexity": d["complexity"],
        "calls": calls[:40],
        "called_by": [c["name"] for c in d["callers"]][:20],
    }


def _class_facts(node: dict[str, Any]) -> dict[str, Any]:
    d = node["details"]
    return {
        "kind": "dataclass" if d["is_dataclass"] else "class",
        "name": d["qualname"],
        "bases": d["bases"],
        "decorators": d["decorators"],
        "methods": [{"name": m["name"], "lines": [m["start_line"], m["end_line"]]} for m in d["methods"]],
        "class_attributes": [a["name"] for a in d["class_attributes"]],
        "instance_attributes": [a["name"] for a in d["instance_attributes"]],
    }


OVERVIEW_SYSTEM = """You describe what a software project does, for a student who has to explain it.

Rules:
1. Use ONLY the facts given. They come from static analysis and are exact.
2. Never invent file names, function names, counts, or line numbers. If you state a count, copy it exactly from the facts.
3. If the purpose is unclear from the facts, say what the code clearly does and that the rest is not certain.
4. Reply with ONE JSON object and nothing else, in exactly this shape:
{"summary": "3-5 sentences on what the project does and how it is organised", "key_parts": [{"text": "what this part does", "file": "path.py", "lines": [start, end]}]}
5. key_parts has 2 to 6 entries. Each "file" and "lines" pair must be copied from the facts (a function, class, or entry point with its exact line range)."""


def build_overview_prompt(analysis: dict[str, Any], project_name: str, level: str, language: str) -> tuple[str, str]:
    """Project-level facts only: names and exact ranges, no full source."""
    findings = analysis["findings"]
    files = []
    for f in analysis["files"][:60]:
        parts = [
            {"kind": x["kind"], "name": x["details"]["qualname"], "lines": [x["start_line"], x["end_line"]]}
            for x in findings
            if x["file"] == f["path"]
            and x["kind"] in ("class", "function")
            and not x["details"].get("parent_function")
            and not (x["kind"] == "function" and x["details"].get("is_method"))
        ]
        files.append({"file": f["path"], "lines": f["lines"], "defines": parts[:25]})
    entry_points = [
        {"kind": x["details"]["concept"], "name": x["name"], "file": x["file"], "lines": [x["start_line"], x["end_line"]],
         "evidence": x["details"]["evidence"]}
        for x in findings if x["kind"] == "entry_point"
    ][:15]
    summary = analysis["summary"]
    facts = {
        "project": project_name,
        "totals": {k: summary["totals"][k] for k in ("files", "lines", "functions", "methods", "classes") if k in summary["totals"]},
        "files": files,
        "entry_points": entry_points,
        "imports_between_files": [
            {"from": e["source"].removeprefix("file:"), "to": e["target"].removeprefix("file:")}
            for e in analysis["graph"]["edges"] if e["kind"] == "imports"
        ][:40],
        "libraries": [lib["name"] for lib in analysis["external_libraries"]][:30],
        "concepts": summary.get("concepts", {}),
        "data_structure_roles": summary.get("structure_roles", {}),
        "languages": {k: {"files": v["files"], "functions": v["functions"]} for k, v in summary.get("languages", {}).items()},
    }
    user = (
        f"Audience: {LEVELS[level]}\n"
        f"Language: {LANGUAGES[language]}\n\n"
        f"Facts from static analysis (exact):\n{json.dumps(facts, ensure_ascii=False)}\n\n"
        "Describe it in terms of the programming languages listed in the facts and their idioms. "
        "Reply with the JSON object only."
    )
    return OVERVIEW_SYSTEM, user


def build_explain_prompt(
    node: dict[str, Any],
    file_lines: list[str],
    concepts: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    level: str,
    language: str,
) -> tuple[str, str]:
    """Return (system, user) messages for one function or class."""
    start, end = node["start_line"], node["end_line"]
    body = file_lines[start - 1 : end]
    truncated = len(body) > MAX_SOURCE_LINES
    if truncated:
        body = body[:MAX_SOURCE_LINES]
    facts = _function_facts(node, by_id) if node["kind"] == "function" else _class_facts(node)
    facts["file"] = node["file"]
    facts["lines"] = [start, end]
    if concepts:
        facts["concepts_found_by_analysis"] = [
            {"concept": c["details"]["concept"], "lines": [c["start_line"], c["end_line"]], "evidence": c["details"]["evidence"]}
            for c in concepts[:15]
        ]

    shown_end = start + len(body) - 1
    user = (
        f"Audience: {LEVELS[level]}\n"
        f"{code_language(node['details'].get('language'))}\n"
        f"Language: {LANGUAGES[language]}\n\n"
        f"Facts from static analysis (exact):\n{json.dumps(facts, ensure_ascii=False)}\n\n"
        f"Code of {node['file']}, lines {start}-{shown_end}"
        + (" (truncated; the rest is not shown)" if truncated else "")
        + f":\n{number_lines(body, start)}\n\n"
        f"Cite only line numbers between {start} and {shown_end}. Reply with the JSON object only."
    )
    return SYSTEM, user
