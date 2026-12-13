#!/usr/bin/env python3
"""analyze.py — Step 2: assumption-checked statistical analysis from an explicit plan.

Usage:
  python3 analyze.py --data cleaned.csv --plan plan.json --out analysis.json
  python3 analyze.py --data cleaned.csv --group species --values a,b,c --out analysis.json
                     (shortcut: descriptives + group comparison per value)

Plan JSON schema (see resources/analysis-plan-template.json):
  alpha, seed, correction ("holm"|"bh"|"bonferroni"),
  descriptives: {"columns": [...], "by_group": "col"|null}
  comparisons:  [{"value": "y", "group": "g"}                 # 2 or k groups, auto
                 {"value": "y", "group": "g", "paired_id": "id"}  # paired
                 {"value": "y", "mu0": 0}]                    # one-sample
  categorical:  [{"row": "a", "col": "b"}]
  correlations: [{"x": "a", "y": "b", "method": "auto|pearson|spearman"}]
  regressions:  [{"y": "strength", "x": ["cement", "age", ...]}]
  proportions:  [{"column": "outcome", "success": "yes", "by_group": "arm"|null}]

Method selection is rule-based and every decision is recorded with its reason
(assumption checks first, then method). The non-chosen family (parametric vs
rank-based) is always run as a sensitivity analysis and concordance reported.
Every primary p-value is also reported with multiple-comparison adjustment
across the comparisons family. Effect size + CI accompany every test.
Missing values: complete-case per analysis, with n and missing counts per
group always reported; missing is never treated as 0.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio
import statlib as S

VERSION = "1.0.0"


def numeric_column(rows, col):
    """Return (values, n_missing, n_coercion_failed) aligned to rows (None=missing)."""
    vals, n_miss, n_fail = [], 0, 0
    for r in rows:
        v, status = dataio.coerce_number(r.get(col))
        if status == "ok":
            vals.append(v)
        else:
            vals.append(None)
            if status == "missing":
                n_miss += 1
            else:
                n_fail += 1
    return vals, n_miss, n_fail


def group_values(rows, value_col, group_col):
    vals, n_miss, n_fail = numeric_column(rows, value_col)
    groups, missing_by_group, n_no_group = {}, {}, 0
    for r, v in zip(rows, vals):
        g = r.get(group_col)
        if dataio.is_missing(g):
            n_no_group += 1
            continue
        g = str(g).strip()
        if v is None:
            missing_by_group[g] = missing_by_group.get(g, 0) + 1
        else:
            groups.setdefault(g, []).append(v)
    return groups, {"n_missing_value_total": n_miss, "n_coercion_failed": n_fail,
                    "n_missing_group_label": n_no_group,
                    "n_missing_value_by_group": missing_by_group}


def fmt_p(p):
    if p is None:
        return None
    return p


def compare_two(name_a, a, name_b, b, alpha, paired=False, seed=20261211):
    """Assumption checks -> primary method + sensitivity method."""
    out = {"design": "paired" if paired else "independent_two_group",
           "group_a": name_a, "group_b": name_b, "n_a": len(a), "n_b": len(b),
           "descriptives": {name_a: S.describe(a, alpha), name_b: S.describe(b, alpha)}}
    if len(a) < 3 or len(b) < 3:
        out["status"] = "insufficient_data"
        out["limitation"] = (f"n_a={len(a)}, n_b={len(b)}: at least one group has n<3; "
                             "no inferential test is defensible — descriptives only")
        out["primary"] = None
        return out
    if paired:
        diffs = [x - y for x, y in zip(a, b)]
        out["differences_descriptives"] = S.describe(diffs, alpha)
        norm = S.normality_assessment(diffs, alpha)
        out["assumption_checks"] = {"normality_of_differences": norm,
                                    "note": "paired design: normality is assessed on the "
                                            "within-pair differences, not on each arm"}
        zero_var = S.sd(diffs) == 0
        if zero_var:
            out["status"] = "degenerate"
            out["limitation"] = "all paired differences identical (SD=0); t undefined"
            out["primary"] = S.wilcoxon_signed_rank(a, b)
            out["method_rationale"] = ["SD of differences = 0 -> signed-rank only"]
            return out
        if norm["verdict"] == "approximately_normal":
            primary, sens = S.t_test_paired(a, b, alpha), S.wilcoxon_signed_rank(a, b)
            rationale = ["differences approximately normal -> paired t primary; "
                         "Wilcoxon signed-rank as sensitivity"]
        else:
            primary, sens = S.wilcoxon_signed_rank(a, b), S.t_test_paired(a, b, alpha)
            rationale = [f"differences verdict '{norm['verdict']}' "
                         f"({'; '.join(norm['reasons'])}) -> Wilcoxon signed-rank primary; "
                         "paired t as sensitivity"]
    else:
        norm_a, norm_b = S.normality_assessment(a, alpha), S.normality_assessment(b, alpha)
        lev = S.levene([a, b], center="median")
        var_ratio = (max(S.variance(a), S.variance(b)) /
                     min(S.variance(a), S.variance(b))) if min(S.variance(a), S.variance(b)) > 0 else None
        out["assumption_checks"] = {
            f"normality_{name_a}": norm_a, f"normality_{name_b}": norm_b,
            "variance_homogeneity_brown_forsythe": lev,
            "variance_ratio_larger_over_smaller": var_ratio,
            "note": "Welch t does not assume equal variances and is the default "
                    "parametric choice; Student t is reported only inside sensitivity "
                    "when variances look homogeneous"}
        both_normal = norm_a["verdict"] == norm_b["verdict"] == "approximately_normal"
        small = min(len(a), len(b)) < 15
        if S.sd(a) == 0 and S.sd(b) == 0:
            out["status"] = "degenerate"
            out["limitation"] = "both groups have zero variance; no test is meaningful"
            out["primary"] = None
            return out
        if both_normal:
            primary = S.t_test_ind(a, b, equal_var=False, alpha=alpha)
            sens = S.mann_whitney(a, b, alpha)
            rationale = ["both groups approximately normal -> Welch t primary "
                         "(robust to unequal variances); Mann-Whitney U as sensitivity"]
        elif small:
            primary = S.mann_whitney(a, b, alpha)
            sens = S.t_test_ind(a, b, equal_var=False, alpha=alpha)
            rationale = [f"normality not established (a: {norm_a['verdict']}, "
                         f"b: {norm_b['verdict']}) and min n={min(len(a), len(b))}<15, so the "
                         "central limit theorem cannot be leaned on -> Mann-Whitney U "
                         "primary; Welch t as sensitivity"]
        else:
            primary = S.t_test_ind(a, b, equal_var=False, alpha=alpha)
            sens = S.mann_whitney(a, b, alpha)
            rationale = [f"normality verdicts a: {norm_a['verdict']}, b: {norm_b['verdict']}, "
                         f"but min n={min(len(a), len(b))}>=15; Welch t on means remains "
                         "interpretable via CLT and targets the mean difference — kept "
                         "primary WITH Mann-Whitney sensitivity; if the two disagree, "
                         "trust the rank result and investigate skew/outliers"]
        # bootstrap CI for median difference (distribution-free location estimate)
        out["median_difference_bootstrap"] = S.bootstrap_diff_ci(
            a, b, stat_fn=S.median, n_boot=2000, alpha=alpha, seed=seed)
        d = S.cohens_d(a, b).get("cohens_d")
        if d is not None:
            out["precision_context"] = S.power_two_sample_t(d, len(a), len(b), alpha)
    out["primary"] = primary
    out["sensitivity"] = sens
    out["method_rationale"] = rationale
    p1, p2 = primary.get("p_value"), sens.get("p_value")
    if p1 is not None and p2 is not None:
        out["sensitivity_concordance"] = {
            "primary_significant_at_alpha": p1 < alpha,
            "sensitivity_significant_at_alpha": p2 < alpha,
            "agree": (p1 < alpha) == (p2 < alpha),
            "note": "disagreement => conclusion is method-sensitive; report both, "
                    "examine skew/outliers, do not cherry-pick the smaller p"}
    out["status"] = "ok"
    return out


def compare_k(groups, alpha, seed=20261211):
    names = sorted(groups.keys())
    gs = [groups[n] for n in names]
    out = {"design": "independent_k_group", "groups": names,
           "n_per_group": {n: len(groups[n]) for n in names},
           "descriptives": {n: S.describe(groups[n], alpha) for n in names}}
    if any(len(g) < 3 for g in gs):
        out["status"] = "insufficient_data"
        out["limitation"] = "at least one group n<3; omnibus test not defensible"
        out["primary"] = None
        return out
    norms = {n: S.normality_assessment(groups[n], alpha) for n in names}
    lev = S.levene(gs, center="median")
    out["assumption_checks"] = {"normality_by_group": norms,
                                "variance_homogeneity_brown_forsythe": lev}
    all_normal = all(v["verdict"] == "approximately_normal" for v in norms.values())
    var_ok = lev["p_value"] is None or lev["p_value"] >= alpha
    if all_normal and var_ok:
        primary, sens = S.one_way_anova(gs, alpha), S.kruskal_wallis(gs)
        rationale = ["all groups approximately normal and Brown-Forsythe does not reject "
                     "equal variances -> one-way ANOVA primary; Kruskal-Wallis sensitivity"]
    elif all_normal and not var_ok:
        primary, sens = S.kruskal_wallis(gs), S.one_way_anova(gs, alpha)
        rationale = [f"normality acceptable but variances heterogeneous "
                     f"(Brown-Forsythe p={lev['p_value']:.4g}) -> Kruskal-Wallis primary "
                     "(Welch ANOVA not implemented; KW is the conservative choice); "
                     "ANOVA as sensitivity"]
    else:
        primary, sens = S.kruskal_wallis(gs), S.one_way_anova(gs, alpha)
        bad = [n for n in names if norms[n]["verdict"] != "approximately_normal"]
        rationale = [f"normality not established for {bad} -> Kruskal-Wallis primary; "
                     "ANOVA as sensitivity"]
    out["primary"], out["sensitivity"] = primary, sens
    out["method_rationale"] = rationale
    # pairwise follow-ups with Holm correction (only interpreted if omnibus noted)
    pairs = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = groups[names[i]], groups[names[j]]
            mw = S.mann_whitney(a, b, alpha)
            wt = S.t_test_ind(a, b, equal_var=False, alpha=alpha)
            pairs.append({"pair": [names[i], names[j]], "n": [len(a), len(b)],
                          "mann_whitney": mw, "welch_t": wt,
                          "median_diff": S.median(a) - S.median(b),
                          "mean_diff": S.mean(a) - S.mean(b)})
    raw = [p["mann_whitney"].get("p_value") for p in pairs]
    for p, adj in zip(pairs, S.adjust_pvalues(raw, "holm")):
        p["mann_whitney_p_holm_adjusted"] = adj
    raw_t = [p["welch_t"].get("p_value") for p in pairs]
    for p, adj in zip(pairs, S.adjust_pvalues(raw_t, "holm")):
        p["welch_t_p_holm_adjusted"] = adj
    out["pairwise_followups"] = {
        "pairs": pairs, "correction": "holm within this value's pairwise family",
        "note": "pairwise p-values are Holm-adjusted; unadjusted values remain visible "
                "inside each test object. Interpret pairwise claims in light of the "
                "omnibus result."}
    out["status"] = "ok"
    return out


def run_plan(rows, columns, plan):
    alpha = plan.get("alpha", 0.05)
    seed = plan.get("seed", 20261211)
    correction = plan.get("correction", "holm")
    result = {"alpha": alpha, "seed": seed, "correction_family_method": correction,
              "n_rows": len(rows), "columns": columns,
              "missing_policy": "complete-case per analysis; n and missing counts "
                                "reported; missing never treated as 0",
              "descriptives": {}, "comparisons": [], "categorical": [],
              "correlations": [], "regressions": [], "proportions": [],
              "limitations": []}

    desc = plan.get("descriptives") or {}
    desc_cols = desc.get("columns") or []
    if desc_cols == "all_numeric":
        desc_cols = [c for c in columns
                     if dataio.column_profile(rows, c)["inferred_kind"].startswith("numeric")]
    by_group = desc.get("by_group")
    for col in desc_cols:
        vals, n_miss, n_fail = numeric_column(rows, col)
        present = [v for v in vals if v is not None]
        entry = {"overall": S.describe(present, alpha),
                 "n_missing": n_miss, "n_coercion_failed": n_fail,
                 "outliers_flagged": S.outliers(present)}
        if by_group:
            groups, miss_info = group_values(rows, col, by_group)
            entry["by_group"] = {g: S.describe(v, alpha) for g, v in sorted(groups.items())}
            entry["missing_info"] = miss_info
        result["descriptives"][col] = entry

    primary_ps, primary_refs = [], []
    for comp in plan.get("comparisons", []):
        value = comp["value"]
        if "mu0" in comp and "group" not in comp:
            vals, n_miss, n_fail = numeric_column(rows, value)
            present = [v for v in vals if v is not None]
            norm = S.normality_assessment(present, alpha) if len(present) >= 3 else None
            entry = {"value": value, "design": "one_sample", "mu0": comp["mu0"],
                     "n": len(present), "n_missing": n_miss,
                     "descriptives": S.describe(present, alpha),
                     "assumption_checks": {"normality": norm},
                     "primary": S.t_test_1samp(present, comp["mu0"], alpha),
                     "method_rationale": ["one-sample t vs stated mu0; if normality "
                                          "verdict is poor and n small, treat p as "
                                          "approximate and lean on the CI/bootstrap"],
                     "status": "ok" if len(present) >= 3 else "insufficient_data"}
            if len(present) >= 3:
                entry["median_bootstrap"] = S.bootstrap_ci(present, S.median, seed=seed)
        elif comp.get("paired_id"):
            # pivot: one row per (id, group); exactly 2 groups required
            pid, grp = comp["paired_id"], comp["group"]
            vals, _, _ = numeric_column(rows, value)
            by_id = {}
            for r, v in zip(rows, vals):
                if dataio.is_missing(r.get(pid)) or dataio.is_missing(r.get(grp)) or v is None:
                    continue
                by_id.setdefault(str(r.get(pid)).strip(), {})[str(r.get(grp)).strip()] = v
            group_names = sorted({g for d in by_id.values() for g in d})
            if len(group_names) != 2:
                entry = {"value": value, "design": "paired", "status": "invalid_design",
                         "limitation": f"paired design needs exactly 2 conditions, "
                                       f"found {group_names}"}
                result["comparisons"].append(entry)
                continue
            pairs = [(d[group_names[0]], d[group_names[1]])
                     for d in by_id.values() if len(d) == 2]
            n_incomplete = len(by_id) - len(pairs)
            entry = compare_two(group_names[0], [p[0] for p in pairs],
                                group_names[1], [p[1] for p in pairs],
                                alpha, paired=True, seed=seed)
            entry.update({"value": value, "paired_id_column": pid,
                          "n_complete_pairs": len(pairs),
                          "n_ids_dropped_incomplete_pair": n_incomplete,
                          "note": "ids without both conditions are excluded from the "
                                  "paired test and counted here, never imputed"})
        else:
            groups, miss_info = group_values(rows, value, comp["group"])
            names = sorted(groups.keys())
            if len(names) == 2:
                entry = compare_two(names[0], groups[names[0]], names[1],
                                    groups[names[1]], alpha, seed=seed)
            elif len(names) > 2:
                entry = compare_k(groups, alpha, seed=seed)
            else:
                entry = {"status": "invalid_design",
                         "limitation": f"group column '{comp['group']}' yields "
                                       f"{len(names)} non-empty group(s) for '{value}'"}
            entry.update({"value": value, "group_column": comp["group"],
                          "missing_info": miss_info})
        result["comparisons"].append(entry)
        prim = entry.get("primary") or {}
        if prim.get("p_value") is not None:
            primary_ps.append(prim["p_value"])
            primary_refs.append(entry)

    if primary_ps:
        for method in ("holm", "bh", "bonferroni"):
            for entry, adj in zip(primary_refs, S.adjust_pvalues(primary_ps, method)):
                entry.setdefault("p_adjusted_across_comparisons_family", {})[method] = adj
        result["multiplicity"] = {
            "family": "primary test of each planned comparison",
            "family_size": len(primary_ps), "headline_method": correction,
            "note": "raw p, Holm (FWER), BH (FDR) and Bonferroni are all reported; "
                    "headline claims use the headline method. Choosing the correction "
                    "after seeing p-values would invalidate it — it is fixed in the plan."}

    for cat in plan.get("categorical", []):
        rcol, ccol = cat["row"], cat["col"]
        pairs = [(str(r.get(rcol)).strip(), str(r.get(ccol)).strip()) for r in rows
                 if not dataio.is_missing(r.get(rcol)) and not dataio.is_missing(r.get(ccol))]
        rlevels = sorted({p[0] for p in pairs})
        clevels = sorted({p[1] for p in pairs})
        table = [[sum(1 for p in pairs if p == (rl, cl)) for cl in clevels]
                 for rl in rlevels]
        entry = {"row_column": rcol, "col_column": ccol, "row_levels": rlevels,
                 "col_levels": clevels, "n_used": len(pairs),
                 "n_excluded_missing": len(rows) - len(pairs),
                 "row_proportions": {rl: {cl: (table[i][j] / sum(table[i])
                                                if sum(table[i]) else None)
                                          for j, cl in enumerate(clevels)}
                                     for i, rl in enumerate(rlevels)}}
        if len(rlevels) >= 2 and len(clevels) >= 2:
            entry["primary"] = S.chi_square_independence(table, alpha)
            entry["method_rationale"] = [
                "chi-square test of independence; Fisher exact added for 2x2 and "
                "preferred when any expected count <5"]
            entry["status"] = "ok"
        else:
            entry["status"] = "invalid_design"
            entry["limitation"] = "need >=2 levels on each variable"
        result["categorical"].append(entry)

    for corr in plan.get("correlations", []):
        xv, _, _ = numeric_column(rows, corr["x"])
        yv, _, _ = numeric_column(rows, corr["y"])
        pairs = [(a, b) for a, b in zip(xv, yv) if a is not None and b is not None]
        xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
        entry = {"x": corr["x"], "y": corr["y"], "n_pairs": len(pairs),
                 "n_excluded_missing_either": len(rows) - len(pairs)}
        if len(pairs) >= 4:
            pear, spear = S.pearson(xs, ys, alpha), S.spearman(xs, ys, alpha)
            method = corr.get("method", "auto")
            nx = S.normality_assessment(xs, alpha)
            ny = S.normality_assessment(ys, alpha)
            if method == "pearson":
                primary, rationale = pear, ["Pearson requested in plan"]
            elif method == "spearman":
                primary, rationale = spear, ["Spearman requested in plan"]
            elif nx["verdict"] == ny["verdict"] == "approximately_normal":
                primary = pear
                rationale = ["both variables approximately normal -> Pearson primary; "
                             "Spearman sensitivity"]
            else:
                primary = spear
                rationale = [f"normality x: {nx['verdict']}, y: {ny['verdict']} -> "
                             "Spearman (rank, monotone) primary; Pearson sensitivity. "
                             "Inspect scatter: Spearman does not capture non-monotone "
                             "structure either"]
            entry.update({"primary": primary,
                          "sensitivity": spear if primary is pear else pear,
                          "assumption_checks": {"normality_x": nx, "normality_y": ny},
                          "method_rationale": rationale, "status": "ok",
                          "interpretation_guardrail": "correlation is not causation; "
                          "report r/rho with CI, not p alone"})
        else:
            entry["status"] = "insufficient_data"
            entry["limitation"] = f"only {len(pairs)} complete pairs"
        result["correlations"].append(entry)

    for reg in plan.get("regressions", []):
        yv, _, _ = numeric_column(rows, reg["y"])
        xcols = {name: numeric_column(rows, name)[0] for name in reg["x"]}
        keep = [i for i in range(len(rows))
                if yv[i] is not None and all(xcols[n][i] is not None for n in reg["x"])]
        y = [yv[i] for i in keep]
        X = [[xcols[n][i] for i in keep] for n in reg["x"]]
        entry = {"y": reg["y"], "x": reg["x"], "n_used": len(keep),
                 "n_excluded_missing": len(rows) - len(keep)}
        if len(keep) > len(reg["x"]) + 2:
            fit = S.ols_regression(y, X, reg["x"], alpha)
            fitted, resid = fit.pop("fitted", None), fit.pop("residuals", None)
            entry["primary"] = fit
            entry["residual_summary"] = S.describe(resid, alpha) if resid else None
            entry["status"] = "ok" if fit.get("coefficients") else "fit_failed"
            entry["method_rationale"] = [
                "OLS with intercept; coefficients reported with SE/CI/p, R2 and "
                "adjusted R2, VIF for collinearity, residual normality and a "
                "heteroscedasticity screen; associations, not causal effects"]
            if fitted is not None:
                entry["_fitted"] = fitted
                entry["_residuals"] = resid
                entry["_y_used"] = y
        else:
            entry["status"] = "insufficient_data"
            entry["limitation"] = "too few complete rows for the requested predictors"
        result["regressions"].append(entry)

    for prop in plan.get("proportions", []):
        col, success = prop["column"], str(prop["success"])
        entry = {"column": col, "success_value": success}
        if prop.get("by_group"):
            groups = {}
            for r in rows:
                if dataio.is_missing(r.get(col)) or dataio.is_missing(r.get(prop["by_group"])):
                    continue
                g = str(r.get(prop["by_group"])).strip()
                k, n = groups.get(g, (0, 0))
                groups[g] = (k + (str(r.get(col)).strip() == success), n + 1)
            entry["by_group"] = {g: S.proportion_ci(k, n, alpha)
                                 for g, (k, n) in sorted(groups.items())}
            names = sorted(groups)
            if len(names) == 2:
                (k1, n1), (k2, n2) = groups[names[0]], groups[names[1]]
                entry["two_group_table"] = [[k1, n1 - k1], [k2, n2 - k2]]
                entry["group_order"] = names
                entry["primary"] = S.chi_square_independence(entry["two_group_table"], alpha)
                entry["risk_difference"] = {
                    "estimate": k1 / n1 - k2 / n2,
                    "note": f"p({names[0]}) - p({names[1]}); judge practical size here, "
                            "not from p alone"}
        else:
            vals = [str(r.get(col)).strip() for r in rows if not dataio.is_missing(r.get(col))]
            entry["overall"] = S.proportion_ci(sum(v == success for v in vals),
                                               len(vals), alpha)
        entry["status"] = "ok"
        result["proportions"].append(entry)

    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True)
    ap.add_argument("--plan", default=None, help="analysis plan JSON")
    ap.add_argument("--group", default=None, help="shortcut: grouping column")
    ap.add_argument("--values", default=None, help="shortcut: comma-separated value columns")
    ap.add_argument("--table", default=None)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    columns, rows, info = dataio.load_table(args.data, table=args.table)
    if args.plan:
        with open(args.plan, encoding="utf-8") as f:
            plan = json.load(f)
    elif args.group and args.values:
        values = [v.strip() for v in args.values.split(",") if v.strip()]
        plan = {"alpha": args.alpha,
                "descriptives": {"columns": values, "by_group": args.group},
                "comparisons": [{"value": v, "group": args.group} for v in values]}
    else:
        ap.error("provide --plan or both --group and --values")
    result = run_plan(rows, columns, plan)
    result["source"] = info
    result["plan_used"] = plan
    result["tool"] = {"name": "analyze.py", "version": VERSION,
                      "statlib_version": S.__version__,
                      "dependencies": "python3 standard library only"}
    # strip bulky per-row arrays from the headline file; keep them if small
    for reg in result["regressions"]:
        if reg.get("_fitted") and len(reg["_fitted"]) > 2000:
            reg.pop("_fitted"); reg.pop("_residuals"); reg.pop("_y_used")
            reg["note_arrays"] = "fitted/residual arrays omitted (>2000 rows); recompute from data+plan"
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    n_ok = sum(1 for c in result["comparisons"] if c.get("status") == "ok")
    print(f"analysis written to {args.out}: {len(result['comparisons'])} comparison(s) "
          f"({n_ok} ok), {len(result['correlations'])} correlation(s), "
          f"{len(result['regressions'])} regression(s), "
          f"{len(result['categorical'])} categorical")
    return 0


if __name__ == "__main__":
    sys.exit(main())
