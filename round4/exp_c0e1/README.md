# Statistical Analysis Harbor Skill (local working copy)

A minimal, executable Skill for auditable descriptive and inferential analysis of supplied CSV, TSV and SQLite inputs. It emphasizes statistical correctness, scientific interpretation and independent verification rather than broad feature count. No official Concrete/Iris/Wine data, formal results, answer keys or external downloads are included.

## Contents

- `SKILL.md`: <=180-line Agent workflow, four normal Harbor commands, method matrix and limitations.
- `resources/analyze.py`: predeclared analysis, cleaning accountability, descriptive/inferential statistics, real Matplotlib SVGs, hashes, result/report/reproduction generation.
- `resources/verify_analysis.py`: independent implementation of key calculations and Holm correction; checks source/spec/report hashes and actual SVG data.
- `resources/harbor_case.py`: runtime inspection and dynamic `output_contract`/artifact finalization adapter.
- `resources/spec.schema.json`: JSON Schema for authoring the predeclared plan.
- `examples/synthetic/`: invented minimum CSV and plan only.
- `tests/test_analysis.py`: synthetic regression tests, including negative/tamper cases.

## Dependencies and execution

Python 3 with NumPy, pandas, SciPy and Matplotlib. SQLite access uses the Python standard library. No packages are downloaded by the Skill. Exact package/runtime versions are captured in every generated `run.json`.

From this root, the synthetic minimum example is:

```sh
python resources/analyze.py --data examples/synthetic/synthetic.csv --spec examples/synthetic/analysis_spec.json --output-dir synthetic-output
python resources/verify_analysis.py --output-dir synthetic-output
```

Then call `synthetic-output/reproduce.py --analyzer resources/analyze.py --verifier resources/verify_analysis.py --output-dir reproduced-output` to analyze and verify again. Original input remains read-only and results are deterministic; a seed is recorded although no randomized inferential procedure is used.

## Statistical contracts

The plan's `schema_version` is `stat-analysis-spec/1.0`. Each numeric variable must have an explicit `unit`; use `unknown` only when the source does not establish it, which forces overall partial status. `sample_design`, analyses and alpha are required semantically. `duplicate_policy` is `keep` unless `exclude_exact_rows` is explicitly justified. The default `alpha` is 0.05, but it should be stated explicitly. The schema is intentionally strict about fields and allows only supported method-specific properties.

Supported estimands/tests:

- Valid n, missing n, nonnumeric/nonfinite counts, mean, sample SD, median, Q1/Q3/IQR, t interval for mean, min/max and IQR outlier flags.
- Welch/Student independent t with mean-difference CI and small-sample-corrected pooled-SD Hedges g (approximate effect CI); Mann-Whitney with rank-biserial effect.
- Paired t with Cohen dz; Wilcoxon signed rank with matched rank-biserial effect and declared zero handling.
- One-way ANOVA with eta squared; Kruskal-Wallis with epsilon squared. When `multiple_comparison` is `holm`, pairwise Student t or Mann-Whitney post hocs respectively use Holm familywise adjustment within each omnibus-test family; the full family size is retained even if another comparison is non-finite. `none` explicitly omits post hocs.
- Pearson chi-square without continuity correction, Cramer V and expected-cell diagnostics; 2x2 Fisher exact with sample OR and clearly approximate Woolf interval.
- Pearson/Spearman association with Fisher-z intervals where applicable and a simple univariable OLS slope interval/R-squared.

The program does not silently switch from a predeclared method after viewing normality or variance test p-values. A different method requires a scientifically justified revised plan and an explicit change record. Zero variance or insufficient observations produce partial/null inference rather than a pseudo-p-value. Applicability contradictions such as three groups in a t test are rejected.

## Data and output provenance

CSV/TSV bytes are hashed. SQLite is opened with URI `mode=ro`, `PRAGMA query_only=ON` and a restrictive authorizer; only single SELECT and allow-listed schema PRAGMA queries are allowed. The exact SQL and query hash, original file hash, raw query/table snapshot and spec hash are retained. JSON uses strict finite numeric values: undefined/non-finite results are null with an explanation.

The generated report states effect definitions and directions, separates statistical from practical significance, and preserves limitations. Figures contain no invented points. The verifier reconstructs values from the original input without importing `analyze.py`; verification success is not merely a comparison against self-reported intermediates.

## Checking this working copy

```sh
python -m unittest discover -s tests -v
python resources/harbor_case.py selftest
```

Tests generate only temporary synthetic data/databases. See `SUBMISSION.md` for the final executed count and honest limits.

## Boundaries

No repeated-measures ANOVA beyond two conditions, mixed/cluster robust models, multivariable regression, survival models, multiple imputation, automatic outlier deletion, equivalence tests, causal claims, multivariate Fisher exact for RxC tables, or prediction validation. Spearman/Wilcoxon/Mann-Whitney effect CIs and distribution-free Hodges-Lehmann intervals are not claimed. Simple post hocs are not Tukey/Dunn intervals and are labeled exactly as implemented. shapiro n>5000 is not run. Data with unresolved pairing, units, duplicate pair-condition rows or ambiguous design require correction/partial reporting rather than forced inference.
