---
name: c6011c12-figure-series-style
description: 科研绘图 G01 系列统一：发现输入、锁定可复用 style_spec 与 asset_mapping，在零篡改约束下用确定性脚本统一多张 SVG 图稿的配色、字体、字号、线宽与面板标签，经机械与视觉双重核验后按 output_contract 组装 result.json（含预算、CJK 回退与诚实 limitation 规则）。
---

# G01 figure-series style unification

Use this skill when a case supplies a set of existing or to-be-added research
figures and asks for one coherent series: same palette, same type system, same
stroke language, same panel labels, same canvas. The science is frozen. Only
presentation may change.

The package is mounted at `/skills/weekly-skill`; the submission entry is
`/app/submission/SKILL.md`. Runtime inputs are `/input/case.json` and
`/input/task.md`, scratch space is `/app/work`, deliverables go to
`/app/output`.

## Non-negotiable rules

1. **Zero content change.** Never alter a number, unit, word, legend entry,
   node count, edge/connection, arrow direction, panel order or data point.
   Permitted changes: colour, font family, font size, font weight, stroke
   width, panel-label letter, margins/position that does not clip content.
2. **Editable SVG is the deliverable.** Text stays real `<text>`, geometry stays
   vector, no `<foreignObject>`, no embedded raster, no external href/font.
3. **Never fake a PNG.** Render only with cairosvg / rsvg-convert / inkscape.
   No renderer means no PNG and an explicit limitation.
4. **No invented facts.** Missing asset, missing font, ambiguous brief and
   unrun checks are limitations, not silent guesses.
5. **Stop on failed fidelity.** If the hard gate in `apply_style.py` fails, do
   not write the figure; fix or report.
6. **No credentials** in any delivered file.

## Budget

Hard caps: **64 model requests / 900 seconds** for the whole case. Script runs
are local and do not consume model requests, but they do consume time.

| phase | requests | seconds | notes |
|---|---:|---:|---|
| discover inputs + contract | 5 | 90 | read case/task, run inventory |
| lock style spec | 8 | 120 | extract, validate, one repair loop |
| lock asset mapping | 5 | 60 | map objects/assets, mark `data-asset` |
| per-figure restyle | 4 × N | 300 | N ≤ 10; batch above that |
| mechanical audit + fixes | 4 | 120 | `apply_style` + `check_consistency` |
| visual audit | 3 | 90 | only if a renderer exists |
| assemble + final check | 2 | 60 | result.json, contract fields |
| reserve | 5 | 60 | surprises |

If a cap is hit, ship the verified subset, set `status: partial`, and list what
was not attempted. Never spend the reserve on speculative redraws.

## Workflow

### 0. Discover the inputs

Read `/input/task.md` first, then `case.json`. Extract:

- `case_id`, figure list / globs, reference figure(s), style brief path;
- objects, assets, required counts and `used_in` correspondence;
- `output_contract.required_fields` and `required_files`;
- explicit style requirements and any forbidden changes.

Run the inventory before touching files:

```bash
python /skills/weekly-skill/scripts/inventory.py \
  --input /input --out /app/work/inventory.json --md /app/work/inventory.md
```

It classifies figure / reference / asset / config by case references and
extension, hashes every file, detects duplicates and reports unresolved case
paths. If a declared figure is missing, record it now; do not invent it.

### 1. Lock `style_spec`

Precedence: explicit requirement in task/case/brief > extracted reference >
sensible default. Extract and validate:

```bash
python /skills/weekly-skill/scripts/style_tokens.py extract \
  --reference /input/reference --brief /input/style-brief.json \
  --name g01-series --out /app/work/style_spec.json
python /skills/weekly-skill/scripts/style_tokens.py validate \
  --spec /app/work/style_spec.json --strict
python /skills/weekly-skill/scripts/style_tokens.py prompt \
  --spec /app/work/style_spec.json
```

The spec is the single source of truth: canvas, background, named palette with
roles, font family + CJK fallback, font-size tiers, stroke-width tiers, panel
label policy, margins, tolerance, explicit `color_map`. Publish it to
`/app/output/style_spec.json`. Print the STYLE BLOCK and keep it verbatim in
every generation/redraw prompt.

Rules:

- palette stays a top-level list of `{name, hex}`; background is not a data
  colour; aim for ≤ 8 data colours;
- one type family; tiers only (no arbitrary 10.5/13.7 px);
- one stroke ladder; axes thinner than outlines, connectors consistent;
- if the brief is silent, extract from the reference; if both are silent,
  choose Okabe-Ito + one family and write the choice into `notes`;
- run `validate` after every edit; FAIL blocks the pipeline.

### 2. Lock `asset_mapping`

Fill `resources/asset-mapping-template.json` into
`/app/output/asset_mapping.json` (or `/app/work` then publish). For every
object/asset record: id, role, source path, destination figure(s), expected
count, status (`USED` / `UNUSED` / `MISSING`), evidence. Mark the
corresponding SVG elements with `data-asset="<id>"` so counts are auditable.
Never substitute a look-alike icon; a missing asset is a limitation.

### 3. Restyle each figure

Selection order: explicit manifest > case figure list > all SVGs except
reference/style/template directories. Keep the canvas; use
`--allow-canvas-mismatch` only when the brief explicitly asks for a new canvas
and document it.

```bash
python /skills/weekly-skill/scripts/apply_style.py \
  --spec /app/output/style_spec.json \
  --input /input/figures --output /app/output \
  --case /input/case.json --renumber-panels
```

What it does, deterministically:

- explicit `color_map` first; otherwise nearest palette colour by CIE76 ΔE,
  grey by relative brightness, near-white to background;
- sets one font stack (CJK fallback included when Chinese text is present);
- snaps every font-size and stroke-width to the nearest tier;
- rewrites CSS `<style>` colour/font/size declarations consistently;
- optionally renumbers marked panel labels a, b, c …;
- rewrites an SVG only after the hard fidelity gate passes: every path `d`,
  element count/order, non-panel text and fingerprint must match the source.
  Any mismatch → exit 1, no output written.

If a figure must be redrawn, generate it into `/app/work` with the STYLE BLOCK,
copying all values/labels/nodes/connections from the source, then run
`apply_style.py` on it. Do not hand-edit scientific text or path data.

Raster input (PNG): with Pillow you may remap its palette and record that it
stays raster; without Pillow or without a redraw, record the limitation. A
raster file is never renamed to `.svg`.

### 4. Mechanical verification

```bash
python /skills/weekly-skill/scripts/check_consistency.py \
  --spec /app/output/style_spec.json --input /app/output \
  --change-log /app/output/change_log.json --case /input/case.json \
  --json /app/output/consistency_report.json \
  --md /app/output/consistency_report.md
```

It audits every figure: canvas, colours within tolerance (reports nearest and
ΔE), single font family, size/width tiers, one-panel-per-figure series order,
asset totals, CJK fallback, and content fingerprint against `change_log.json`.
FAIL exits 1 and must be fixed before assembly.

Run one negative test yourself: copy an output SVG, change one text value or
one path `d`, re-run the audit with the unchanged `change_log.json`; it must
report `content-tampered` and exit non-zero. This proves the gate is live.

### 5. Visual verification

```bash
python /skills/weekly-skill/scripts/render_preview.py \
  --input /app/output --output /app/output/preview
```

Inspect previews for clipping, collisions, off-canvas arrows, unreadable
labels, inconsistent arrowheads and broken hierarchy. Record fixes. If the
script reports `SKIPPED` because no renderer exists, do not claim a rendered
visual check; perform a structural review instead and write the limitation.

### 6. Assemble `result.json`

```bash
python /skills/weekly-skill/scripts/assemble_result.py \
  --case /input/case.json --output /app/output \
  --style-spec /app/output/style_spec.json \
  --consistency /app/output/consistency_report.json
```

It publishes `style_spec.json` and `asset_mapping.json`, lists the files
actually written, maps contract synonyms (`figures`/`figure_files`,
`style_config`, `asset_mapping`, `consistency`, …), and records
`unfilled_contract_fields` and `missing_contract_files`. Status is `complete`
only when all required fields are filled, no declared file is missing, the
audit passes and at least one figure exists; otherwise `partial`; no figures
means `failed`.

Before finishing, verify `result.json` parses, `case_id` matches, every
required field is filled, `outputs` contains no phantom path, and limitations
are honest.

## CJK typography

When any figure contains Chinese/Japanese/Korean text:

- set the family stack explicitly, e.g.
  `"Arial", "Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimSun", sans-serif`;
- keep CJK text verbatim — never translate, transliterate or drop it;
- sizes follow the same tiers (CJK glyphs often need ≥ 11 px; if the brief's
  tier is smaller, keep the tier and note legibility);
- if the runtime font is absent, the vector still names the fallback; record
  the rendering limitation rather than replacing text with outlines or paths.

## Failure and honesty rules

| situation | action |
|---|---|
| `apply_style` fidelity mismatch | stop that figure, keep source, report exact element/attribute |
| palette FAIL | add explicit `color_map` or correct the spec; rerun; never widen tolerance to hide it |
| asset missing | `missing_assets` + limitation; no look-alike |
| renderer absent | `SKIPPED` manifest + limitation; no PNG |
| raster-only input | palette remap optional; no fake vectorisation |
| contract field unfillable | `unfilled_contract_fields` + `status: partial` |
| time/request cap | ship verified subset, status partial, list remaining work |
| ambiguous style brief | state the precedence decision in `notes`, not silently |

A limitation must name the concrete missing capability and the evidence. It is
never a substitute for a check that could have been run.

## Package map

```
SKILL.md  SUBMISSION.md  GITHUB_URL.txt  README.md
scripts/  common.py inventory.py style_tokens.py apply_style.py
          check_consistency.py assemble_result.py render_preview.py preflight.py
resources/ style-spec-template.json asset-mapping-template.json palettes.json
           prompt-templates.md figure-brief-template.md verification-checklist.md
examples/input/  three deliberately inconsistent SVGs + case.json + style brief
examples/README.md  end-to-end commands and the negative test
```

`preflight.py` is a package self-check (frontmatter, text-only, ≤ 50 files,
≤ 500 KB/file, ≤ 2 MB total, JSON/Python validity, no credentials), not a
runtime step:
`python /skills/weekly-skill/scripts/preflight.py`.
