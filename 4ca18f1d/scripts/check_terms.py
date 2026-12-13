#!/usr/bin/env python3
"""Independent checker for a termbank output directory.

Exit codes:
    0  every hard check passed
    1  at least one hard check failed (bad quote, bad reference, ...)
    2  the case or output directory could not be read

The checker re-opens every source card and re-locates every evidence quote.  A
quote that is no longer present verbatim is a hard error, not a warning.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import termbank_lib as lib  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check a termbank output directory.")
    parser.add_argument("--case", required=True, help="path to case.json")
    parser.add_argument("--out", required=True, help="output directory")
    parser.add_argument("--result", action="store_true", help="also require result.json")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)

    case_path = os.path.abspath(args.case)
    out_dir = os.path.abspath(args.out)
    if not os.path.exists(case_path):
        print("ERR: case file not found: %s" % case_path, file=sys.stderr)
        return 2
    if not os.path.isdir(out_dir):
        print("ERR: output directory not found: %s" % out_dir, file=sys.stderr)
        return 2

    report = lib.validate_outputs(case_path, out_dir, require_result=args.result)
    errors = report["errors"]
    warnings = report["warnings"]
    stats = report["stats"]

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not errors,
                    "stats": stats,
                    "errors": errors,
                    "warnings": warnings,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for warning in warnings:
            print("WARN: %s" % warning, file=sys.stderr)
        for error in errors:
            print("ERR: %s" % error, file=sys.stderr)
        print(
            "check: terms=%s pending=%s evidence=%s changes=%s sources=%s verified=%s"
            % (
                stats.get("terms", 0),
                stats.get("pending", 0),
                stats.get("evidence", 0),
                stats.get("changes", 0),
                stats.get("sources", 0),
                stats.get("verified", 0),
            )
        )
        if report.get("stats", {}).get("target_count"):
            print(
                "target: %s/%s met=%s"
                % (
                    stats.get("terms", 0),
                    stats["target_count"],
                    stats.get("target_met"),
                )
            )
        print("result: %s" % ("FAIL" if errors else "PASS"))

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
