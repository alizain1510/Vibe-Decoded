"""CLI: python -m app.analyzer <project_dir> [--summary] [--kind function]

Prints analysis results as JSON. Static analysis only; the project is never executed.
"""

from __future__ import annotations

import argparse
import json
import sys

from app.analyzer.runner import analyze_project


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.analyzer", description=__doc__)
    parser.add_argument("project_dir")
    parser.add_argument("--summary", action="store_true", help="print only the summary")
    parser.add_argument("--kind", help="print only findings of this kind")
    args = parser.parse_args(argv)

    try:
        result = analyze_project(args.project_dir)
    except NotADirectoryError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.summary:
        output = {"summary": result["summary"], "parse_errors": result["parse_errors"]}
    elif args.kind:
        output = [f for f in result["findings"] if f["kind"] == args.kind]
    else:
        output = result
    json.dump(output, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
