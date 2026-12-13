#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convenience wrapper: explore -> analyze -> check -> assemble, stopping on first failure.

Equivalent to running the four scripts by hand:

    python scripts/explore_data.py     --input /input --work /app/work --output /app/output
    python scripts/analyze.py          --input /input --work /app/work --output /app/output
    python scripts/check_analysis.py   --input /input --work /app/work --output /app/output
    python scripts/assemble_result.py  --input /input --work /app/work --output /app/output

Exit codes: 0 all four steps passed, 1 a step failed, 2 bad arguments.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
STEPS = ["explore_data.py", "analyze.py", "check_analysis.py", "assemble_result.py"]


def build_parser():
    parser = argparse.ArgumentParser(
        prog="run_all.py",
        description="Run the whole pipeline in order and report each step's exit code.",
        epilog="Exit codes: 0 success, 1 a step failed, 2 bad arguments.")
    parser.add_argument("--input", default="/input", help="directory with case.json and task.md")
    parser.add_argument("--work", default="/app/work", help="scratch directory")
    parser.add_argument("--output", default="/app/output", help="deliverable directory")
    parser.add_argument("--allow-partial", action="store_true",
                        help="pass --allow-partial to assemble_result.py")
    parser.add_argument("--quiet", action="store_true", help="suppress per-step banners")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    for label in ("input", "work", "output"):
        if not getattr(args, label):
            print("error: --%s is required" % label, file=sys.stderr)
            return 2
    if not os.path.isdir(args.output):
        print("error: --output directory does not exist: %s" % args.output, file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    for step in STEPS:
        command = [sys.executable, os.path.join(SCRIPTS_DIR, step),
                   "--input", args.input, "--work", args.work, "--output", args.output]
        if step == "assemble_result.py" and args.allow_partial:
            command.append("--allow-partial")
        if args.quiet:
            command.append("--quiet")
        if not args.quiet:
            print("== %s" % step)
        completed = subprocess.run(command, text=True, encoding="utf-8", errors="replace")
        if completed.returncode != 0:
            print("run_all: %s failed (exit %d)" % (step, completed.returncode), file=sys.stderr)
            return 1
    print("run_all: OK (result.json written to %s)" % os.path.join(args.output, "result.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
