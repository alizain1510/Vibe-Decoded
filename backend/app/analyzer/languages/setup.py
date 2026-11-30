"""Download the tree-sitter grammars every registered language needs (run once after install).

    python -m app.analyzer.languages.setup

Grammars go to the tree-sitter-language-pack cache, or to TREE_SITTER_GRAMMAR_DIR when set.
Analysis never downloads grammars itself; a language whose grammar is missing is listed as
skipped with a note to run this command.
"""

from __future__ import annotations

import sys

from app.analyzer.languages import grammars
from app.analyzer.languages.registry import build_registry


def main() -> int:
    registry = build_registry()
    needed = sorted({g for a in registry.adapters for g in getattr(a, "grammars", lambda: set())()})
    if not needed:
        print("No tree-sitter languages are registered yet; Python needs no grammar.")
        return 0
    print(f"Downloading grammars: {', '.join(needed)}")
    try:
        ready = grammars.download(needed)
    except Exception as exc:
        print(f"Could not download grammars: {exc}", file=sys.stderr)
        return 1
    missing = sorted(set(needed) - set(ready))
    for adapter in registry.adapters:
        state = "ready" if not adapter.missing_grammars() else "missing grammar " + ", ".join(sorted(adapter.missing_grammars()))
        print(f"  {adapter.label:12} {state}")
    if missing:
        print(f"These grammars did not install: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
