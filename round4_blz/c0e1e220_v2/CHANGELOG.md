# Changelog

## 1.0.1 — 2026-12-12 (pre-submission audit)
- `report.py`/`run_all.py`: new `--case-json` carries every
  `output_contract` field into `result.json` (unfilled = null +
  `unfilled_contract_fields`); `run_all.py` also passes `--dedupe`.
- SKILL.md: explicit duplicate decision — `--dedupe none` for
  legitimate replicates / complete snapshots with stated n.
  Re-ran examples: verify PASS 61/61 and 21/21 (paired).

## 1.0.0 — 2026-12-11
Initial release for Bohrium Period 2, Research Data Analysis track
(统计分析与结果解读).
- `statlib.py`: dependency-free statistics core — incomplete beta/gamma,
  normal/t/chi-square/F distributions, descriptives, Anderson-Darling +
  Jarque-Bera normality, Brown-Forsythe Levene, Welch/Student/paired/
  one-sample t, Mann-Whitney (exact DP for small untied samples), Wilcoxon
  signed-rank (exact subset-sum DP), ANOVA, Kruskal-Wallis, chi-square +
  Fisher exact + odds ratio, Wilson CIs, Pearson/Spearman, OLS with VIF and
  residual diagnostics, Holm/BH/Bonferroni, seeded bootstrap, power/MDE.
  Cross-validated against scipy 1.11 (28 checks, max deviation ~1e-14).
- `dataio.py` + `profile_data.py`: CSV/TSV/JSON/SQLite (read-only, schema
  introspection) loading; missing-token, coercion-failure, exact-duplicate
  and repeated-ID accounting; outlier flagging (never silent deletion);
  unit hints; sha256 source fingerprint; itemized cleaning log.
- `analyze.py`: plan-driven analysis; assumption checks before method
  choice with recorded rationale; sensitivity analysis from the non-chosen
  family with concordance flag; effect size + CI for every test;
  multiplicity correction across the planned family.
- `make_charts.py`: SVG box+points / histogram / scatter / proportion bars
  with recorded chart-choice reasons.
- `report.py`: report.md + result.json generated solely from analysis.json,
  guardrailed interpretation sentences, specific limitations.
- `verify.py`: independent recomputation (separate code path) and structural
  invariants; failure blocks delivery.
- Examples: seeded 3-arm dataset with deliberate defects and a paired
  dataset, with real generated outputs (verify PASS 61/61 and 21/21).
