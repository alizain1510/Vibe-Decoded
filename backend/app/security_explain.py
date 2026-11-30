"""Security tab: test results and a validated AI explanation for one finding.

The AI sees the finding's facts and the code around it with every secret masked. Its answer goes
through the same validator as function explanations (cited lines must lie in the code shown).
When the AI is unavailable, the finding's own deterministic explanation and fix are used.
"""

from __future__ import annotations

import hashlib
from typing import Any

from app import projects
from app.analyzer.files import decode, split_lines
from app.analyzer.security.base import LANGUAGE_BY_EXT
from app.analyzer.security.redact import redact_text
from app.explain import UNCHECKED_MESSAGE, _cache_get, _cache_put, _unavailable
from app.llm_provider import get_llm
from app.prompts import LANGUAGES, LEVELS, SECURITY_PROMPT_VERSION, build_security_prompt
from app.storage import NotFound
from app.validator import extract_json, validate_explanation

CONTEXT_LINES = 4
MAX_SHOWN_LINES = 40
MAX_FIXED_CODE = 1500


class FindingNotFound(Exception):
    pass


def report(project_id: str) -> dict[str, Any]:
    """Every test with its status and every finding (sorted by severity, then confidence)."""
    data = projects.security_report(project_id)
    return {
        "note": data["note"],
        "tests": data["tests"],
        "findings": data["findings"],
        "counts": data["counts"],
        "bandit": data.get("bandit"),
        "config_files": data.get("config_files", []),
    }


def _fallback(finding: dict[str, Any]) -> dict[str, Any]:
    return {k: finding[k] for k in ("explanation", "why_it_matters", "fix", "safe_example")}


def _shown_lines(project_id: str, finding: dict[str, Any]) -> tuple[list[str], int]:
    """The flagged lines plus a little context (and the data-flow source if it is close), secrets masked."""
    try:
        text = decode(projects.read_source(project_id, finding["file"]))
    except NotFound:
        return finding["snippet"].split("\n"), finding["start_line"]
    lines = split_lines(redact_text(finding["file"], text))
    start = max(1, finding["start_line"] - CONTEXT_LINES)
    source = (finding.get("flow") or {}).get("source_line")
    if source and 0 < finding["start_line"] - source <= 20:
        start = min(start, max(1, source - 1))
    end = min(len(lines), finding["end_line"] + CONTEXT_LINES, start + MAX_SHOWN_LINES - 1)
    return lines[start - 1 : end], start


def explain_finding(project_id: str, finding_id: str, level: str, language: str) -> dict[str, Any]:
    if level not in LEVELS or language not in LANGUAGES:
        raise ValueError("Unknown level or language.")
    finding = next((f for f in projects.security_report(project_id)["findings"] if f["id"] == finding_id), None)
    if finding is None:
        raise FindingNotFound(finding_id)
    base = {
        "finding_id": finding_id, "level": level, "language": language,
        "start_line": finding["start_line"], "end_line": finding["end_line"], "fallback": _fallback(finding),
    }

    lines, first = _shown_lines(project_id, finding)
    ext = "." + finding["file"].rsplit(".", 1)[-1].lower() if "." in finding["file"] else ""
    system, user = build_security_prompt(finding, lines, first, level, language, LANGUAGE_BY_EXT.get(ext))
    key = "security:" + hashlib.sha256(f"{SECURITY_PROMPT_VERSION}\0{finding_id}\0{user}".encode("utf-8")).hexdigest()[:24] + f":{level}:{language}"

    cached = _cache_get(project_id, key)
    if cached is not None:
        return {**base, **cached, "cached": True}

    result = get_llm().complete(system, user)
    if not result.ok:
        return _unavailable(base, result.reason)

    shown_end = first + len(lines) - 1
    checked = validate_explanation(result.text or "", first, shown_end)
    if checked is None:
        return _unavailable(base, "unchecked", UNCHECKED_MESSAGE)
    raw_code = (extract_json(result.text or "") or {}).get("fixed_code")
    fixed_code = redact_text(finding["file"], raw_code)[:MAX_FIXED_CODE].strip() if isinstance(raw_code, str) else ""
    entry = {"status": "ok", "model_id": result.model_id, **checked.to_dict(), "fixed_code": fixed_code, "shown_lines": [first, shown_end]}
    _cache_put(project_id, key, entry)
    return {**base, **entry, "cached": False}
