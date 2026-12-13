# SUBMISSION — research-data-viz (challenge-9562cc8d)

This directory is the local submission package for the Playground case
**Research Data Visualization** (`challenge-9562cc8d`). Nothing here has been
committed, pushed or sent over the network.

## What the evaluator mounts

* Package root → `/skills/research-data-viz/`
* This file's content is the skill entry point → `/app/submission/SKILL.md`
* Inputs → `/input/case.json` (and `/input/task.md` when the case has one)
* Scratch/work → `/app/work`
* Deliverable → `/app/output/result.json` + `/app/output/artifacts/`

## What is delivered

| File | Role |
|---|---|
| `SKILL.md` | Skill contract: trigger, runtime paths, budget, non-negotiable rules, failure honesty, acceptance checklist |
| `README.md` | Build report, end-to-end evidence, negative-test evidence, known limits |
| `GITHUB_URL.txt` | Repository URL + `SKILL.md` entry (line 2) |
| `scripts/explore_data.py` | Profile data, clean it with explicit rules, recommend a chart, write the analysis table |
| `scripts/plot.py` | Render the figure as pure, editable SVG with a full manifest |
| `scripts/check_figure.py` | Independently re-derive every plotted number and audit legibility/vector honesty |
| `scripts/assemble_result.py` | Copy artefacts byte-exact and write the contract-shaped `result.json` |
| `scripts/run_all.py` | End-to-end driver with the platform defaults |
| `scripts/negative_test.py` | Proves the auditor rejects tampered data, missing units, hidden marks and raster embeds |
| `scripts/file_inventory.py` | Self-check of file count / size / text-only policy |
| `scripts/common.py`, `scripts/svgfig.py` | Shared data/statistics layer and pure-SVG drawing toolkit |
| `examples/anscombe/` | Minimal runnable case with data, task text and expected figure |

## How to evaluate

Run from any directory (the example is copied to a temp dir so the package
stays clean):

```bash
tmp=$(mktemp -d)
cp -r examples/anscombe "$tmp/case"
python scripts/run_all.py --case "$tmp/case/case.json" \
    --work "$tmp/work" --output "$tmp/out"
# -> exit 0, status=complete, checks_ok=True
```

Then check the audit and the negative controls:

```bash
python scripts/check_figure.py --case "$tmp/case/case.json" --work "$tmp/work"
python scripts/negative_test.py --case "$tmp/case/case.json" \
    --evidence "$tmp/negative_test.json"
```

Expected: `check_figure.py` exit 0 with 48 passing checks; `negative_test.py`
exit 0 with the four tamper scenarios rejected (checker exit 3 each).

## Contract compliance summary

* `SKILL.md` has YAML frontmatter with `name` and `description`.
* `GITHUB_URL.txt` line 1 is the repository URL, line 2 is `SKILL.md`.
* Standard library only; no `matplotlib` import anywhere; pure-SVG fallback is
  the only renderer.
* Data used by the figure is read from the case input and traced by `__row_id`.
* Axes, ticks, tick labels, legend, title, caption, unit text and provenance
  note are present; unknown units are labelled `(unit not specified)`.
* SVG text is real `<text>`; colours are hex; no raster, base64 or embedded
  font can pass the auditor.
* `result.json` is written to the delivery directory with the case's
  `required_fields`; missing fields are `null` + `partial`, never fabricated.
* All scripts support `--help`, validate arguments and exit non-zero on
  failure (2 usage, 3 data/audit, 4 assembly).
* No file uses machine-specific absolute paths at runtime; the only `/input`,
  `/app/work`, `/app/output` defaults are the platform contract paths.

## Known limits

* The skill does not use a model at runtime: chart choice is rule-based. It
  covers the six chart types in `SKILL.md`; figure types outside that set are
  rejected with a clear error rather than drawn badly.
* CJK glyphs are emitted as live `<text>` and rely on the viewer having a CJK
  font; the SVG does not embed fonts.
* A 900-second platform budget is respected by construction (the example run is
  ~2 s); the package cannot measure or enforce the platform's token counter.
* `check_figure.py` validates structure and arithmetic, not domain
  appropriateness of the chosen chart — that judgement is documented in
  `profile.json` rationale and must be reviewed by the agent/user.
