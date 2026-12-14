---
name: figure-series-style-unification
description: Unify the visual style of a series of scientific figures — same object drawing, icons, palette and typography in every figure — while preserving the original scientific content exactly, and deliver a reusable style specification plus asset-to-figure mapping so added or replaced figures keep following the confirmed rules. Use when a case provides existing/reference figures, designated objects or assets, and a target style (reference figure, journal spec or brief), and asks for a consistent figure series generated or restyled with an image model and/or vector editing.
---

# Figure Series Style Unification — lock tokens, map assets, verify every figure

**Version 1.1** (2026-12-12; pre-submission audit pass). The core idea: consistency is not achieved by
asking a model to "keep the style consistent" in each prompt. It is achieved
by (1) extracting/locking the style as machine-readable **tokens**
(`style_spec.json`), (2) locking **which designated object appears where, how
many times, drawn how** (`asset_mapping.json`), (3) assembling every figure
prompt from the **same verbatim blocks** generated from those two files, and
(4) **verifying** each figure mechanically (SVG audit) and visually
(checklist) before delivery. A later added/replaced figure reuses the same
two files — nothing is re-derived from memory.

Scoring this skill is built for: designated objects/assets used correctly;
object drawing, icons, colors and fonts unified across the series; content
that must be preserved kept complete and accurate; delivered figures and
reusable configuration meeting the case requirements.

## When to use / not use

Use for: a set of related figures (paper, report, slides) whose style must be
unified; restyling existing figures to a reference/journal style; generating
a new figure that must match an existing series; replacing one figure without
breaking series consistency.

Do not use to invent scientific content, data or conclusions. If the case
does not state what an object means or what values to show, do not guess —
record the gap in `result.json` limitations. This skill unifies presentation;
it never alters science.

## What you produce (per case, in `/app/output/`; work in `/app/work/`)

| File | What it is |
|---|---|
| `fig01-…`, `fig02-…`, … | The unified series, named in series order. Editable SVG plus PNG preview where the case requires it (follow `output_contract`). |
| `style_spec.json` | Locked style tokens: palette + role colors, typography tiers, stroke tiers, panel-label convention, iconography recipes, canvas. Reusable for the next figure. |
| `asset_mapping.json` | Designated object → figure correspondence with exact counts, drawing recipes, preserve lists. Reusable. |
| `consistency_report.json` / `.md` | Output of `scripts/check_consistency.py`: per-figure deviations, panel sequence, color-vision + grayscale screening, asset-count verification. |
| `change_log.json` | Per figure: what was changed and why (from `apply_style.py` for vector restyling; written by you for generated figures). |
| `inventory.json` | Input inventory from `scripts/inventory.py` (roles, sizes, dimensions/DPI, duplicates). |
| `result.json` | `case_id` + every `output_contract` field; built by `scripts/assemble_result.py`, status/limitations honest. |

Save partial deliverables early: create `/app/work/` and `/app/output/` and
write `style_spec.json` + `asset_mapping.json` as soon as they are locked,
before generating anything. Budget: ~64 model requests / 900 s — the scripts
cost no model calls; spend model budget on generation + visual verification,
not on re-deriving style in prose.

**Script paths:** every `scripts/…` / `resources/…` path below is relative
to this skill's directory (the directory containing this `SKILL.md`, mounted
at `/skills/weekly-skill` on the platform) — not to `/app/work`. Resolve it
once (`SKILL_DIR=/skills/weekly-skill`, or wherever `SKILL.md` actually is)
and invoke `python3 "$SKILL_DIR/scripts/inventory.py" …`, or `cd` there
first. Never write outputs into the skill directory; work/output paths stay
absolute (`/app/work`, `/app/output`).

## Workflow

### Step 0 — Discover the input (never assume)

1. Read `/input/case.json` and the task description (`/input/task.md` if
   present, else `task.md` in the work/input directory — locate it, do not
   assume one path). Record `case_id` (`case_id`, else `id`) and the full
   `output_contract` — required fields, file formats, counts, sizes, exact
   output file names if given. Never guess them; if the contract names
   files, those names win over the `fig01-…` convention below.
2. Inventory everything the case points to:

```bash
python3 scripts/inventory.py --input <input-dir> \
    --out /app/work/inventory.json --md /app/work/inventory.md
```

   Classify each file: existing figure / reference (style target) / asset
   (designated object or icon) / config. Resolve duplicates (same hash),
   ambiguous series order (unnumbered figure files), and low-resolution
   rasters flagged by the inventory. A reference mistaken for a figure, or an
   asset nobody listed, is how "指定对象和素材是否用对" is lost.
3. Extract the case's hard requirements into `/app/work/case-notes.md`:
   designated objects and their counts per figure, content to preserve,
   target style source, delivery formats/sizes, panel-label convention.

### Step 0b — Preflight the skill package

```bash
python3 scripts/preflight.py
```

Checks frontmatter, required root files, text-only file types, platform
limits (≤50 files, ≤500 KB each, ≤2 MB total), JSON validity, script
compilation. Fix errors before spending model budget.

### Step 1 — Lock the style tokens (`style_spec.json`)

Source of truth, in priority order: (a) explicit style brief/journal spec in
the case → transcribe it into the template
(`resources/style-spec-template.json`); (b) reference figure(s) → extract
mechanically, then review; (c) neither → choose a colorblind-safe palette
from `resources/palettes.json` and state the choice in the spec's `source`.

```bash
# from reference SVG(s)
python3 scripts/style_tokens.py extract --input <reference.svg|dir> \
    --out /app/work/style_spec.json --name <series-name>
# always validate before locking
python3 scripts/style_tokens.py validate --spec /app/work/style_spec.json
```

**Raster reference figures (PNG/JPEG):** `extract` reads SVG only. For a
raster reference, transcribe the tokens by inspection instead: sample the
dominant flat colors (image tool / eyedropper values, snapped to the nearest
published palette color when within a few ΔE), estimate the typeface class
and relative size tiers from the image, note stroke weights, panel-label
style/position, canvas aspect and margins — then write the same
`style_spec.json` shape from the template and `validate` it. Record
`"source": {"extracted_from": […], "note": "raster reference, transcribed
by inspection; colors sampled, font matched by class"}` so the provenance
is honest. Do not claim mechanical extraction you did not do.

**CJK labels:** if any label contains Chinese/Japanese/Korean text, the
locked font stack must include a CJK-capable family (e.g. `Arial, "Noto
Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", sans-serif`) in
every figure — a Latin-only family renders tofu boxes in PNG previews even
though the SVG text is correct. Check glyph coverage on the first rendered
preview before producing the rest.

A locked spec must contain: categorical palette + **role colors** (same
category/object = same hex in every figure), grays, background, text/axis
colors; one font family with size tiers (title > panel label > axis/section
label > tick/annotation); stroke-width tiers + arrowhead/marker convention;
panel-label convention (default bold lowercase a/b/c, top-left inside panel);
canvas size/aspect and margins; **iconography**: one drawing recipe per
designated object (shape, fill role, outline, relative size). If extraction
proposes tiers, snap them to round values (16/14/12/10 pt; 2.0/1.2/0.8
strokes) and record that you did. Validation warnings about palette pairs
that are close under color-vision deficiency are not cosmetic: either change
the palette or guarantee redundant encoding (direct labels, marker shapes)
and record which.

### Step 2 — Lock the asset mapping (`asset_mapping.json`)

From `resources/asset-mapping-template.json`, one entry per figure: panel
letter, designated assets with **exact counts**, preserve list (texts,
values, node counts, layout orientation, connections), changes allowed
(palette/font/strokes/panel label/margins). Plus a global `assets` table:
description, source (case asset file / reference / recipe), role color,
drawing recipe. **When the case supplies an asset file, reuse that file
itself** — embed it unchanged in SVG output (`<image>` with the file copied
alongside, or a data URI when a self-contained SVG is required) or attach
it to the image-model call; redrawing a supplied asset from a description
is how "素材用对" is lost. Record `source_file` and its SHA-256 (from the
inventory) in the assets table so reuse is auditable. This file is the
contract for both generation and
verification — if the case says an object appears twice, the mapping says
twice, the prompt says "exactly 2", and verification counts 2.

### Step 3 — Write a figure brief per figure (before generating)

Use `resources/figure-brief-template.md`: purpose, source, designated
objects + counts, layout/orientation/node count, **every text label
character-for-character**, exact values, connections, preserve list. The
brief is simultaneously the prompt's content source and the verification
checklist. Anything not in the brief does not go in the prompt.

### Step 4 — Produce each figure (choose the route per figure)

**Route A — image-model generation** (new figures, or raster originals).
Assemble the prompt from locked blocks per
`resources/prompt-templates.md`: verbatim STYLE BLOCK
(`style_tokens.py prompt --spec …`) + ASSET ANCHOR BLOCK (recipes + exact
counts; attach asset/reference images when the model accepts them) + CONTENT
BLOCK (from the brief) + PRESERVE BLOCK + fixed NEGATIVE BLOCK. Only the
content block varies between figures. Paraphrasing the style per figure is
the #1 cause of series drift — never do it.

**Route B — vector restyling** (existing SVG figures). Deterministic, no
model call, content provably preserved:

```bash
python3 scripts/apply_style.py --spec /app/work/style_spec.json \
    --input <figs-in-dir> --out /app/output \
    --change-log /app/output/change_log.json
```

Recolors to the palette (explicit `color_map` first, else nearest categorical
color by ΔE; grays snapped by luminance), sets the font family, snaps font
sizes and stroke widths to spec tiers, renumbers panel labels a/b/c… — and
**hard-verifies** that geometry, element count/order and all text except
panel labels are unchanged. A verification failure exits non-zero; never
deliver past it.

**Route C — plotted figures** (charts from data): use the spec's matplotlib
equivalent so charts match generated/restyled siblings exactly:

```bash
python3 scripts/style_tokens.py mpl --spec /app/work/style_spec.json
```

**Text strategy:** image models garble labels. Spell every label in quotes in
the prompt and check every character afterwards. Where the case allows,
prefer generating artwork without text and overlaying labels as SVG `<text>`
afterwards — fonts and sizes are then exact by construction and mechanically
auditable. For data charts, always plot (Route C) rather than asking an image
model to draw bars/axes — values must be exact.

**PNG previews (when the contract requires them):** render from the final
SVG, never re-generate. Probe for a renderer in this order and use the
first that exists: `rsvg-convert`, `inkscape`, Python `cairosvg`,
`matplotlib` (for plotted figures, `savefig` both formats from the same
figure object). Render at the contract's size/DPI (default: ≥2× the SVG
pixel size, white background unless the spec says otherwise), then verify
each PNG's dimensions and that no label rendered as tofu/missing-glyph
boxes. If no renderer is available, deliver the SVG, state the missing
preview plainly in `result.json` limitations, and never fake a PNG by
renaming another file.

### Step 5 — Verify (mechanical first, then visual; loop until clean)

```bash
python3 scripts/check_consistency.py --spec /app/work/style_spec.json \
    --input /app/output --mapping /app/work/asset_mapping.json \
    --out /app/output/consistency_report.json \
    --md /app/output/consistency_report.md
```

Audits palette adherence (off-palette colors with nearest spec color + ΔE),
single font family, size/stroke tiers, panel-label sequence, canvas
consistency, color-vision (protanopia/deuteranopia/tritanopia simulation) and
grayscale separation of the colors actually used, and asset counts vs the
mapping. Exit 1 = FAIL: fix and re-run.

Then the visual pass with `resources/verification-checklist.md` — the
mechanical audit cannot see raster figures or judge whether an object *looks*
like the same object. Count designated objects one by one, compare siblings
side by side, check every label character and value against the brief.
Regeneration rule: fix the **content block only**, never reword the style
block; max 3 regenerations per figure, then deliver the best attempt with the
defect recorded in `result.json` limitations.

### Step 6 — Assemble the deliverables

Copy `style_spec.json` and `asset_mapping.json` into `/app/output/` (they are
deliverables, not work files — the next figure is styled from them). For
generated figures, write `change_log.json` entries yourself (per figure: what
changed vs the original/reference and why). Then:

```bash
python3 scripts/assemble_result.py --out-dir /app/output \
    --case /input/case.json \
    --consistency /app/output/consistency_report.json \
    --change-log /app/output/change_log.json \
    --mapping /app/output/asset_mapping.json \
    --spec /app/output/style_spec.json \
    --inventory /app/work/inventory.json \
    --limitation "<anything not fully achieved, honestly>"
```

It lists files actually present, derives status from the consistency verdict
(never invents a PASS), and surfaces any `output_contract` field it could not
fill as null + `unfilled_contract_fields` — fill those from the case before
finishing. It understands the common contract shapes (a field list, or
`required_fields` / `fields` / synonym keys such as `figures`,
`style_config`, `consistency_report`) and flags contract-named files that
are missing from the output directory as `missing_contract_files` — resolve
those before finishing too. Final check: every required output exists,
`result.json` parses, `case_id` matches the case.

## Decision rules & edge cases

- **Conflicting style sources** (brief vs reference figure disagree): the
  explicit brief wins for tokens it specifies; record the conflict and the
  resolution in `style_spec.json` `source.note`.
- **More categories than palette colors:** extend from the same published
  palette family (`resources/palettes.json`), never invent hues ad hoc; add
  redundant encoding. Record the extension in the spec.
- **A figure that must keep a non-palette color** (e.g. a mandated brand or
  phase color): add it as a named role color in the spec so the audit treats
  it as in-spec everywhere, instead of leaving one figure off-palette.
- **Raster-only originals:** Route A with the original attached as reference;
  preserve block lists node counts/orientation/labels explicitly. Mechanical
  audit then covers the palette/spec, visual checklist covers the pixels —
  say so in limitations.
- **Added/replaced figure mid-task:** reuse delivered `style_spec.json` +
  `asset_mapping.json` + STYLE BLOCK verbatim; append to the mapping and
  change log; re-run the audit on the whole series, not just the new figure.
- **Fonts unavailable at render time:** keep the spec family name in SVG
  (`font-family`) with the fallback list; do not silently substitute a
  different-looking family in one figure only.
- **Never** change a value, label wording, node count or connection to make
  styling easier. If preservation and unification truly conflict, preserve
  and report.

## Limits (state these in result.json when they bite)

- `apply_style.py` restyles vector presentation attributes; it does not
  redraw geometry, fix layout, or restyle text baked into raster images or
  `<path>` outlines.
- Color-vision simulation is a screening approximation (Vienot-style
  matrices, CIE76 ΔE), good for ranking palette pairs, not a clinical model.
- Image-model output cannot be made pixel-exact; the skill minimizes drift
  via verbatim blocks + verification loop, and prefers vector/plotted routes
  whenever exactness matters.
- Asset-count verification is mechanical only when SVGs carry `data-asset`
  markers; otherwise it is a visual count against the mapping.

## Files in this package

`scripts/` — `inventory.py`, `style_tokens.py` (extract/validate/prompt/mpl),
`apply_style.py`, `check_consistency.py`, `assemble_result.py`,
`preflight.py`, `make_sample_series.py`, `_common.py` (color science + SVG
helpers). All Python ≥3.8, standard library only — no installs needed.
`resources/` — style-spec & asset-mapping templates, colorblind-safe
palettes, prompt templates, figure-brief template, verification checklist.
`examples/` — a complete author-made sample run (input series in three
clashing styles → unified series + reports + `result.json`); see
`examples/minimal-example.md`.
