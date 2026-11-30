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


FILE_PROMPT_VERSION = "file-purpose-v1"

FILE_SYSTEM = """You explain what one source file does in a software project, for a student who has to explain it.

Rules:
1. Use ONLY the facts given. They come from static analysis and are exact. You are not shown the code.
2. Never invent file names, class names, function names, libraries, counts, or line numbers. Mention only names that appear in the facts, and wrap every code or file name in backticks, for example `app.py` or `Library`.
3. Cite a line number only if it appears in the facts, and only as "line N" or "lines N-M".
4. If the purpose is unclear from the facts, say what the file clearly contains and that the rest is not certain.
5. Reply with ONE JSON object and nothing else, in exactly this shape:
{"purpose": "one sentence on what this file is for", "description": "2 or 3 sentences on its job in the project", "connections": "1 or 2 sentences on how it connects to the other files it depends on and is used by"}"""


def build_file_prompt(info: dict[str, Any], project_name: str, level: str, language: str) -> tuple[str, str]:
    """Facts for one file: its role and evidence, definitions with lines, and the names of linked files."""
    def lines(start: int | None, end: int | None) -> list[int] | None:
        return None if start is None else [start, end if end is not None else start]

    facts = {
        "project": project_name,
        "file": info["path"],
        "lines_in_file": info["lines"],
        "role": info["role_label"],
        "role_evidence": [
            {k: v for k, v in (("evidence", e["text"]), ("lines", lines(e["start_line"], e["end_line"]))) if v is not None}
            for e in info["evidence"]
        ],
        "counts": {
            "classes": info["class_count"],
            "standalone_functions": info["standalone_function_count"],
            "methods": info["method_count"],
        },
        "classes": [{"name": c["name"], "lines": [c["start_line"], c["end_line"]]} for c in info["classes"][:25]],
        "functions": [
            {"name": f["name"], "kind": "method" if f["is_method"] else "function", "lines": [f["start_line"], f["end_line"]]}
            for f in info["functions"][:40]
        ],
        "entry_points": [{"name": e["name"], "lines": [e["start_line"], e["end_line"]]} for e in info["entry_points"]],
        "depends_on": [{"file": d["file"], "imported_at_lines": d["lines"]} for d in info["depends_on"]],
        "used_by": [u["file"] for u in info["used_by"]],
        "libraries": [lib["name"] for lib in info["libraries"]][:20],
    }
    user = (
        f"Audience: {LEVELS[level]}\n"
        f"{code_language(info.get('language'))}\n"
        f"Language: {LANGUAGES[language]}\n\n"
        f"Facts from static analysis (exact):\n{json.dumps(facts, ensure_ascii=False)}\n\n"
        "Reply with the JSON object only."
    )
    return FILE_SYSTEM, user


SECURITY_PROMPT_VERSION = "security-v1"

SECURITY_SYSTEM = """You help a student understand and fix one finding from a static security check of their own code.

Rules:
1. Explain in plain language what the risk is in THIS code and why it matters here. Be concrete about the names in the code.
2. Give a fix specific to this code. Keep it defensive: show the safe version. Never write attack payloads, exploit strings, or steps to abuse the weakness.
3. Use ONLY the facts and the code shown. Cite line numbers only from the numbers at the start of each code line. Never invent line numbers, files, or names.
4. Secret values in the code are masked with ********. Never guess or reconstruct them.
5. The check is static and can be wrong. If the code shown suggests it may be a false positive, say so in gotchas.
6. Reply with ONE JSON object and nothing else, in exactly this shape:
{"summary": "2-4 sentences: what is risky here and why", "step_by_step": [{"text": "one concrete change", "lines": [start, end]}], "concepts_used": ["short name"], "gotchas": ["one sentence"], "fixed_code": "a short safe version of the flagged lines, or an empty string"}
7. step_by_step has 1 to 5 changes, each citing the lines it changes. gotchas has at most 3 items."""


def build_security_prompt(
    finding: dict[str, Any], code_lines: list[str], first_line: int, level: str, language: str, code_language_id: str | None
) -> tuple[str, str]:
    """Facts for one security finding plus the (secret-masked) code around it, with real line numbers."""
    facts = {
        "test": finding["test_name"],
        "finding": finding["title"],
        "severity": finding["severity"],
        "confidence": finding["confidence"],
        "cwe": finding["cwe"],
        "owasp": finding["owasp_category"],
        "file": finding["file"],
        "flagged_lines": [finding["start_line"], finding["end_line"]],
        "what_the_check_found": finding["explanation"],
        "why_it_matters": finding["why_it_matters"],
        "general_fix": finding["fix"],
        "also_flagged_by": finding.get("also_flagged_by", []),
    }
    if finding.get("flow"):
        facts["data_flow"] = finding["flow"]
    last = first_line + len(code_lines) - 1
    user = (
        f"Audience: {LEVELS[level]}\n"
        f"{code_language(code_language_id)}\n"
        f"Language: {LANGUAGES[language]}\n\n"
        f"Facts from static analysis (exact):\n{json.dumps(facts, ensure_ascii=False)}\n\n"
        f"Code of {finding['file']}, lines {first_line}-{last} (secrets masked):\n{number_lines(code_lines, first_line)}\n\n"
        f"Cite only line numbers between {first_line} and {last}. Reply with the JSON object only."
    )
    return SECURITY_SYSTEM, user
