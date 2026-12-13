# README — research-data-viz (challenge-9562cc8d)

Build report for the local submission package of **Research Data Visualization**
(`challenge-9562cc8d`). Built on Windows with CPython 3.13, standard library
only. **Nothing was committed, pushed, or sent over the network.** The package
is text-only: no binaries, no caches, no credentials.

## Status

* End-to-end example: **PASS** (`run_all.py` exit 0, `status=complete`,
  `checks_ok=True`, 48/48 audit checks).
* Figure reproduction: **PASS** — regenerated `figure.svg` SHA-256 equals the
  committed `examples/anscombe/expected/figure.svg`
  (`f9b2216dac2e6037c35d836cd2ddd210cf308e5e3a7b11994dae616634bd988f`).
* Negative controls: **PASS** — four tampered figures all rejected with exit
  code 3 by `check_figure.py`.
* Size policy: **PASS** — all files UTF-8 text, largest 66,554 bytes, total well
  under 2 MB.

## Package contents (bytes at build time)

| File | Bytes | Purpose |
|---|---:|---|
| `SKILL.md` | 6,773 | Skill contract (frontmatter, mount paths, budget, rules, acceptance) |
| `SUBMISSION.md` | 4,252 | Submission/evaluation instructions and compliance summary |
| `GITHUB_URL.txt` | 68 | Repository URL + `SKILL.md` entry line |
| `README.md` | this file | Build evidence (grows when this table is inserted; run `file_inventory.py` for authoritative totals) |
| `scripts/common.py` | 35,625 | CSV/TSV/SQLite loading, type inference, cleaning primitives, statistics (OLS, t-test, five-number), colours, ticks, text metrics |
| `scripts/svgfig.py` | 18,121 | Pure-SVG toolkit: canvas, scales with log/date support, axes, ticks, legend, scatter/box/bar/line primitives, escaping |
| `scripts/explore_data.py` | 40,158 | Step 1: profile, clean with explicit rules, recommend chart, write `analysis_data.csv`, `profile.json`, `cleaning_log.json`, `explore_summary.md` |
| `scripts/plot.py` | 66,554 | Step 2: render scatter/line/bar/box/histogram/heatmap as editable SVG plus `figure.json` manifest |
| `scripts/check_figure.py` | 33,431 | Step 3: independent audit — re-derive marks from the table, check axes/units/ticks/legend, vector honesty, palette contrast; writes `check_report.json` |
| `scripts/assemble_result.py` | 16,194 | Step 4: byte-exact artifact copies + contract-shaped `result.json`; honest `partial`/`failed` statuses |
| `scripts/run_all.py` | 7,260 | End-to-end driver with platform defaults (`/input`, `/app/work`, `/app/output`) and `run_log.json` |
| `scripts/negative_test.py` | 9,278 | Four tamper scenarios proving the auditor rejects bad figures |
| `scripts/file_inventory.py` | 3,865 | Self-check of file count, size limits and text-only policy |
| `examples/anscombe/case.json` | 1,095 | Minimal case: four datasets, faceted scatter, 165 mm, output contract |
| `examples/anscombe/task.md` | 400 | Example task text (mirrors `/input/task.md`) |
| `examples/anscombe/data/anscombe.csv` | 559 | Anscombe's quartet, 44 rows, 3 columns |
| `examples/anscombe/expected/figure.svg` | 33,266 | Expected editable figure (44 marks, 4 panels, 59 live `<text>`) |
| `examples/anscombe/expected/figure.json` | 20,604 | Manifest for the expected figure |
| `examples/anscombe/expected/result.json` | 8,570 | Expected contract-shaped result |

The inventory before this README was expanded reported **306,073 bytes over 18
files**; the final authoritative numbers are printed by:

```bash
python scripts/file_inventory.py
```

## What each script does

**`explore_data.py`** reads `/input/case.json` (or a directory), resolves the
declared CSV/TSV/SQLite table, infers column kinds, profiles missingness and
duplicates, applies explicit cleaning rules (duplicate policy, listwise
deletion on the fields used by the figure, optional Tukey-outlier handling),
scores chart candidates against the inferred intent and column roles, and
writes the exact analysis table later steps must reproduce. It never invents
data and records every rule with row ids in `cleaning_log.json`.

**`plot.py`** is the renderer. It reads the analysis table and the request,
computes scales (linear, log, date), lays out panels, axes, ticks, labels,
legend, title, caption and a provenance note, and emits SVG text directly
through `svgfig.py`. Every drawn mark gets a stable id (`pt-…`, `bar-…`,
`box-…`, `bin-…`, `cell-…`) and a `data-*` attribute carrying its exact value;
the manifest records both source values and pixel anchors so the auditor can
re-derive them. No `<image>`, base64 or embedded font is ever emitted. If the
requested canvas is too short for legible axes plus notes, the height grows and
the adjustment is stated in the figure note.

**`check_figure.py`** is deliberately independent of the drawing code: it
re-reads `analysis_data.csv`, `figure.json` and the SVG, recomputes means,
five-number summaries, OLS fits, bin counts and matrix correlations, maps each
mark back through the declared axis transform, verifies ticks and tick labels,
unit honesty, legend consistency, provenance (data SHA, row counts, rules),
live `<text>`, absence of raster/embedded payloads, and palette separation under
greyscale and deuteranopia simulation. It exits 0 only when all checks pass,
3 when any check fails (ids in `check_report.json`), 2 on usage errors.

**`assemble_result.py`** copies the six run products into
`/app/output/artifacts/` **byte-for-byte** (never through text mode, which would
rewrite line endings), then writes `result.json` with the fields required by
the case contract. Missing/unresolvable required fields become `null` and
status `partial` (exit 3); a failed audit or missing figure yields `failed`
(exit 4). It re-hashes every artifact and reports mismatches instead of hiding
them.

**`run_all.py`** chains explore → plot → check → assemble with
`sys.executable`, stops at the first non-zero step, and records argv, return
codes, durations and output tails in `run_log.json`. Defaults follow the
platform contract exactly (`/input/case.json`, `/input/task.md`, `work`,
`output`).

**`negative_test.py`** builds a clean figure, then tampers with it in four
ways — bumps a manifest point value, claims a unit the label does not show,
hides one mark, and injects a base64 `<image>` — and requires the auditor to
reject each with the expected check id while the clean control passes.

**`file_inventory.py`** walks the package, prints each file's size, flags any
non-UTF-8 artefact, any file over 500 KB and any total over 2 MB.

## End-to-end acceptance evidence

All commands below were run on 2026-12-13 from a **temporary directory** (the
example was copied there, so the package itself stays clean).

```text
> python -m py_compile scripts/common.py scripts/svgfig.py scripts/explore_data.py scripts/plot.py scripts/check_figure.py scripts/assemble_result.py scripts/run_all.py scripts/negative_test.py scripts/file_inventory.py
py_compile exit=0

> python <pkg>/scripts/run_all.py --case <tmp>/case/case.json --task <tmp>/case/task.md --work <tmp>/work --output <tmp>/out
[assemble] figure: artifacts/figure.svg (f9b2216dac2e6037)
[assemble] contract: satisfied present=['case_id', 'status', 'summary', 'figure', 'artifacts', 'evidence', 'uncertainties', 'changes'] missing=[]
[assemble] wrote <tmp>/out/result.json (8570 bytes)
[run_all] total 1.65s; result.json: <tmp>/out/result.json
[run_all] status=complete figure=artifacts/figure.svg checks_ok=True
run_all exit=0
```

Figure identity and structural checks:

```text
expected_sha f9b2216dac2e6037c35d836cd2ddd210cf308e5e3a7b11994dae616634bd988f
generated_sha f9b2216dac2e6037c35d836cd2ddd210cf308e5e3a7b11994dae616634bd988f
identical True
live_text 59
image_tags 0
result_status complete n_points 44 width_mm 165.0
panels 4 points 44
units_unspecified ['x', 'y']
```

The SVG parses with `xml.etree.ElementTree`, contains no `<image>` element and
59 live `<text>` nodes; the manifest records 44 point marks in 4 panels. Both
unknown units are labelled `(unit not specified)` and reported as
uncertainties.

## Negative-test evidence

```text
> python scripts/negative_test.py --case <tmp>/case/case.json --source-work <tmp>/work --evidence <tmp>/negative_test.json
[negative] PASS clean_control: exit=0 expected=None failures=[]
[negative] PASS data_mismatch: exit=3 expected=points.values failures=["marks.svg_attrs: mark attributes match manifest (['pt-0-0 data-x=10 vs 11.0'])", "points.values: values re-read from the table (['pt-0-0 (11.0,8.04) vs (10.0,8.04)'])"]
[negative] PASS unit_claim: exit=3 expected=units.x failures=["units.x.stated: x unit 'mm' appears in label 'x'"]
[negative] PASS point_hidden: exit=3 expected=marks.ids_match failures=["marks.ids_match: 44 SVG marks vs 43 manifest marks (diff=['pt-3-10'])", "points.coverage: 43 points vs 44 complete rows (missing=[43.0], extra=[])"]
[negative] PASS raster_embed: exit=3 expected=svg.no_raster failures=["svg.no_raster: forbidden tags=['image'], attrs=['image@href=data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=='], embedded=['data:image', 'base64,', '<image']", "manifest.svg_sha: manifest sha256 equals the audited SVG"]
[negative] all negative cases rejected; evidence: <tmp>/negative_test.json
negative exit=0
```

This is the required "figure data does not match the input / missing unit /
bitmap embedded" rejection: the checker never exits 0 on those files.

## Reproducing the build

```bash
# 1. syntax
python -m py_compile scripts/*.py

# 2. example, end to end, in a temp dir
tmp=$(mktemp -d); cp -r examples/anscombe "$tmp/case"
python scripts/run_all.py --case "$tmp/case/case.json" \
    --work "$tmp/work" --output "$tmp/out"

# 3. negative controls
python scripts/negative_test.py --case "$tmp/case/case.json" \
    --evidence "$tmp/negative.json"

# 4. size / text-only self-check
python scripts/file_inventory.py
```

## Known limitations

* Chart selection is rule-based, not model-based: the renderer covers scatter,
  line, bar, box, histogram and correlation heatmap. Any other chart type is
  refused with a clear message rather than approximated.
* CJK text is emitted as live `<text>`; the viewer must supply a CJK font (no
  font is embedded, by design).
* The audit checks structural and arithmetic honesty (values, axes, units,
  vector-ness, palette contrast), not whether the chosen chart is the best
  domain choice — that rationale is written in `profile.json` for review.
* The platform's 64-request / 900-second / 16,384-token budget cannot be
  measured from inside the package; the pipeline is deterministic and the
  example runs in ~2 s, leaving the budget to the agent's reasoning.
* `result.json` cannot carry a required field the case does not supply data for;
  in that situation the assembler reports `partial` + `null` on purpose.

## Safety / provenance statements

* No network access: the skill only reads local files declared by the case and
  refuses remote (`http://`, `s3://`, …) data references.
* No third-party imports: standard library only; `matplotlib` is neither
  imported nor required.
* No credentials or machine-specific paths: the only absolute paths are the
  platform contract paths (`/input`, `/app/work`, `/app/output`), and the
  package contains no secrets.
* **Not submitted, not pushed.** This is a local build only.
