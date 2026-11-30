"""Explanations for one function or class: grounded prompt, LLM call, validation, cache."""

from __future__ import annotations

import hashlib
import io
import re
import threading
import tokenize
from typing import Any

from app import projects
from app.llm_provider import get_llm
from app.prompts import LANGUAGES, LEVELS, PROMPT_VERSION, build_explain_prompt, build_overview_prompt
from app.storage import NotFound, get_storage
from app.validator import validate_explanation, validate_overview

UNAVAILABLE_MESSAGE = "AI explanations are unavailable. Showing analysis only."
UNCHECKED_MESSAGE = (
    "The AI answer could not be checked against the code, so it is not shown. Showing analysis only."
)
CACHE_DOC = "explanations.json"
_lock = threading.Lock()


class NodeNotFound(Exception):
    pass


def decode(data: bytes) -> str:
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        return data.decode(encoding)
    except (SyntaxError, UnicodeDecodeError, LookupError):
        return data.decode("utf-8", errors="replace")


def split_lines(text: str) -> list[str]:
    """Split exactly like Python and the code viewer: \\r\\n, \\r, and \\n."""
    lines = re.split(r"\r\n|\r|\n", text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def node_hash(node: dict[str, Any], body: list[str]) -> str:
    h = hashlib.sha256()
    h.update(PROMPT_VERSION.encode())
    h.update(node["id"].encode())
    h.update("\n".join(body).encode("utf-8", errors="replace"))
    return h.hexdigest()[:24]


def _concepts_in(analysis: dict[str, Any], node: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        f for f in analysis["findings"]
        if f["kind"] in ("oop", "structure", "algorithm")
        and f["file"] == node["file"]
        and node["start_line"] <= f["start_line"]
        and f["end_line"] <= node["end_line"]
    ]


PROJECT_NODE = "project"


def _cache_get(project_id: str, key: str) -> dict[str, Any] | None:
    with _lock:
        cache = get_storage().load_json(project_id, CACHE_DOC) or {}
    return cache.get(key)


def _cache_put(project_id: str, key: str, entry: dict[str, Any]) -> None:
    storage = get_storage()
    with _lock:
        cache = storage.load_json(project_id, CACHE_DOC) or {}
        cache[key] = entry
        storage.save_json(project_id, CACHE_DOC, cache)


def _unavailable(base: dict[str, Any], reason: str | None, message: str = UNAVAILABLE_MESSAGE) -> dict[str, Any]:
    return {**base, "status": "unavailable", "reason": reason, "message": message, "cached": False}


def explain_project(project_id: str, level: str, language: str) -> dict[str, Any]:
    """A validated paragraph on what the whole project does, from project-level facts."""
    analysis = projects.load_analysis(project_id)
    meta = projects.load_meta(project_id)
    system, user = build_overview_prompt(analysis, meta["name"], level, language)
    key = "project:" + hashlib.sha256((PROMPT_VERSION + user).encode("utf-8")).hexdigest()[:24] + f":{level}:{language}"
    base = {"node_id": PROJECT_NODE, "level": level, "language": language}

    cached = _cache_get(project_id, key)
    if cached is not None:
        return {**base, **cached, "cached": True}

    llm = get_llm()
    result = llm.complete(system, user)
    if not result.ok:
        return _unavailable(base, result.reason)

    ranges: dict[str, list[tuple[int, int]]] = {}
    for f in analysis["findings"]:
        if f["kind"] in ("function", "class", "entry_point"):
            ranges.setdefault(f["file"], []).append((f["start_line"], f["end_line"]))
    checked = validate_overview(result.text or "", analysis["summary"]["totals"], ranges)
    if checked is None:
        return _unavailable(base, "unchecked", UNCHECKED_MESSAGE)
    entry = {"status": "ok", "model_id": result.model_id, **checked.to_dict()}
    _cache_put(project_id, key, entry)
    return {**base, **entry, "cached": False}


def explain(project_id: str, node_id: str, level: str, language: str) -> dict[str, Any]:
    if level not in LEVELS or language not in LANGUAGES:
        raise ValueError("Unknown level or language.")
    if node_id == PROJECT_NODE:
        return explain_project(project_id, level, language)
    analysis = projects.load_analysis(project_id)
    by_id = {f["id"]: f for f in analysis["findings"]}
    node = by_id.get(node_id)
    if node is None or node["kind"] not in ("function", "class"):
        raise NodeNotFound(node_id)

    lines = split_lines(decode(projects.read_source(project_id, node["file"])))
    body = lines[node["start_line"] - 1 : node["end_line"]]
    key = f"{node_hash(node, body)}:{level}:{language}"
    base = {
        "node_id": node_id,
        "level": level,
        "language": language,
        "start_line": node["start_line"],
        "end_line": node["end_line"],
    }

    cached = _cache_get(project_id, key)
    if cached is not None:
        return {**base, **cached, "cached": True}

    llm = get_llm()
    system, user = build_explain_prompt(node, lines, _concepts_in(analysis, node), by_id, level, language)
    result = llm.complete(system, user)
    if not result.ok:
        return _unavailable(base, result.reason)

    checked = validate_explanation(result.text or "", node["start_line"], node["end_line"])
    if checked is None:
        return _unavailable(base, "unchecked", UNCHECKED_MESSAGE)

    entry = {"status": "ok", "model_id": result.model_id, **checked.to_dict()}
    _cache_put(project_id, key, entry)
    return {**base, **entry, "cached": False}


__all__ = ["explain", "NodeNotFound", "NotFound", "UNAVAILABLE_MESSAGE"]
