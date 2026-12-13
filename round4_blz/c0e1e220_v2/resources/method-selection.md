# Method-selection decision rules (implemented in scripts/analyze.py)

Assumption checks run **before** any test, and the chosen method plus its
reason are recorded in `analysis.json: method_rationale`. The non-chosen
family always runs as a sensitivity analysis; disagreement is flagged, never
hidden.

## Step 0 — design before distribution
1. **Paired or independent?** Same subject/unit measured twice (pre/post,
   matched pairs) → paired methods on within-pair differences. Treating
   paired data as independent inflates n and understates SE. Incomplete
   pairs are excluded **and counted**.
2. **How many groups?** 2 → two-sample; ≥3 → omnibus (ANOVA/Kruskal-Wallis)
   + Holm-adjusted pairwise follow-ups. Never run repeated two-sample t-tests
   across 3+ groups without correction.
3. **Outcome type?** Continuous → location tests; binary/categorical →
   proportions/chi-square/Fisher; counts with exposure → rate methods
   (out of scope here — say so rather than forcing a t-test).

## Normality assessment (per group; on differences if paired)
Anderson-Darling + Jarque-Bera + adjusted skew/kurtosis, combined:
- n < 8: verdict `undetermined_small_n` — formal tests unreliable; prefer
  rank-based or report both.
- 8 ≤ n ≤ 200: non-normal if AD or JB p < alpha, or |skew| > 1, or
  |excess kurtosis| > 3.
- n > 200: formal tests reject trivial departures, so verdict rests on
  |skew| ≤ 1 and |kurtosis| ≤ 3; formal p-values still recorded.

## Two independent groups
| Situation | Primary | Sensitivity |
|---|---|---|
| both approx. normal | Welch t (never assumes equal variances) | Mann-Whitney U |
| non-normal, min n < 15 | Mann-Whitney U (exact p if no ties & na·nb ≤ 400) | Welch t |
| non-normal, min n ≥ 15 | Welch t (CLT; targets mean difference) | Mann-Whitney U — if they disagree, trust rank result, investigate skew/outliers |
| zero variance both groups | no test (degenerate, stated) | — |

Always also: median-difference bootstrap CI (seeded), Cohen d / Hedges g with
CI, rank-biserial r + P(a>b), precision context (minimum detectable d at 80%
power). Student t is available but never the default: Welch loses almost
nothing when variances are equal and protects when they are not.

## Paired
Differences approx. normal → paired t (+ Cohen dz). Otherwise → Wilcoxon
signed-rank (exact p for n ≤ 25 without ties; zero differences dropped and
counted) + matched rank-biserial r.

## k groups
All normal + Brown-Forsythe (median Levene) p ≥ alpha → one-way ANOVA
(eta² and omega²). Heterogeneous variances or non-normality →
Kruskal-Wallis (epsilon²). Pairwise: Mann-Whitney + Welch, Holm-adjusted
within the value's pairwise family.

## Categorical
Chi-square independence + Cramér's V + standardized residuals + expected
counts. Any expected < 5 → warning; 2×2 → Fisher exact preferred, odds ratio
with Woolf CI (Haldane-Anscombe if a cell is 0, flagged). Proportions get
Wilson score CIs (never Wald).

## Correlation / regression
Both approx. normal → Pearson r (Fisher-z CI); otherwise Spearman rho.
Always look at the scatter: neither captures non-monotone structure.
OLS regression: coefficients with SE/CI/p, R² + adjusted R², residual SD,
overall F, VIF, residual-normality verdict, heteroscedasticity screen.
Coefficients are adjusted associations, not causal effects.

## Multiplicity
The family = primary test of each planned comparison. Raw p, Holm (FWER),
Benjamini-Hochberg (FDR) and Bonferroni are all reported; the headline method
is fixed in the plan **before** seeing results (default Holm). Pairwise
follow-ups are Holm-adjusted within their own family.

## Chart choice
- one numeric → histogram with mean/median marks (gap shows skew)
- numeric × group → box + jittered raw points (n ≤ 200/group); never
  bar-of-means (hides spread, skew, n), never truncated axis
- two numeric → scatter; OLS line only if a linear fit is reported
- proportions × group → bars from 0 with Wilson CI whiskers; never pie
- paired pre/post → slope/spaghetti or difference histogram (report the
  difference distribution, not two independent boxes alone)
