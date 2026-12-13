---
name: research-data-visualization
description: Turn research data (CSV/TSV/JSON/SQLite) into publication-ready, verifiable figures - profile the data first, choose the chart by data structure and analytical goal with stated reasons, plot with colourblind-safe encoding, defined error bars and unit-bearing axis labels, generate a self-contained caption (n, statistics, error definition), export SVG/PDF/300dpi PNG at journal column widths, and machine-verify every plotted value against the source. Use whenever a task asks to plot, chart, visualise or figure research/experimental data, compare groups, show distributions/relationships/trends, or prepare figures for a paper or report.
---

# Research Data Visualization — from data table to投稿-ready, verifiable figure

**Version 1.0** (2026-12-11). Core principle: a figure is a claim about data.
Every visual element must trace back to a source value, and the delivery
must let a third party re-run and check it element by element. A pretty
chart with an undefined error bar, a truncated baseline or an unlabelled
unit is a wrong chart.

## When to use

Any task that turns research data into figures: group comparisons,
distributions, relationships/correlations, trends over time or dose,
composition, correlation matrices. Especially when the figure must enter a
paper, thesis or formal report without manual repair.

Not for: experimental design, inventing statistical methods, image
beautification/post-processing, or plotting data you have not inspected.

## What you produce (per case)

Work in `/app/work/`, deliver in `/app/output/`:

| File | What it is |
|---|---|
| `profile.json` | Data profile: column types, units, missing counts, duplicates, outliers, warnings (`scripts/profile_data.py`) |
| `recommendation.json` | Chosen chart + alternatives + anti-recommendations with reasons (`scripts/recommend_chart.py`) |
| `fig<N>/figure.svg` (+ `figure.pdf`, `figure.png` 300 dpi) | The figure at journal column width |
| `fig<N>/plot_data.csv` | Every plotted value (points, or per-group n/mean/median/SD/SEM/quartiles/error half-width) |
| `fig<N>/caption.md` | Self-contained caption: what is plotted, n per group, error definition, statistics, source, exclusions |
| `fig<N>/figure_spec.json` | Resolved spec: columns, units, renderer, stats, dropped-row counts |
| `fig<N>/check_report.json` | Machine verification verdict (`scripts/check_figure.py`) |
| `result.json` | Structured result with `case_id`, `status`, `sources`, `figures`, `verification`, `uncertainty`, `limitations`, `change_records`, `metrics` (`scripts/assemble_result.py`) |

Save a first complete deliverable early (profile + one checked figure +
result.json), then add panels. A partial result must say what is missing.

## Workflow

### Step 0 — Discover the input (never assume)

1. Read `/input/case.json` and `task.md`. Record `case_id` from `case_id`
   (else `id`, else the file stem) — never guess it. Note every field of
   the output contract; `result.json` must carry all of them.
2. Locate the actual data files the case points to (CSV/TSV/JSON/SQLite).
   Read the data dictionary / field semantics if provided. Do not infer
   content from a filename or label.
3. Create `/app/work/` and `/app/output/` immediately.

### Step 1 — Profile before plotting (mandatory)

```bash
python3 scripts/profile_data.py <data> [--table T | --query SQL] --out /app/work/profile.json
```

Record: column types (numeric/categorical/datetime/text), units declared
in column names, missing counts, duplicate rows, IQR outliers, category
counts. Decide and write down the data口径: missing values are excluded
per-figure and counted in the caption (never imputed silently); outliers
are shown, not deleted, unless the task explicitly says otherwise;
duplicate rows are flagged, not dropped, until confirmed as errors vs
replicates. Wide vs long tables, mixed types, Chinese column names and
date columns are all handled by the profiler — check its warnings.

### Step 2 — Choose the chart by structure + goal, with reasons

```bash
python3 scripts/recommend_chart.py --profile /app/work/profile.json \
  --goal comparison --x species --y "petal_length (cm)" \
  --out /app/work/recommendation.json
```

Goals: `distribution | comparison | relationship | trend | composition |
correlation`. Full rule table: `resources/chart-selection-rules.md`.
Non-negotiable rules:

- Distribution → histogram (one variable) or box/strip (per group).
- Group comparison → bar of means **only** with a defined error bar, or
  box when skewed / n small. Overlay raw points when n per group ≤ ~30.
- Relationship → scatter (fit line only with r + 95% CI stated);
  many variables → annotated correlation heatmap, scale fixed to [-1, 1].
- Trend → line only for genuinely ordered x (time/dose); unordered
  categories get bars/boxes, never a line.
- Composition → sorted/stacked bars, not pie (angle judgement is
  inaccurate; >4 slices unreadable).
- Never: 3-D charts, dual y-axes (use panels), truncated bar baselines,
  rainbow/jet colormaps, mean-only bars hiding tiny samples.
- >12 categories: facet, sort-and-truncate with disclosure, or aggregate
  — do not cram into one panel. State the choice in the caption.

### Step 3 — Write the figure spec and plot

```bash
python3 scripts/make_figure.py --spec /app/work/fig1-spec.json --outdir /app/output/fig1
```

Spec template: `resources/figure-spec-template.json`. Chart types:
`scatter | line | bar | box | histogram | heatmap`. Key fields: `data`,
`table`/`query` (SQLite), `x`, `y`, `group`, `error` (`sd|sem|ci95`,
default `ci95`), `xlabel`/`ylabel` (include units — default is the column
name, which carries its declared unit), `title`, `panel` ("A", "B", …),
`width_mm` (89 single-column / 183 double-column; see
`resources/export-specs.json`), `show_points`, `fit`, `log_y`.

Encoding standards enforced by the renderer:

- Okabe-Ito colourblind-safe palette (`resources/palette.json`) **plus**
  distinct marker shapes / line styles per series, so the figure survives
  grayscale printing and colour-vision deficiency.
- Bars always start at zero. Error bars always have caps and are always
  defined in the caption (SD vs SEM vs 95% CI are different claims —
  pick deliberately: SD describes spread, CI describes estimate precision;
  never leave it ambiguous).
- Axis labels carry units; tick labels stay legible at final size
  (base font 8 pt, labels 9 pt at column width — never shrink a big
  figure down).
- Export: SVG (text stays text) + PDF (fonts embedded, type 42) +
  PNG at 300 dpi. If matplotlib is unavailable, a stdlib SVG renderer
  produces the same figure as vector text — the pipeline never hard-fails
  on a missing plotting library.

### Step 4 — Caption: self-contained or it is not done

`make_figure.py` drafts `caption.md`; review and enrich it. A caption must
let a reader who never sees the body text answer: what is plotted, what
each mark means, n per group, what the error bars are, which statistical
test (if any) with effect size and exact p, the data source, and what was
excluded. Template: `resources/caption-template.md`. Statistics computed
by the pipeline: Welch's t-test + Cohen's d (two-group bar/box), Pearson r
with Fisher-z 95% CI (scatter/heatmap). Do not add significance stars
without the test, n and p behind them; do not claim significance the
numbers do not support.

### Step 5 — Verify before delivering (mandatory)

```bash
python3 scripts/check_figure.py --figdir /app/output/fig1
```

Recomputes every plotted aggregate/point from the source data and compares
with `plot_data.csv`; checks axis labels and units, error definition and n
in the caption, export files, SVG text, and grayscale palette separation.
Fix every FAIL; explain every warning you accept in `result.json`
limitations. Also eyeball the rendered figure once (open the PNG/SVG):
overlapping labels, clipped ticks, legend covering data, wrong series
colours vs legend.

### Step 6 — Assemble result.json

```bash
python3 scripts/assemble_result.py --case-json /input/case.json \
  --outdir /app/output \
  --figdir /app/output/fig1 [--figdir ...] --profile /app/work/profile.json \
  [--status partial --limitation "..."]
```

`--case-json` copies `case_id` verbatim and carries every
`output_contract` field into `result.json` (unfilled fields stay null and
are listed in `unfilled_contract_fields` — fill them yourself if you
honestly can). Include honest `status`, `sources`, `uncertainty`,
`limitations` and `change_records`. If a requested figure could not be made (missing column,
n too small, export failure), say so explicitly — never substitute
invented data or a decorative chart.

## Exception handling

| Situation | Action |
|---|---|
| Missing values in plotted columns | Exclude per figure, count in caption + spec; never impute silently |
| Outliers | Show them (box points / scatter); deletion only if task requires, then disclose count and rule |
| Duplicate rows | Flag in profile; keep unless confirmed erroneous |
| n per group < 3 | No error bar / no test; show raw points, state n, mark as descriptive only |
| >12 categories | Facet, aggregate, or top-k with disclosure in caption |
| Constant column / zero variance | Report it; correlation undefined — say so, do not plot NaNs |
| Mixed types / non-numeric junk in numeric column | Profiler counts them; treat as missing, disclose |
| Chinese labels / special symbols | UTF-8 throughout; check rendered output for tofu boxes; if the font lacks glyphs, note it and use a font that has them |
| Log scale | Only when data span orders of magnitude; declare in axis label and caption; never log-scale bars |
| matplotlib missing | Automatic stdlib SVG fallback; note renderer in figure_spec.json |
| Export failure (permissions, path) | Retry under /app/work, report honestly in result.json; never claim a file exists unchecked |

## Dependencies

Python 3.9+ standard library for everything except raster/PDF export.
Optional: matplotlib (any recent version) for PNG/PDF rendering —
`pip install matplotlib`. No other packages; statistics (Welch t, Pearson
r, exact p-values via the incomplete beta function) are implemented in
`scripts/vizlib.py` and validated against known values in the examples.

## Limitations

- One figure per spec; multi-panel layouts are assembled by the caller
  from panel-labelled single figures (keeps each panel independently
  verifiable).
- Grouped (dodged) bars/boxes supported; faceting is done by generating
  one figure per facet with the same spec template.
- Statistics are deliberately conservative: two-group Welch test and
  Pearson correlation only. For multi-group inference, state that an
  omnibus test is needed rather than running many pairwise t-tests.
