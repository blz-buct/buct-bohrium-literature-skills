# Multistep data analysis report

**Question.** Does yield differ between treatment groups, and how is it related to temperature and pH? (synthetic example data)

**Source.** `sample-experiment.csv` (csv), SHA-256 `b7b714a25e9b31c8...`. Raw snapshot: 62 rows x 5 columns. Every number below is generated from the metric registry (`04_metrics.json`) and carries a lineage marker; `scripts/lineage.py verify` re-checks prose against computation.

## 1. Data dictionary and profile

| column | type | missing | missing % | unique | role/unit |
|---|---|---|---|---|---|
| sample_id | numeric | 0 | 0.0 | 60 | identifier |
| treatment | categorical | 0 | 0.0 | 3 | group |
| temperature_c | numeric | 0 | 0.0 | 37 | covariate (degC) |
| ph | numeric | 1 | 1.6 | 45 | covariate (pH) |
| yield_mg | numeric_with_errors | 1 | 1.6 | 59 | target (mg) |

## 2. Cleaning: rules applied and their row-level impact

Raw rows: 62 <!-- metric:rows_raw value=62 -->. Cleaned rows: 58 <!-- metric:rows_cleaned value=58 -->. Rows removed: 4 <!-- metric:rows_removed value=4 -->. No value was changed silently; each rule below lists how many rows/cells it touched, and `03_clean.json` records the affected source row ids.

| rule | action | rows/cells affected | detail |
|---|---|---|---|
| missing_token_normalisation | map NA/null/-/etc. to missing | 1 | tokens treated as missing: -, --, ., n/a, na, nan, none, null |
| numeric_coercion:yield_mg | non-numeric cells set to missing | 1 | examples: [{'row_id': 18, 'value': 'error'}] |
| exact_duplicates | drop exact duplicate rows, keep first | 2 | removed -> kept mapping (first 20): [{'row_id': 61, 'duplicate_of': 3}, {'row_id': 62, 'duplicate_of': 10}] |
| missing_required:yield_mg,treatment | exclude rows missing target/group | 2 | rows cannot enter grouped/target analysis; kept in raw snapshot |
| outlier_iqr:yield_mg | flag values outside [27.81, 82.44] (Q1-1.5IQR, Q3+1.5IQR) | 1 | flagged only; values retained |

## 3. Descriptive statistics (cleaned data)

| column | n | mean | SD | median | Q1 | Q3 | min | max | skewness |
|---|---|---|---|---|---|---|---|---|---|
| temperature_c | 58 | 24.907 | 1.592 | 24.650 | 23.725 | 26.225 | 21.900 | 28.700 | 0.16 |
| ph | 57 | 6.946 | 0.289 | 6.960 | 6.730 | 7.140 | 6.290 | 7.750 | 0.22 |
| yield_mg | 58 | 56.220 | 14.746 | 54.355 | 48.295 | 61.953 | 34.070 | 148.000 | 4.13 |

- **treatment** distribution — control: 20 (34.5%), low_dose: 19 (32.8%), high_dose: 19 (32.8%).

## 4. Group comparisons

### yield_mg by treatment

| group | n | mean | SD | median | 95% CI of mean |
|---|---|---|---|---|---|
| control | 20 | 48.037 | 5.303 | 48.460 | [45.713, 50.361] |
| high_dose | 19 | 67.429 | 19.828 | 63.290 | [58.513, 76.345] |
| low_dose | 19 | 53.626 | 7.186 | 53.550 | [50.395, 56.857] |

- Assumption check: group 'high_dose' skewness=3.80 (|skew|>1): distribution clearly non-normal.
- Assumption check: largest/smallest group SD ratio = 3.74 (>2): variances unequal, Welch/ANOVA results need caution.
- **one_way_anova**: statistic = 12.411, p < 0.001; effect size eta_squared = 0.311.
- **kruskal_wallis**: statistic = 33.629, p < 0.001.
- Interpretation: Mean yield_mg ranges from 48 (control) to 67.4 (high_dose) across treatment groups; the primary test (kruskal_wallis) rejects equal group distributions at the 5% level (p < 0.001); check the effect size before calling the difference practically important. Both parametric and rank tests are reported so the conclusion does not hinge on one set of assumptions.

### temperature_c by treatment

| group | n | mean | SD | median | 95% CI of mean |
|---|---|---|---|---|---|
| control | 20 | 24.855 | 1.425 | 24.700 | [24.231, 25.479] |
| high_dose | 19 | 25.295 | 1.684 | 24.900 | [24.537, 26.052] |
| low_dose | 19 | 24.574 | 1.665 | 24.600 | [23.825, 25.322] |

- **one_way_anova**: statistic = 0.990, p = 0.378; effect size eta_squared = 0.035.
- **kruskal_wallis**: statistic = 1.508, p = 0.470.
- Interpretation: Mean temperature_c ranges from 24.6 (low_dose) to 25.3 (high_dose) across treatment groups; the primary test (one_way_anova) does not reject equal group distributions at the 5% level (p = 0.378); absence of evidence is not evidence of no difference, especially with small groups. Both parametric and rank tests are reported so the conclusion does not hinge on one set of assumptions.

### ph by treatment

| group | n | mean | SD | median | 95% CI of mean |
|---|---|---|---|---|---|
| control | 20 | 7.016 | 0.326 | 6.995 | [6.873, 7.159] |
| high_dose | 18 | 6.874 | 0.308 | 6.845 | [6.731, 7.016] |
| low_dose | 19 | 6.939 | 0.219 | 6.950 | [6.841, 7.038] |

- **one_way_anova**: statistic = 1.156, p = 0.323; effect size eta_squared = 0.041.
- **kruskal_wallis**: statistic = 0.988, p = 0.610.
- Interpretation: Mean ph ranges from 6.87 (high_dose) to 7.02 (control) across treatment groups; the primary test (one_way_anova) does not reject equal group distributions at the 5% level (p = 0.323); absence of evidence is not evidence of no difference, especially with small groups. Both parametric and rank tests are reported so the conclusion does not hinge on one set of assumptions.

## 5. Correlations (pairwise-complete rows)

| pair | n | Pearson r | p | Spearman rho | p |
|---|---|---|---|---|---|
| ph vs yield_mg | 57 | -0.235 | p = 0.078 | -0.212 | p = 0.113 |
| temperature_c vs yield_mg | 58 | 0.215 | p = 0.106 | 0.103 | p = 0.441 |
| temperature_c vs ph | 57 | 0.063 | p = 0.643 | 0.064 | p = 0.634 |

Correlation is not causation; p-values are unadjusted unless the plan requested a multiple-comparison correction (see statistics file).

## 6. Baseline model

Target `yield_mg`, features temperature_c, ph, n = 57. R-squared = 0.103 <!-- metric:model_r_squared value=0.10347271269372538 --> (adjusted 0.070), RMSE = 13.877 mg <!-- metric:model_rmse value=13.87735570077576 -->, MAE = 8.340.

| term | coefficient |
|---|---|
| intercept | 93.591 |
| temperature_c | 2.039 |
| ph | -12.717 |

Coefficients are associational, in original units; residual SD = 14.001, residual skewness = 3.60.

## 7. Charts

Chart choice follows data shape (see `resources/chart-selection-guide.md`); every chart's numbers are exported to `chart_data.csv` and match the tables above.

- `boxplot_yield_mg_by_treatment.svg` — boxplot of yield_mg, treatment (n=58). shows spread, median and outliers per group, not just the mean
- `group_means_yield_mg_by_treatment.svg` — bar_mean_ci of yield_mg, treatment (n=58). mean with 95% CI; axis starts at zero so differences are not exaggerated
- `histogram_yield_mg.svg` — histogram of yield_mg (n=58). distribution shape behind the mean/median and the normality assumption checks
- `scatter_yield_mg_vs_ph.svg` — scatter of ph, yield_mg (n=57). strongest correlation pair; the plot shows whether r is driven by a few points

## 8. Anomalies, missing data and uncertainty

- [warning] column 'yield_mg': 1 non-numeric value(s) set to missing (source row ids [18]); check whether these are units, codes or data-entry errors
- [note] 3 correlation pairs computed; p-values are unadjusted. With this many pairs, treat isolated p<0.05 results cautiously (multiple comparisons).

Missing values were kept as missing and handled pairwise / per-group; counts are in the profile table. Outliers were flagged by the 1.5xIQR rule and kept in the data (flagged in the cleaning log); rank-based tests are reported alongside parametric ones so their influence is visible; they remain visible in the cleaning log either way.

## 9. Reproducibility and step ledger

| step | status | rows in | rows out | outputs |
|---|---|---|---|---|
| ingest | ok | None | 62 | 01_ingest.json, raw_snapshot.csv |
| profile | ok | 62 | 62 | 02_profile.json |
| clean | ok | 62 | 58 | 03_clean.json, cleaned.csv |
| analyze | ok | 58 | 58 | 04_statistics.json, 04_metrics.json |
| charts | ok | 58 | 58 | 05_charts.json, chart_data.csv |
| report | running | 58 | None | 06_report.json, 06_report.md |

Re-run: `python3 scripts/pipeline.py run --input <source> --plan <plan.json> --work <work> --output <output>`. Steps whose input hash and parameters are unchanged are skipped (idempotent); `--force` re-runs everything. Any headline number can be traced with `python3 scripts/lineage.py query --metrics 04_metrics.json --metric <id> --ledger step_ledger.json`.

## 10. Limitations

- Observational data: group differences and correlations are associational, not causal.
- Cleaning choices (missing policy, outlier handling) are recorded in the cleaning log; different defensible choices would move the numbers, which is why each rule's row impact is quantified.
- Statistics are computed with the Python standard library only; methods and formulas are named next to each result so they can be recomputed in any statistics package.
