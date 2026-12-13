# Interpretation guide — writing conclusions the numbers actually support

## The order of every result sentence
1. **Estimate + CI + n** (how big, how precise, based on how much data)
2. **Effect size** in standardized or domain units
3. **Test statistic, df, p** (raw and multiplicity-adjusted)
4. **What it does and does not license** (practical importance, causality)

Example: "Mean score was 56.2 in high_dose (n=60) and 50.1 in control (n=59);
estimated difference 6.1 (95% CI [3.2, 9.0]), Hedges g = 0.74 [0.37, 1.11];
Welch t(116.4) = 4.18, p = 5.8e-05, Holm-adjusted p = 1.7e-04."

## p-value guardrails
- p is P(data at least this extreme | null), **not** P(null is true), not
  P(effect is real), not effect size.
- p = 0.04 is not "proof"; p = 0.06 is not "no effect". The CI is the
  informative object: it shows every effect size compatible with the data.
- Non-significant ≠ equivalent. Equivalence needs a pre-specified margin and
  an equivalence (TOST) test. Without one, write "no evidence of a difference
  at this precision; effects between X and Y remain compatible".
- Significant ≠ important. With n = 100,000, a trivial difference is
  "significant". Judge the estimate against a domain threshold.
- Never shop methods until p < 0.05. Primary method is chosen by assumptions
  recorded before the result; sensitivity results are reported either way.

## Confidence intervals
- A 95% CI is a procedure with 95% long-run coverage; informally, the range
  of parameter values reasonably compatible with the data.
- A CI for a **mean** is not a range for **individuals** (that is a prediction
  interval / reference range — much wider). Do not write "95% of patients
  fall in [CI]".
- CI width = precision. Same point estimate, wider CI = less information
  (smaller n, larger variance). Report estimate size and precision separately.
- If a 95% CI for a difference excludes 0, the corresponding two-sided test
  rejects at alpha = 0.05 — they must agree; if they don't, something is wrong.

## Effect sizes
- Cohen d / Hedges g: 0.2/0.5/0.8 = small/medium/large by convention only.
  A d = 0.2 on mortality can matter more than d = 0.8 on a questionnaire.
- Rank-biserial r and P(a>b) (common-language effect size) are often clearer:
  "a random treated subject outscores a random control with probability 0.71".
- eta² is descriptive and biased upward; omega² / epsilon² estimate the
  population share. R² is in-sample; adjusted R² penalizes predictors;
  neither is out-of-sample predictive accuracy.
- Odds ratios exaggerate relative risk when outcomes are common; report the
  two proportions and risk difference alongside.

## Uncertainty that statistics cannot remove
- Missing-data mechanism (MCAR/MAR/MNAR) is not verifiable from the observed
  data; complete-case analysis assumes it away — say so.
- Outlier exclusion is a judgment: flag, justify, sensitivity-test; never
  delete silently to reach significance.
- Confounding/selection/reverse causation in observational data: association
  language only ("was higher in", "was associated with"), never "caused /
  improved / proved" without a design that supports it.
- Unit ambiguity (µg vs mg = 1000×) dwarfs most statistical error: confirm
  units from the data dictionary before interpreting magnitudes.
