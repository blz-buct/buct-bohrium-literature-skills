# Statistical analysis report — example-illustrative

**Research question.** Do score and biomarker differ by arm, and is responder rate associated with arm? (illustrative example data)

## 1. Data and provenance

- Source: `/home/hatch/workspace/bohrium/challenge-c0e1e220-submission/examples/sample-data.csv` (csv, 6203 bytes, sha256 `8661ed8b310215af…`)
- Rows × columns as loaded: 181 × 7; alpha = 0.05; bootstrap seed = 20261211; dependencies: Python standard library only.
- Exact duplicate rows beyond first occurrence: 1 (policy: exact; removals itemized in cleaning_log.json). Outliers are flagged, never silently removed.

| column | kind | n missing (%) | coercion failures | unit |
|---|---|---|---|---|
| subject_id | text_or_id | 0 (0.0%) | — | not confirmed |
| arm | categorical | 0 (0.0%) | — | not confirmed |
| age_years | numeric_continuous | 0 (0.0%) | 0 | days / age — confirm unit and reference date |
| sex | categorical | 0 (0.0%) | — | not confirmed |
| biomarker_mg | numeric_continuous | 2 (1.105%) | 0 | milligram (mg) |
| score | numeric_continuous | 1 (0.552%) | 0 | not confirmed |
| responder | categorical | 0 (0.0%) | — | not confirmed |
- ⚠ column 'age_years': unit hint 'days / age — confirm unit and reference date' from name only — confirm unit with data dictionary before reporting magnitudes
- ⚠ column 'biomarker_mg': unit hint 'milligram (mg)' from name only — confirm unit with data dictionary before reporting magnitudes
- ⚠ 1 exact duplicate row(s) beyond first occurrence in 1 group(s)

Missing-data policy: complete-case per analysis; n and missing counts reported for every result; missing values are never treated as 0 and never imputed by this workflow.

## 2. Descriptive statistics

SD uses ddof=1; quantiles are type-7 linear interpolation. Mean CI is a t interval for the population mean — not a range for individual observations.

### age_years (n=180, missing=0)

mean 52.21, SD 8.753, median 52, IQR [46, 58], range [26, 74], skew -0.108, mean 95% CI [50.92, 53.5]. Outliers flagged (retained): 1.
- control: n=60, mean 52.77, SD 9.392, median 54, IQR [45, 58], range [34, 74]
- high_dose: n=60, mean 52.45, SD 8.456, median 51.5, IQR [47, 59], range [34, 68]
- low_dose: n=60, mean 51.42, SD 8.468, median 52, IQR [46, 57.25], range [26, 73]

### biomarker_mg (n=178, missing=2)

mean 12.95, SD 9.897, median 10.7, IQR [7.473, 15.71], range [2.21, 96.4], skew 4.2, mean 95% CI [11.49, 14.42]. Outliers flagged (retained): 6.
- control: n=58, mean 15.21, SD 8.893, median 13.58, IQR [9.562, 20.05], range [3.76, 56.35]
- high_dose: n=60, mean 9.67, SD 4.861, median 9.445, IQR [6.022, 12.75], range [2.21, 25.06]
- low_dose: n=60, mean 14.06, SD 13.29, median 11.72, IQR [7.705, 14.68], range [3.36, 96.4]

### score (n=179, missing=1)

mean 53.89, SD 10.69, median 54.1, IQR [48.65, 58.4], range [25.2, 148], skew 3.66, mean 95% CI [52.31, 55.46]. Outliers flagged (retained): 7.
- control: n=59, mean 53.35, SD 15.09, median 52.3, IQR [47.95, 57.05], range [25.2, 148]
- high_dose: n=60, mean 55.55, SD 7.913, median 55.65, IQR [49.65, 59.88], range [33.1, 76.8]
- low_dose: n=60, mean 52.75, SD 7.354, median 52.85, IQR [48.33, 58.05], range [33, 65.7]

## 3. Group comparisons (assumption-checked)

Multiplicity: 3 primary comparison(s); headline correction = holm; raw, Holm, BH and Bonferroni p-values all reported in analysis.json.

### score by arm

- Method choice: normality not established for ['control'] -> Kruskal-Wallis primary; ANOVA as sensitivity
- Kruskal-Wallis test: H(2) = 4.047, p = 0.132, epsilon² = 0.0116; group medians {'control': 52.3, 'high_dose': 55.65, 'low_dose': 52.85}.
- Sensitivity (one-way ANOVA): p = 0.322.
- Pairwise follow-ups (Holm-adjusted within this value):
  - control vs high_dose: median diff -3.35, mean diff -2.206, Mann-Whitney Holm p = 0.197, Welch Holm p = 0.644
  - control vs low_dose: median diff -0.55, mean diff 0.5924, Mann-Whitney Holm p = 0.797, Welch Holm p = 0.787
  - high_dose vs low_dose: median diff 2.8, mean diff 2.798, Mann-Whitney Holm p = 0.218, Welch Holm p = 0.141
- An omnibus p-value says only that not all groups are equal; which groups differ, by how much, is in the pairwise effect estimates above.

### biomarker_mg by arm

- Method choice: normality not established for ['control', 'high_dose', 'low_dose'] -> Kruskal-Wallis primary; ANOVA as sensitivity
- Kruskal-Wallis test: H(2) = 15.22, p = 4.95e-04, epsilon² = 0.0756; group medians {'control': 13.58, 'high_dose': 9.445, 'low_dose': 11.725}.
- Sensitivity (one-way ANOVA): p = 0.005.
- Pairwise follow-ups (Holm-adjusted within this value):
  - control vs high_dose: median diff 4.135, mean diff 5.542, Mann-Whitney Holm p = 3.22e-04, Welch Holm p = 2.06e-04
  - control vs low_dose: median diff 1.855, mean diff 1.156, Mann-Whitney Holm p = 0.084, Welch Holm p = 0.579
  - high_dose vs low_dose: median diff -2.28, mean diff -4.386, Mann-Whitney Holm p = 0.057, Welch Holm p = 0.038
- An omnibus p-value says only that not all groups are equal; which groups differ, by how much, is in the pairwise effect estimates above.

### age_years by sex

- Method choice: both groups approximately normal -> Welch t primary (robust to unequal variances); Mann-Whitney U as sensitivity
- Mean age_years was 52.61 in F (n=83) and 51.87 in M (n=97); the estimated mean difference (F − M) is 0.7485 (95% CI [-1.84, 3.337]), Hedges g = 0.085 (95% CI [-0.207, 0.3769]). Welch's independent-samples t-test: t(173.6) = 0.571, p = 0.569, Holm-adjusted p = 0.569 across the planned family. This is not evidence of no difference: the CI above shows the range of effect sizes still compatible with the data at this sample size. A claim of equivalence would need a pre-specified equivalence margin and an equivalence test, which was not done.
- Sensitivity (Mann-Whitney U test): p = 0.585.

## 4. Categorical associations

### arm × responder (n=180, excluded missing=0)

Table (rows ['control', 'high_dose', 'low_dose'], cols ['no', 'yes']): [[39, 21], [18, 42], [28, 32]]. Chi-square(2) = 14.76, p = 6.25e-04, Cramér's V = 0.286. Minimum expected count 28.3.
- Association in a contingency table is not causation; confounders are not adjusted here.

## 5. Correlations

- age_years vs score (n=179 pairs): Spearman rank correlation = 0.0588 (95% CI [-0.0886, 0.2038]), p = 0.434. normality x: approximately_normal, y: non_normal -> Spearman (rank, monotone) primary; Pearson sensitivity. Inspect scatter: Spearman does not capture non-monotone structure either. Correlation does not imply causation; check the scatter plot for curvature and influential points.
- biomarker_mg vs score (n=177 pairs): Spearman rank correlation = -0.0875 (95% CI [-0.232, 0.06076]), p = 0.247. normality x: non_normal, y: non_normal -> Spearman (rank, monotone) primary; Pearson sensitivity. Inspect scatter: Spearman does not capture non-monotone structure either. Correlation does not imply causation; check the scatter plot for curvature and influential points.

## 6. Regression

### score ~ age_years + biomarker_mg (n=177, excluded missing=3)

R² = 0.00208, adjusted R² = -0.00939, residual SD = 10.8, overall F(2, 174) = 0.1814, p = 0.834. R² is in-sample variance explained, not predictive accuracy on new data.

| term | estimate | SE | 95% CI | p | VIF |
|---|---|---|---|---|---|
| (intercept) | 54.79 | 4.971 | [44.98, 64.6] | 9.21e-22 | — |
| age_years | -0.005166 | 0.09398 | [-0.1907, 0.1803] | 0.956 | 1.02 |
| biomarker_mg | -0.0487 | 0.08274 | [-0.212, 0.1146] | 0.557 | 1.02 |

Residual normality verdict: non_normal (Anderson-Darling p=2.57e-11 < 0.05; Jarque-Bera p=0 < 0.05; |skew|=3.692 or |excess kurtosis|=33.321 large). Heteroscedasticity screen: corr(|residual|, fitted) r = -0.0346, p = 0.647. Coefficients are adjusted associations; causal reading requires a design that supports it. VIF > 5–10 flags collinearity that inflates SEs.

## 7. Proportions

- control: 0.35 (21/60), Wilson 95% CI [0.2417, 0.4764]
- high_dose: 0.7 (42/60), Wilson 95% CI [0.5749, 0.801]
- low_dose: 0.5333 (32/60), Wilson 95% CI [0.4089, 0.6537]

## 8. Figures

- `box_score_by_arm.svg` — numeric by group -> box + raw points (shows centre, spread, skew, outliers and n; bar-of-means would hide all but the mean)
- `box_biomarker_mg_by_arm.svg` — numeric by group -> box + raw points (shows centre, spread, skew, outliers and n; bar-of-means would hide all but the mean)
- `box_age_years_by_sex.svg` — numeric by group -> box + raw points (shows centre, spread, skew, outliers and n; bar-of-means would hide all but the mean)
- `hist_age_years.svg` — single numeric distribution -> histogram with mean/median marks (gap between them visualizes skew)
- `hist_biomarker_mg.svg` — single numeric distribution -> histogram with mean/median marks (gap between them visualizes skew)
- `hist_score.svg` — single numeric distribution -> histogram with mean/median marks (gap between them visualizes skew)
- `scatter_score_vs_age_years.svg` — two numeric variables -> scatter; OLS line shown because a linear fit is reported, check curvature/outliers visually before trusting r
- `scatter_score_vs_biomarker_mg.svg` — two numeric variables -> scatter; OLS line shown because a linear fit is reported, check curvature/outliers visually before trusting r
- `prop_responder.svg` — proportions by group -> bars from 0 with Wilson CI whiskers (never truncated axis, never pie)

## 9. Limitations and what was NOT done

- Unit of 'age_years' was not confirmed by a data dictionary; magnitudes are reported in raw data units.
- Unit of 'biomarker_mg' was not confirmed by a data dictionary; magnitudes are reported in raw data units.
- Unit of 'score' was not confirmed by a data dictionary; magnitudes are reported in raw data units.
- Outliers flagged in age_years, biomarker_mg, score were retained; a sensitivity analysis excluding them (with justification) is recommended before publication if conclusions are borderline.
- No causal claim is made: group differences/associations from observational data may reflect confounding, selection, or reverse causation.
- No equivalence/non-inferiority test, no imputation, no outlier deletion, and no post-hoc subgroup hunting were performed.
- Effect-size magnitude labels (small/medium/large) follow generic Cohen conventions and must be re-judged against domain thresholds.
- Normality verdicts combine Anderson-Darling, Jarque-Bera, skew and kurtosis; with large n formal tests reject trivial departures, so magnitude criteria dominate there (recorded per test).

## 10. Reproduction

Re-run: `profile_data.py` → `analyze.py` (plan recorded inside analysis.json as `plan_used`) → `make_charts.py` → `report.py` → `verify.py`. All scripts are Python-standard-library only; the source file fingerprint (sha256) above pins the exact input bytes; bootstrap uses the recorded seed. verify.py independently recomputes headline numbers from the cleaned data and checks report/JSON consistency.
