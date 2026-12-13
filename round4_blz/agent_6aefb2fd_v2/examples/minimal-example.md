# Minimal examples (synthetic data, real pipeline outputs)

All sample data is synthetic and labelled as such; outputs below were
produced by actually running the pipeline, not written by hand. They
illustrate the interface only and are not answers to any official case.

## Example 1 — grouped experiment CSV (missing, duplicates, outlier, bad cell)

Input: `sample-experiment.csv` (62 rows: treatment groups, temperature,
pH, yield; contains 1 missing yield, 1 `NA` pH, 1 non-numeric yield,
1 outlier yield of 148 mg, 2 exact duplicate rows).
Plan: `sample-plan.json`.

```bash
python3 scripts/pipeline.py run \
  --input examples/sample-experiment.csv \
  --plan examples/sample-plan.json \
  --work /tmp/work --output /tmp/output --case-id example-experiment
# {"status": "complete", "rows_raw": 62, "rows_cleaned": 58,
#  "charts": ["boxplot_yield_mg_by_treatment.svg", ...],
#  "verification_ok": true, "anomalies": 2}
```

Outputs in `sample-outputs/` (report.md, result.json, step_ledger.json,
cleaning_log.json, statistics.json, metrics.json, verification.json,
cleaned.csv, chart_data.csv, one SVG). Headline: mean yield rises from
control to high dose; Kruskal-Wallis (primary, because the outlier makes
the distribution skewed) p < 0.001. Every removed row is accounted for
in the cleaning log.

## Example 2 — materials regression CSV

Input: `sample-materials.csv` (48 rows: cement, water, age, strength).
Plan: target `strength_mpa`. Result: OLS on cement + water + age,
R-squared 0.883, RMSE about 2.93 MPa; strongest correlation is
strength vs cement. (Run it with a plan naming the target; see
`resources/analysis-plan-template.json`.)

## Example 3 — two-table SQL dump with join, classification target

Input: `sample-lab.sql.txt` (specimens + measurements tables), plan
`sample-plan-lab.json` (target `species`).

```bash
python3 scripts/pipeline.py run \
  --input examples/sample-lab.sql.txt \
  --query "SELECT s.specimen_id, s.species, s.site, m.petal_length, \
m.petal_width, m.sepal_length FROM specimens s \
JOIN measurements m ON s.specimen_id = m.specimen_id" \
  --plan examples/sample-plan-lab.json \
  --work /tmp/work3 --output /tmp/output3 --case-id example-lab-db
```

Outputs in `sample-outputs-2/`. The query is recorded verbatim in the
ledger and report; kNN 5-fold CV accuracy 1.00 vs majority-class
baseline 0.33; petal length differs by species (ANOVA p < 0.001).

## Audit commands (any example)

```bash
python3 scripts/lineage.py verify --metrics /tmp/work/04_metrics.json \
  --report /tmp/output/report.md
python3 scripts/lineage.py query --metrics /tmp/work/04_metrics.json \
  --metric mean_yield_mg_high_dose --ledger /tmp/work/step_ledger.json
python3 scripts/contracts.py check --step clean \
  --payload /tmp/work/03_clean.json
python3 scripts/pipeline.py status --work /tmp/work
```
