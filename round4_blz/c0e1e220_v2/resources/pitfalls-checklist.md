# Pitfalls checklist — the seven failure modes, and where each is handled

Run through this before writing any conclusion. Each item names the script
output that proves it was checked.

## 1. Missing values
- [ ] Missing counted per column and per group (`profile.json`,
      `analysis.json: missing_info`); tokens NA/n/a/null/… recognized, never
      read as 0.
- [ ] n reported for **every** analysis (complete-case n differs per test).
- [ ] Missing > 20% in a key column → mechanism discussed; conclusion hedged.
- [ ] No imputation unless a stated model justifies it (this workflow: none).

## 2. Outliers
- [ ] Flagged by 1.5×IQR fences and MAD robust-z > 3.5 (`profile.json:
      outlier_flags`), retained by default.
- [ ] Any exclusion justified in writing + sensitivity analysis with/without.
- [ ] Mean vs median gap checked as a skew/outlier symptom.

## 3. Duplicate records
- [ ] Exact duplicate rows counted and removed only under a logged policy
      (`cleaning_log.json` lists row indices).
- [ ] Repeated IDs checked separately (`--id-column`): same subject twice in
      an "independent" analysis is a design error, not a data-cleaning detail.

## 4. Statistical assumptions
- [ ] Normality per group (or on paired differences): AD + JB + skew/kurtosis
      verdict recorded before method choice.
- [ ] Variance homogeneity: Brown-Forsythe; Welch default avoids the issue.
- [ ] Paired vs independent structure respected; k ≥ 3 groups → omnibus test,
      not repeated t-tests.
- [ ] Expected counts ≥ 5 for chi-square, else Fisher/exact/collapse.
- [ ] Regression: residual normality, heteroscedasticity screen, VIF.

## 5. Chart choice
- [ ] Box + raw points for group comparisons; histogram for distributions;
      scatter for two numeric; proportion bars from 0 with Wilson whiskers.
- [ ] No pie, no truncated bar axis, no dual axis, no bar-of-means hiding n.

## 6. Code running / reproducibility
- [ ] Standard-library-only scripts (no scipy/numpy version roulette);
      source sha256, plan, seed, alpha recorded in outputs.
- [ ] `verify.py` independently recomputes headline numbers (different code
      path) and checks p/CI/n invariants; FAIL blocks delivery.
- [ ] Report numbers generated from analysis.json, never hand-typed.

## 7. Database fields / units / types
- [ ] SQLite: schema introspected (tables, declared types, row counts),
      read-only connection, table choice stated if auto-picked.
- [ ] Declared type ≠ actual content: coercion failures logged per column;
      numeric-looking codes (e.g. 1/2/3 categories) flagged as
      `numeric_few_distinct` for human confirmation.
- [ ] Units confirmed from data dictionary; name-based hints (mg/µg/MPa/%)
      are warnings, not facts. Percent strings converted explicitly and logged.

## Interpretation traps (final read-through)
- [ ] Effect size + CI lead; p never stands alone; adjusted p shown.
- [ ] No "proves / effective / no difference" overclaims; non-significant
      results state which effects remain compatible.
- [ ] Association vs causation language matches the design.
- [ ] Limitations section present and specific (not boilerplate).
