#!/usr/bin/env python3
"""verify.py — Step 4: independent recomputation + consistency checks.

Deliberately does NOT import statlib for the recomputation path: means, SDs,
medians and the Welch t statistic are recomputed with the `statistics` module
and plain arithmetic from cleaned.csv, then compared with analysis.json.
Also checks structural invariants that a correct analysis must satisfy:
  * p-values in [0,1]; adjusted p >= raw p (Holm/BH/Bonferroni);
  * CIs contain their point estimate and are ordered;
  * group ns sum to the analysis n; descriptives n + missing = rows;
  * result.json carries case_id/status/sources/uncertainty/limitations;
  * report.md exists and mentions each compared value;
  * no NaN/Infinity tokens in JSON outputs.
Exit code 0 = all checks pass; 1 = failures listed (never silently passed).

Usage:
  python3 verify.py --data cleaned.csv --analysis analysis.json \
      --result result.json --report report.md [--out verification.json]
"""
import argparse
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio

TOL = 1e-6


def close(a, b, tol=TOL):
    if a is None or b is None:
        return a is b
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True, help="cleaned.csv used for analysis")
    ap.add_argument("--analysis", required=True)
    ap.add_argument("--result", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    columns, rows, _ = dataio.load_table(args.data)
    with open(args.analysis, encoding="utf-8") as f:
        raw_text = f.read()
    analysis = json.loads(raw_text)
    check("analysis_json_no_nan_infinity",
          "NaN" not in raw_text and "Infinity" not in raw_text)
    check("analysis_n_rows_matches_data", analysis.get("n_rows") == len(rows),
          f"analysis n_rows={analysis.get('n_rows')} vs data rows={len(rows)}")

    def col_values(col, group_col=None, group=None):
        vals = []
        for r in rows:
            if group_col and str(r.get(group_col)).strip() != str(group):
                continue
            v, status = dataio.coerce_number(r.get(col))
            if status == "ok":
                vals.append(v)
        return vals

    # descriptives recomputation
    for col, entry in analysis.get("descriptives", {}).items():
        vals = col_values(col)
        o = entry["overall"]
        if not vals:
            continue
        check(f"desc_{col}_n", o["n"] == len(vals), f"{o['n']} vs {len(vals)}")
        check(f"desc_{col}_mean", close(o["mean"], statistics.fmean(vals)),
              f"{o['mean']} vs {statistics.fmean(vals)}")
        if len(vals) > 1:
            check(f"desc_{col}_sd", close(o["sd_ddof1"], statistics.stdev(vals)),
                  f"{o['sd_ddof1']} vs {statistics.stdev(vals)}")
        check(f"desc_{col}_median", close(o["median"], statistics.median(vals)),
              f"{o['median']} vs {statistics.median(vals)}")
        check(f"desc_{col}_n_plus_missing",
              o["n"] + entry["n_missing"] + entry["n_coercion_failed"] == len(rows))

    # comparisons: recompute Welch t / group stats independently
    for comp in analysis.get("comparisons", []):
        value = comp.get("value")
        prim = comp.get("primary") or {}
        p = prim.get("p_value")
        if p is not None:
            check(f"comp_{value}_p_in_range", 0.0 <= p <= 1.0, f"p={p}")
        for method, adj in (comp.get("p_adjusted_across_comparisons_family")
                            or {}).items():
            if p is not None and adj is not None:
                check(f"comp_{value}_adj_{method}_ge_raw", adj + 1e-12 >= p,
                      f"adj={adj} raw={p}")
        ci = prim.get("diff_ci")
        if ci and prim.get("mean_diff_a_minus_b") is not None:
            check(f"comp_{value}_ci_contains_estimate",
                  ci[0] <= prim["mean_diff_a_minus_b"] <= ci[1] and ci[0] <= ci[1])
        if comp.get("design") == "independent_two_group" and comp.get("group_column"):
            a = col_values(value, comp["group_column"], comp["group_a"])
            b = col_values(value, comp["group_column"], comp["group_b"])
            check(f"comp_{value}_group_ns",
                  len(a) == comp["n_a"] and len(b) == comp["n_b"],
                  f"{len(a)}/{len(b)} vs {comp['n_a']}/{comp['n_b']}")
            if len(a) > 1 and len(b) > 1 and prim.get("test", "").startswith("welch"):
                ma, mb = statistics.fmean(a), statistics.fmean(b)
                va, vb = statistics.variance(a), statistics.variance(b)
                t = (ma - mb) / math.sqrt(va / len(a) + vb / len(b))
                check(f"comp_{value}_welch_t_recomputed",
                      close(prim["statistic_t"], t, 1e-9),
                      f"{prim['statistic_t']} vs {t}")
                check(f"comp_{value}_mean_diff_recomputed",
                      close(prim["mean_diff_a_minus_b"], ma - mb, 1e-9))
        if comp.get("design") == "independent_k_group":
            total = sum(comp["n_per_group"].values())
            miss = (comp.get("missing_info") or {})
            accounted = total + sum(miss.get("n_missing_value_by_group", {}).values()) \
                + miss.get("n_missing_group_label", 0)
            check(f"comp_{value}_k_group_n_accounting", accounted == len(rows),
                  f"{accounted} vs {len(rows)}")
            for pair in comp.get("pairwise_followups", {}).get("pairs", []):
                raw = pair["mann_whitney"].get("p_value")
                adj = pair.get("mann_whitney_p_holm_adjusted")
                if raw is not None and adj is not None:
                    check(f"comp_{value}_pair_holm_ge_raw", adj + 1e-12 >= raw)

    for corr in analysis.get("correlations", []):
        prim = corr.get("primary") or {}
        coef = prim.get("r") if prim.get("r") is not None else prim.get("rho")
        if coef is not None:
            check(f"corr_{corr['x']}_{corr['y']}_in_range", -1 <= coef <= 1)
            ci = prim.get("r_ci_fisher_z")
            if ci:
                check(f"corr_{corr['x']}_{corr['y']}_ci_contains",
                      ci[0] <= coef <= ci[1])

    for reg in analysis.get("regressions", []):
        fit = reg.get("primary") or {}
        if fit.get("r_squared") is not None:
            check(f"reg_{reg['y']}_r2_in_range", 0 <= fit["r_squared"] <= 1)
            check(f"reg_{reg['y']}_adj_r2_le_r2",
                  fit["adjusted_r_squared"] <= fit["r_squared"] + 1e-12)
            for c in fit.get("coefficients", []):
                if c.get("ci"):
                    check(f"reg_{reg['y']}_coef_{c['term']}_ci_contains",
                          c["ci"][0] <= c["estimate"] <= c["ci"][1])

    if args.result and os.path.exists(args.result):
        with open(args.result, encoding="utf-8") as f:
            result = json.load(f)
        for field in ("case_id", "status", "sources", "uncertainty", "limitations"):
            check(f"result_has_{field}", field in result and result[field] not in (None, ""))
    elif args.result:
        check("result_exists", False, args.result)

    if args.report and os.path.exists(args.report):
        with open(args.report, encoding="utf-8") as f:
            report = f.read()
        check("report_nonempty", len(report) > 500, f"{len(report)} chars")
        for comp in analysis.get("comparisons", []):
            if comp.get("value"):
                check(f"report_mentions_{comp['value']}", comp["value"] in report)
        check("report_has_limitations_section", "Limitations" in report)
        banned = ["proves that", "证明有效", "no difference between"]
        found = [b for b in banned if b in report]
        check("report_no_overclaim_phrases", not found, f"found {found}")
    elif args.report:
        check("report_exists", False, args.report)

    n_fail = sum(1 for c in checks if not c["pass"])
    verdict = {"verdict": "PASS" if n_fail == 0 else "FAIL",
               "n_checks": len(checks), "n_failed": n_fail, "checks": checks}
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(verdict, f, ensure_ascii=False, indent=2)
    print(f"verify: {verdict['verdict']} ({len(checks) - n_fail}/{len(checks)} checks)")
    for c in checks:
        if not c["pass"]:
            print(f"  FAIL {c['check']}: {c['detail']}")
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
