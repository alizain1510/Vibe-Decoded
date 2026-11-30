"""Optional cross-check with Bandit (a static analyzer for Python; it parses code and never runs it).

If the `bandit` package is installed, it is run on the project's Python files and every finding
of ours that Bandit also reports on an overlapping line is marked "also flagged by Bandit".
When Bandit is missing or fails, this is skipped silently. Set SECURITY_BANDIT=0 to turn it off.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.analyzer.parser import SKIP_DIRS

TIMEOUT = 60


def available() -> bool:
    return os.getenv("SECURITY_BANDIT", "1").strip() not in ("0", "false", "no", "off") and importlib.util.find_spec("bandit") is not None


def run_bandit(root: Path, python_files: list[str]) -> list[dict[str, Any]] | None:
    """Bandit's results as (file, start, end, test id, text), or None when it could not run."""
    if not python_files or not available():
        return None
    excluded = ",".join(str(root / d) for d in SKIP_DIRS)
    try:
        done = subprocess.run(
            [sys.executable, "-m", "bandit", "-q", "-f", "json", "-x", excluded, *[str(root / p) for p in python_files]],
            capture_output=True, text=True, timeout=TIMEOUT, cwd=str(root), check=False,
        )
        data = json.loads(done.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    out = []
    for r in data.get("results", []):
        try:
            path = Path(r["filename"]).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            continue
        lines = r.get("line_range") or [r.get("line_number")]
        out.append({"file": path, "start_line": min(lines), "end_line": max(lines), "test_id": r.get("test_id"),
                    "text": r.get("issue_text", "")})
    return out


def mark_overlaps(findings: list[dict[str, Any]], bandit: list[dict[str, Any]]) -> int:
    """Mark our findings that Bandit also reports. Returns how many Bandit results matched one of ours."""
    matched = 0
    for b in bandit:
        hit = False
        for f in findings:
            if f["file"] == b["file"] and f["start_line"] <= b["end_line"] and b["start_line"] <= f["end_line"]:
                if "Bandit" not in f["also_flagged_by"]:
                    f["also_flagged_by"].append("Bandit")
                hit = True
        matched += hit
    return matched
