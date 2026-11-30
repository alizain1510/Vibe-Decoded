"""Markdown docs built from the analysis: README section, report-ready description, architecture,
concepts summary, line-reference appendix, and a one-page cheat sheet.

Every count and line reference comes from the analyzer. The only AI text is the project
summary paragraph, which goes through the same validation as the Overview tab and falls back
to an analysis-only summary.
"""

from __future__ import annotations

from typing import Any

from app import explain as explain_service
from app import projects

SECTIONS = ("readme", "description", "architecture", "files", "concepts", "security", "appendix")

CONCEPT_LABELS = {
    "structure": ("Data structures", {
        "dict": "Dictionary", "list": "List", "set": "Set", "tuple": "Tuple", "deque": "Deque",
        "heap": "Heap (priority queue)", "defaultdict": "defaultdict", "counter": "Counter", "queue": "Queue",
        "adjacency_graph": "Graph (adjacency list)", "recursive_class": "Tree or linked structure",
        "comprehension": "Comprehension", "linked_list": "Linked list", "tree": "Tree",
    }),
    "oop": ("Object-oriented concepts", {
        "inheritance": "Inheritance", "overriding": "Method overriding", "polymorphism": "Polymorphism",
        "abstraction": "Abstraction", "encapsulation": "Encapsulation", "composition": "Composition",
    }),
    "algorithm": ("Algorithms and patterns", {
        "recursion": "Recursion", "memoization": "Memoization", "sorting": "Sorting", "searching": "Binary search",
        "generator": "Generator", "decorator": "Decorator", "context_manager": "Context manager", "async": "Async and await",
        "promise": "Promises", "manual_memory": "Manual memory management", "template": "Templates (generic code)",
    }),
    "component": ("Components", {
        "function_component": "React function component", "class_component": "React class component",
    }),
}


def ref(file: str, start: int, end: int) -> str:
    return f"`{file}` line {start}" if start == end else f"`{file}` lines {start}-{end}"


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _analysis_summary(name: str, analysis: dict[str, Any]) -> str:
    t = analysis["summary"]["totals"]
    entries = [f for f in analysis["findings"] if f["kind"] == "entry_point"]
    third = [lib["name"] for lib in analysis["external_libraries"] if not lib["stdlib"]]
    langs = sorted((lang for lang in analysis["summary"].get("languages", {}).values() if lang["files"]), key=lambda lang: lang["label"])
    if len(langs) <= 1:
        label = langs[0]["label"] if langs else "Python"
        files = plural(t["files"], f"{label} file", f"{label} files")
    else:
        files = plural(t["files"], "source file", "source files") + " (" + ", ".join(f"{lang['files']} {lang['label']}" for lang in langs) + ")"
    python_only = all(lang["label"] == "Python" for lang in langs)
    parts = [
        f"{name} has {files} with "
        f"{plural(t['functions'], 'function', 'functions')} and {plural(t['classes'], 'class', 'classes')}."
    ]
    if entries:
        parts.append("It starts from " + ", ".join(e["name"] for e in entries) + ".")
    if third:
        parts.append(f"It uses {', '.join(third)} beyond the standard library.")
    else:
        parts.append("It uses only the Python standard library." if python_only else "It uses no third-party libraries.")
    return " ".join(parts)


def _overview_text(project_id: str, name: str, analysis: dict[str, Any]) -> tuple[str, str]:
    """(paragraph, source note). Uses the validated AI summary when available."""
    try:
        result = explain_service.explain_project(project_id, "beginner", "en")
    except Exception:  # the export must never fail because of the AI layer
        result = {"status": "unavailable"}
    if result.get("status") == "ok":
        return result["summary"], f"Summary written by {result.get('model_id')} from the analysis; counts were checked."
    return _analysis_summary(name, analysis), "Summary written from the static analysis."


def section_readme(project_id: str, name: str, analysis: dict[str, Any]) -> list[str]:
    text, note = _overview_text(project_id, name, analysis)
    entries = [f for f in analysis["findings"] if f["kind"] == "entry_point"]
    out = [f"# {name}", "", text, "", f"_{note}_", "", "## How it starts", ""]
    if entries:
        out += [f"- {e['details']['evidence']} ({ref(e['file'], e['start_line'], e['end_line'])})" for e in entries]
    else:
        out.append("- No entry point was found: there is no `__main__` block, web route, or command-line parser.")
    return out + [""]


def section_description(name: str, analysis: dict[str, Any]) -> list[str]:
    t = analysis["summary"]["totals"]
    concepts = analysis["summary"].get("concepts", {})
    structures = [CONCEPT_LABELS["structure"][1].get(k, k).lower() for k in concepts.get("structure", {}) if k != "comprehension"]
    oop = [CONCEPT_LABELS["oop"][1].get(k, k).lower() for k in concepts.get("oop", {})]
    algos = [CONCEPT_LABELS["algorithm"][1].get(k, k).lower() for k in concepts.get("algorithm", {}) if k != "decorator"]
    entries = [f for f in analysis["findings"] if f["kind"] == "entry_point"]
    labels = sorted(lang["label"] for lang in analysis["summary"].get("languages", {}).values() if lang["files"]) or ["Python"]
    kind = f"a {labels[0]} project" if len(labels) == 1 else f"a project in {', '.join(labels[:-1])} and {labels[-1]}"
    text = (
        f"{name} is {kind} of {plural(t['files'], 'source file', 'source files')} and {t['lines']} lines, "
        f"organised into {plural(t['classes'], 'class', 'classes')} and {plural(t['functions'], 'function', 'functions')} "
        f"({plural(t.get('methods', 0), 'method', 'methods')})."
    )
    if entries:
        text += f" Execution begins at {entries[0]['name']} in `{entries[0]['file']}`."
    if structures:
        text += f" It stores data in {', '.join(structures)}."
    if oop:
        text += f" Its design uses {', '.join(oop)}."
    if algos:
        text += f" Notable techniques include {', '.join(algos)}."
    return ["## Description for a report", "", text, "", "_Every number above was counted by static analysis._", ""]


def section_architecture(analysis: dict[str, Any]) -> list[str]:
    findings = analysis["findings"]
    imports: dict[str, list[str]] = {}
    for e in analysis["graph"]["edges"]:
        if e["kind"] == "imports":
            imports.setdefault(e["source"].removeprefix("file:"), []).append(e["target"].removeprefix("file:"))
    out = ["## Architecture", "", "| File | Lines | Classes | Functions | Imports from the project |", "|---|---|---|---|---|"]
    for f in analysis["files"]:
        classes = [x["name"] for x in findings if x["file"] == f["path"] and x["kind"] == "class"]
        fns = [x for x in findings if x["file"] == f["path"] and x["kind"] == "function"]
        out.append(
            f"| `{f['path']}` | {f['lines']} | {_md_cell(', '.join(classes) or '-')} | {len(fns)} | "
            f"{_md_cell(', '.join(f'`{p}`' for p in imports.get(f['path'], [])) or '-')} |"
        )
    classes = [x for x in findings if x["kind"] == "class"]
    if classes:
        out += ["", "### Classes", ""]
        for c in classes:
            bases = c["details"]["bases"]
            line = f"- `{c['details']['qualname']}` ({ref(c['file'], c['start_line'], c['end_line'])})"
            if bases:
                line += " inherits from " + ", ".join(f"`{b}`" for b in bases)
            methods = [m["name"] for m in c["details"]["methods"]]
            if methods:
                line += f"; methods: {', '.join(methods)}"
            out.append(line + ".")
    libs = analysis["external_libraries"]
    if libs:
        third = [lib["name"] for lib in libs if not lib["stdlib"]]
        std = [lib["name"] for lib in libs if lib["stdlib"]]
        out += ["", "### Libraries", "", f"- Third-party: {', '.join(third) or 'none'}", f"- Standard library: {', '.join(std) or 'none'}"]
    return out + [""]


def section_files(project_id: str) -> list[str]:
    """Role and purpose per file. The purpose is the validated AI sentence when one was already
    written (files opened in the app); otherwise the sentence built from the analysis."""
    info = projects.file_info(project_id)
    out = [
        "## Files", "",
        "| File | Role | Lines | Functions | Classes |", "|---|---|---|---|---|",
    ]
    for path, f in sorted(info.items()):
        out.append(f"| `{_md_cell(path)}` | {f['role_label']} | {f['lines']} | {f['function_count']} | {f['class_count']} |")
    out += ["", "### What each file does", ""]
    ai = 0
    for path, f in sorted(info.items()):
        try:
            cached = explain_service.cached_file_purpose(project_id, path)
        except Exception:  # the export must never fail because of the AI layer
            cached = None
        purpose = f["purpose"]
        if cached and cached.get("status") == "ok":
            purpose = cached["purpose"]
            ai += 1
        out.append(f"- `{path}` ({f['role_label'].lower()}): {_md_cell(purpose)}")
    note = "Roles come from static analysis evidence."
    if ai:
        note += f" {plural(ai, 'purpose line was', 'purpose lines were')} written by AI from the analysis and checked; the rest come from the analysis."
    else:
        note += " Purpose lines come from the analysis."
    return out + ["", f"_{note}_", ""]


SEVERITY_LABELS = {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low", "info": "Info"}
TOP_FINDINGS = 10


def section_security(project_id: str) -> list[str]:
    """Tests run, counts by severity, and the top findings with line references (no secret values: snippets are left out)."""
    report = projects.security_report(project_id)
    tests, findings = report["tests"], report["findings"]
    ran = [t for t in tests if t["status"] != "not_run"]
    out = ["## Security summary", "", f"_{report['note']}_", "",
           f"{len(ran)} of {len(tests)} static security tests ran; {plural(len(findings), 'finding', 'findings')} in total.", "",
           "| Severity | Findings |", "|---|---|"]
    out += [f"| {label} | {report['counts'].get(key, 0)} |" for key, label in SEVERITY_LABELS.items()]
    out += ["", "### Tests", "", "| Test | Result |", "|---|---|"]
    for t in tests:
        result = "Passed" if t["status"] == "passed" else plural(t["issues"], "issue", "issues") if t["status"] == "issues" else f"Not run: {t['reason']}"
        out.append(f"| {_md_cell(t['name'])} | {_md_cell(result)} |")
    out += ["", "### Top findings", ""]
    if not findings:
        out.append("- No findings. That does not prove the code is secure; static checks cannot find every issue.")
    for f in findings[:TOP_FINDINGS]:
        out.append(f"- **{SEVERITY_LABELS[f['severity']]}** ({f['confidence']} confidence): {f['title']} in {ref(f['file'], f['start_line'], f['end_line'])}. "
                   f"{f['test_name']}, {f['cwe']}. Fix: {f['fix']}")
    if len(findings) > TOP_FINDINGS:
        out += ["", f"_{len(findings) - TOP_FINDINGS} more findings are listed in the Security tab._"]
    return out + [""]


def section_concepts(analysis: dict[str, Any]) -> list[str]:
    out = ["## Concepts", ""]
    for kind, (title, labels) in CONCEPT_LABELS.items():
        items = [f for f in analysis["findings"] if f["kind"] == kind]
        out += [f"### {title}", ""]
        if not items:
            out += ["None found.", ""]
            continue
        for concept, label in labels.items():
            uses = [f for f in items if f["details"]["concept"] == concept]
            if not uses:
                continue
            out.append(f"**{label}** ({len(uses)})")
            out.append("")
            for u in uses:
                role = f": used as a {u['details']['role']}" if u["details"].get("role") else ""
                out.append(f"- {u['name']} ({ref(u['file'], u['start_line'], u['end_line'])}){role}")
            out.append("")
    return out


def section_appendix(analysis: dict[str, Any]) -> list[str]:
    out = ["## Line reference appendix", "", "| Name | Kind | File | Lines |", "|---|---|---|---|"]
    for f in analysis["findings"]:
        if f["kind"] in ("class", "function"):
            kind = f["kind"] if f["kind"] == "class" else ("method" if f["details"]["is_method"] else "function")
            out.append(f"| `{_md_cell(f['details']['qualname'])}` | {kind} | `{f['file']}` | {f['start_line']}-{f['end_line']} |")
    return out + [""]


def build_markdown(project_id: str, sections: list[str] | None = None) -> str:
    analysis = projects.load_analysis(project_id)
    name = projects.load_meta(project_id)["name"]
    wanted = [s for s in SECTIONS if s in (sections or SECTIONS)]
    lines: list[str] = []
    for s in wanted:
        if s == "readme":
            lines += section_readme(project_id, name, analysis)
        elif s == "description":
            lines += section_description(name, analysis)
        elif s == "architecture":
            lines += section_architecture(analysis)
        elif s == "files":
            lines += section_files(project_id)
        elif s == "concepts":
            lines += section_concepts(analysis)
        elif s == "security":
            lines += section_security(project_id)
        elif s == "appendix":
            lines += section_appendix(analysis)
    if "readme" not in wanted:
        lines = [f"# {name}", ""] + lines
    lines += ["---", "", "_Generated by Vibe Decoded. Counts and line references come from static analysis of the code._", ""]
    return "\n".join(lines)


def build_cheatsheet(project_id: str) -> str:
    analysis = projects.load_analysis(project_id)
    name = projects.load_meta(project_id)["name"]
    findings = analysis["findings"]
    t = analysis["summary"]["totals"]
    fns = [f for f in findings if f["kind"] == "function"]
    key = sorted(fns, key=lambda f: (-(f["details"]["complexity"] or 0) - len(f["details"]["callers"]), f["file"]))[:8]
    roles = [f for f in findings if f["kind"] == "structure" and f["details"].get("role")]
    oop = analysis["summary"].get("concepts", {}).get("oop", {})
    health = analysis["summary"].get("health", {})
    out = [
        f"# {name}: cheat sheet",
        "",
        f"{t['files']} files, {t['lines']} lines, {t['functions']} functions, {t['classes']} classes.",
        "",
        "## Starts at",
        "",
        *[f"- {e['name']} ({ref(e['file'], e['start_line'], e['end_line'])})" for e in findings if e["kind"] == "entry_point"],
        "",
        "## Classes",
        "",
        *[f"- `{c['details']['qualname']}` ({ref(c['file'], c['start_line'], c['end_line'])})"
          + (f" < {', '.join(c['details']['bases'])}" if c["details"]["bases"] else "") for c in findings if c["kind"] == "class"],
        "",
        "## Key functions",
        "",
        *[f"- `{f['details']['qualname']}` ({ref(f['file'], f['start_line'], f['end_line'])}): complexity "
          f"{f['details']['complexity']}, called by {len(f['details']['callers'])}" for f in key],
        "",
        "## Data structures and their roles",
        "",
        *([f"- `{r['name']}` ({ref(r['file'], r['start_line'], r['end_line'])}): {r['details']['role']}" for r in roles] or ["- No roles detected."]),
        "",
        "## Object-oriented concepts",
        "",
        "- " + (", ".join(f"{CONCEPT_LABELS['oop'][1].get(k, k)} ({v})" for k, v in oop.items()) or "None found."),
        "",
        "## Health",
        "",
        f"- {health.get('high', 0)} high, {health.get('medium', 0)} medium, and {health.get('low', 0)} low severity issues.",
        "",
    ]
    return "\n".join(out)
