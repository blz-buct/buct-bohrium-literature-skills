---
name: weekly-skill
description: Auditable CSV/TSV/read-only-SQLite statistical analysis with predeclared methods, correct CIs/effect sizes, diagnostics, guarded interpretation, reproducible SVG evidence, and independent numeric verification.
---

# Statistical analysis and interpretation

Use when actual tabular data require cleaning accountability, descriptive/inferential analysis, effect sizes, confidence intervals, figures, SQLite extraction, or reproducible interpretation. Do not download data, infer units from dataset names, or use prepared answers.

## Workflow

1. Read the actual `case.json`, task, data dictionary, field labels and constraints. Run:
   `python /skills/weekly-skill/resources/harbor_case.py inspect --case /input/case.json --task /input/task.md --out /app/work/context.json`
2. Locate the supplied CSV, TSV or SQLite file. For SQLite inspect schema using a safe PRAGMA, then choose a SELECT. Never assume names/units from UCI labels. Record input rows, fields, units, sample/pairing design, missing semantics and plausible duplicate semantics.
3. Write `/app/work/analysis_spec.json` using `resources/spec.schema.json` and the synthetic example. Fix every method, group order/direction, alpha, Holm policy, practical threshold (if supplied), and figure **before** running inferential analyses. Do not choose a method because it yields a smaller diagnostic or inferential p-value.
4. Run the actual input:
   `python /skills/weekly-skill/resources/analyze.py --data "<actual-input-file>" --spec /app/work/analysis_spec.json --output-dir /app/output`
5. Independently recompute estimates, CIs, df, p-values, effects, Holm adjustments and figure data:
   `python /skills/weekly-skill/resources/verify_analysis.py --output-dir /app/output`
6. Read the outputs and ensure scientific wording matches numeric direction and units. Populate `result.json` with the actual `case_id` and **every original dynamic `output_contract` field**, mapping fields to substantive results/artifact paths rather than merely relying on generic keys. Then bind all artifacts:
   `python /skills/weekly-skill/resources/harbor_case.py finalize --case /input/case.json --task /input/task.md --output-dir /app/output`

Four normal execution commands are used; writing the spec and scientific review are Agent reasoning/file steps. Finalizer exit 1 means unresolved contract fields must remain null and status partial, never invented.

## Predeclared method matrix

| Actual design/question | Method key | Main estimate and effect | Required boundary |
|---|---|---|---|
| Numeric fields | automatic descriptives | valid/missing n, mean, sample SD, median, IQR, t CI for mean | CI is not an individual prediction range |
| Two independent numeric groups | `welch_t` | first-minus-second mean difference, Welch CI; pooled-SD Hedges g | Exactly two groups; n>=2/group; nonzero within-group variances |
| Two independent groups, equal variances defensible | `student_t` | mean difference, pooled CI; Hedges g | Predeclare equal-variance rationale; Levene is diagnostic, not a switch |
| Two independent distributions/orderings | `mann_whitney` | rank-biserial correlation `2U/(n1*n2)-1` | Not automatically a median test; effect CI not claimed |
| Paired numeric differences | `paired_t` | mean first-minus-second difference; Cohen dz | Complete unique pairs; n>=2; nonzero difference SD |
| Paired distribution/location | `wilcoxon` | median difference; matched rank-biserial | Unique pairs; zeros handled explicitly; symmetry needed for location wording |
| >=3 independent groups, parametric mean comparison | `anova` | F, eta squared | >=2/group; pairwise Student t post hocs when Holm predeclared |
| >=3 independent ranked distributions | `kruskal` | H, epsilon squared | Pairwise Mann-Whitney post hocs when Holm predeclared |
| Independent categorical counts | `chi_square` | uncorrected Pearson chi-square, Cramer V | Inspect expected cells; approximation adequacy is reported |
| 2x2 categorical counts requiring exact conditional test | `fisher` | sample odds ratio and Fisher p | Larger-table Fisher is rejected; Woolf OR CI is approximate |
| Paired numeric association | `pearson` / `spearman` | r/rho and Fisher-z CI where valid | Linear vs monotonic meaning; n>=3; no causation |
| One continuous predictor/outcome | `ols_simple` | unadjusted slope CI and in-sample R-squared | n>=3; linearity/residual/influence review still needed |

## Cleaning and interpretation rules

- Missing, blank, nonnumeric and infinite values never become zero. Each analysis uses only its required complete observations and reports exclusions. `duplicate_policy` defaults to `keep`; `exclude_exact_rows` is allowed only when scientifically justified and always counted. Repeated subjects are not solved by row deduplication.
- IQR outliers are flagged with fences and counts, never silently removed. No automatic imputation, winsorization, outlier deletion, label repair or unit conversion is performed.
- `(1-alpha)` CIs and two-sided p-values use the same predeclared model. Effect direction is stated explicitly. Effect-size CIs that are approximations are labeled; unavailable intervals remain null rather than fabricated.
- Shapiro-Wilk and Levene results are diagnostics with limitations, not proof of assumptions or selectors for whichever method is most significant. Inspect figures and design as well.
- Distinguish statistical evidence, practical magnitude, causal identification and generalizability. Non-significance is not equivalence; p<alpha is not proof. ANOVA R-squared-like quantities describe this sample, not causal explained variance.
- A failed applicability check (for example, three groups supplied to t) rejects the run. Insufficient n, all-missing data or non-finite/zero-variance inference returns partial with null p and an explicit limitation.

## SQLite boundary

Only one SELECT or allow-listed schema PRAGMA (`table_info`, `table_xinfo`, `index_list`, `index_info`, `foreign_key_list`, `database_list`, `table_list`) is accepted. Connection URI uses `mode=ro` plus `query_only` and an authorizer. Writes, transactions, attachments, comments, stacked statements, CTE-prefixed statements and PRAGMA assignments are rejected. The original file hash, exact query and query hash are recorded.

## Outputs and limits

`analysis-results.json/.md`, `descriptives.csv`, `posthoc.csv` (when applicable), `assumptions.json`, copied `analysis_spec.json`, `raw_snapshot.csv`, `run.json`, `reproduce.py`, SVGs and `result.json` remain under `/app/output`. `run.json` records source/query/spec hashes, environment versions, seed and exclusions. SVGs contain actual per-figure values and a data hash. `verify_analysis.py` independently reads the original source and rejects changed report, numeric, adjustment or SVG evidence.

Unsupported: clustered/longitudinal mixed models, multivariable adjustment, survival analysis, equivalence testing, exact larger-table Fisher, missing-data imputation, causal inference and automatic diagnosis-driven method selection. Rank-effect CIs are unavailable. Parametric normality checks outside Shapiro's supported range are marked not run. State these limits instead of implying coverage.
