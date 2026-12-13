#!/usr/bin/env python3
"""assemble_result.py -- turn analysis.json + checks.json into the result contract.

Inputs (produced by run_test.py / check_analysis.py):
  <work>/plan.json      (design and data provenance)
  <output>/analysis.json (statistical results, one record per comparison)
  <work>/checks.json    (independent verification, see check_analysis.py)

Output: <output>/result.json with the fields required by the case
output_contract (case_id, status, summary, data_quality, methods, comparisons,
artifacts, verification, uncertainty, notes), plus a payload-free summary in
the console.

Exit codes: 0 result written, 2 bad or incomplete inputs, 3 verification did
not pass (override with --allow-failed-checks).

Usage:
  python scripts/assemble_result.py --input <case_dir> --work <work_dir> \
      --output <out_dir>
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import common

REQUIRED = ["case_id", "status", "summary", "data_quality", "methods",
            "comparisons", "artifacts", "verification", "uncertainty", "notes"]


class AssembleError(Exception):
    def __init__(self, message, code=2):
        Exception.__init__(self, message)
        self.code = code


def _load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _rel_to_input(path, inp):
    try:
        rel = os.path.relpath(os.path.abspath(path), inp)
    except ValueError:
        return os.path.basename(path)
    if rel.startswith(".."):
        return os.path.basename(path)
    return rel.replace(os.sep, "/")


def _file_entry(rel, out_dir):
    path = os.path.join(out_dir, rel.replace("/", os.sep))
    entry = {"path": rel, "bytes": 0}
    if os.path.isfile(path):
        entry["bytes"] = os.path.getsize(path)
        entry["sha256"] = common.sha256_file(path)[:16]
    return entry


def _artifact_list(out_dir):
    rels = []
    for rel in ("result.json", "analysis.md", "check_report.md"):
        if os.path.isfile(os.path.join(out_dir, rel)):
            rels.append(rel)
    for pattern, prefix in (("tables/*.csv", "tables/"), ("figures/*.svg", "figures/")):
        for path in sorted(glob.glob(os.path.join(out_dir, pattern))):
            rels.append(os.path.relpath(path, out_dir).replace(os.sep, "/"))
    return [_file_entry(rel, out_dir) for rel in rels]


def build_data_quality(analysis, inp):
    inputs = analysis.get("inputs") or {}
    files = []
    for path in inputs.get("data_files") or []:
        rel = _rel_to_input(path, inp)
        entry = {"path": rel, "bytes": 0}
        if os.path.isfile(path):
            entry["bytes"] = os.path.getsize(path)
            entry["sha256"] = common.sha256_file(path)[:16]
        files.append(entry)
    per_comp = []
    totals = {}
    seen_tables = set()
    for comp in analysis.get("comparisons") or []:
        data = comp.get("data") or {}
        excl = data.get("excluded") or {}
        per_comp.append({
            "id": comp.get("id"),
            "table": comp.get("table"),
            "n_used": data.get("n_used"),
            "n_per_group": data.get("n_per_group") or {},
            "excluded": excl,
            "groups": sorted((data.get("groups") or {}).keys()),
        })
        table = comp.get("table")
        if table not in seen_tables:
            seen_tables.add(table)
            for key, val in excl.items():
                if isinstance(val, (int, float)):
                    totals[key] = totals.get(key, 0) + val
    notes = ["n_used is the number of rows that entered the statistical test "
             "after removing duplicate rows and rows missing the outcome or the group."]
    if totals:
        notes.append("Exclusions across tables: %s." %
                     ", ".join("%s=%s" % (k, v) for k, v in sorted(totals.items())))
    if inputs.get("read_errors"):
        notes.append("Some declared data files could not be read: %s."
                     % "; ".join(str(e) for e in inputs["read_errors"]))
    return {
        "data_files": files,
        "case_sha256": inputs.get("case_sha256"),
        "read_errors": inputs.get("read_errors") or [],
        "comparisons": per_comp,
        "excluded_totals": totals,
        "notes": notes,
    }


def build_methods(analysis):
    out = []
    for comp in analysis.get("comparisons") or []:
        method = comp.get("method") or {}
        if comp.get("status") != "ok" and not method:
            out.append({"id": comp.get("id"), "name": None, "status": comp.get("status"),
                        "error": comp.get("error")})
            continue
        out.append({
            "id": comp.get("id"),
            "name": method.get("name"),
            "label": method.get("label"),
            "rationale": method.get("rationale") or [],
            "assumption_basis": method.get("assumption_basis") or [],
            "effect_size": method.get("effect_size"),
            "sensitivity": method.get("sensitivity") or [],
            "requested_method": method.get("requested_method"),
            "forced": method.get("forced", False),
            "violation": method.get("violation"),
            "alpha": method.get("alpha") or analysis.get("alpha"),
            "p_adjusted": (comp.get("decision") or {}).get("p_adjusted"),
        })
    return out


def build_comparisons(analysis):
    out = []
    for comp in analysis.get("comparisons") or []:
        if comp.get("status") != "ok":
            out.append({"id": comp.get("id"), "status": comp.get("status"),
                        "error": comp.get("error")})
            continue
        res = comp.get("result") or {}
        decision = comp.get("decision") or {}
        out.append({
            "id": comp.get("id"),
            "status": comp.get("status"),
            "question": comp.get("question"),
            "kind": comp.get("kind"),
            "table": comp.get("table"),
            "outcome": comp.get("outcome_label"),
            "groups": (comp.get("data") or {}).get("levels") or [],
            "n_used": (comp.get("data") or {}).get("n_used"),
            "method": (comp.get("method") or {}).get("name"),
            "statistic": res.get("statistic"),
            "df": res.get("df"),
            "p_value": comp.get("p_value"),
            "p_adjusted": decision.get("p_adjusted"),
            "reject_h0": decision.get("reject"),
            "reject_h0_adjusted": decision.get("reject_adjusted"),
            "direction": decision.get("direction"),
            "effect": comp.get("effect"),
            "conclusion": comp.get("conclusion"),
            "basis": comp.get("basis") or [],
            "assumptions": comp.get("assumptions") or [],
            "sensitivity": comp.get("outlier_sensitivity"),
            "alternatives": comp.get("alternatives") or [],
            "evidence": {
                "table": (comp.get("files") or {}).get("table"),
                "figure": (comp.get("files") or {}).get("figure"),
                "p_value_source": comp.get("p_value_source"),
            },
        })
    return out


def build_uncertainty(analysis, checks):
    comps = [c for c in analysis.get("comparisons") or [] if c.get("status") == "ok"]
    assumptions = []
    for comp in comps:
        for a in comp.get("assumptions") or []:
            assumptions.append({"id": comp.get("id"), "check": a.get("name"),
                                "verdict": a.get("verdict"),
                                "p": a.get("p") if isinstance(a.get("p"), (int, float)) else None,
                                "note": a.get("note")})
    sensitivity = []
    for comp in comps:
        sens = comp.get("outlier_sensitivity")
        if sens:
            sensitivity.append({"id": comp.get("id"), "test": sens.get("test"),
                                "p_without_extremes": sens.get("p"),
                                "ran": sens.get("ran")})
    multiplicity = {
        "method": (analysis.get("correction") or {}).get("method"),
        "family_size": len(comps),
        "adjusted_p_values": [
            {"id": c.get("id"), "p": c.get("p_value"),
             "p_adjusted": (c.get("decision") or {}).get("p_adjusted")} for c in comps],
        "note": "Holm adjustment over the planned family of comparisons; "
                "unadjusted p values remain the per-test evidence.",
    }
    limitations = [
        "Two-sided tests at alpha = %s; the reported p value is the probability of a "
        "result at least as extreme as the observed one under the null hypothesis."
        % analysis.get("alpha"),
        "Percentile bootstrap confidence intervals use a fixed seed and are "
        "approximate for small samples.",
        "Rank tests are based on the normal approximation with tie correction; "
        "the exact p value is used only when the sample is small and tie-free.",
        "Independence of observations is assumed; clustered or repeated-measure "
        "designs need a mixed model rather than the tests applied here.",
        "Absence of a significant result is not evidence of no effect; the "
        "confidence interval bounds the plausible effect size.",
    ]
    if analysis.get("blocked"):
        details = []
        blocked_ids = analysis.get("blocked") or []
        for comp in analysis.get("comparisons") or []:
            if comp.get("id") in blocked_ids and comp.get("status") == "blocked":
                codes = [b.get("code") for b in comp.get("blocking") or []]
                details.append("%s (%s)" % (comp.get("id"), ",".join(codes) or "blocked"))
        limitations.append("Some comparisons were blocked by design gates: %s." %
                           "; ".join(details or [str(x) for x in blocked_ids]))
    if checks.get("failed"):
        limitations.append("Verification flagged %d issue(s); see verification.failed."
                           % len(checks["failed"]))
    return {
        "alpha": analysis.get("alpha"),
        "confidence_level": 0.95,
        "p_value_definition": "two-sided tail probability under the null hypothesis",
        "assumptions": assumptions,
        "sensitivity": sensitivity,
        "multiplicity": multiplicity,
        "limitations": limitations,
    }


def build_summary(analysis):
    comps = [c for c in analysis.get("comparisons") or [] if c.get("status") == "ok"]
    significant = [c for c in comps if (c.get("decision") or {}).get("reject_adjusted")]
    methods = [{"id": c.get("id"), "method": (c.get("method") or {}).get("name"),
                "p": c.get("p_value"),
                "p_adjusted": (c.get("decision") or {}).get("p_adjusted"),
                "reject_h0": (c.get("decision") or {}).get("reject")} for c in comps]
    if significant:
        headline = ("%d of %d comparison(s) remain significant after the Holm "
                    "correction; see comparisons for effect sizes and intervals."
                    % (len(significant), len(comps)))
    else:
        headline = ("No comparison remained significant after the Holm correction; "
                    "the confidence intervals still bound the plausible effect sizes.")
    return {
        "headline": headline,
        "n_comparisons": len(comps),
        "n_run": len([c for c in analysis.get("comparisons") or []
                      if c.get("status") == "ok"]),
        "n_blocked": len(analysis.get("blocked") or []),
        "n_significant": len(significant),
        "n_significant_unadjusted": len([c for c in comps
                                         if (c.get("decision") or {}).get("reject")]),
        "alpha": analysis.get("alpha"),
        "correction": (analysis.get("correction") or {}).get("method"),
        "methods": methods,
    }


def build_notes(analysis, case):
    lines = []
    lines.append("Analysis produced by the four-stage pipeline (explore -> choose -> "
                 "run -> verify) documented in SKILL.md.")
    lines.append("Question: %s" % (case.get("question") or analysis.get("question") or ""))
    lines.append("Method selection is gate driven: normality, variance homogeneity and "
                 "expected-cell checks decide between parametric and rank/categorical "
                 "routes, and the rationale travels with every comparison.")
    lines.append("Each comparison records the data actually used, the assumption checks, "
                 "the test statistic and df, the two-sided p value with its source, the "
                 "effect size with a confidence interval, the decision and its basis.")
    adjustments = (analysis.get("correction") or {}).get("method")
    if adjustments:
        lines.append("Multiplicity across the planned family is handled with %s; both "
                     "unadjusted and adjusted decisions are reported." % adjustments)
    lines.append("Verification recomputes p values from the recorded statistic where a "
                 "closed form exists and cross-checks the decision logic; see "
                 "verification and check_report.md.")
    return "\n".join(lines)


def run(args):
    inp, work, out_dir = common.prepare(args)
    case = common.load_case(inp)
    contract = case.get("output_contract") or {}
    required = contract.get("required_fields") or REQUIRED
    missing_required = [f for f in REQUIRED if f not in required]
    if missing_required:
        sys.stderr.write("warning: case contract does not list %s; the assembler still "
                         "emits them\n" % ", ".join(missing_required))

    analysis_path = args.analysis or os.path.join(out_dir, "analysis.json")
    checks_path = os.path.join(work, "checks.json")
    if not os.path.isfile(analysis_path):
        raise AssembleError("missing %s (run run_test.py first)" % analysis_path)
    if not os.path.isfile(checks_path):
        raise AssembleError("missing %s (run check_analysis.py first)" % checks_path)
    analysis = _load_json(analysis_path)
    checks = _load_json(checks_path)
    if not checks.get("summary", {}).get("passed") and not args.allow_failed_checks:
        raise AssembleError("verification failed: %s" %
                            "; ".join(c.get("name") for c in checks.get("failed") or []),
                            code=3)

    artifacts = _artifact_list(out_dir)

    result = {
        "schema_version": "result.v1",
        "case_id": analysis.get("challenge_id") or case.get("case_id"),
        "title": analysis.get("title") or case.get("title"),
        "question": analysis.get("question") or case.get("question"),
        "status": analysis.get("status"),
        "summary": build_summary(analysis),
        "data_quality": build_data_quality(analysis, inp),
        "methods": build_methods(analysis),
        "comparisons": build_comparisons(analysis),
        "artifacts": {
            "files": artifacts,
            "analysis_json": "analysis.json",
            "check_report": "check_report.md",
            "tables": [f["path"] for f in artifacts if f["path"].startswith("tables/")],
            "figures": [f["path"] for f in artifacts if f["path"].startswith("figures/")],
        },
        "verification": {
            "passed": checks.get("summary", {}).get("passed"),
            "n_checks": checks.get("summary", {}).get("n_checks"),
            "n_failed": checks.get("summary", {}).get("n_failed"),
            "n_skipped": checks.get("summary", {}).get("n_skipped"),
            "failed": checks.get("failed") or [],
            "report": "check_report.md",
            "method": "independent re-derivation of p values from the recorded "
                      "statistic plus decision/evidence consistency checks",
        },
        "uncertainty": build_uncertainty(analysis, checks),
        "notes": build_notes(analysis, case),
        "provenance": {
            "analysis_schema": analysis.get("schema_version"),
            "backend": analysis.get("backend"),
            "seed": analysis.get("seed"),
            "alpha": analysis.get("alpha"),
            "case_sha256": (analysis.get("inputs") or {}).get("case_sha256"),
        },
    }
    for field in required:
        if field not in result:
            raise AssembleError("result.json is missing required field %r" % field)
    if result["status"] != "ok":
        sys.stderr.write("warning: analysis status is %r\n" % result["status"])
    common.write_json(os.path.join(out_dir, "result.json"), result)
    print("result.json written: %d comparison(s), %d significant, verification %s"
          % (result["summary"]["n_comparisons"], result["summary"]["n_significant"],
             "passed" if result["verification"]["passed"] else "FAILED"))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="Assemble result.json from analysis.json and checks.json.",
        epilog="Exit codes: 0 ok, 2 bad input, 3 verification failed.")
    parser.add_argument("--input", required=True, help="case directory (case.json, data/)")
    parser.add_argument("--work", required=True, help="work directory (plan.json, checks.json)")
    parser.add_argument("--output", required=True, help="output directory (analysis.json, tables/, figures/)")
    parser.add_argument("--analysis", default=None,
                        help="analysis.json path (default: <output>/analysis.json)")
    parser.add_argument("--allow-failed-checks", action="store_true",
                        help="assemble even if verification failed (not recommended)")
    parser.add_argument("--alpha", type=float, default=None,
                        help="accepted for interface compatibility; alpha is read from analysis.json")
    parser.add_argument("--seed", type=int, default=None,
                        help="accepted for interface compatibility; unused")
    parser.add_argument("--quiet", action="store_true", help="only print the final line")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except AssembleError as exc:
        sys.stderr.write("assemble_result failed: %s\n" % exc)
        return exc.code
    except Exception as exc:  # noqa: BLE001 - top-level guard
        sys.stderr.write("assemble_result failed: %s: %s\n" % (type(exc).__name__, exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
