# Example 3 — categorical + numeric secondary outcome

End-to-end case with two comparisons, a 2×2 contingency table and a
numeric secondary outcome, demonstrating the Holm family correction.

## Data

`data/outcomes.csv` — synthetic and fixed, rebuilt byte-for-byte by
`../generate_example_data.py` (seed 20240103), 240 usable rows:

| column | meaning |
| --- | --- |
| `participant_id` | 1..240 |
| `arm` | `control` / `treatment` |
| `outcome` | `success` / `failure` (two rows have an empty outcome and are excluded) |
| `age` | integer age; two per arm are missing and are excluded for the age comparison |

`case.json` declares two comparisons:

1. `cmp_arm_pass_rate` — `categorical`, is success/failure independent of arm?
2. `cmp_arm_age` — `two_group`, do the arms differ in age?

Both two-sided at alpha 0.05; the family of two tests is Holm-corrected.

## Method choice (made by `choose_test.py`)

- `cmp_arm_pass_rate`: 2×2 table, every expected count ≥ 5 → **Pearson
  chi-square** (Fisher exact reported as sensitivity).
- `cmp_arm_age`: age is bounded and skewed for both arms (normality gate not
  met) → **Mann-Whitney U** (rank-biserial effect size), not a t test.

## Expected conclusions

- Pass rate: chi-square = **8.906** (df 1), p = **0.00284**, Holm-adjusted
  p = **0.00569**, Cramér's V = **0.201** (small). Reject H0: pass rate
  differs by arm.
- Age: Mann-Whitney U = **7730**, p = **0.221**, rank-biserial = **-0.092**
  (negligible). Do not reject H0 — report the absence of evidence explicitly
  as such, not as evidence of equality.
- Summary: 1 of 2 comparisons remains significant after Holm correction.

## Run it

From this directory:

```bash
python ../../scripts/explore_data.py   --input . --work work --output out
python ../../scripts/choose_test.py    --input . --work work --output out
python ../../scripts/run_test.py       --input . --work work --output out
python ../../scripts/check_analysis.py --input . --work work --output out
python ../../scripts/assemble_result.py --input . --work work --output out
```

Expected: every command exits 0; `out/result.json` has
`case_id = "example-categorical"`, `n_comparisons = 2`, `n_significant = 1`
and `verification.passed = true`. Observed: `checks: 68 passed, 0 failed (1 skipped)`
(including the chi-square p value recomputed from the statistic).

## Layout after a run

```
work/explore.json   work/plan.json   work/checks.json
out/analysis.json   out/analysis.md  out/check_report.md  out/result.json
out/tables/         out/figures/     (bar chart per comparison)
```
