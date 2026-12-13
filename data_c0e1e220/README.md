# 统计分析与解读 — submission package

Skill package for the Playground challenge **challenge-c0e1e220**
(统计分析与解读: statistical method selection, hypothesis testing, effect
sizes, confidence intervals and result interpretation on tabular research
data).

Pure Python 3.9+ standard library; no third-party dependencies, no network,
no model calls. The package is installed as a Skill under `/skills/<name>/`
and driven by the official DSH agent through five CLI steps.

## Quickstart

From the package root, reproduce any bundled example (each step exits 0):

```bash
python scripts/explore_data.py    --input examples/01_two_group --work work_example --output out_example
python scripts/choose_test.py     --input examples/01_two_group --work work_example --output out_example
python scripts/run_test.py        --input examples/01_two_group --work work_example --output out_example
python scripts/check_analysis.py  --input examples/01_two_group --work work_example --output out_example
python scripts/assemble_result.py --input examples/01_two_group --work work_example --output out_example
```

In the evaluator the defaults are the contract paths, so plain
`--input /input --work /app/work --output /app/output` works:

```bash
python /skills/<name>/scripts/explore_data.py   --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/choose_test.py    --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/run_test.py       --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/check_analysis.py --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/assemble_result.py --input /input --work /app/work --output /app/output
```

Outputs: `work/explore.json`, `work/plan.json`, `work/checks.json`,
`output/analysis.json`, `output/analysis.md`, `output/check_report.md`,
`output/tables/`, `output/figures/` and the deliverable
`output/result.json` (carrying every field from the case's
`output_contract.required_fields`).

## Layout

```
SKILL.md                     Skill instructions (frontmatter: name, description)
SUBMISSION.md                task / work / effect narrative with measured numbers
GITHUB_URL.txt               repository URL + entry file
README.md                    this file
scripts/
  explore_data.py            profile + clean data, propose candidate analyses
  choose_test.py             assumption gates -> justified method -> plan.json
  run_test.py                execute plan: statistics, effect sizes, CIs, memo
  check_analysis.py          independent verification of every number
  assemble_result.py         assemble the contract-compliant result.json
  design.py                  comparison resolution, gates, method choice
  stats_core.py              stdlib statistical engine (distributions, tests)
  common.py                  I/O, case loading, formatting, artifacts
tests/negative_tests.py      four deliberately wrong analyses, all must be caught
examples/
  generate_example_data.py   deterministic dataset generator (seeded)
  01_two_group/              Welch t example (case, data, expected, README)
  02_paired/                 paired t example
  03_categorical/            chi-square + Mann-Whitney, Holm family
```

## How it works

1. **Explore** (`explore_data.py`) parses CSV/TSV/TXT/JSON/JSONL/SQLite,
   records excluded rows (duplicates, missing outcome/group) instead of
   silently dropping them, profiles columns and proposes comparisons when
   `case.json` has none.
2. **Choose** (`choose_test.py`) runs explicit gates per comparison — normality
   (D'Agostino-Pearson), variance homogeneity (Levene/Brown-Forsythe), expected
   counts, paired-difference normality, minimum n — and records the selected
   method, why it was selected, sensitivity alternatives and the effect-size
   definition in `plan.json`.
3. **Run** (`run_test.py`) computes the primary test, effect size with 95% CI,
   sensitivity alternatives, Holm-adjusted p across the primary family,
   direction and a written conclusion. Every comparison record contains the
   data summary, assumptions with p values/verdicts, statistic, df, p, effect,
   decision, basis and file references.
4. **Check** (`check_analysis.py`) verifies independently: recomputes p from
   the recorded statistic/df (t, F, chi²), checks decision↔p consistency,
   adjusted-p consistency, CI coverage, conclusion wording, evidence
   completeness and artifact existence; compares to `expected.json` when the
   case provides one. Any failure → exit 1 and no `result.json` is assembled.
5. **Assemble** (`assemble_result.py`) refuses to run when verification failed,
   then emits `result.json` with provenance, hashes, uncertainty and
   limitations.

Method selection follows the gates, not the dataset: Welch t for normal
two-group data (chosen even when variances look equal), Mann-Whitney when
normality fails or n < 8/group, one-way/Welch ANOVA or Kruskal-Wallis for 2+
groups, paired t / Wilcoxon signed-rank for paired data, Pearson/Spearman for
correlation, chi-square with Fisher fallback for contingency tables. The
requested method is honoured only when compatible; otherwise the plan records
an override (or a violation when `force_method` is used). See
[SKILL.md](SKILL.md) for the full table.

## Bundled examples (fixed seeds, end-to-end)

| example | design | result |
| --- | --- | --- |
| `examples/01_two_group` | 60 subjects, control vs treatment | Welch t = -3.003 (df 55.6), p = 0.0040, Cohen's d = -0.775 (medium); reject H0, treatment higher |
| `examples/02_paired` | 24 before/after pairs | paired t = 7.779 (df 23), p = 6.9e-08, dz = 1.588 (large); reject H0, scores increase |
| `examples/03_categorical` | 240 subjects, arm × pass/fail + age | chi² = 8.906 (df 1), p = 0.00284 (Holm 0.00569), V = 0.201; age Mann-Whitney p = 0.221, rank-biserial -0.092; 1 of 2 significant |

Each example directory has a README with the expected numbers and the exact
reproduction commands.

## Verification evidence (measured on this machine, Windows, Python 3.13)

All five steps run on copies of the three examples in a temporary directory:

```
=== 01_two_group ===
  wrote explore.json (1 table(s), 1 proposed comparison(s), 0 blocker(s))
  planned 1 comparison(s): welch_t
  analysis status: ok (1 comparison(s), 0 blocked, 0 error(s))
  checks: 40 passed, 0 failed (1 skipped)
  result.json written: 1 comparison(s), 1 significant, verification passed
=== 02_paired ===
  planned 1 comparison(s): paired_t
  analysis status: ok (1 comparison(s), 0 blocked, 0 error(s))
  checks: 40 passed, 0 failed (1 skipped)
  result.json written: 1 comparison(s), 1 significant, verification passed
=== 03_categorical ===
  planned 2 comparison(s): chi_square, mann_whitney
  analysis status: ok (2 comparison(s), 0 blocked, 0 error(s))
  checks: 68 passed, 0 failed (1 skipped)
  result.json written: 2 comparison(s), 1 significant, verification passed
ACCEPT_FAILURES=0
```

The one skip per run is either "no family correction needed" (single
comparison) or "p recomputed from statistic" for rank/permutation p values
that have no closed form.

`python -m py_compile` over every script exits 0.

## Negative tests — the pipeline must refuse bad science

`python tests/negative_tests.py` builds four deliberately wrong submissions
and asserts that the tooling rejects each one; it exits 0 only when all four
are caught. Observed:

```
N1 method_mismatch              CAUGHT  choose_test exit=3, strict codes=['method_violation']; violation note: force_method=true keeps the requested method although the gate failed; run_test --strict refuses this plan unless --allow-violations is passed
N2 insufficient_sample          CAUGHT  run_test exit=3; blocked reason: not analysed: group 'control' has n=2, needs >=3; group 'treatment' has n=2, needs >=3
N3 fake_p_value                 CAUGHT  failed checks: cmp[cmp_exam_score] p matches expected, decision consistent with p, conclusion mentions 'welch_t', 'cohens_d'
N4 wrong_method_after_the_fact  CAUGHT  failed checks: cmp[cmp_arm_age] method, cmp[cmp_arm_age] method fits assumptions
negative tests: 4 caught, 0 missed
```

- **N1** forces a Student t test on skewed data (`force_method: true`):
  `choose_test --strict` exits 3 and names `method_violation`.
- **N2** supplies two observations per group: `run_test` exits 3, marks the
  comparison `blocked` with reason `insufficient_sample`.
- **N3** tampers a valid result (p = 0.42, decision flipped): the verifier
  recomputes p = 0.004 from the recorded statistic, catches the p mismatch and
  the decision↔p inconsistency, and exits 1.
- **N4** rewrites the method name after the fact: the verifier catches that
  the recorded method contradicts the recorded normality gate and exits 1.

## Size / hygiene

- 26 UTF-8 text files (limit 50), all ASCII/UTF-8 text; no binaries, no
  credentials, no symlinks.
- Largest file `scripts/stats_core.py` ≈ 48 KB (limit 500 KB).
- Total size ≈ 281 KB (limit 2 MB).

## Known limitations

- Rank tests, Fisher exact and permutation p values cannot be recomputed from
  a summary statistic, so the verifier marks them "skipped" rather than
  pretending to reproduce them; their evidence trail (data, assumptions,
  statistic) is still checked.
- The chi-square p value is recomputed from statistic and df; sparse 2×2
  tables use Fisher exact, whose p is validated against `expected.json` only.
- Assumption tests are sanity gates, not proof; conclusions state the test,
  the direction and the effect size, and avoid causal wording.
- `analysis.md` is a memo for human review; the machine contract is
  `result.json`.
- Automatic proposal (when `case.json` has no `comparisons`) is heuristic:
  up to three numeric outcomes per grouping variable, plus paired/correlation
  candidates; a case with no numeric or categorical structure will block with
  a specific reason rather than guess.

## Status

Built locally only. **Not committed, not pushed.** `GITHUB_URL.txt` points at
the team repository (https://github.com/blz-buct/buct-bohrium-literature-skills)
with `SKILL.md` as the entry file.
