# Submission — statistical analysis and interpretation

## 好任务

Research tables commonly contain missing values, duplicates, ambiguous units and non-independent records. A numerically valid p-value can still answer the wrong question. This Skill addresses the practical need to turn an actual CSV/TSV/SQLite query into an interpretable analysis while preserving exclusions, uncertainty, estimates, intervals, effect definitions and reproducible evidence. It refuses structurally wrong tests instead of making them appear complete.

## 好作品

The Agent reads the real task/data dictionary and writes `analysis_spec.json` before inference. The specification binds fields, units, sample/pairing design, test method, alpha, group direction, multiplicity and figures. `resources/analyze.py` then computes descriptive and design-matched inferential results, generates actual-data SVGs and preserves source/query/spec hashes, raw snapshot, package versions, seed and exclusions. `resources/verify_analysis.py` independently reconstructs key estimates, CIs, df, p-values, effect sizes and Holm adjustments and checks report/SVG integrity. `resources/harbor_case.py` binds the real case ID and every dynamic official output-contract field.

The documented multigroup post hocs are pairwise Student t after ANOVA and pairwise Mann-Whitney after Kruskal-Wallis, both Holm-adjusted—not mislabeled Tukey or Dunn procedures. Approximate effect/OR intervals are identified. Missing values are never zero-imputed, duplicates default to retained, and IQR outliers default to flagged only. Three-group t tests, invalid SQL and ambiguous paired records are rejected; insufficient/zero-variance inference is partial with null p.

All official runtime artifacts belong under `/app/output`, including `result.json`, analysis JSON/Markdown, CSVs, assumptions, spec, run metadata, reproduction script and SVGs. The four-command Harbor workflow and limitations are in `SKILL.md`; the general guide and synthetic example are in `README.md` and `examples/synthetic/`.

## 好效果

No official case, whiteboard, baseline Agent output or benchmark score was available or used. No improvement percentage or official score is claimed. Evidence is limited to local synthetic functional/numerical tests and the Harbor adapter selftest. The tests include independent recomputation and deliberate tampering, rather than only checking that files exist.

Final local validation is recorded in `VALIDATION.md` with exact commands and counts. Synthetic success demonstrates executable behavior on the covered methods; it does not establish performance on unseen official data, domain-specific unit correctness without a data dictionary, or superiority to a baseline.

Known limits include no mixed models, multivariable adjustment, multiple imputation, survival/equivalence analysis, exact RxC Fisher, Tukey/Dunn procedures, or automatic diagnosis-driven model selection. Rank-based effect CIs are reported as unavailable, and assumption tests cannot prove model adequacy. Manual scientific review of design, units, residuals, leverage, practical thresholds and transportability remains necessary.

GitHub: the public work URL is recorded in `GITHUB_URL.txt` and points to this Skill.
