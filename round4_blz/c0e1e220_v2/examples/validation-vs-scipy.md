# Validation of scripts/statlib.py against scipy (development-time only)

The skill itself depends only on the Python standard library. During
development, every statistic in `statlib.py` was cross-checked against
scipy 1.11.4 / numpy 1.26.4 on seeded random data (normal samples n=20–30,
exact-test small samples, a 2×2 table, and a 2-predictor OLS fit).
Reproduce by importing `statlib` next to scipy and comparing the same calls.

| Quantity | max \|statlib − scipy\| |
|---|---|
| Welch t statistic / p | 8.2e-15 / 7.6e-15 |
| Student t p | 5.0e-15 |
| Paired t p | 1.2e-15 |
| Mann-Whitney U / p (normal approx.) | 0 / 0 |
| Mann-Whitney exact p (4 vs 5) | 0 |
| Wilcoxon signed-rank p | 0 |
| One-way ANOVA F / p | 2.7e-15 / 9.0e-17 |
| Kruskal-Wallis H / p | 2.8e-14 / 2.0e-16 |
| Brown-Forsythe Levene p | 1.2e-17 |
| Chi-square statistic / p | 0 / 3.4e-17 |
| Fisher exact 2×2 p | 2.7e-20 |
| Pearson r / p | 5.6e-17 / 3.3e-16 |
| Spearman rho | 0 |
| Adjusted skewness / excess kurtosis | 6.5e-15 / 3.1e-15 |
| Anderson-Darling statistic | 0 |
| Jarque-Bera statistic | 3.9e-16 |
| t quantile (0.975, df=17) | 3.6e-14 |
| Normal quantile (0.001) | 6.7e-15 |
| OLS coefficients (vs numpy lstsq) | ≤1.8e-15 |
| Holm / BH adjustment | exact on hand-checked example ([0.01,0.04,0.03] → Holm [0.03,0.06,0.06], BH [0.03,0.04,0.04]) |

All 28 checks passed at tolerance ≤1e-8 (exact/approx rank tests ≤2e-3).
