---
name: multistep-data-analysis
description: Run a complete, auditable multistep scientific data analysis (ingest -> profile -> clean -> statistics -> charts -> report -> verify) on CSV/TSV/JSON/SQLite data with a step ledger, inter-step contract checks, per-rule cleaning log with source row ids, and metric lineage so every number in the report can be traced to its formula, columns, row set and source file hash. Use when a task gives raw tables or a database plus an analysis question and expects cleaned data, statistics, charts and a reproducible report.
---

# Multistep Scientific Data Analysis — results with their calculation basis

**Version 1.0** (2026-12-11). Standard-library-only Python (>= 3.8); no
installation, no network. See `CHANGELOG.md`.

The failure this skill prevents: an agent that returns a conclusion and a
screenshot, where nobody can tell how many rows were dropped, by what
rule, whether the chart matches the table, or whether the number in the
text is the number that was computed. Here the five stages run as one
checkpointed pipeline; every stage records its inputs, rules, row counts
and failure state in a **step ledger**, every headline number is a
registered **metric with lineage**, and a final **verify** step proves
the report's numbers still equal the computation.

## When to use

Use when the task provides one or more data tables (CSV/TSV/JSON), a
SQLite database, or a SQL dump, plus a question such as "do groups
differ", "what predicts Y", "clean this and summarise it", and expects
cleaned data, statistics, charts and a written report. Also use for
database questions where the analysis table must be produced by a query
(join/filter) — the query is recorded verbatim in the ledger.

Do not use for: pure literature/text tasks, image-only data, or when the
task explicitly forbids code execution. If the input is a spreadsheet
(.xlsx), convert it to CSV first with whatever tool the environment
provides and record the conversion in the case notes; the pipeline
itself accepts text tables and SQLite only, by design (auditable inputs).

## What you produce (per case)

Work in `/app/work/`, deliver in `/app/output/`:

| File | What it is |
|---|---|
| `result.json` | Structured result: `case_id`, `status`, `summary`, `main_results`, `metrics` (with lineage), `artifacts`, `sources`, `methods`, `quality_checks`, `anomalies`, `uncertainty`, `limitations`, `change_records`, `step_ledger`, **plus every field of the case's `output_contract`, preserved verbatim** |
| `report.md` | Human report generated from the metric registry (never hand-typed numbers); each headline number carries a hidden lineage marker |
| `cleaned.csv` | Cleaned analysis table with `_row_id` = source row number |
| `raw_snapshot.csv` | Untouched source rows, same `_row_id` |
| `cleaning_log.json` | Every cleaning rule: action, rows/cells affected, affected source row ids |
| `statistics.json` | Descriptives, group comparisons (parametric + rank tests, effect sizes, assumption checks), correlations, baseline model |
| `metrics.json` | Metric registry: formula, columns, n, filter, row-id sample, source SHA-256 per number |
| `*.svg` + `chart_data.csv` | Charts (box plot, group means ±95% CI, histogram, scatter) and the exact numbers behind them |
| `step_ledger.json` | Per-step status, input hash, rows in/out, outputs, warnings, failure class |
| `profile.json`, `verification.json` | Column profile; report-vs-computation and row-count checks |

## Workflow

### Step 0 — Discover the input (never assume)

1. Read `/input/case.json` and `task.md`. Copy `case_id` exactly
   (`case_id`, else `id`); never invent one. List every
   `output_contract` field — all of them must appear in `result.json`.
2. List the actual material files. Read the data dictionary / field
   semantics and constraints the case provides **before** looking at
   values. Note which column is the target, which is a grouping factor,
   units, and any required query or join.
3. Create `/app/work/` and `/app/output/`; save `case-notes.md` (template
   in `templates/`) with the above. Save honest partial deliverables
   early and improve incrementally.
4. Run preflight once: `python3 scripts/preflight.py` (exit 0 = go).

### Step 1 — Write the analysis plan

Copy `resources/analysis-plan-template.json` to `/app/work/plan.json` and
fill in what the case actually says: `question`, `target`,
`group_column`, `data_dictionary` (role/unit/type per column, unit
`convert_factor` if needed), cleaning policy, model options. Leave a key
out rather than guessing: the pipeline infers column types, picks a text
categorical as grouping factor, and keeps missing values / flags
outliers by default. The plan is hashed into the ledger, so the exact
rules behind a result are always recoverable. **Decision rules:**
impute only if the task asks or missingness is small and you record why;
delete outliers only on explicit instruction — flagging plus rank tests
is the default; never drop rows missing the target silently (the
pipeline counts and logs them). **Exact duplicates:** the plan default
(`drop_exact_duplicates: true`) suits recording-error duplicates or a
repeated ID; if identical rows are legitimate replicates or the case is
a complete attributed snapshot with a stated n and no ID column, set
`drop_exact_duplicates: false`, keep n as stated, and report the
duplicate count as a finding rather than shrinking the sample.

### Step 2 — Run the pipeline (one command, seven checkpointed steps)

```bash
python3 scripts/pipeline.py run \
  --input <data.csv|data.db|dump.sql> [--input <secondary>] \
  --plan /app/work/plan.json --work /app/work --output /app/output \
  --case-json /input/case.json
# SQLite join/filter instead of a raw table:
#   --query "SELECT ... FROM a JOIN b ON ..."   (recorded verbatim)
#   --table <name>                              (default: largest table)
```

Steps: `ingest` (snapshot + SHA-256 + `_row_id` on every row) →
`profile` (type/missing/unique per column) → `clean` (trim, missing
tokens, numeric coercion, unit conversion, exact duplicates,
required-column exclusions, optional imputation, 1.5×IQR outlier flags —
each logged with affected row ids) → `analyze` (descriptives; group
comparisons with assumption checks choosing the primary test; Pearson +
Spearman correlations; OLS/ridge for a numeric target or stratified
kNN CV for a categorical target) → `charts` (SVG + chart data) →
`report` (generated from the metric registry) → `verify` (report
numbers vs registry, row-count arithmetic).

Between steps, `scripts/contracts.py` validates each payload's shape
(required keys, row-count consistency, unique `_row_id`, metric lineage
fields, no NaN/Inf). A violation stops the run at that exact boundary
instead of contaminating downstream numbers.

### Step 3 — Read the ledger and anomalies before believing anything

```bash
python3 scripts/pipeline.py status --work /app/work
```

Check: every step `ok`; rows in/out per step; warnings. Read
`anomalies` in `result.json` (non-numeric cells, dictionary mismatches,
multiple-comparison caution, skipped model). If a step failed, the
ledger's `error_class` tells you where the fault is:

- `source_data` — fix the input or plan (empty table, wrong target
  column, bad query), then re-run. **Resume is automatic:** steps whose
  input hash and plan are unchanged are skipped; you never restart from
  zero, and re-running a finished analysis is idempotent.
- `contract` — a step broke its declared output shape; inspect that
  step, not the data.
- `step_logic` — data passed its contract but the step crashed; the
  partial `result.json` (status `partial`, contract fields preserved)
  is already in `/app/output/` — improve it, don't delete it.

`--force` re-runs every step (e.g. after editing a script).

### Step 4 — Verify and trace (the audit step)

```bash
python3 scripts/lineage.py verify --metrics /app/work/04_metrics.json \
    --report /app/output/report.md
python3 scripts/lineage.py query --metrics /app/work/04_metrics.json \
    --metric mean_<target>_<group> --ledger /app/work/step_ledger.json
python3 scripts/contracts.py check --step clean \
    --payload /app/work/03_clean.json
```

`verify` must pass before delivery; if you add interpretation prose to
the report, add it around the generated numbers and re-verify — never
retype a number by hand. Use `query` to answer "where did this number
come from" (formula, columns, n, filter, row ids, source hash, upstream
step row counts) and to distinguish "the source data changed" from "an
analysis step changed the result" when a number moves between runs.

### Step 5 — Interpret honestly

The generated report already states effect sizes, assumption checks and
limitations. Your added interpretation must: distinguish statistical
from practical significance; call correlations associational, not
causal; name the missing/outlier policy next to any number it could
move; flag small groups and multiple comparisons; and say explicitly
what could not be computed and why (null metrics carry notes — never
replace them with plausible numbers).

## Method choices (and why)

- **Both parametric and rank tests** (Welch t / ANOVA and Mann-Whitney
  U / Kruskal-Wallis) with effect sizes (Cohen's d, rank-biserial r,
  eta-squared). The primary test is chosen by recorded assumption checks
  (group n, skewness, variance ratio), so the conclusion never hinges
  silently on normality.
- **Outliers flagged, not deleted** (1.5×IQR, row ids logged): deletion
  is a scientific decision, not a default.
- **Missing kept, handled pairwise/per-group** unless the plan requests
  median/mode imputation with the fill value logged.
- **Charts by data shape** (`resources/chart-selection-guide.md`): box
  plot for group spread, mean ±95% CI with zero baseline, histogram for
  distribution, scatter for the strongest correlation — each with n,
  units, source note, and exported chart data.
- **Baseline model only**: OLS/ridge (R², RMSE, coefficients in original
  units, residual diagnostics) or kNN CV vs majority-class baseline.
  It orients the reader; it is not a tuned production model, and the
  report says so.

## Failure handling summary

Empty tables, missing columns, bad encodings (utf-8-sig → gb18030 →
latin-1 fallback, recorded), duplicate headers (renamed + recorded),
non-numeric cells, zero variance, singular designs, wrong SQLite
table/query, and unsupported file types each produce a classified,
actionable error and an honest partial result — never a silent fix or a
fabricated number. Full table: `resources/failure-modes.md`.

## Limitations

- Text tables and SQLite only; spreadsheets must be converted to CSV
  first (record the conversion).
- Statistics are standard-library implementations of named, standard
  formulas (p-values via incomplete beta/gamma); they match reference
  values on known cases (see README) but are not a substitute for a
  full statistics package for exotic models.
- Group comparisons cap at the first 6 numeric value columns and
  correlations at 12 numeric columns (all computed pairs are counted;
  the report notes multiple comparisons).
- Categorical predictors enter via group comparison, not as model
  features; the model block notes this when it applies.
- Observational data: nothing here establishes causation.

## Examples

`examples/` contains three synthetic inputs with real pipeline outputs:
a grouped experiment CSV with missing values, duplicates, an outlier and
a non-numeric cell (`sample-experiment.csv` → `sample-outputs/`), a
materials regression CSV (`sample-materials.csv`), and a two-table SQL
dump requiring a join (`sample-lab.sql.txt` → `sample-outputs-2/`). They are
illustrations of the interface, not answers to any official case.
See `examples/minimal-example.md`.
