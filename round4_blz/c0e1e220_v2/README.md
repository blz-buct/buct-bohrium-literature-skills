# Statistical Analysis & Interpretation Skill

Assumption-checked statistical analysis for research data: profile and clean
with a full audit log, check assumptions before choosing a test, report
effect sizes with confidence intervals (never p alone), correct for multiple
comparisons, chart with the data visible, and independently re-verify every
headline number.

**Dependencies: Python 3.9+ standard library only.** No scipy/numpy/pandas —
the statistics core (`scripts/statlib.py`) is hand-implemented and was
cross-validated against scipy during development
(`examples/validation-vs-scipy.md`), so a missing or mismatched package in the
runtime can never break or silently change an analysis.

## Quick start
```bash
# full pipeline on the illustrative example
python3 scripts/run_all.py \
  --data examples/sample-data.csv --plan examples/sample-plan.json \
  --work-dir /tmp/work --out-dir /tmp/output \
  --case-id example --id-column subject_id \
  --question "Do score and biomarker differ by arm?"
# -> /tmp/output/report.md, result.json, analysis.json, charts/, verification.json
```

## Layout
- `SKILL.md` — agent workflow: input discovery, plan-first analysis,
  interpretation guardrails, exception handling, limitations.
- `scripts/` — `dataio.py` (CSV/TSV/JSON/SQLite loading, missing/coercion/
  duplicate accounting), `profile_data.py`, `analyze.py` (assumption-checked
  method selection + sensitivity + multiplicity), `make_charts.py` (SVG),
  `report.py` (report.md + result.json from analysis.json only),
  `verify.py` (independent recomputation), `run_all.py`, `statlib.py`.
- `resources/` — method-selection decision rules, interpretation guide,
  pitfalls checklist (missing/outliers/duplicates/assumptions/charts/code/
  database fields), analysis-plan and data-dictionary templates.
- `examples/` — seeded illustrative datasets (with deliberate defects),
  plans, and real generated outputs for a 3-arm comparison and a paired
  design; scipy validation record.

## What it covers
Descriptives (n, mean/SD, median/IQR, quantiles, skew/kurtosis, mean CI);
Welch/Student/paired/one-sample t; Mann-Whitney U (exact for small untied
samples); Wilcoxon signed-rank (exact n≤25); one-way ANOVA; Kruskal-Wallis;
Holm-adjusted pairwise follow-ups; chi-square + Fisher exact + odds ratio;
Wilson proportion CIs; Pearson/Spearman with Fisher CIs; OLS regression with
VIF and residual diagnostics; Cohen d/Hedges g, rank-biserial r, eta²/omega²/
epsilon², Cramér's V; Holm/BH/Bonferroni; seeded bootstrap CIs; power/MDE
context. Degenerate inputs (n<3, zero variance, expected counts <5, singular
design) yield stated limitations instead of crashes or invented numbers.

## License
MIT (see LICENSE).
