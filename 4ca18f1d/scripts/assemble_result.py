#!/usr/bin/env python3
"""Assemble result.json from the checked termbank artefacts.

The assembler refuses to run when the independent checker reports a hard error,
so a result file can never hide a broken quote.  It is deterministic: the same
inputs always produce byte-identical output.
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


def _load(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _target(case, case_path):
    target = case.get("target_count")
    if target is None:
        brief_path = (case.get("materials") or {}).get("brief")
        if brief_path:
            absolute = lib.safe_join(os.path.dirname(case_path), brief_path)
            if os.path.exists(absolute):
                brief = _load(absolute)
                target = brief.get("target_count")
    try:
        return int(target) if target is not None else 0
    except (TypeError, ValueError):
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Assemble result.json for a termbank case.")
    parser.add_argument("--case", required=True, help="path to case.json")
    parser.add_argument("--out", required=True, help="output directory")
    args = parser.parse_args(argv)

    case_path = os.path.abspath(args.case)
    out_dir = os.path.abspath(args.out)
    if not os.path.exists(case_path):
        print("ERR: case file not found: %s" % case_path, file=sys.stderr)
        return 2
    if not os.path.isdir(out_dir):
        print("ERR: output directory not found: %s" % out_dir, file=sys.stderr)
        return 2

    report = lib.validate_outputs(case_path, out_dir, require_result=False)
    if report["errors"]:
        for error in report["errors"]:
            print("ERR: %s" % error, file=sys.stderr)
        print("assemble: refused because validation failed", file=sys.stderr)
        return 1

    case = report["case"]
    case_id = str(case.get("case_id") or "")
    terms = _load(os.path.join(out_dir, "terms.json"))
    pending = _load(os.path.join(out_dir, "pending.json"))
    sources = _load(os.path.join(out_dir, "sources.json"))
    evidence = _load(os.path.join(out_dir, "evidence.json"))
    changes = _load(os.path.join(out_dir, "changes.json"))
    summary_path = os.path.join(out_dir, "summary.md")
    if not os.path.exists(summary_path):
        print("ERR: summary.md is missing", file=sys.stderr)
        return 1

    target = _target(case, case_path)
    status = "ok" if not pending else "partial"
    if target and len(terms) < target:
        status = "partial"

    result = {
        "case_id": case_id,
        "status": status,
        "result": {
            "terms": len(terms),
            "pending": len(pending),
            "changes": len(changes),
            "sources": len(sources),
            "evidence": len(evidence),
            "target_count": target,
            "target_met": bool(target and len(terms) >= target) if target else None,
        },
        "evidence": [
            {
                "id": item.get("id"),
                "term_id": item.get("term_id"),
                "source_id": item.get("source_id"),
                "location": item.get("location"),
                "quote": item.get("quote"),
            }
            for item in evidence
        ],
        "uncertainties": [
            {
                "id": item.get("id"),
                "zh": item.get("zh"),
                "en": item.get("en"),
                "reason_code": item.get("reason_code"),
                "reason": item.get("reason"),
            }
            for item in pending
        ],
        "checks": {
            "quotes_verbatim": True,
            "claims_without_evidence": 0,
            "sources_counted_twice": 0,
        },
    }

    result_path = os.path.join(out_dir, "result.json")
    with open(result_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2, sort_keys=False)
        handle.write("\n")

    # Re-run the same checker with result.json required, so the final hand-off
    # is validated as one complete bundle.
    final_report = lib.validate_outputs(case_path, out_dir, require_result=True)
    if final_report["errors"]:
        for error in final_report["errors"]:
            print("ERR: %s" % error, file=sys.stderr)
        print("assemble: final validation failed", file=sys.stderr)
        return 1

    print(
        "assemble: status=%s terms=%d pending=%d evidence=%d changes=%d sources=%d"
        % (status, len(terms), len(pending), len(evidence), len(changes), len(sources))
    )
    print("result=%s" % result_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
