#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a deliberately broken deliverable from a passing one (negative-test fixture).

The repair audit in check_analysis.py must reject every mutation below; the
expected verdict for each mutation is listed in ``MUTATIONS`` and exercised by
``scripts/selftest.py``.

Usage::

    cp -r out out_bad
    python examples/negative/make_bad_case.py --dir out_bad --mutation wrong_unit
    python scripts/check_analysis.py --input examples/example_min/input \\
        --work _run/work --output out_bad        # must exit 1

Exit codes: 0 fixture written, 2 bad arguments or unreadable input.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "scripts")))


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _save(path, payload):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _first(statistics, name, kind=None):
    for stat in statistics:
        if stat.get("name") == name and (kind is None or stat.get("kind") == kind):
            return stat
    raise KeyError("no statistic named %r" % name)


def _read_report(directory):
    path = os.path.join(directory, "report.md")
    with open(path, encoding="utf-8") as handle:
        return path, handle.read()


def _write_report(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


# --- mutations -------------------------------------------------------------
def mutate_p_value(directory):
    """Result says p = 0.2 while the data give p ~ 4e-7 -> conclusion vs data."""
    path = os.path.join(directory, "result.json")
    result = _load(path)
    _first(result["statistics"], "p_value")["value"] = 0.2
    result["results"]["primary"]["p_value"] = 0.2
    _save(path, result)
    return "result.statistics p_value := 0.2 (recomputed p stays 4.273e-07)"


def mutate_unit(directory):
    """Report a unit that the variable does not have -> unit error."""
    path = os.path.join(directory, "result.json")
    result = _load(path)
    stat = _first(result["statistics"], "mean", kind="descriptive")
    stat["unit"] = "mg"
    _save(path, result)
    return "descriptive mean unit := 'mg' (case declares U/mL)"


def mutate_missing_evidence(directory):
    """Drop the calculation trail entirely."""
    path = os.path.join(directory, "result.json")
    result = _load(path)
    result.pop("evidence", None)
    _save(path, result)
    return "result.evidence removed"


def mutate_direction(directory):
    """Flip the wording of C2 without flipping the numbers."""
    path = os.path.join(directory, "result.json")
    result = _load(path)
    for claim in result["claims"]:
        if claim.get("id") == "C2":
            claim["text"] = claim["text"].replace("高", "低", 1)
            break
    else:
        raise KeyError("claim C2 not found")
    _save(path, result)
    return "claim C2 text says '低' while the data say higher"


def mutate_inconsistent_claim(directory):
    """The claim prints a p-value that contradicts result.statistics."""
    path = os.path.join(directory, "result.json")
    result = _load(path)
    for claim in result["claims"]:
        if claim.get("id") == "C1":
            claim["value"] = 0.9
            claim["p_value"] = 0.9
            break
    else:
        raise KeyError("claim C1 not found")
    _save(path, result)
    return "claim C1 p := 0.9 while statistics keep 4.273e-07"


def mutate_summary(directory):
    """Summary claims 'not significant' although p < alpha."""
    path = os.path.join(directory, "result.json")
    result = _load(path)
    result["summary"] = "两组间差异不显著，p = 0.5000；数据与结论不一致。"
    _save(path, result)
    return "summary := '差异不显著' (p < 0.05)"


def mutate_report_mean(directory):
    """Tamper with a descriptive table cell in report.md."""
    path, text = _read_report(directory)
    lines = text.splitlines(keepends=True)
    changed = False
    for index, line in enumerate(lines):
        if line.startswith("|") and "Control" in line and "41.9667" in line:
            lines[index] = line.replace("41.9667", "45.0000")
            changed = True
            break
    if not changed:
        raise ValueError("could not find the Control row in report.md")
    _write_report(path, "".join(lines))
    return "report.md Control mean 41.9667 -> 45.0000"


def mutate_report_claim(directory):
    """Delete the conclusion sentence from report.md."""
    path, text = _read_report(directory)
    lines = text.splitlines(keepends=True)
    kept = [line for line in lines if "均值比" not in line]
    if len(kept) == len(lines):
        raise ValueError("could not find the direction claim in report.md")
    _write_report(path, "".join(kept))
    return "report.md lost the direction claim"


def mutate_missing_figure(directory):
    """Remove figure.svg so the contract file is missing."""
    path = os.path.join(directory, "figure.svg")
    if os.path.isfile(path):
        os.remove(path)
    return "figure.svg deleted"


MUTATIONS = {
    "p_value_mismatch": (mutate_p_value, "E_STAT_VALUE / E_CLAIM_P"),
    "wrong_unit": (mutate_unit, "E_UNIT"),
    "missing_evidence": (mutate_missing_evidence, "E_MISSING_FIELD / E_EVIDENCE"),
    "direction_flip": (mutate_direction, "E_CLAIM_DIRECTION_TEXT"),
    "inconsistent_claim": (mutate_inconsistent_claim, "E_CLAIM_P"),
    "summary_contradiction": (mutate_summary, "E_SUMMARY_CONTRADICTION"),
    "report_mean": (mutate_report_mean, "E_REPORT_TABLE"),
    "report_missing_claim": (mutate_report_claim, "E_REPORT_CLAIM"),
    "missing_figure": (mutate_missing_figure, "E_FIGURE + contract missing_files"),
}


def build_parser():
    parser = argparse.ArgumentParser(
        prog="make_bad_case.py",
        description="Apply one defect to a passing deliverable so that the checker must reject it.",
        epilog="Exit codes: 0 written, 2 bad arguments.",
    )
    parser.add_argument("--dir", default=None, help="copy of a passing output directory (modified in place)")
    parser.add_argument("--mutation", default=None, choices=sorted(MUTATIONS),
                        help="which defect to inject")
    parser.add_argument("--list", action="store_true", help="list mutations and their expected verdicts")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.list:
        for name in sorted(MUTATIONS):
            print("%-24s -> %s" % (name, MUTATIONS[name][1]))
        return 0
    if not args.mutation:
        print("error: --mutation is required (see --list)", file=sys.stderr)
        return 2
    if not args.dir:
        print("error: --dir is required", file=sys.stderr)
        return 2
    if not os.path.isdir(args.dir):
        print("error: --dir is not a directory: %s" % args.dir, file=sys.stderr)
        return 2
    if not os.path.isfile(os.path.join(args.dir, "result.json")):
        print("error: %s has no result.json; run assemble_result.py first" % args.dir, file=sys.stderr)
        return 2
    function, verdict = MUTATIONS[args.mutation]
    try:
        detail = function(args.dir)
    except (KeyError, ValueError, OSError) as exc:
        print("error: cannot apply %s: %s" % (args.mutation, exc), file=sys.stderr)
        return 2
    print("mutation=%s expected_verdict=%s" % (args.mutation, verdict))
    print("applied: %s" % detail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
