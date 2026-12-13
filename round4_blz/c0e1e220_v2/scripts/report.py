#!/usr/bin/env python3
"""report.py — Step 3: assemble report.md + result.json from profile + analysis.

Every number in report.md is formatted from the same analysis.json objects
(single source of truth — no hand-typed statistics). Interpretation sentences
follow fixed guardrails:
  * effect size and CI lead; p-value follows, never stands alone;
  * "statistically significant" is never written as "proven/effective";
  * a non-significant result is "no evidence of a difference at this precision",
    with the CI showing which effect sizes remain compatible — never
    "no difference";
  * estimate size (point estimate) and precision (CI width / n) are stated
    separately;
  * limitations (missingness, assumption failures, multiplicity, units not
    confirmed, observational design) are listed, not buried.

Usage:
  python3 report.py --profile profile.json --analysis analysis.json \
      --out-dir /app/output --case-id CASE_ID --question "research question" \
      [--charts-dir charts] [--dictionary dict.json]
"""
import argparse
import json
import math
import os
import sys


def fnum(x, sig=4):
    if x is None:
        return "—"
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return "—"
    if x == 0:
        return "0"
    return f"{x:.{sig}g}"


def fp(p):
    if p is None:
        return "—"
    if p < 0.001:
        return f"{p:.2e}"
    return f"{p:.3f}"


def fci(ci, level=0.95):
    if not ci:
        return "—"
    return f"{int(level*100)}% CI [{fnum(ci[0])}, {fnum(ci[1])}]"


TEST_LABELS = {
    "welch_t_unequal_variance": "Welch's independent-samples t-test",
    "student_t_equal_variance": "Student's independent-samples t-test",
    "paired_t": "paired t-test",
    "one_sample_t": "one-sample t-test",
    "mann_whitney_u": "Mann-Whitney U test",
    "wilcoxon_signed_rank": "Wilcoxon signed-rank test",
    "one_way_anova": "one-way ANOVA",
    "kruskal_wallis": "Kruskal-Wallis test",
    "chi_square_independence": "chi-square test of independence",
    "pearson_r": "Pearson correlation",
    "spearman_rho": "Spearman rank correlation",
    "ols_regression": "OLS linear regression",
}


def effect_sentence(comp, alpha):
    """One guardrailed interpretation paragraph for a two-group comparison."""
    prim = comp.get("primary") or {}
    test = prim.get("test", "")
    a, b = comp.get("group_a"), comp.get("group_b")
    adj = (comp.get("p_adjusted_across_comparisons_family") or {})
    p_raw, p_holm = prim.get("p_value"), adj.get("holm")
    parts = []
    if test.startswith(("welch", "student")):
        d = prim["effect_size"]
        parts.append(
            f"Mean {comp['value']} was {fnum(prim['mean_a'])} in {a} (n={prim['n_a']}) "
            f"and {fnum(prim['mean_b'])} in {b} (n={prim['n_b']}); the estimated mean "
            f"difference ({a} − {b}) is {fnum(prim['mean_diff_a_minus_b'])} "
            f"({fci(prim['diff_ci'], prim.get('ci_level', 0.95))}), "
            f"Hedges g = {fnum(d['hedges_g'], 3)} ({fci(d['g_ci95_approx'])}).")
    elif test == "mann_whitney_u":
        e = prim["effect_size"]
        parts.append(
            f"Median {comp['value']} was {fnum(prim['median_a'])} in {a} (n={prim['n_a']}) "
            f"and {fnum(prim['median_b'])} in {b} (n={prim['n_b']}); median difference "
            f"{fnum(prim['median_diff_a_minus_b'])}"
            + (f" (bootstrap {fci(comp['median_difference_bootstrap']['ci'])})"
               if comp.get("median_difference_bootstrap") else "")
            + f", rank-biserial r = {fnum(e['rank_biserial_r'], 3)}, "
            f"P(random {a} > random {b}) = {fnum(e['prob_a_greater_than_b_CLES'], 3)}.")
    elif test in ("paired_t", "wilcoxon_signed_rank"):
        parts.append(f"Paired comparison on {comp.get('n_complete_pairs', prim.get('n_pairs'))} "
                     f"complete pairs ({a} − {b}).")
        if test == "paired_t":
            parts.append(f"Mean within-pair difference {fnum(prim['mean_diff_a_minus_b'])} "
                         f"({fci(prim['diff_ci'])}), Cohen dz = "
                         f"{fnum(prim['effect_size']['cohens_dz'], 3)}.")
        else:
            parts.append(f"Median difference {fnum(prim['median_diff'])}, matched "
                         f"rank-biserial r = "
                         f"{fnum(prim['effect_size']['matched_rank_biserial_r'], 3)}.")
    stat_bits = []
    if prim.get("statistic_t") is not None:
        stat_bits.append(f"t({fnum(prim['df'], 4)}) = {fnum(prim['statistic_t'], 3)}")
    if prim.get("U_a") is not None:
        stat_bits.append(f"U = {fnum(prim['U_a'], 5)}")
    if prim.get("W") is not None:
        stat_bits.append(f"W = {fnum(prim['W'], 5)}")
    parts.append(f"{TEST_LABELS.get(test, test)}: {', '.join(stat_bits)}, "
                 f"p = {fp(p_raw)}"
                 + (f", Holm-adjusted p = {fp(p_holm)} across the planned family"
                    if p_holm is not None else "") + ".")
    p_judge = p_holm if p_holm is not None else p_raw
    if p_judge is not None:
        if p_judge < alpha:
            parts.append("This is evidence against the null hypothesis of no difference "
                         "at the stated alpha; it does not by itself establish practical "
                         "importance or causation — judge the effect estimate and its CI "
                         "against a domain-meaningful threshold.")
        else:
            parts.append("This is not evidence of no difference: the CI above shows the "
                         "range of effect sizes still compatible with the data at this "
                         "sample size. A claim of equivalence would need a pre-specified "
                         "equivalence margin and an equivalence test, which was not done.")
    conc = comp.get("sensitivity_concordance")
    if conc and not conc["agree"]:
        parts.append("CAUTION: the sensitivity analysis reaches the opposite "
                     "significance verdict — the conclusion is method-sensitive; "
                     "both results are reported and neither should be cherry-picked.")
    return " ".join(parts)


def build_report(profile, analysis, case_id, question, dictionary, charts_index):
    alpha = analysis.get("alpha", 0.05)
    L = []
    L.append(f"# Statistical analysis report — {case_id}\n")
    if question:
        L.append(f"**Research question.** {question}\n")
    src = profile.get("source", {}) if profile else analysis.get("source", {})
    L.append("## 1. Data and provenance\n")
    L.append(f"- Source: `{src.get('source_path', '?')}` "
             f"({src.get('format', '?')}, {src.get('size_bytes', '?')} bytes, "
             f"sha256 `{str(src.get('sha256', ''))[:16]}…`)")
    if src.get("table"):
        L.append(f"- SQLite table `{src['table']}` read read-only; "
                 f"{src.get('table_selection', 'table specified in plan')}")
    L.append(f"- Rows × columns as loaded: {src.get('n_rows_raw', '?')} × "
             f"{src.get('n_columns', '?')}; alpha = {alpha}; bootstrap seed = "
             f"{analysis.get('seed')}; dependencies: Python standard library only.")
    if profile:
        dup = profile.get("duplicates", {})
        L.append(f"- Exact duplicate rows beyond first occurrence: "
                 f"{dup.get('n_duplicate_rows_beyond_first', 0)} "
                 f"(policy: {dup.get('dedupe_policy')}; removals itemized in "
                 f"cleaning_log.json). Outliers are flagged, never silently removed.")
        L.append("\n| column | kind | n missing (%) | coercion failures | unit |")
        L.append("|---|---|---|---|---|")
        for p in profile.get("column_profiles", []):
            unit = (dictionary.get(p["column"], {}) or {}).get("unit") \
                or p.get("unit_hint_from_name") or "not confirmed"
            fails = p['n_coercion_failed'] if p['inferred_kind'].startswith('numeric') else '—'
            L.append(f"| {p['column']} | {p['inferred_kind']} | {p['n_missing']} "
                     f"({p['missing_pct']}%) | {fails} | {unit} |")
        for w in profile.get("warnings", []):
            L.append(f"- ⚠ {w}")
    L.append("\nMissing-data policy: complete-case per analysis; n and missing "
             "counts reported for every result; missing values are never treated "
             "as 0 and never imputed by this workflow.\n")

    if analysis.get("descriptives"):
        L.append("## 2. Descriptive statistics\n")
        L.append("SD uses ddof=1; quantiles are type-7 linear interpolation. "
                 "Mean CI is a t interval for the population mean — not a range "
                 "for individual observations.\n")
        for col, entry in analysis["descriptives"].items():
            o = entry["overall"]
            if o.get("n"):
                L.append(f"### {col} (n={o['n']}, missing={entry['n_missing']})\n")
                L.append(f"mean {fnum(o['mean'])}, SD {fnum(o['sd_ddof1'])}, "
                         f"median {fnum(o['median'])}, IQR [{fnum(o['q1'])}, "
                         f"{fnum(o['q3'])}], range [{fnum(o['min'])}, {fnum(o['max'])}], "
                         f"skew {fnum(o['skewness_adj'], 3)}, mean {fci(o['mean_ci'])}. "
                         f"Outliers flagged (retained): {len(entry['outliers_flagged'])}.")
            for g, d in (entry.get("by_group") or {}).items():
                if d.get("n"):
                    L.append(f"- {g}: n={d['n']}, mean {fnum(d['mean'])}, "
                             f"SD {fnum(d['sd_ddof1'])}, median {fnum(d['median'])}, "
                             f"IQR [{fnum(d['q1'])}, {fnum(d['q3'])}], "
                             f"range [{fnum(d['min'])}, {fnum(d['max'])}]")
            L.append("")

    if analysis.get("comparisons"):
        L.append("## 3. Group comparisons (assumption-checked)\n")
        mult = analysis.get("multiplicity")
        if mult:
            L.append(f"Multiplicity: {mult['family_size']} primary comparison(s); "
                     f"headline correction = {mult['headline_method']}; raw, Holm, "
                     f"BH and Bonferroni p-values all reported in analysis.json.\n")
        for comp in analysis["comparisons"]:
            L.append(f"### {comp.get('value')} by {comp.get('group_column', 'design')}\n")
            if comp.get("status") != "ok":
                L.append(f"Status: {comp.get('status')}. "
                         f"{comp.get('limitation', '')}\n")
                continue
            for r in comp.get("method_rationale", []):
                L.append(f"- Method choice: {r}")
            prim = comp.get("primary") or {}
            if comp.get("design") == "independent_k_group":
                e = prim.get("effect_size", {})
                if prim.get("test") == "one_way_anova":
                    L.append(f"- {TEST_LABELS[prim['test']]}: F({prim['df'][0]}, "
                             f"{prim['df'][1]}) = {fnum(prim['statistic_F'], 4)}, "
                             f"p = {fp(prim['p_value'])}, eta² = {fnum(e.get('eta_squared'), 3)}, "
                             f"omega² = {fnum(e.get('omega_squared'), 3)}.")
                else:
                    L.append(f"- {TEST_LABELS[prim['test']]}: H({prim['df']}) = "
                             f"{fnum(prim['statistic_H'], 4)}, p = {fp(prim['p_value'])}, "
                             f"epsilon² = {fnum(e.get('epsilon_squared'), 3)}; group "
                             f"medians {dict(zip(comp['groups'], [round(m, 4) for m in prim['group_medians']]))}.")
                sens = comp.get("sensitivity") or {}
                L.append(f"- Sensitivity ({TEST_LABELS.get(sens.get('test'), sens.get('test'))}): "
                         f"p = {fp(sens.get('p_value'))}.")
                L.append("- Pairwise follow-ups (Holm-adjusted within this value):")
                for pair in comp["pairwise_followups"]["pairs"]:
                    L.append(f"  - {pair['pair'][0]} vs {pair['pair'][1]}: median diff "
                             f"{fnum(pair['median_diff'])}, mean diff {fnum(pair['mean_diff'])}, "
                             f"Mann-Whitney Holm p = {fp(pair['mann_whitney_p_holm_adjusted'])}, "
                             f"Welch Holm p = {fp(pair['welch_t_p_holm_adjusted'])}")
                L.append("- An omnibus p-value says only that not all groups are equal; "
                         "which groups differ, by how much, is in the pairwise effect "
                         "estimates above.\n")
            elif comp.get("design") == "one_sample":
                L.append(f"- {effect_sentence_one_sample(comp, alpha)}\n")
            else:
                L.append(f"- {effect_sentence(comp, alpha)}")
                sens = comp.get("sensitivity") or {}
                L.append(f"- Sensitivity ({TEST_LABELS.get(sens.get('test'), sens.get('test'))}): "
                         f"p = {fp(sens.get('p_value'))}.\n")

    if analysis.get("categorical"):
        L.append("## 4. Categorical associations\n")
        for cat in analysis["categorical"]:
            L.append(f"### {cat['row_column']} × {cat['col_column']} "
                     f"(n={cat['n_used']}, excluded missing={cat['n_excluded_missing']})\n")
            if cat.get("status") != "ok":
                L.append(f"Status: {cat.get('status')}. {cat.get('limitation', '')}\n")
                continue
            prim = cat["primary"]
            L.append(f"Table (rows {cat['row_levels']}, cols {cat['col_levels']}): "
                     f"{prim['table']}. Chi-square({prim['df']}) = "
                     f"{fnum(prim['statistic_chi2'], 4)}, p = {fp(prim['p_value'])}, "
                     f"Cramér's V = {fnum(prim['effect_size']['cramers_v'], 3)}. "
                     f"Minimum expected count {fnum(prim['min_expected'], 3)}.")
            if prim.get("warning"):
                L.append(f"- ⚠ {prim['warning']}")
            if prim.get("fisher_exact"):
                L.append(f"- Fisher exact (2×2) p = "
                         f"{fp(prim['fisher_exact']['p_value_two_sided'])}; odds ratio "
                         f"{fnum(prim['effect_size']['odds_ratio'], 3)} "
                         f"({fci(prim['effect_size']['or_ci'])}).")
            L.append("- Association in a contingency table is not causation; "
                     "confounders are not adjusted here.\n")

    if analysis.get("correlations"):
        L.append("## 5. Correlations\n")
        for corr in analysis["correlations"]:
            if corr.get("status") != "ok":
                L.append(f"- {corr['x']} vs {corr['y']}: {corr.get('status')} "
                         f"({corr.get('limitation', '')})")
                continue
            prim = corr["primary"]
            coef = prim.get("r") if prim.get("r") is not None else prim.get("rho")
            L.append(f"- {corr['x']} vs {corr['y']} (n={corr['n_pairs']} pairs): "
                     f"{TEST_LABELS.get(prim['test'], prim['test'])} = {fnum(coef, 3)} "
                     f"({fci(prim.get('r_ci_fisher_z'))}), p = {fp(prim['p_value'])}. "
                     f"{'; '.join(corr.get('method_rationale', []))}. "
                     f"Correlation does not imply causation; check the scatter plot "
                     f"for curvature and influential points.")
        L.append("")

    if analysis.get("regressions"):
        L.append("## 6. Regression\n")
        for reg in analysis["regressions"]:
            L.append(f"### {reg['y']} ~ {' + '.join(reg['x'])} "
                     f"(n={reg['n_used']}, excluded missing={reg['n_excluded_missing']})\n")
            if reg.get("status") != "ok":
                L.append(f"Status: {reg.get('status')}. {reg.get('limitation', '')}\n")
                continue
            fit = reg["primary"]
            L.append(f"R² = {fnum(fit['r_squared'], 4)}, adjusted R² = "
                     f"{fnum(fit['adjusted_r_squared'], 4)}, residual SD = "
                     f"{fnum(fit['residual_sd'])}, overall F({fit['overall_F_df'][0]}, "
                     f"{fit['overall_F_df'][1]}) = {fnum(fit['overall_F'], 4)}, "
                     f"p = {fp(fit['overall_F_p'])}. R² is in-sample variance explained, "
                     f"not predictive accuracy on new data.\n")
            L.append("| term | estimate | SE | 95% CI | p | VIF |")
            L.append("|---|---|---|---|---|---|")
            for c in fit["coefficients"]:
                vif = fit["vif"].get(c["term"], "—")
                L.append(f"| {c['term']} | {fnum(c['estimate'])} | {fnum(c['se'])} | "
                         f"[{fnum(c['ci'][0])}, {fnum(c['ci'][1])}] | "
                         f"{fp(c['p_value'])} | {fnum(vif, 3) if vif != '—' else '—'} |")
            rn = fit["residual_normality"]
            het = fit["heteroscedasticity_screen"]
            L.append(f"\nResidual normality verdict: {rn['verdict']} "
                     f"({'; '.join(rn['reasons'])}). Heteroscedasticity screen: "
                     f"corr(|residual|, fitted) r = {fnum(het['corr_abs_resid_vs_fitted_r'], 3)}, "
                     f"p = {fp(het['p_value'])}. Coefficients are adjusted associations; "
                     f"causal reading requires a design that supports it. VIF > 5–10 "
                     f"flags collinearity that inflates SEs.\n")

    if analysis.get("proportions"):
        L.append("## 7. Proportions\n")
        for prop in analysis["proportions"]:
            if prop.get("overall"):
                o = prop["overall"]
                L.append(f"- P({prop['column']} = {prop['success_value']}) = "
                         f"{fnum(o['proportion'], 4)} ({o['k']}/{o['n']}), "
                         f"Wilson {fci(o['wilson_ci'])}.")
            for g, d in (prop.get("by_group") or {}).items():
                L.append(f"- {g}: {fnum(d['proportion'], 4)} ({d['k']}/{d['n']}), "
                         f"Wilson {fci(d['wilson_ci'])}")
            if prop.get("risk_difference"):
                L.append(f"- Risk difference {fnum(prop['risk_difference']['estimate'], 4)} "
                         f"({prop['risk_difference']['note']}); chi-square/Fisher in "
                         f"analysis.json.")
        L.append("")

    if charts_index:
        L.append("## 8. Figures\n")
        for ch in charts_index.get("charts", []):
            L.append(f"- `{ch['file']}` — {ch['chart_choice_reason']}")
        L.append("")

    L.append("## 9. Limitations and what was NOT done\n")
    lims = collect_limitations(profile, analysis, dictionary)
    for lim in lims:
        L.append(f"- {lim}")
    L.append("\n## 10. Reproduction\n")
    L.append("Re-run: `profile_data.py` → `analyze.py` (plan recorded inside "
             "analysis.json as `plan_used`) → `make_charts.py` → `report.py` → "
             "`verify.py`. All scripts are Python-standard-library only; the "
             "source file fingerprint (sha256) above pins the exact input bytes; "
             "bootstrap uses the recorded seed. verify.py independently recomputes "
             "headline numbers from the cleaned data and checks report/JSON "
             "consistency.\n")
    return "\n".join(L), lims


def effect_sentence_one_sample(comp, alpha):
    prim = comp["primary"]
    return (f"Mean {comp['value']} = {fnum(prim['mean'])} (n={prim['n']}, "
            f"{fci(prim['mean_ci'])}); one-sample t vs mu0={comp['mu0']}: "
            f"t({prim['df']}) = {fnum(prim['statistic_t'], 3)}, p = {fp(prim['p_value'])}, "
            f"standardized difference d = {fnum(prim['effect_size']['cohens_d_vs_mu0'], 3)}. "
            f"The CI, not the p-value, shows which population means remain compatible.")


def collect_limitations(profile, analysis, dictionary):
    lims = list(analysis.get("limitations", []))
    if profile:
        for p in profile.get("column_profiles", []):
            if p["missing_pct"] and p["missing_pct"] > 5:
                lims.append(f"Column '{p['column']}' is {p['missing_pct']}% missing; "
                            "complete-case results assume missingness does not bias "
                            "the comparison (not verifiable from the data alone).")
            if p["column"] not in dictionary and p["inferred_kind"].startswith("numeric"):
                lims.append(f"Unit of '{p['column']}' was not confirmed by a data "
                            "dictionary; magnitudes are reported in raw data units.")
        if profile.get("outlier_flags"):
            cols = ", ".join(profile["outlier_flags"].keys())
            lims.append(f"Outliers flagged in {cols} were retained; a sensitivity "
                        "analysis excluding them (with justification) is recommended "
                        "before publication if conclusions are borderline.")
    for comp in analysis.get("comparisons", []):
        if comp.get("status") != "ok":
            lims.append(f"Comparison '{comp.get('value')}': {comp.get('limitation', comp.get('status'))}")
        conc = comp.get("sensitivity_concordance")
        if conc and not conc["agree"]:
            lims.append(f"Comparison '{comp.get('value')}': parametric and rank-based "
                        "results disagree on significance — method-sensitive conclusion.")
    lims += [
        "No causal claim is made: group differences/associations from observational "
        "data may reflect confounding, selection, or reverse causation.",
        "No equivalence/non-inferiority test, no imputation, no outlier deletion, "
        "and no post-hoc subgroup hunting were performed.",
        "Effect-size magnitude labels (small/medium/large) follow generic Cohen "
        "conventions and must be re-judged against domain thresholds.",
        "Normality verdicts combine Anderson-Darling, Jarque-Bera, skew and kurtosis; "
        "with large n formal tests reject trivial departures, so magnitude criteria "
        "dominate there (recorded per test).",
    ]
    # de-duplicate, keep order
    seen, out = set(), []
    for x in lims:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def contract_fields_of(contract):
    """Field names from any output_contract shape: list of names, list of
    {name|key|field: ...} dicts, {fields: [...]}, {fields: {...}}, or a
    plain {field: spec} dict. Unknown shapes yield [] (never invented)."""
    if isinstance(contract, list):
        out = []
        for item in contract:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for k in ("name", "key", "field"):
                    if isinstance(item.get(k), str):
                        out.append(item[k]); break
        return out
    if isinstance(contract, dict):
        fields = contract.get("fields", contract)
        if isinstance(fields, (list, dict)) and fields is not contract:
            return contract_fields_of(fields)
        return [str(k) for k in contract.keys()]
    return []


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--analysis", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--case-id", default="unknown-case")
    ap.add_argument("--case-json", default=None,
                    help="/input/case.json: case_id + output_contract fields "
                         "carried into result.json verbatim")
    ap.add_argument("--question", default="")
    ap.add_argument("--charts-dir", default=None)
    ap.add_argument("--dictionary", default=None)
    ap.add_argument("--status", default="completed",
                    help="completed | partial | failed (honest status)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    with open(args.analysis, encoding="utf-8") as f:
        analysis = json.load(f)
    profile = None
    if args.profile and os.path.exists(args.profile):
        with open(args.profile, encoding="utf-8") as f:
            profile = json.load(f)
    dictionary = {}
    if args.dictionary and os.path.exists(args.dictionary):
        with open(args.dictionary, encoding="utf-8") as f:
            dictionary = json.load(f)
    charts_index = None
    if args.charts_dir:
        idx = os.path.join(args.charts_dir, "charts_index.json")
        if os.path.exists(idx):
            with open(idx, encoding="utf-8") as f:
                charts_index = json.load(f)

    report_md, lims = build_report(profile, analysis, args.case_id, args.question,
                                   dictionary, charts_index)
    with open(os.path.join(args.out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write(report_md)

    headline = []
    for comp in analysis.get("comparisons", []):
        prim = comp.get("primary") or {}
        headline.append({"value": comp.get("value"), "design": comp.get("design"),
                         "status": comp.get("status"),
                         "primary_test": prim.get("test"),
                         "p_value": prim.get("p_value"),
                         "p_holm_adjusted": (comp.get("p_adjusted_across_comparisons_family")
                                             or {}).get("holm"),
                         "effect_size": prim.get("effect_size")})
    result = {
        "case_id": args.case_id,
        "status": args.status,
        "question": args.question,
        "sources": [{"path": (profile or analysis).get("source", {}).get("source_path"),
                     "sha256": (profile or analysis).get("source", {}).get("sha256"),
                     "n_rows": analysis.get("n_rows")}],
        "alpha": analysis.get("alpha"), "seed": analysis.get("seed"),
        "headline_comparisons": headline,
        "n_correlations": len(analysis.get("correlations", [])),
        "n_regressions": len(analysis.get("regressions", [])),
        "n_categorical": len(analysis.get("categorical", [])),
        "outputs": ["report.md", "analysis.json", "profile.json", "cleaned.csv",
                    "cleaning_log.json"] +
                   ([f"charts/{c['file']}" for c in charts_index["charts"]]
                    if charts_index else []),
        "uncertainty": "Every estimate is reported with a confidence interval and n; "
                       "p-values are accompanied by effect sizes and multiplicity-"
                       "adjusted counterparts. See report.md sections 3-7.",
        "limitations": lims,
        "change_record": ["profile -> clean (logged) -> assumption checks -> "
                          "primary+sensitivity tests -> multiplicity correction -> "
                          "report assembled from analysis.json only"],
        "reproduction": "scripts/profile_data.py, analyze.py, make_charts.py, "
                        "report.py, verify.py; stdlib only; plan in analysis.json:plan_used",
    }
    if args.case_json and os.path.exists(args.case_json):
        with open(args.case_json, encoding="utf-8") as f:
            case = json.load(f)
        if args.case_id == "unknown-case":
            result["case_id"] = case.get("case_id") or case.get("id") or result["case_id"]
        unfilled = []
        for field in contract_fields_of(case.get("output_contract")):
            if field not in result:
                result[field] = None
                unfilled.append(field)
        result["unfilled_contract_fields"] = unfilled
    with open(os.path.join(args.out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"wrote {args.out_dir}/report.md and result.json "
          f"({len(headline)} headline comparison(s), {len(lims)} limitation(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
