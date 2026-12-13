---
name: statistical-analysis
description: Assumption-checked statistical analysis and interpretation for research data (CSV/TSV/JSON/SQLite) — data profiling and logged cleaning (missing values, outliers, duplicates, units, database fields), descriptive statistics, automatic test selection after normality/variance/design checks (Welch/paired t, Mann-Whitney, Wilcoxon, ANOVA, Kruskal-Wallis, chi-square/Fisher, correlation, OLS regression), effect sizes with confidence intervals, multiple-comparison correction, SVG charts, and a reproducible report whose numbers are independently re-verified. Use when a task asks whether groups differ, how large an effect is, how certain a conclusion is, or to summarize/interpret research measurements.
---

# Statistical Analysis & Interpretation — assumption-checked, effect-size-first, reproducible

**Version 1.0.0** (2026-12-11). All computation is Python-3 standard library
only (`scripts/statlib.py`, hand-implemented distributions cross-validated
against scipy during development — see `examples/validation-vs-scipy.md`), so
results do not depend on whether the runtime has scipy/numpy/pandas or which
versions. See `CHANGELOG.md`.

## When to use

Use when the task is to analyze research data and answer questions like: do
groups differ, by how much, how certain is that, what does this dataset look
like, are two variables associated, what predicts an outcome. Typical inputs:
experiment measurements, clinical follow-up tables, omics result tables,
questionnaire exports, database (SQLite) dumps — CSV/TSV/JSON/SQLite.

Do **not** use for: experimental design / sample-size planning (only a
precision/MDE context is reported), causal inference from observational data
(associations only, labeled as such), survival analysis, mixed-effects /
repeated-measures beyond simple pairing, or Bayesian modeling. If a case
needs those, say so explicitly in limitations and deliver the defensible
subset — never force an unsupported method.

## What you produce (per case)

Work in `/app/work/`, deliver in `/app/output/`:

| File | What it is |
|---|---|
| `report.md` | Human-readable report: provenance, descriptives, assumption-checked comparisons with effect+CI+p interpretation, categorical/correlation/regression/proportions, figures, limitations, reproduction steps. Every number generated from `analysis.json`. |
| `result.json` | Structured result: `case_id`, honest `status`, `sources` (path+sha256), headline comparisons (test, raw + Holm p, effect size), `uncertainty`, `limitations`, `change_record`, `reproduction`. |
| `analysis.json` | Full machine-readable analysis: plan used, per-analysis n/missing, assumption checks, method rationale, primary + sensitivity tests, effect sizes, CIs, adjusted p-values. |
| `profile.json` / `cleaned.csv` / `cleaning_log.json` | Column kinds, missing/coercion accounting, duplicate groups, outlier flags; cleaned table; itemized log of every removal/coercion. |
| `charts/*.svg` + `charts/charts_index.json` | Box+points / histogram / scatter / proportion-bar charts with the chart-choice reason recorded. |
| `verification.json` | Independent recomputation verdict (PASS/FAIL with per-check detail). |

## Workflow

### Step 0 — Discover the input (never assume paths or content)
1. Read `/input/case.json` and `task.md`. Record `case_id` from `case_id`
   (else `id`, else file stem) — never guess it. Note the exact research
   question(s), requested outputs, and any `output_contract` fields; keep
   every contract field in `result.json`.
2. Locate the actual data files the case points to (CSV/TSV/JSON/SQLite).
   Read the real files; do not trust filenames/labels to describe content.
   If a data dictionary is provided, use it (units, levels, missing codes);
   if not, units stay "not confirmed" and magnitudes are reported in raw
   data units with that caveat.
3. Create `/app/work/` and `/app/output/` immediately. Save an honest
   partial `result.json` early (`status: partial`) and improve it — a
   verified partial deliverable beats an unverified complete-looking one.

### Step 1 — Profile and clean (logged, reversible)
```bash
python3 scripts/profile_data.py --data <input> --out-dir /app/work \
    [--table NAME] [--id-column ID] [--dictionary dictionary.json]
```
- SQLite: schema is introspected first (tables, declared types, row counts),
  connection is read-only; if no table is specified the largest table is
  chosen **and that choice is stated** — confirm it matches the task.
- Missing tokens (empty, NA, n/a, null, …) are counted, never read as 0.
  Numeric coercion failures are listed per column. Exact duplicate rows are
  removed only under the logged default policy; repeated IDs are reported
  separately. Outliers (1.5×IQR, MAD robust-z) are **flagged, retained**.
- **Duplicate decision (make it explicitly, record it):** exact-duplicate
  removal (`--dedupe exact`, the default) is right when duplicates are
  recording errors or a repeated ID proves double-entry. It is **wrong**
  when identical rows are legitimate replicates or the case gives a
  complete attributed snapshot with a stated n (e.g. a published dataset
  of 150/178/1030 rows and no ID column): then pass `--dedupe none`
  (also on `run_all.py`), keep n as stated, and report the duplicate
  count as a finding instead of silently shrinking the sample.
- Read the warnings. Missing >20%, unit hints without a dictionary, or
  `numeric_few_distinct` columns (possible codes) must shape the plan and
  the limitations — if a field's unit/meaning is genuinely ambiguous and the
  conclusion depends on it, state the ambiguity and analyze in raw units
  rather than inventing a conversion.

### Step 2 — Write the analysis plan BEFORE looking at p-values
Copy `resources/analysis-plan-template.json`. Fix `alpha` (default 0.05),
`seed`, and multiplicity `correction` (default Holm) in advance. Decide from
the **design**, not from results:
- paired (same unit twice → `paired_id`) vs independent;
- 2 groups vs k groups; continuous vs categorical outcome;
- which correlations/regressions answer the question (not all pairs —
  every extra test joins the multiplicity family or is labeled exploratory).
Descriptives: all variables named in the question, by group where relevant.

### Step 3 — Analyze (assumptions first, then method, always effect+CI)
```bash
python3 scripts/analyze.py --data /app/work/cleaned.csv --plan plan.json \
    --out /app/work/analysis.json
# shortcut for a simple group comparison:
python3 scripts/analyze.py --data cleaned.csv --group species \
    --values sepal_length,petal_width --out analysis.json
```
Method selection is rule-based (`resources/method-selection.md`): normality
(Anderson-Darling + Jarque-Bera + skew/kurtosis, with large-n magnitude
criteria) and Brown-Forsythe variance checks precede the choice among
Welch t / Mann-Whitney / paired t / Wilcoxon / ANOVA / Kruskal-Wallis;
chi-square+Fisher for categorical; Pearson/Spearman by normality; OLS with
VIF + residual diagnostics. The non-chosen family always runs as sensitivity;
disagreement is flagged as method-sensitive. Every test ships an effect size
with CI (Hedges g, rank-biserial + P(a>b), eta²/omega²/epsilon², Cramér's V,
odds ratio, r/rho with Fisher CI, regression coefficients with CI), raw p
plus Holm/BH/Bonferroni across the planned family, per-analysis n and missing
counts, and a seeded bootstrap median-difference CI. Degenerate cases
(n<3, zero variance, expected counts <5, singular design) produce stated
limitations, not crashes or fabricated numbers.

### Step 4 — Charts (choice justified, data visible)
```bash
python3 scripts/make_charts.py --data /app/work/cleaned.csv --plan plan.json \
    --analysis /app/work/analysis.json --out-dir /app/output/charts
```
Box + raw points for group comparisons, histograms with mean/median marks,
scatter (OLS line only if fitted), proportion bars from 0 with Wilson
whiskers. No pie/truncated-axis/bar-of-means. SVG is text; render PNG/PDF
previews at runtime only if the case asks for them.

### Step 5 — Report and interpret with guardrails
```bash
python3 scripts/report.py --profile /app/work/profile.json \
    --analysis /app/work/analysis.json --out-dir /app/output \
    --case-id <case_id> --case-json /input/case.json \
    --question "<research question>" \
    --charts-dir /app/output/charts [--dictionary dictionary.json]
```
Then read `report.md` critically and add case-specific interpretation
following `resources/interpretation-guide.md`: estimate+CI+n first, effect
size, then p (raw + adjusted); significant ≠ important/proven;
non-significant ≠ no difference (state compatible effects); association ≠
causation; CI for a mean ≠ range for individuals. Check
`resources/pitfalls-checklist.md` item by item.

### Step 6 — Verify independently; fix, don't ship failures
```bash
python3 scripts/verify.py --data /app/work/cleaned.csv \
    --analysis /app/work/analysis.json --result /app/output/result.json \
    --report /app/output/report.md --out /app/output/verification.json
```
Recomputes means/SDs/medians/Welch t via a separate code path and checks
p∈[0,1], adjusted ≥ raw, CIs contain estimates, n accounting, result fields,
no overclaim phrases. Exit 1 = failures listed; resolve or downgrade
`status` to `partial` with the reason.

One-command equivalent of Steps 1–6: `scripts/run_all.py --data … --plan …
--work-dir /app/work --out-dir /app/output --case-id …
--case-json /input/case.json [--dedupe none]` (`--case-json` carries every
`output_contract` field into `result.json`; unfilled fields stay null and
are listed in `unfilled_contract_fields` — fill them yourself if you
honestly can).

## Worked example (illustrative, not a formal case)
`examples/sample-data.csv` (seeded, contains missing tokens, an exact
duplicate, outliers, a skewed biomarker, categorical outcome) +
`examples/sample-plan.json` → real outputs in `examples/sample-outputs/`
(verify PASS 61/61). Paired example: `examples/sample-paired.csv` +
`sample-paired-plan.json` → `examples/sample-outputs-paired/` (39 complete
pairs, 1 incomplete pair counted). Regenerate data with
`examples/make_sample_data.py`. SQLite inputs use the same pipeline with
`--table`.

## Exception handling
- File unreadable / no table / empty: report the exact failure in
  `result.json` (`status: failed` or `partial`), deliver whatever profile
  was obtained; never fabricate data.
- Column named in the task missing from data: state it, analyze what exists,
  list the gap as a limitation — do not substitute a similarly-named column
  silently.
- n too small / zero variance / all missing: descriptives only, stated.
- Assumption failure with no good method (e.g. heavily tied tiny samples):
  report both families, flag method-sensitivity, recommend the design fix.
- Unit/field meaning unknown: raw units + explicit caveat; ask-in-report
  (human confirmation item) rather than guessing a conversion.

## Limitations of this skill
No survival/mixed/Bayesian models; Welch ANOVA not implemented (Kruskal-Wallis
is the conservative fallback under heteroscedasticity); heteroscedasticity
check is a screen, robust SEs not implemented; bootstrap CIs are percentile
(not BCa); power/MDE uses a normal approximation and is context, not a
post-hoc justification. Effect-size labels follow Cohen conventions and must
be re-judged per domain.
