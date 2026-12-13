# Example 1 — two independent groups (Welch t test)

Minimal end-to-end case: does the new teaching method change the mean exam
score compared with the control group?

## Data

`data/measurements.csv` — synthetic and fixed, rebuilt byte-for-byte by
`../generate_example_data.py` (seed 20240101):

| column | meaning |
| --- | --- |
| `participant_id` | 1..60, unique |
| `group` | `control` / `treatment`, 30 each |
| `score` | exam score, control ~ N(66, 8), treatment ~ N(72, 8) |

`case.json` declares one `two_group` comparison (`cmp_exam_score`, outcome
`score`, group `group`, alpha 0.05, two-sided) and the output contract.
`expected.json` pins the expected statistical evidence used by
`scripts/check_analysis.py`.

## Method choice (made by `choose_test.py`, not hard-coded)

Both groups pass the Shapiro-Wilk normality gate and Levene's test does not
reject equal variances, so the pipeline selects Welch's t test (chosen even
when variances look equal: it keeps type-I error near alpha and loses almost
nothing). Sensitivity checks: Student's t and Mann-Whitney U.

## Expected conclusion

- Welch t = **-3.003** (df 55.6), two-sided **p = 0.0040**
- Cohen's d = **-0.775** (medium), 95% CI [-1.300, -0.251]
- Mean difference (control - treatment) = **-6.153** points, 95% CI [-10.26, -2.05]
- Decision: **reject H0**, the treatment group scores higher on average.
- Sensitivity: Student t p = 0.0039; Mann-Whitney p = 0.0042 — same decision.

The direction is reported as "higher in treatment" because control minus
treatment is negative.

## Run it

From this directory (any Python 3.9+; no third-party packages required):

```bash
python ../../scripts/explore_data.py   --input . --work work --output out
python ../../scripts/choose_test.py    --input . --work work --output out
python ../../scripts/run_test.py       --input . --work work --output out
python ../../scripts/check_analysis.py --input . --work work --output out
python ../../scripts/assemble_result.py --input . --work work --output out
```

Expected: every command exits 0; the last one writes `out/result.json` with
`case_id = "example-two-group"`, `status = "ok"` and
`verification.passed = true`. Observed: `checks: 40 passed, 0 failed (1 skipped)`.

## Layout after a run

```
work/explore.json      profile + suggested candidates
work/plan.json         chosen method, gates, sensitivity checks
work/checks.json       independent verification report
out/analysis.json      full evidence trail
out/analysis.md        human-readable memo
out/tables/            descriptives per comparison
out/figures/           SVG box/scatter figure
out/check_report.md    verification memo
out/result.json        platform deliverable
```
