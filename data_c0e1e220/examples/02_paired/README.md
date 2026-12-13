# Example 2 — paired before/after (paired t test)

Minimal end-to-end case: did the coaching programme change each participant's
score from pre to post?

## Data

`data/pre_post.csv` — synthetic and fixed, rebuilt byte-for-byte by
`../generate_example_data.py` (seed 20240102):

| column | meaning |
| --- | --- |
| `participant_id` | 1..24, unique, the pairing unit |
| `pre_score` / `post_score` | score before and after coaching |
| `cohort` | A/B label, not used by the comparison |

The true mean within-pair change is +5 points (SD 3.5). `case.json` declares
one `paired` comparison (`cmp_pre_post`, pre `pre_score`, post `post_score`,
unit `participant_id`, alpha 0.05, two-sided).

## Method choice (made by `choose_test.py`)

The within-pair differences pass the Shapiro-Wilk normality gate with n = 24,
so the pipeline selects the paired t test with Cohen's dz. Sensitivity check:
Wilcoxon signed-rank.

## Expected conclusion

- Paired t = **7.779** (df 23), two-sided **p = 6.9e-08**
- Mean within-pair change (post - pre) = **+5.2** points, 95% CI [3.82, 6.58]
- Cohen's dz = **1.588** (large)
- Decision: **reject H0**; scores increase from pre to post (`direction: increase`).
- Sensitivity: Wilcoxon signed-rank p ≈ 1e-06 — same decision.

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
`case_id = "example-paired"` and `verification.passed = true`.
Observed: `checks: 40 passed, 0 failed (1 skipped)`.

## Layout after a run

```
work/explore.json   work/plan.json   work/checks.json
out/analysis.json   out/analysis.md  out/check_report.md  out/result.json
out/tables/         out/figures/     (SVG before/after line plot)
```
