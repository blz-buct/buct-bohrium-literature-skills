---
name: statistical-analysis-interpretation
description: Run an assumption-gated statistical analysis end to end on a case directory - profile and clean the data, choose a justified test, compute effect sizes and intervals, verify every number independently, and write a verified result.json plus an auditable evidence trail. Use for statistical method selection, hypothesis testing, effect-size reporting and result interpretation on tabular research data.
---

# Statistical analysis and interpretation

A Skill for the "统计分析与解读" research task: given a case directory
(`case.json` + data files + optional `task.md`), produce a defensible
statistical analysis and a `result.json` that satisfies the case's
`output_contract`. Nothing is hard-coded per dataset: methods are selected
from the data by explicit assumption gates, and every reported number is
recomputed by an independent verifier before the deliverable is written.

The package is pure Python 3.9+ standard library (numpy/scipy are reported in
`backend` when present but never required). No network access, no LLM calls,
no state outside the three directories below.

## Mounting contract

The evaluator installs this package under a skill root and runs it with the
official DSH agent. Paths used by the scripts (also their defaults):

| path | meaning |
| --- | --- |
| `/app/submission/SKILL.md` | this file, installed from the package root |
| `/skills/<name>/` | installed package (this directory, with `scripts/`, `examples/`, `tests/`) |
| `/input/case.json`, `/input/task.md`, `/input/data/` | read-only case input |
| `/app/work/` | intermediate artifacts (`explore.json`, `plan.json`, `checks.json`) |
| `/app/output/` | deliverables: `analysis.json`, `analysis.md`, `result.json`, `tables/`, `figures/`, `check_report.md` |

Run the scripts from the known paths (`/skills/<name>/scripts/...`) or set
`--input/--work/--output`. The defaults already match the contract, so the
five commands below work unmodified inside the evaluator:

```bash
python /skills/<name>/scripts/explore_data.py   --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/choose_test.py    --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/run_test.py       --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/check_analysis.py --input /input --work /app/work --output /app/output
python /skills/<name>/scripts/assemble_result.py --input /input --work /app/work --output /app/output
```

## Input contract (`/input/case.json`)

Recognised keys (all optional except `data_files`; every script validates what
it needs and exits 2 with a specific message on bad input):

```json
{
  "case_id": "2025-stats-001",
  "title": "Does the programme change the outcome?",
  "question": "One sentence research question.",
  "data_files": ["data/measurements.csv"],
  "output_contract": {"required_fields": ["case_id", "status", "summary", "..."]},
  "design": {"type": "two_group", "outcome": "score", "group": "arm"},
  "comparisons": [
    {"id": "cmp_score", "kind": "two_group", "outcome": "score", "group": "arm",
     "groups": ["control", "treatment"], "alpha": 0.05,
     "requested_method": "welch_t", "force_method": false}
  ],
  "alpha": 0.05,
  "seed": 20240101
}
```

Supported comparison `kind`s:

- `two_group` — numeric outcome, exactly two groups (`groups` optional; must
  match the data).
- `multi_group` — numeric outcome, 2+ groups (two-level designs fall back to
  the two-group rules internally).
- `paired` — wide format (`pre` / `post` columns, `unit` = pairing id) or long
  format (`outcome` + `group` + `unit`).
- `correlation` — two numeric columns (`x`, `y`).
- `categorical` — two categorical columns (`group`, `outcome`) forming a
  contingency table.

Data files may be CSV/TSV/TXT (delimiter and encoding auto-detected),
JSON/JSONL/NDJSON arrays of records, or SQLite databases (`.db/.sqlite`,
first table or `table#name`). When `comparisons` is absent, `explore_data.py`
profiles the columns and `design.auto_comparisons` proposes sensible
comparisons (group-by-numeric, paired pre/post, correlation pairs, up to
three numeric outcomes); `choose_test.py` turns the proposal into a plan.
When `comparisons` is present it is authoritative.

If `task.md` exists it is attached to `analysis.md` evidence; it never
overrides `case.json` fields.

## Workflow

1. **`explore_data.py`** — parse and clean: drop duplicate rows, rows with a
   missing outcome/group, report counts (never silently delete); profile each
   column (type, n, missing, mean/sd/median/IQR/min/max/skewness, outliers by
   the 1.5×IQR rule); propose candidate comparisons. Writes `work/explore.json`
   and `work/explore.md`. Exit 2 on unreadable/missing data.
2. **`choose_test.py`** — for every comparison, evaluate the assumption gates
   and pick the method, recording the reason: normality (D'Agostino-Pearson
   skewness+kurtosis test, assessed only with n≥8), variance homogeneity
   (Levene/Brown-Forsythe), expected cell counts, paired-difference normality,
   minimum sample size. Writes `work/plan.json` (method, rationale, gates,
   sensitivity checks, effect-size definition). `--strict` turns recorded
   assumption violations into exit 3.
3. **`run_test.py`** — execute the plan: descriptives, primary test, effect
   size with 95% interval (bootstrap for rank/association effects, analytic
   for t/F intervals), sensitivity alternatives, Holm correction across the
   family of primary tests, decision, direction and a written conclusion.
   Writes `output/analysis.json` (+ `analysis.md`, `tables/`, `figures/`).
   Data gates that block inference (n<3 per group, empty expected cells)
   produce a `blocked` record and exit 3 unless `--allow-blocked` is given.
4. **`check_analysis.py`** — independent verification, separate code path:
   recompute p from the recorded statistic and df (t/F/chi²), check p∈[0,1],
   decision↔p consistency, adjusted-p consistency, effect CI covering the
   estimate, conclusion naming the actual test and effect, evidence trail
   present for every comparison, artifacts on disk, Holm family complete.
   If `/input/expected.json` exists (examples) it is also compared field by
   field; without it the verifier runs in internal-consistency mode.
   Writes `work/checks.json` and `output/check_report.md`. Exit 1 if any check
   fails, 2 on bad input.
5. **`assemble_result.py`** — refuse to continue unless verification passed
   (unless `--allow-failed-checks`); assemble `output/result.json` with every
   field named by `output_contract.required_fields` (plus the standard set
   below), including the full evidence trail, artifact hashes, uncertainty and
   limitations. Exit 3 when verification did not pass.

## Method selection rules (implemented in `scripts/design.py`)

| design | gate outcome | primary method | effect size |
| --- | --- | --- | --- |
| two groups | normal, n≥8/group | Welch t (never plain Student unless requested and compatible) | Cohen's d (Hedges-Olkin CI) |
| two groups | non-normal or n<8 | Mann-Whitney U | rank-biserial (bootstrap CI) |
| 2+ groups | normal, n≥8/group | one-way ANOVA; Welch ANOVA when variances differ | eta² / omega² |
| 2+ groups | non-normal | Kruskal-Wallis (+ Dunn post-hoc if >2 levels) | epsilon² |
| paired | differences normal, n≥8 | paired t test | Cohen's dz |
| paired | otherwise | Wilcoxon signed-rank | matched-pairs rank-biserial |
| correlation | both normal | Pearson r (Fisher z CI) | r² |
| correlation | otherwise | Spearman rho | rho |
| 2×2 table | min expected ≥5 | Pearson chi-square (Fisher as sensitivity) | Cramér's V / odds ratio |
| 2×2 table | min expected <5 | Fisher exact | odds ratio (Woolf logit CI) |
| r×c table | any | Pearson chi-square, sparse cells reported as a caveat | Cramér's V |

`requested_method` is honoured when it is compatible with the gates; when the
data contradict it the plan records an `override` and uses the justified
method. `force_method: true` keeps the requested method and records a
`violation`; `run_test --strict` and `choose_test --strict` refuse such plans.

## Result contract (`/app/output/result.json`)

Always emitted: `schema_version` (`result.v1`), `case_id`, `title`,
`question`, `status`, `summary`, `data_quality`, `methods`, `comparisons`,
`artifacts`, `verification`, `uncertainty`, `notes`, `provenance`. If
`case.json` lists `required_fields`, every listed name must be present or the
assembler fails (exit 2) - it never silently drops a contract field.

- `summary`: headline, comparison counts, significant counts (raw and
  Holm-adjusted), alpha, correction method, methods used.
- `data_quality`: per file path/bytes/sha256[:16], case hash, read errors,
  per-comparison n_used/n_per_group/excluded counts and descriptive stats.
- `methods`: selected method per comparison with rationale, assumption basis,
  sensitivity checks and effect-size definition.
- `comparisons`: statistic, df, p, adjusted p, reject flags, direction, effect
  size + CI, conclusion, basis (one-line justification per number),
  assumptions, alternatives (sensitivity results), artifacts.
- `verification`: independent check summary, pass/fail counts and report path.
- `uncertainty`: alpha, CI level, p-value definition, assumptions,
  sensitivity analyses, multiplicity note, limitations.
- `provenance`: package, seed, alpha, backends, input checksums.

`status` is `ok` only when every comparison ran; `partial` when some were
blocked/errored (then exit codes already signalled the problem), `error`
otherwise. Never report a p-value, effect size or CI that `check_analysis.py`
could not reproduce.

## Exit codes

| script | codes |
| --- | --- |
| explore/choose/run | 0 ok, 2 bad input, 3 blocked (run) or strict violations (choose), 4 strict method violations (run), 5 runtime error |
| check_analysis | 0 all checks pass, 1 failed check, 2 bad input |
| assemble_result | 0 ok, 2 missing/invalid input or contract field, 3 verification failed |

Every script supports `--help`, validates its arguments, prints errors to
stderr and exits non-zero on failure. No script writes outside `--work`,
`--output` (and never into `/input`).

## Verification and negative tests

`tests/negative_tests.py` builds deliberately wrong analyses and asserts that
the pipeline rejects each one (see the package README for the exact evidence):
a forced method that contradicts the gates, a two-person sample, a tampered
p-value, and a post-hoc method switch. The suite exits 0 only when all four
are caught; each failure message names the check that caught it.

## Examples

`examples/01_two_group`, `02_paired`, `03_categorical` are complete cases
(case.json + fixed data + expected.json + README with expected numbers). Run
the five steps with `--input <example>` to reproduce, or copy an example to a
temporary directory and run with its own `--work/--output`:

```bash
cp -r examples/01_two_group /tmp/case && cd /tmp/case
python /skills/<name>/scripts/explore_data.py   --input . --work work --output out
python /skills/<name>/scripts/choose_test.py    --input . --work work --output out
python /skills/<name>/scripts/run_test.py       --input . --work work --output out
python /skills/<name>/scripts/check_analysis.py --input . --work work --output out
python /skills/<name>/scripts/assemble_result.py --input . --work work --output out
```

## Operational notes

- Deterministic: every random step (bootstrap, permutation) is seeded from
  `case.json` `seed` (default 20240101); results are reproducible.
- Budget: five short-lived processes, no network, no model calls. For very
  large files reduce bootstrap resamples with `--bootstrap 1000`; skip SVG
  figures with `--no-figures` (the verifier records them as skipped, not
  missing).
- Failure handling: unreadable data → exit 2 with the file name; blocked
  design → exit 3 with the gate reason; verification failure → exit 1 and no
  `result.json`; the assembler never overwrites a failed verification with a
  clean-looking deliverable.
