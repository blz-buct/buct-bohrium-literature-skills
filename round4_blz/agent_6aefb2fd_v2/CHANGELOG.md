# Changelog

## 1.0.1 — 2026-12-12 (pre-submission audit)
- `report.py`/`pipeline.py`: `output_contract` parsing handles every
  shape (list, `{fields: [...]}`, plain dict, `[{name: ...}]`) in both
  the complete and partial result paths.
- SKILL.md: explicit exact-duplicate decision
  (`drop_exact_duplicates: false` for legitimate replicates / complete
  snapshots with stated n). Re-ran 3 examples: verification_ok true.

## 1.0.0 — 2026-12-11

Initial release for Bohrium Period 2, Research Data Analysis track
(agent-6aefb2fd).

- Seven-step checkpointed pipeline (ingest, profile, clean, analyze,
  charts, report, verify) with step ledger, failure classification
  (source_data / contract / step_logic), idempotent resume.
- Inter-step contract validation (`scripts/contracts.py`).
- Cleaning log with per-rule row impact and source row ids; outliers
  flagged not deleted; missing kept pairwise by default.
- Statistics: descriptives, Welch t, Mann-Whitney U, one-way ANOVA,
  Kruskal-Wallis, chi-square, Pearson/Spearman, OLS/ridge, stratified
  kNN CV — standard library only, p-values via incomplete beta/gamma.
- SVG charts (box plot, group means ±95% CI, histogram, scatter) with
  exported chart data.
- Metric lineage registry; report generated from the registry with
  hidden markers; `lineage.py verify/query` audit tools.
- Inputs: CSV/TSV/JSON/SQLite/SQL dump, recorded SQL queries, secondary
  inputs profiled.
- Three synthetic examples with real generated outputs; preflight
  package check.
