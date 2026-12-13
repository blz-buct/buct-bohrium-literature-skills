# Statistical analysis report — example-paired

**Research question.** Does systolic BP change from baseline to week 8 within subjects? (illustrative)

## 1. Data and provenance

- Source: `/home/hatch/workspace/bohrium/challenge-c0e1e220-submission/examples/sample-paired.csv` (csv, 1488 bytes, sha256 `a062f15a7f02e21b…`)
- Rows × columns as loaded: 79 × 3; alpha = 0.05; bootstrap seed = 20261211; dependencies: Python standard library only.
- Exact duplicate rows beyond first occurrence: 0 (policy: exact; removals itemized in cleaning_log.json). Outliers are flagged, never silently removed.

| column | kind | n missing (%) | coercion failures | unit |
|---|---|---|---|---|
| subject_id | text_or_id | 0 (0.0%) | 79 | not confirmed |
| timepoint | categorical | 0 (0.0%) | 79 | not confirmed |
| sbp_mmhg | numeric_continuous | 0 (0.0%) | 0 | not confirmed |

Missing-data policy: complete-case per analysis; n and missing counts reported for every result; missing values are never treated as 0 and never imputed by this workflow.

## 2. Descriptive statistics

SD uses ddof=1; quantiles are type-7 linear interpolation. Mean CI is a t interval for the population mean — not a range for individual observations.

### sbp_mmhg (n=79, missing=0)

mean 115.7, SD 12.31, median 116.8, IQR [107.8, 124.7], range [75.9, 142.2], skew -0.541, mean 95% CI [113, 118.5]. Outliers flagged (retained): 1.
- baseline: n=40, mean 118.5, SD 11.65, median 119, IQR [110.8, 125.8], range [86.3, 142.2]
- week8: n=39, mean 112.9, SD 12.45, median 112.7, IQR [106.3, 121.3], range [75.9, 137.4]

## 3. Group comparisons (assumption-checked)

Multiplicity: 1 primary comparison(s); headline correction = holm; raw, Holm, BH and Bonferroni p-values all reported in analysis.json.

### sbp_mmhg by design

- Method choice: differences approximately normal -> paired t primary; Wilcoxon signed-rank as sensitivity
- Paired comparison on 39 complete pairs (baseline − week8). Mean within-pair difference 6.344 (95% CI [4.79, 7.898]), Cohen dz = 1.32. paired t-test: t(38) = 8.26, p = 5.14e-10, Holm-adjusted p = 5.14e-10 across the planned family. This is evidence against the null hypothesis of no difference at the stated alpha; it does not by itself establish practical importance or causation — judge the effect estimate and its CI against a domain-meaningful threshold.
- Sensitivity (Wilcoxon signed-rank test): p = 6.52e-07.

## 8. Figures

- `hist_sbp_mmhg.svg` — single numeric distribution -> histogram with mean/median marks (gap between them visualizes skew)

## 9. Limitations and what was NOT done

- Unit of 'sbp_mmhg' was not confirmed by a data dictionary; magnitudes are reported in raw data units.
- Outliers flagged in sbp_mmhg were retained; a sensitivity analysis excluding them (with justification) is recommended before publication if conclusions are borderline.
- No causal claim is made: group differences/associations from observational data may reflect confounding, selection, or reverse causation.
- No equivalence/non-inferiority test, no imputation, no outlier deletion, and no post-hoc subgroup hunting were performed.
- Effect-size magnitude labels (small/medium/large) follow generic Cohen conventions and must be re-judged against domain thresholds.
- Normality verdicts combine Anderson-Darling, Jarque-Bera, skew and kurtosis; with large n formal tests reject trivial departures, so magnitude criteria dominate there (recorded per test).

## 10. Reproduction

Re-run: `profile_data.py` → `analyze.py` (plan recorded inside analysis.json as `plan_used`) → `make_charts.py` → `report.py` → `verify.py`. All scripts are Python-standard-library only; the source file fingerprint (sha256) above pins the exact input bytes; bootstrap uses the recorded seed. verify.py independently recomputes headline numbers from the cleaned data and checks report/JSON consistency.
