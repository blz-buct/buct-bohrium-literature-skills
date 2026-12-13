# Multistep data analysis report

**Question.** Do petal/sepal measurements differ by species, and can species be classified from them? (synthetic example)

**Source.** `sample-lab.sql.txt` (sql_dump), SHA-256 `ba6c6adebaf536c6...`. Raw snapshot: 45 rows x 6 columns. Every number below is generated from the metric registry (`04_metrics.json`) and carries a lineage marker; `scripts/lineage.py verify` re-checks prose against computation.

Database query used (recorded verbatim): `SELECT s.specimen_id, s.species, s.site, m.petal_length, m.petal_width, m.sepal_length FROM specimens s JOIN measurements m ON s.specimen_id=m.specimen_id`

## 1. Data dictionary and profile

| column | type | missing | missing % | unique | role/unit |
|---|---|---|---|---|---|
| specimen_id | numeric | 0 | 0.0 | 45 | - |
| species | categorical | 0 | 0.0 | 3 | target |
| site | categorical | 0 | 0.0 | 2 | - |
| petal_length | numeric | 0 | 0.0 | 41 | - |
| petal_width | numeric | 0 | 0.0 | 37 | - |
| sepal_length | numeric | 0 | 0.0 | 43 | - |

## 2. Cleaning: rules applied and their row-level impact

Raw rows: 45 <!-- metric:rows_raw value=45 -->. Cleaned rows: 45 <!-- metric:rows_cleaned value=45 -->. Rows removed: 0 <!-- metric:rows_removed value=0 -->. No value was changed silently; each rule below lists how many rows/cells it touched, and `03_clean.json` records the affected source row ids.

| rule | action | rows/cells affected | detail |
|---|---|---|---|

## 3. Descriptive statistics (cleaned data)

| column | n | mean | SD | median | Q1 | Q3 | min | max | skewness |
|---|---|---|---|---|---|---|---|---|---|
| petal_length | 45 | 3.488 | 1.691 | 3.520 | 1.820 | 5.390 | 0.600 | 6.140 | 0.01 |
| petal_width | 45 | 1.119 | 0.686 | 1.120 | 0.450 | 1.880 | 0.090 | 2.200 | 0.07 |
| sepal_length | 45 | 5.648 | 0.839 | 5.690 | 4.850 | 6.380 | 4.210 | 7.470 | -0.07 |

- **species** distribution — setosa: 15 (33.3%), versicolor: 15 (33.3%), virginica: 15 (33.3%).
- **site** distribution — site_1: 24 (53.3%), site_2: 21 (46.7%).

## 4. Group comparisons

### petal_length by species

| group | n | mean | SD | median | 95% CI of mean |
|---|---|---|---|---|---|
| setosa | 15 | 1.486 | 0.358 | 1.500 | [1.305, 1.667] |
| versicolor | 15 | 3.473 | 0.290 | 3.520 | [3.326, 3.620] |
| virginica | 15 | 5.505 | 0.347 | 5.520 | [5.330, 5.681] |

- **one_way_anova**: statistic = 546.151, p < 0.001; effect size eta_squared = 0.963.
- **kruskal_wallis**: statistic = 39.141, p < 0.001.
- Interpretation: Mean petal_length ranges from 1.49 (setosa) to 5.51 (virginica) across species groups; the primary test (one_way_anova) rejects equal group distributions at the 5% level (p < 0.001); check the effect size before calling the difference practically important. Both parametric and rank tests are reported so the conclusion does not hinge on one set of assumptions.

### petal_width by species

| group | n | mean | SD | median | 95% CI of mean |
|---|---|---|---|---|---|
| setosa | 15 | 0.322 | 0.151 | 0.290 | [0.246, 0.398] |
| versicolor | 15 | 1.095 | 0.151 | 1.120 | [1.019, 1.172] |
| virginica | 15 | 1.940 | 0.179 | 1.950 | [1.850, 2.030] |

- **one_way_anova**: statistic = 380.543, p < 0.001; effect size eta_squared = 0.948.
- **kruskal_wallis**: statistic = 39.161, p < 0.001.
- Interpretation: Mean petal_width ranges from 0.322 (setosa) to 1.94 (virginica) across species groups; the primary test (one_way_anova) rejects equal group distributions at the 5% level (p < 0.001); check the effect size before calling the difference practically important. Both parametric and rank tests are reported so the conclusion does not hinge on one set of assumptions.

### sepal_length by species

| group | n | mean | SD | median | 95% CI of mean |
|---|---|---|---|---|---|
| setosa | 15 | 4.732 | 0.386 | 4.600 | [4.536, 4.928] |
| versicolor | 15 | 5.727 | 0.505 | 5.690 | [5.471, 5.982] |
| virginica | 15 | 6.486 | 0.389 | 6.410 | [6.289, 6.683] |

- **one_way_anova**: statistic = 62.612, p < 0.001; effect size eta_squared = 0.749.
- **kruskal_wallis**: statistic = 32.643, p < 0.001.
- Interpretation: Mean sepal_length ranges from 4.73 (setosa) to 6.49 (virginica) across species groups; the primary test (one_way_anova) rejects equal group distributions at the 5% level (p < 0.001); check the effect size before calling the difference practically important. Both parametric and rank tests are reported so the conclusion does not hinge on one set of assumptions.

## 5. Correlations (pairwise-complete rows)

| pair | n | Pearson r | p | Spearman rho | p |
|---|---|---|---|---|---|
| petal_length vs petal_width | 45 | 0.945 | p < 0.001 | 0.856 | p < 0.001 |
| petal_length vs sepal_length | 45 | 0.854 | p < 0.001 | 0.813 | p < 0.001 |
| petal_width vs sepal_length | 45 | 0.840 | p < 0.001 | 0.804 | p < 0.001 |

Correlation is not causation; p-values are unadjusted unless the plan requested a multiple-comparison correction (see statistics file).

## 6. Baseline model

Target `species` (classification baseline, kNN k=5, 5-fold stratified CV, n = 45). CV accuracy = 1.000 <!-- metric:model_cv_accuracy value=1.0 --> vs majority-class baseline 0.333.

Confusion matrix (rows = actual, columns = predicted) and per-class precision/recall are in `04_statistics.json`. This is an untuned baseline for orientation, not a production classifier.

## 7. Charts

Chart choice follows data shape (see `resources/chart-selection-guide.md`); every chart's numbers are exported to `chart_data.csv` and match the tables above.

- `boxplot_petal_length_by_species.svg` — boxplot of petal_length, species (n=45). shows spread, median and outliers per group, not just the mean
- `group_means_petal_length_by_species.svg` — bar_mean_ci of petal_length, species (n=45). mean with 95% CI; axis starts at zero so differences are not exaggerated
- `histogram_petal_length.svg` — histogram of petal_length (n=45). distribution shape behind the mean/median and the normality assumption checks
- `scatter_petal_width_vs_petal_length.svg` — scatter of petal_length, petal_width (n=45). strongest correlation pair; the plot shows whether r is driven by a few points

## 8. Anomalies, missing data and uncertainty

- [note] 3 correlation pairs computed; p-values are unadjusted. With this many pairs, treat isolated p<0.05 results cautiously (multiple comparisons).

Missing values were kept as missing and handled pairwise / per-group; counts are in the profile table. Outliers were flagged by the 1.5xIQR rule and kept in the data (flagged in the cleaning log); rank-based tests are reported alongside parametric ones so their influence is visible; they remain visible in the cleaning log either way.

## 9. Reproducibility and step ledger

| step | status | rows in | rows out | outputs |
|---|---|---|---|---|
| ingest | ok | None | 45 | 01_ingest.json, raw_snapshot.csv |
| profile | ok | 45 | 45 | 02_profile.json |
| clean | ok | 45 | 45 | 03_clean.json, cleaned.csv |
| analyze | ok | 45 | 45 | 04_statistics.json, 04_metrics.json |
| charts | ok | 45 | 45 | 05_charts.json, chart_data.csv |
| report | running | 45 | None | 06_report.json, 06_report.md |

Re-run: `python3 scripts/pipeline.py run --input <source> --plan <plan.json> --work <work> --output <output>`. Steps whose input hash and parameters are unchanged are skipped (idempotent); `--force` re-runs everything. Any headline number can be traced with `python3 scripts/lineage.py query --metrics 04_metrics.json --metric <id> --ledger step_ledger.json`.

## 10. Limitations

- Observational data: group differences and correlations are associational, not causal.
- Cleaning choices (missing policy, outlier handling) are recorded in the cleaning log; different defensible choices would move the numbers, which is why each rule's row impact is quantified.
- Statistics are computed with the Python standard library only; methods and formulas are named next to each result so they can be recomputed in any statistics package.
