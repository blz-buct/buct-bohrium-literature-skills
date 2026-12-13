#!/usr/bin/env python3
"""check_analysis.py -- validate analysis.json against the case's expected results.

Checks fall into four groups:
  * result checks   : chosen method, p value, adjusted p, decision, direction,
                      effect size and the wording of the conclusion;
  * evidence checks : every comparison carries data, assumptions, statistic,
                      numeric p and a conclusion (the evidence trail);
  * integrity checks: p values recomputed from the recorded statistic and df,
                      p in [0, 1], CI covering the estimate, decision consistent
                      with p, no NaN/Inf, artifacts referenced actually exist;
  * contract checks : case_id, status, number of comparisons, number of
                      significant results, the Holm family correction.

The report is written to work/checks.json (machine readable) and
<output>/check_report.md (human readable).  Exit code 0 means every check
passed, 1 means at least one check failed, 2 means bad input.

Usage:
  python scripts/check_analysis.py --input <case_dir> --work <work_dir> \
      --output <out_dir> [--expected <expected.json>]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import common
import stats_core

PARAMETRIC_TESTS = {
    "welch_t": "t", "student_t": "t", "two_sample_t": "t", "paired_t": "t",
    "one_way_anova": "f", "welch_anova": "f", "pearson": "t",
    "chi_square": "chi2",
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
class Report(object):
    def __init__(self):
        self.checks = []

    def add(self, name, ok, detail="", skipped=False):
        status = "skip" if skipped else ("pass" if ok else "fail")
        self.checks.append({"name": name, "status": status, "detail": str(detail)})
        return ok

    def failures(self):
        return [c for c in self.checks if c["status"] == "fail"]

    def passed(self):
        return not self.failures()

    def summary(self):
        n_fail = len(self.failures())
        n_skip = len([c for c in self.checks if c["status"] == "skip"])
        return {"n_checks": len(self.checks), "n_failed": n_fail, "n_skipped": n_skip,
                "passed": n_fail == 0}


def _recompute_p(comp):
    """Recompute a two-sided p value from the recorded statistic and df.

    Returns None when the test has no closed-form distribution (rank tests,
    permutation/bootstrap based p values).
    """
    res = comp.get("result") or {}
    test = res.get("test")
    stat = res.get("statistic")
    df = res.get("df")
    n = res.get("n")
    if stat is None or test not in PARAMETRIC_TESTS:
        return None
    kind = PARAMETRIC_TESTS[test]
    try:
        if kind == "t":
            if df is None and test == "pearson" and n:
                df = n - 2
            p = 2.0 * min(0.5, max(0.0, stats_core.t_sf(abs(stat), df)))
            return p
        if kind == "f":
            if isinstance(df, list) and len(df) == 2:
                return max(0.0, stats_core.f_sf(stat, df[0], df[1]))
            return None
        if kind == "chi2":
            if isinstance(df, (int, float)):
                return max(0.0, stats_core.chi2_sf(stat, df))
            return None
    except Exception:
        return None
    return None


def _p_close(observed, expected, tol):
    if observed is None or expected is None:
        return False
    if not (0.0 <= observed <= 1.0):
        return False
    rel = tol.get("rel", 0.01)
    ab = tol.get("abs", 1e-9)
    return abs(observed - expected) <= max(ab, rel * abs(expected))


def _finite(value):
    if isinstance(value, bool) or value is None:
        return True
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    return True


def _walk_finite(obj, path=""):
    bad = []
    if isinstance(obj, dict):
        for key, val in obj.items():
            bad.extend(_walk_finite(val, path + "/" + str(key)))
    elif isinstance(obj, list):
        for i, val in enumerate(obj):
            bad.extend(_walk_finite(val, path + "[%d]" % i))
    elif isinstance(obj, float) and not math.isfinite(obj):
        bad.append(path or "/")
    return bad


def _rel_exists(out_dir, rel):
    if not rel:
        return False
    path = os.path.join(out_dir, rel.replace("/", os.sep))
    return os.path.isfile(path)


def _load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _find_analysis(work, out_dir):
    """analysis.json is written by run_test.py next to the output artifacts."""
    for base in (out_dir, work):
        path = os.path.join(base, "analysis.json")
        if os.path.isfile(path):
            return path
    return os.path.join(out_dir, "analysis.json")


def _assumption(comp, prefix):
    for a in comp.get("assumptions") or []:
        if str(a.get("name", "")).startswith(prefix):
            return a
    return None


def _blocked_text(analysis):
    """analysis.blocked is a list of comparison ids; details live in the comparison."""
    ids = analysis.get("blocked") or []
    parts = []
    for comp in analysis.get("comparisons") or []:
        if comp.get("id") in ids and comp.get("status") == "blocked":
            detail = (comp.get("conclusion") or "")
            codes = [b.get("code") for b in comp.get("blocking") or []]
            parts.append("%s: %s (%s)" % (comp.get("id"), detail, ",".join(codes)))
    return "; ".join(parts) if parts else ", ".join(str(x) for x in ids)


def _method_misuse(comp):
    """Parametric method chosen although its normality gate was rejected."""
    method = (comp.get("method") or {}).get("name")
    if method not in PARAMETRIC_TESTS:
        return None
    for a in comp.get("assumptions") or []:
        name = str(a.get("name", ""))
        if name.startswith("normality") and a.get("verdict") in ("rejected", "skewed"):
            return "%s is parametric but %s was %s (p=%s)" % (
                method, name, a.get("verdict"), common.fmt_p(a.get("p")))
    return None


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------
def check_case(report, analysis, expected, case):
    rep = report
    want_id = expected.get("case_id") if expected else case.get("case_id")
    rep.add("case_id matches input", analysis.get("challenge_id") == want_id,
            "%r vs %r" % (analysis.get("challenge_id"), want_id))
    want_status = expected.get("status", "ok") if expected else "ok"
    rep.add("analysis status", analysis.get("status") == want_status,
            "status=%r" % analysis.get("status"))
    rep.add("no runtime errors", not analysis.get("errors"),
            analysis.get("errors") or "none")
    rep.add("no blocked comparisons", not analysis.get("blocked"),
            _blocked_text(analysis) or "none")
    alpha = analysis.get("alpha")
    exp_alpha = expected.get("alpha") if expected else None
    rep.add("alpha", alpha is not None and abs(alpha - (exp_alpha if exp_alpha is not None else 0.05)) < 1e-12,
            "alpha=%r" % alpha)


def check_coverage(report, analysis, expected):
    comps = analysis.get("comparisons") or []
    if expected is None:
        report.add("expected results supplied", True,
                   "no expected.json: internal consistency only", skipped=True)
        report.add("number of comparisons", True, "%d comparison(s) present" % len(comps),
                   skipped=True)
        return
    exp_comps = expected.get("comparisons") or []
    ids = [c.get("id") for c in comps if c.get("status") == "ok"]
    exp_ids = [c.get("id") for c in exp_comps]
    report.add("comparisons present", ids == exp_ids, "got %r expected %r" % (ids, exp_ids))
    n_exp = expected.get("n_comparisons")
    report.add("number of comparisons", n_exp is None or len(comps) == n_exp,
               "got %d expected %r" % (len(comps), n_exp))


def check_comparison(report, comp, exp, alpha, expect_figure=True):
    cid = (exp or {}).get("id") or (comp or {}).get("id")
    prefix = "cmp[%s]" % cid
    if comp is None:
        report.add(prefix + " present", False, "comparison missing from analysis.json")
        return
    rep = report
    rep.add(prefix + " status", comp.get("status") == "ok", comp.get("status"))
    if comp.get("status") != "ok":
        return

    method = (comp.get("method") or {}).get("name")
    if exp and exp.get("method") is not None:
        rep.add(prefix + " method", method == exp.get("method"),
                "%r vs expected %r" % (method, exp.get("method")))
    misuse = _method_misuse(comp)
    rep.add(prefix + " method fits assumptions", misuse is None, misuse or "ok")

    res = comp.get("result") or {}
    p = comp.get("p_value") if comp.get("p_value") is not None else res.get("p")
    rep.add(prefix + " p in range", p is not None and 0.0 <= p <= 1.0, p)
    if exp and exp.get("p") is not None:
        rep.add(prefix + " p matches expected",
                _p_close(p, exp["p"], expected_tol(exp)),
                "p=%.6g expected=%.6g" % (p, exp["p"]))

    decision = comp.get("decision") or {}
    reject = decision.get("reject")
    if exp and exp.get("reject") is not None:
        rep.add(prefix + " decision matches expectation", reject == exp["reject"],
                "reject=%r expected=%r" % (reject, exp["reject"]))
    if p is not None and alpha:
        rep.add(prefix + " decision consistent with p",
                reject == (p < alpha), "reject=%r, p=%s, alpha=%s" % (reject, p, alpha))
    p_adj = decision.get("p_adjusted")
    rep.add(prefix + " adjusted p present", p_adj is not None, p_adj)
    if exp and exp.get("p_adjusted") is not None:
        rep.add(prefix + " adjusted p matches expected",
                _p_close(p_adj, exp["p_adjusted"], expected_tol(exp)),
                "p_adj=%.6g expected=%.6g" % (p_adj, exp["p_adjusted"]))
    if p_adj is not None and alpha:
        rep.add(prefix + " adjusted decision consistent",
                decision.get("reject_adjusted") == (p_adj < alpha),
                "reject_adj=%r p_adj=%s" % (decision.get("reject_adjusted"), p_adj))

    if exp and exp.get("direction") is not None:
        rep.add(prefix + " direction", decision.get("direction") == exp["direction"],
                "%r vs expected %r" % (decision.get("direction"), exp["direction"]))

    effect = comp.get("effect") or {}
    if exp and exp.get("effect_name"):
        rep.add(prefix + " effect size", effect.get("name") == exp["effect_name"],
                "%r vs expected %r" % (effect.get("name"), exp["effect_name"]))
    if exp and exp.get("effect_magnitude"):
        rep.add(prefix + " effect magnitude", effect.get("magnitude") == exp["effect_magnitude"],
                "%r vs expected %r" % (effect.get("magnitude"), exp["effect_magnitude"]))

    conclusion = str(comp.get("conclusion") or "")
    for phrase in (exp.get("conclusion_contains") if exp else None) or []:
        rep.add(prefix + " conclusion mentions %r" % phrase, phrase.lower() in conclusion.lower(),
                conclusion[:160])

    # evidence trail
    data = comp.get("data") or {}
    rep.add(prefix + " sample size recorded", data.get("n_used") is not None,
            data.get("n_used"))
    if exp and exp.get("n_used") is not None:
        rep.add(prefix + " sample size matches expected", data.get("n_used") == exp["n_used"],
                "n=%r expected=%r" % (data.get("n_used"), exp["n_used"]))
    rep.add(prefix + " assumptions recorded",
            bool(comp.get("assumptions")) and all(a.get("name") and a.get("verdict")
                                                  for a in comp["assumptions"]),
            "%d assumption check(s)" % len(comp.get("assumptions") or []))
    rep.add(prefix + " statistic recorded", res.get("statistic") is not None,
            res.get("statistic"))
    rep.add(prefix + " p source recorded", bool(comp.get("p_value_source")),
            comp.get("p_value_source"))
    rep.add(prefix + " conclusion non-trivial", len(conclusion) >= 40, len(conclusion))
    rep.add(prefix + " basis recorded", bool(comp.get("basis")), len(comp.get("basis") or []))

    recomputed = _recompute_p(comp)
    if recomputed is None:
        rep.add(prefix + " p recomputed from statistic", True,
                "not closed-form for %r (rank/permutation), skipped" % method, skipped=True)
    else:
        rep.add(prefix + " p recomputed from statistic",
                _p_close(p, recomputed, {"rel": 0.02, "abs": 1e-9}),
                "recorded p=%.6g, recomputed=%.6g" % (p, recomputed))

    ci = (effect.get("ci") or {})
    if effect.get("value") is not None and ci.get("low") is not None:
        rep.add(prefix + " CI covers the estimate",
                ci["low"] - 1e-12 <= effect["value"] <= ci["high"] + 1e-12,
                "value=%s ci=[%s, %s]" % (effect["value"], ci["low"], ci["high"]))
    files = comp.get("files") or {}
    rep.add(prefix + " table artifact exists", files.get("table") is not None,
            files.get("table"))
    if expect_figure:
        rep.add(prefix + " figure artifact exists", files.get("figure") is not None,
                files.get("figure"))
    else:
        rep.add(prefix + " figure artifact exists", True,
                "figures disabled for this run", skipped=True)


def expected_tol(exp):
    return exp.get("p_tolerance") or {"rel": 0.01, "abs": 1e-9}


def check_globals(report, analysis, expected):
    comps = analysis.get("comparisons") or []
    ok = [c for c in comps if c.get("status") == "ok"]
    n_sig = len([c for c in ok if (c.get("decision") or {}).get("reject")])
    summary = analysis.get("summary") or {}
    report.add("summary n_comparisons", summary.get("n_comparisons") == len(comps),
               "summary=%r actual=%d" % (summary.get("n_comparisons"), len(comps)))
    report.add("summary n_significant", summary.get("n_significant") == n_sig,
               "summary=%r actual=%d" % (summary.get("n_significant"), n_sig))
    exp_sig = expected.get("n_significant") if expected else None
    report.add("n_significant", exp_sig is None or n_sig == exp_sig,
               "got %d expected %r" % (n_sig, exp_sig))

    corr = analysis.get("correction") or {}
    if len(ok) > 1:
        report.add("family correction present",
                   corr.get("method") == "holm" and bool(corr.get("family")),
                   corr)
        report.add("family covers all run tests", len(corr.get("family") or []) == len(ok),
                   "family=%d tests=%d" % (len(corr.get("family") or []), len(ok)))
    else:
        report.add("no family correction needed", True, "single comparison", skipped=True)

    bad_numbers = _walk_finite(analysis)
    report.add("no NaN/Inf in analysis", not bad_numbers, bad_numbers[:5] or "none")


def check_artifacts(report, analysis, out_dir):
    missing = []
    for comp in analysis.get("comparisons") or []:
        for key in ("table", "figure"):
            rel = (comp.get("files") or {}).get(key)
            if rel and not _rel_exists(out_dir, rel):
                missing.append(rel)
    report.add("artifacts on disk", not missing, missing[:5] or "none")


def _artifact_inventory(analysis, out_dir):
    files = []
    for comp in analysis.get("comparisons") or []:
        for key in ("table", "figure"):
            rel = (comp.get("files") or {}).get(key)
            if rel:
                path = os.path.join(out_dir, rel.replace("/", os.sep))
                files.append({"path": rel, "bytes": os.path.getsize(path) if os.path.isfile(path) else 0})
    return files


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def build_parser():
    parser = argparse.ArgumentParser(
        description="Validate analysis.json: methods, p values, decisions, evidence trail.",
        epilog="Exit codes: 0 all checks pass, 1 failed checks, 2 bad input.")
    parser.add_argument("--input", required=True, help="case directory (case.json, data/)")
    parser.add_argument("--work", required=True, help="work directory containing analysis.json")
    parser.add_argument("--output", required=True, help="output directory of the run (tables/figures)")
    parser.add_argument("--expected", default=None,
                        help="expected results JSON (default: <input>/expected.json)")
    parser.add_argument("--analysis", default=None,
                        help="analysis.json path (default: output/analysis.json, then work/analysis.json)")
    parser.add_argument("--alpha", type=float, default=None,
                        help="accepted for interface compatibility; alpha is read from analysis.json")
    parser.add_argument("--seed", type=int, default=None,
                        help="accepted for interface compatibility; unused")
    parser.add_argument("--quiet", action="store_true", help="only print the final summary line")
    return parser


def run(args):
    inp, work, out_dir = common.prepare(args)
    analysis_path = args.analysis or _find_analysis(work, out_dir)
    if args.expected:
        expected_path = args.expected
        if not os.path.isfile(expected_path):
            sys.stderr.write("error: missing file %s\n" % expected_path)
            return 2
    else:
        candidate = os.path.join(inp, "expected.json")
        expected_path = candidate if os.path.isfile(candidate) else None
    if not os.path.isfile(analysis_path):
        sys.stderr.write("error: missing file %s\n" % analysis_path)
        return 2
    try:
        analysis = _load_json(analysis_path)
        expected = _load_json(expected_path) if expected_path else None
        case = common.load_case(inp)
    except Exception as exc:  # noqa: BLE001 - bad input
        sys.stderr.write("error: cannot read inputs: %s\n" % exc)
        return 2

    report = Report()
    check_case(report, analysis, expected, case)
    check_coverage(report, analysis, expected)
    by_id = {c.get("id"): c for c in analysis.get("comparisons") or []}
    alpha = analysis.get("alpha")
    comparisons = (expected.get("comparisons") if expected else None) or [
        {"id": c.get("id")} for c in analysis.get("comparisons") or []
        if c.get("status") == "ok"]
    expect_figure = (analysis.get("options") or {}).get("figures", True)
    for exp in comparisons:
        check_comparison(report, by_id.get(exp.get("id")), exp, alpha, expect_figure)
    check_globals(report, analysis, expected)
    check_artifacts(report, analysis, out_dir)

    result = {
        "schema_version": "checks.v1",
        "generated_at": common.now_iso(),
        "case_id": (expected or {}).get("case_id") or case.get("case_id"),
        "analysis_status": analysis.get("status"),
        "expected_path": os.path.basename(expected_path) if expected_path else None,
        "summary": report.summary(),
        "checks": report.checks,
        "failed": [c for c in report.checks if c["status"] == "fail"],
        "artifacts": _artifact_inventory(analysis, out_dir),
    }
    common.write_json(os.path.join(work, "checks.json"), result)

    lines = ["# Validation report", "",
             "Case: `%s`  |  analysis status: `%s`  |  checks: %d  |  failed: %d"
             % (result["case_id"], result["analysis_status"],
                result["summary"]["n_checks"], result["summary"]["n_failed"]), ""]
    for c in report.checks:
        mark = {"pass": "PASS", "fail": "FAIL", "skip": "SKIP"}[c["status"]]
        lines.append("- **%s** `%s` %s" % (mark, c["name"], c["detail"]))
    lines.append("")
    common.write_text(os.path.join(out_dir, "check_report.md"), "\n".join(lines))

    if not args.quiet:
        for c in report.checks:
            if c["status"] == "fail":
                print("FAIL %s: %s" % (c["name"], c["detail"]))
    print("checks: %d passed, %d failed (%d skipped)"
          % (len(report.checks) - len(report.failures()) - len([c for c in report.checks if c["status"] == "skip"]),
             len(report.failures()),
             len([c for c in report.checks if c["status"] == "skip"])))
    return 0 if report.passed() else 1


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - top-level guard
        sys.stderr.write("check_analysis failed: %s: %s\n" % (type(exc).__name__, exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
