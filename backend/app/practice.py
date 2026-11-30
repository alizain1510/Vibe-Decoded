"""Practice: questions written from a module's own functions, and answers graded against the code.

Questions and grades come from the LLM when it is available. Every cited line range is checked
against the node it belongs to; a question whose citation fails keeps the node's own range from
the analyzer, so every chip the user sees is verified. Without the LLM, questions are built from
analysis facts and the user marks their own answer.
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

from app import projects
from app.explain import decode, split_lines
from app.llm_provider import get_llm
from app.prompts import LANGUAGES, LEVELS, PROMPT_VERSION, code_language, number_lines
from app.storage import NotFound, get_storage
from app.validator import _clean_list, _clean_text, extract_json, mentions_outside, parse_citation

QUESTION_COUNT = 5
MAX_NODE_LINES = 60
CACHE_DOC = "practice.json"
_lock = threading.Lock()

AI_UNAVAILABLE_QUESTIONS = "AI questions are unavailable, so these questions come from the analysis."
AI_UNAVAILABLE_GRADING = "AI grading is unavailable. Compare your answer with the code and mark it yourself."

QUESTION_SYSTEM = """You write viva and exam questions about a student's own code.

Rules:
1. Ask about what the code really does: purpose, logic, data structures, design choices, edge cases.
2. Each question is about ONE of the given nodes (functions or classes) and cites lines from that node only, using the numbers shown at the start of each code line.
3. Never invent names, lines, or behavior. Use only the facts and code given.
4. Reply with ONE JSON object and nothing else:
{"questions": [{"node_id": "copied exactly from the facts", "question": "one clear question", "lines": [start, end], "answer_points": ["a point a good answer mentions"]}]}
5. Write exactly 5 questions, spread across the nodes. Each has 2 to 4 answer_points."""

GRADE_SYSTEM = """You grade a student's answer about their own code, using only the code shown.

Rules:
1. Judge the answer against the code, not against general knowledge.
2. Be specific: say what is right, and what is missing or wrong, naming the lines.
3. Cite only line numbers shown at the start of the code lines.
4. Reply with ONE JSON object and nothing else:
{"score": 0-100, "verdict": "correct" | "partly correct" | "incorrect", "feedback": "2-4 sentences", "missing": ["a point the answer missed"], "lines": [start, end]}"""


class NodeNotFound(Exception):
    pass


def _source_lines(project_id: str, file: str) -> list[str]:
    return split_lines(decode(projects.read_source(project_id, file)))


def candidate_nodes(analysis: dict[str, Any], module: str) -> list[dict[str, Any]]:
    """The functions and classes most worth asking about, in source order."""
    nodes = [f for f in analysis["findings"] if f["file"] == module and f["kind"] in ("function", "class")]
    concept_lines = [(f["start_line"], f["end_line"]) for f in analysis["findings"]
                     if f["file"] == module and f["kind"] in ("oop", "structure", "algorithm")]

    def weight(n: dict[str, Any]) -> float:
        d = n["details"]
        size = d.get("size_lines", n["end_line"] - n["start_line"] + 1)
        concepts = sum(1 for s, e in concept_lines if n["start_line"] <= s and e <= n["end_line"])
        return (d.get("complexity") or 1) * 2 + concepts * 3 + min(size, 40) / 4 + (5 if n["kind"] == "class" else 0)

    chosen = sorted((n for n in nodes if n["end_line"] - n["start_line"] >= 1), key=weight, reverse=True)[:QUESTION_COUNT]
    return sorted(chosen, key=lambda n: n["start_line"])


def _node_facts(n: dict[str, Any]) -> dict[str, Any]:
    d = n["details"]
    facts = {"node_id": n["id"], "kind": n["kind"], "name": d["qualname"], "lines": [n["start_line"], n["end_line"]]}
    if n["kind"] == "function":
        facts.update(params=[p["name"] for p in d["params"]], calls=sorted({c["name"] for c in d["calls"]})[:20],
                     called_by=[c["name"] for c in d["callers"]][:10], complexity=d["complexity"])
    else:
        facts.update(bases=d["bases"], methods=[m["name"] for m in d["methods"]],
                     attributes=[a["name"] for a in d["instance_attributes"]])
    return facts


def _node_templates(n: dict[str, Any], inside: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every analysis-based question that fits one node, most specific first."""
    d = n["details"]
    whole = [n["start_line"], n["end_line"]]
    out: list[tuple[str, list[int], list[str]]] = []
    if n["kind"] == "class":
        out.append((f"What is {d['qualname']} responsible for, and what does each of its attributes store?", whole,
                    [f"Attributes: {', '.join(a['name'] for a in d['instance_attributes']) or 'none'}",
                     f"Methods: {', '.join(m['name'] for m in d['methods']) or 'none'}"]))
        if d["bases"]:
            out.append((f"What does {d['qualname']} get from {', '.join(d['bases'])}, and what does it change?", whole,
                        ["Name the methods it overrides and the ones it inherits unchanged."]))
    else:
        rec = next((c for c in inside if c["details"]["concept"] == "recursion"), None)
        if rec:
            out.append((f"How does {d['qualname']} stop calling itself, and what does each call work on?", whole,
                        [rec["details"]["evidence"], "Name the base case and how the input gets smaller."]))
        for c in inside:
            if c["kind"] == "structure" and c["details"].get("role"):
                role = c["details"]["role"]
                article = "an" if role[0] in "aeiou" else "a"
                out.append((f"Why is {c['name']} in {d['qualname']} used as {article} {role}?",
                            [c["start_line"], c["end_line"]], [c["details"]["evidence"]]))
        if (d.get("complexity") or 1) >= 4:
            out.append((f"{d['qualname']} has {d['complexity']} paths through it. Which conditions decide which path runs?",
                        whole, ["Walk through each if, elif, and loop condition in order."]))
        calls = sorted({c["name"] for c in d["calls"] if c["target"]})
        out.append((f"What does {d['qualname']} do with its inputs, and what does it return?", whole,
                    [f"Parameters: {', '.join(p['name'] for p in d['params']) or 'none'}"]))
        if calls:
            out.append((f"Why does {d['qualname']} call {', '.join(calls[:3])}?", whole, [f"It calls {', '.join(calls)}"]))
        if d["callers"]:
            out.append((f"Who calls {d['qualname']}, and what do they need from it?", whole,
                        [f"Called by {', '.join(c['name'] for c in d['callers'][:4])}"]))
    return [{"node_id": n["id"], "question": q, "lines": lines, "answer_points": points, "line_source": "analysis"}
            for q, lines, points in out]


def _template_questions(analysis: dict[str, Any], nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Questions built only from analysis facts, used when the LLM is unavailable.
    Taken round-robin across nodes so the set covers several functions."""
    concepts = [f for f in analysis["findings"] if f["kind"] in ("structure", "algorithm", "oop")]
    per_node = []
    for n in nodes:
        inside = [c for c in concepts if c["file"] == n["file"] and n["start_line"] <= c["start_line"] and c["end_line"] <= n["end_line"]]
        per_node.append(_node_templates(n, inside))
    out: list[dict[str, Any]] = []
    for round_ in range(max((len(q) for q in per_node), default=0)):
        for questions in per_node:
            if round_ < len(questions) and len(out) < QUESTION_COUNT:
                out.append(questions[round_])
    return out


def validate_questions(raw: str, nodes: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    data = extract_json(raw)
    if data is None or not isinstance(data.get("questions"), list):
        return None
    by_id = {n["id"]: n for n in nodes}
    out = []
    for item in data["questions"]:
        if not isinstance(item, dict):
            continue
        node = by_id.get(item.get("node_id"))
        question = _clean_text(item.get("question"), 400)
        if node is None or not question:
            continue  # a question about a node we did not give the model is not shown
        start, end = node["start_line"], node["end_line"]
        cited = parse_citation(item.get("lines"))
        if cited and start <= cited[0] <= cited[1] <= end and not mentions_outside(question, start, end):
            lines, source = [cited[0], cited[1]], "ai"
        else:
            lines, source = [start, end], "analysis"  # fall back to the analyzer's own range
        out.append({"node_id": node["id"], "question": question, "lines": lines,
                    "answer_points": _clean_list(item.get("answer_points"))[:4], "line_source": source})
        if len(out) >= QUESTION_COUNT:
            break
    return out or None


def generate_questions(project_id: str, module: str, level: str, language: str) -> dict[str, Any]:
    if level not in LEVELS or language not in LANGUAGES:
        raise ValueError("Unknown level or language.")
    analysis = projects.load_analysis(project_id)
    if module not in {f["path"] for f in analysis["files"]}:
        raise NotFound(module)
    nodes = candidate_nodes(analysis, module)
    base = {"module": module, "level": level, "language": language}
    if not nodes:
        return {**base, "status": "empty", "source": "analysis", "questions": [],
                "message": f"{module} has no functions or classes to ask about. Pick another module."}

    lines = _source_lines(project_id, module)
    blocks = []
    for n in nodes:
        body = lines[n["start_line"] - 1 : min(n["end_line"], n["start_line"] - 1 + MAX_NODE_LINES)]
        blocks.append(f"Node {n['id']}:\n{number_lines(body, n['start_line'])}")
    facts = [_node_facts(n) for n in nodes]
    user = (
        f"Audience: {LEVELS[level]}\nLanguage: {LANGUAGES[language]}\n"
        f"{code_language(nodes[0]['details'].get('language'))}\n\n"
        f"Facts from static analysis (exact):\n{json.dumps(facts, ensure_ascii=False)}\n\n"
        + "\n\n".join(blocks)
        + "\n\nReply with the JSON object only."
    )
    key = hashlib.sha256((PROMPT_VERSION + user).encode("utf-8")).hexdigest()[:24]
    with _lock:
        cache = get_storage().load_json(project_id, CACHE_DOC) or {}
    questions, source, message = cache.get(key), "ai", None
    if questions is None:
        result = get_llm().complete(QUESTION_SYSTEM, user)
        questions = validate_questions(result.text or "", nodes) if result.ok else None
        if questions:
            with _lock:
                cache = get_storage().load_json(project_id, CACHE_DOC) or {}
                cache[key] = questions
                get_storage().save_json(project_id, CACHE_DOC, cache)
        else:
            questions, source, message = _template_questions(analysis, nodes), "analysis", AI_UNAVAILABLE_QUESTIONS

    names = {n["id"]: n["details"]["qualname"] for n in nodes}
    for i, q in enumerate(questions):
        q["id"] = f"q{i + 1}"
        q["node_name"] = names.get(q["node_id"], "")
        q["file"] = module
    return {**base, "status": "ok", "source": source, "message": message, "questions": questions}


def validate_grade(raw: str, start: int, end: int) -> dict[str, Any] | None:
    data = extract_json(raw)
    if data is None:
        return None
    feedback = _clean_text(data.get("feedback"), 1200)
    if not feedback:
        return None
    score = data.get("score")
    score = int(score) if isinstance(score, (int, float)) and not isinstance(score, bool) else None
    if score is None:
        return None
    score = max(0, min(100, score))
    verdict = data.get("verdict") if data.get("verdict") in ("correct", "partly correct", "incorrect") else None
    verdict = verdict or ("correct" if score >= 80 else "partly correct" if score >= 40 else "incorrect")
    cited = parse_citation(data.get("lines"))
    lines = [cited[0], cited[1]] if cited and start <= cited[0] <= cited[1] <= end else None
    return {"score": score, "verdict": verdict, "feedback": feedback,
            "feedback_verified": not mentions_outside(feedback, start, end),
            "missing": _clean_list(data.get("missing"))[:4], "lines": lines}


def grade_answer(project_id: str, node_id: str, question: str, answer: str, level: str, language: str) -> dict[str, Any]:
    if level not in LEVELS or language not in LANGUAGES:
        raise ValueError("Unknown level or language.")
    analysis = projects.load_analysis(project_id)
    node = next((f for f in analysis["findings"] if f["id"] == node_id and f["kind"] in ("function", "class")), None)
    if node is None:
        raise NodeNotFound(node_id)
    start, end = node["start_line"], node["end_line"]
    body = _source_lines(project_id, node["file"])[start - 1 : end]
    user = (
        f"Audience: {LEVELS[level]}\nLanguage: {LANGUAGES[language]}\n"
        f"{code_language(node['details'].get('language'))}\n\n"
        f"Question: {question[:400]}\n\nStudent answer: {answer[:2000]}\n\n"
        f"Code of {node['file']}, lines {start}-{end}:\n{number_lines(body, start)}\n\n"
        f"Cite only line numbers between {start} and {end}. Reply with the JSON object only."
    )
    base = {"node_id": node_id, "start_line": start, "end_line": end, "file": node["file"]}
    result = get_llm().complete(GRADE_SYSTEM, user)
    graded = validate_grade(result.text or "", start, end) if result.ok else None
    if graded is None:
        return {**base, "status": "unavailable", "message": AI_UNAVAILABLE_GRADING}
    return {**base, "status": "ok", "model_id": result.model_id, **graded}


__all__ = ["generate_questions", "grade_answer", "NodeNotFound", "validate_questions", "validate_grade"]
