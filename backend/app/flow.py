"""Call chains from an entry function, built from stored analysis results.

The chain is a depth-first walk of resolved calls, in the order they appear in the source.
Each step carries the call-site line in its caller. Recursion is shown once and not expanded;
a function already expanded elsewhere in the chain is shown but not expanded again.
"""

from __future__ import annotations

from typing import Any

DEFAULT_MAX_DEPTH = 6
MAX_DEPTH_LIMIT = 20
MAX_STEPS = 200


class EntryNotFound(Exception):
    pass


def _functions(analysis: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["id"]: f for f in analysis["findings"] if f["kind"] == "function"}


def _ordered_targets(calls: list[dict[str, Any]], known: dict[str, Any]) -> list[tuple[str, list[int]]]:
    """Distinct resolved targets in first-call order, with every line each one is called on."""
    order: list[str] = []
    lines: dict[str, list[int]] = {}
    for c in sorted(calls, key=lambda c: c["line"]):
        t = c.get("target")
        if not t or t not in known:
            continue
        if t not in lines:
            order.append(t)
            lines[t] = []
        if c["line"] not in lines[t]:
            lines[t].append(c["line"])
    return [(t, lines[t]) for t in order]


def resolve_entry(analysis: dict[str, Any], entry: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (root step info, calls made by the root) for a function id, entry point id, or qualname."""
    functions = _functions(analysis)
    if entry in functions:
        fn = functions[entry]
        return fn, fn["details"]["calls"]
    for f in analysis["findings"]:
        if f["id"] == entry and f["kind"] == "entry_point":
            fid = f["details"].get("function_id")
            if fid in functions:
                return functions[fid], functions[fid]["details"]["calls"]
            if "calls" in f["details"]:  # __main__ blocks, package.json entry files
                return f, f["details"]["calls"]
    matches = [
        fn for fn in functions.values()
        if fn["details"]["qualname"] == entry or f"{fn['file']}:{fn['details']['qualname']}" == entry
    ]
    if len(matches) == 1:
        return matches[0], matches[0]["details"]["calls"]
    raise EntryNotFound(entry)


def build_flow(analysis: dict[str, Any], entry: str, max_depth: int = DEFAULT_MAX_DEPTH) -> dict[str, Any]:
    max_depth = max(1, min(int(max_depth), MAX_DEPTH_LIMIT))
    functions = _functions(analysis)
    root, root_calls = resolve_entry(analysis, entry)

    steps: list[dict[str, Any]] = []
    expanded: set[str] = set()
    truncated = False

    def step(item: dict[str, Any], depth: int, caller: str | None, call_lines: list[int], **flags: bool) -> dict[str, Any]:
        is_function = item["kind"] == "function"
        s = {
            "step": len(steps) + 1,
            "depth": depth,
            "id": item["id"],
            "name": item["details"]["qualname"] if is_function else item["name"],
            "kind": "function" if is_function else item["details"]["concept"],
            "file": item["file"],
            "start_line": item["start_line"],
            "end_line": item["end_line"],
            "caller_id": caller,
            "call_line": call_lines[0] if call_lines else None,
            "call_lines": call_lines,
            "recursive": flags.get("recursive", False),
            "repeated": flags.get("repeated", False),
            "depth_limited": False,
        }
        steps.append(s)
        return s

    def visit(fid: str, depth: int, caller: str, call_lines: list[int], path: tuple[str, ...]) -> None:
        nonlocal truncated
        if len(steps) >= MAX_STEPS:
            truncated = True
            return
        fn = functions[fid]
        if fid in path:
            step(fn, depth, caller, call_lines, recursive=True)
            return
        if fid in expanded:
            step(fn, depth, caller, call_lines, repeated=True)
            return
        s = step(fn, depth, caller, call_lines)
        children = _ordered_targets(fn["details"]["calls"], functions)
        if depth >= max_depth:
            s["depth_limited"] = bool(children)
            return
        expanded.add(fid)
        for target, lines in children:
            visit(target, depth + 1, fid, lines, path + (fid,))

    step(root, 0, None, [])
    if root["kind"] == "function":
        expanded.add(root["id"])
    for target, lines in _ordered_targets(root_calls, functions):
        visit(target, 1, root["id"], lines, (root["id"],))

    return {
        "entry": {"id": root["id"], "name": steps[0]["name"], "file": root["file"],
                  "start_line": root["start_line"], "end_line": root["end_line"]},
        "max_depth": max_depth,
        "steps": steps,
        "truncated": truncated,
    }
