# Multistep Scientific Data Analysis Skill

A checkpointed pipeline that takes raw scientific tables (CSV/TSV/JSON/
SQLite/SQL dump) plus a question, and returns cleaned data, statistics,
charts and a report in which **every number can be traced back to its
formula, columns, row set, cleaning rules and source-file hash**.

## Quick start

Requires Python >= 3.8, standard library only. Nothing to install.

```bash
python3 scripts/preflight.py
python3 scripts/pipeline.py run \
  --input examples/sample-experiment.csv \
  --plan examples/sample-plan.json \
  --work /tmp/work --output /tmp/output --case-id example-experiment
cat /tmp/output/report.md
python3 scripts/lineage.py verify --metrics /tmp/work/04_metrics.json \
  --report /tmp/output/report.md
python3 scripts/lineage.py query --metrics /tmp/work/04_metrics.json \
  --metric mean_yield_mg_high_dose --ledger /tmp/work/step_ledger.json
```

Re-running the same command skips unchanged steps (idempotent); after a
failure it resumes at the failed step. `--force` re-runs everything.

## Layout

- `SKILL.md` — the skill itself: triggers, workflow, decision rules.
- `SUBMISSION.md` — good task / good work / good effect statement.
- `scripts/pipeline.py` — orchestrator: ingest → profile → clean →
  analyze → charts → report → verify, with step ledger + checkpoints.
- `scripts/contracts.py` — inter-step contract validation.
- `scripts/lineage.py` — metric lineage queries + report verification.
- `scripts/report.py` — report/result assembly from the metric registry.
- `scripts/stats.py` — descriptives, Welch t, Mann-Whitney, ANOVA,
  Kruskal-Wallis, chi-square, correlations, OLS/ridge, kNN CV.
- `scripts/charts.py` — deterministic SVG charts + chart-data export.
- `scripts/preflight.py` — package self-check.
- `resources/` — plan template, chart guide, failure modes, result schema.
- `templates/` — case-notes and report-structure templates.
- `examples/` — three synthetic inputs with real generated outputs.

## Verification performed

- Three end-to-end example runs (grouped experiment CSV with missing/
  duplicate/outlier/non-numeric cells; materials regression CSV;
  two-table SQL dump with join + classification target): all complete,
  report-number verification passes.
- Idempotency: second run skips all seven steps as unchanged and
  reproduces identical results including anomalies.
- Failure localisation: empty table and nonexistent target column stop
  at the correct step with `error_class: source_data` and an honest
  partial `result.json`; fixing the plan and re-running completes.
- Statistics checked against known values (Welch t = -2.0, df = 8,
  p = 0.0805; ANOVA F = 27, p = 0.001; chi-square = 6.667, p = 0.0098;
  Pearson r = 1 on a perfect line).

## Boundaries

Text tables and SQLite only (convert spreadsheets to CSV first and
record it). Baseline models only. Observational associations, not
causal claims. See `SKILL.md` limitations and
`resources/failure-modes.md`.
