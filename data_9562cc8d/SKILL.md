---
name: research-data-viz
description: Turn a tabular research dataset into an honest, fully editable SVG figure (scatter, line, bar, box, histogram or correlation heatmap) and a contract-compliant result.json. Use when a Playground case asks for research data visualisation, a publication-quality chart from a CSV/TSV/SQLite table, editable vector output, or an audited figure where every plotted number is re-derived from the input.
---

# Research Data Visualisation

A four-step, standard-library-only skill that reads a case, profiles the data,
draws a live vector figure, audits every number in it against the source table,
and assembles `result.json` for the platform contract.

## Mounting and runtime contract

| Thing | Path |
|---|---|
| Installed skill package | `/skills/research-data-viz/` (this directory) |
| Submission entry point | `/app/submission/SKILL.md` (copy of this file) |
| Case specification | `/input/case.json` |
| Task text (optional) | `/input/task.md` |
| Working directory | `/app/work` |
| Delivered result | `/app/output/result.json` |
| Delivered figure and evidence | `/app/output/artifacts/` |

All scripts resolve their inputs relative to arguments or to `case.json`, never
to the author's machine. With no arguments `run_all.py` uses exactly the
contract paths above.

## Budget

Per run the platform allows **64 model requests, 900 seconds wall clock and
16,384 tokens** of effective context. The pipeline therefore:

* does all data work deterministically in Python — no model call inside a script;
* expects at most one drafting pass plus two repair loops of the model;
* stops at the first failing step instead of burning the budget on retries;
* keeps `run_all.py` under ~3 s on the example case, leaving the budget to the
  model's own reasoning and prose.

## Workflow

```bash
python scripts/run_all.py --case /input/case.json --task /input/task.md \
    --work /app/work --output /app/output
```

or step by step:

```bash
python scripts/explore_data.py --case /input/case.json --out /app/work
python scripts/plot.py        --case /input/case.json --work /app/work \
                              --out /app/work/figure.svg --json /app/work/figure.json
python scripts/check_figure.py --case /input/case.json --work /app/work
python scripts/assemble_result.py --case /input/case.json --work /app/work \
                              --output /app/output
```

`explore_data.py` profiles columns, applies explicit cleaning rules (duplicates,
missing values, Tukey outliers), recommends a chart with a written rationale,
and writes `analysis_data.csv`. `plot.py` renders the chosen chart as pure SVG.
`check_figure.py` re-reads the table and the SVG and re-derives every mark,
tick, statistic and label. `assemble_result.py` copies the artefacts into
`/app/output/artifacts/` unchanged (byte-for-byte) and writes `result.json`.

## Result contract

`result.json` must contain the fields listed in `case.json` under
`output_contract.required_fields` (defaults: `case_id`, `status`, `summary`,
`figure`, `artifacts`, `evidence`, `uncertainties`, `changes`). The assembler
also accepts aliases such as `figure_svg`/`svg`/`chart`, and records any field
it cannot resolve as `null` under `contract.fields_missing` with status
`partial` — it never invents a value.

Artifact paths are relative to the output directory and must exist:
`artifacts/figure.svg`, `artifacts/figure.json`, `artifacts/analysis_data.csv`,
`artifacts/cleaning_log.json`, `artifacts/profile.json`,
`artifacts/check_report.json`.

## Non-negotiable rules

1. **Data comes from the input.** No synthetic rows, no invented values, no
   borrowing numbers from the task text. Every plotted point carries a
   `__row_id` that exists in the source table.
2. **A chart is not legible without units.** Every axis has a label; a known
   unit is shown in the label, an unknown unit is written as
   `(unit not specified)` instead of being guessed. Ticks, tick labels, legend,
   title, caption and the provenance note are mandatory.
3. **Editable vector only.** Text is live `<text>` elements, colours are
   `#RRGGBB` hex fills, no `<image>`, no base64 payload, no embedded font. A
   bitmap pasted into an SVG is not a vector figure.
4. **The figure must survive an audit.** `check_figure.py` must exit 0 on the
   delivered SVG; a failing check means a missing unit, a hidden mark, a
   mismatched value or a raster embed, not a cosmetic warning.
5. **Offline and standard library only.** No network, no third-party packages;
   `matplotlib` is not required. The SVG is assembled from strings by
   `scripts/svgfig.py`.
6. **Write only inside the run directories** (`/app/work`,
   `/app/output`, `/app/submission`). Never modify `/input`.
7. **The delivered figure is exactly the audited file.** The manifest's
   `svg.sha256` must equal the SHA-256 of the delivered `figure.svg`.

## Failure honesty

* Unreadable/empty data, a missing declared field, or fewer than three usable
  rows: stop with exit 2/3 and say which input and field failed. Do not draw a
  figure from nothing.
* A figure that fails the audit must not be shipped as `complete`. Fix it, or
  deliver status `partial`/`failed` with the failing check ids in `evidence`.
* Unknown units are reported as uncertainties, never silently dropped and never
  filled with a plausible-looking unit.
* If an output-contract field cannot be produced, it is `null` and listed in
  `contract.fields_missing`; status is `partial`, exit code 3.

## Acceptance checklist

Before declaring the task done, run and paste the evidence:

- [ ] `python -m py_compile scripts/*.py` — no syntax errors.
- [ ] Every script answers `--help` and rejects bad arguments with exit 2.
- [ ] `run_all.py` on `examples/anscombe/case.json` in a temporary directory
      exits 0 and prints `checks_ok=True`.
- [ ] `examples/anscombe/expected/figure.svg` matches the regenerated figure
      (same SHA-256), has live `<text>`, no `<image>`, and the expected count of
      marks (`n_points = 44`, 4 panels).
- [ ] `negative_test.py` exits 0 and reports all four tampered figures rejected
      with non-zero checker exits (`points.values`, `units.x`,
      `marks.ids_match`, `svg.no_raster`).
- [ ] `python scripts/file_inventory.py` reports all files UTF-8 text, no file
      over 500 KB, total under 2 MB.
- [ ] `result.json` contains every required field and every artifact path in it
      exists and matches its recorded SHA-256.

## Example

`examples/anscombe/case.json` + `examples/anscombe/data/anscombe.csv` is the
minimal end-to-end case (four datasets, 44 observations, faceted scatter with
OLS fit, 165 mm wide). `examples/anscombe/expected/` holds the expected
`figure.svg`, `figure.json` and `result.json`.
