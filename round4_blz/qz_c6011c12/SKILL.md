---
name: series-figure-style-unify
description: Unify visual style (palette, strokes, typography, corner radii), bind reusable vector assets with ID isolation, standardize scientific terminology, verify structural invariants, and export reusable style/asset configs across a series of scientific SVG figures and newly added/replaced figures.
---

# Series Figure Asset Reuse & Style Unification

Deterministic, DOM-based SVG toolchain for unifying multi-figure scientific series without losing editability, scientific text, or layout topology. All scripts live under `/skills/weekly-skill/scripts/` (or `./scripts/` relative to this `SKILL.md`). Zero `cv2` dependency; no hard dependency on `cairosvg`.

## Step 0: Read Case Context First

1. Read `/input/task.md` (if present) and `/input/case.json` to confirm `case_id`, input paths, asset/term rules, and `output_contract`.
2. Read `environment/resources.yaml` (if present) if tool paths or constraints need confirmation.
3. Never fabricate scientific text, data, or checks. Never wrap a raster PNG inside `<image>` to fake a vector SVG.

## Step 1 (Fast Path): Run One-Shot Unification Pipeline Directly

Do **not** waste turns running `inspect_series.py` separately before `run_case.py` — `run_case.py` already runs baseline inspection, terminology, asset binding, style unification, reusable config export, structural/cross-figure verification, 3-tier PNG preview rendering, contract path auto-materialization, and `result.json` validation in a single call:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py \
  --input-dir /input --out-dir /app/output --case-json /input/case.json
```

What `run_case.py` handles automatically:
- **Terms (`terms.csv`)**: content-only longest-first Unicode-boundary replacement, cross-`<tspan>` & idempotent.
- **Assets (`assets_map.json` + asset SVGs)**: root `<svg>` style preservation, ID/class prefix isolation, `<symbol>` mounting, exact instance counts & placement reconciliation.
- **Style (`style.json` or auto-inferred)**: CSS `<style>` flattening, `var(--x)` resolution, Lab role-bucket colour convergence (protecting `fill="none"` & `<mask>` gradients), unified strokes/radii/fonts (protecting `<tspan>` subscripts/superscripts), low-contrast text fix.
- **Previews & Contract**: 3-tier PNG fallback (`rsvg-convert`/`resvg`/`inkscape`/`cairosvg` -> `matplotlib Agg` with `<tspan>`/gradient/marker support -> `PIL 2x`), auto-materialization of exact `output_contract` paths (including `organizer-local-v1` `{field: {type, required, value}}` entries), and `/app/output/result.json` validation.

If `run_case.py` exits `0` with `SUMMARY ... OK` (`FAIL: 0`) and `CONTRACT PASS`, **proceed directly to final delivery** — no extra passes needed.

## Step 2 (Only on FAIL / Needed Refinement): Targeted Fixes

Only if `run_case.py` reports a `FAIL` or actionable `WARN`:

- **Misclassified element role** (e.g., box treated as `bg` or `other`): re-run with `--role-override ELEMENT_ID=ROLE` (valid: `bg`, `panel`, `node`, `badge`, `connector`, `arrowhead`, `text`, `marker`, `asset`, `placeholder`, `other`).
- **Unwanted strokes on borderless nodes**: re-run with `--no-add-stroke`.
- **Missing custom `output_contract` fields in `result.json`** (supports dotted paths like `outputs.custom_tag`):
  ```bash
  PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/check_contract.py \
    --case /input/case.json --out-dir /app/output --set custom_field='"value"'
  ```
- **Standalone diagnostics**: `inspect_series.py`, `apply_terms.py`, `apply_assets.py`, `unify_svg.py`, `verify_series.py`, `render_png.py`, `export_config.py`, `check_contract.py` remain callable individually when debugging a specific stage.

## Step 3: Reusing Rules for Newly Added or Replaced Figures

When adding a new figure or replacing an existing figure in the series, pass the previously exported `style_config.json` via `--prior-config` (companion `assets_map_resolved.json` in the same directory is auto-discovered, or pass `--prior-assets-map` explicitly):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 /skills/weekly-skill/scripts/run_case.py \
  --input-dir /input --out-dir /app/output --case-json /input/case.json \
  --prior-config /path/to/prior/style_config.json \
  --prior-assets-map /path/to/prior/assets_map_resolved.json
```

## Final Delivery Checklist & Hard Rules

1. Confirm `verify_series` `FAIL: 0` and `CONTRACT PASS` with all referenced files non-empty at their exact contract paths (or record real degradations/limitations in `result.json["limitations"]`).
2. Always deliver native editable SVG (`<text>` retained, zero `<image>`).
3. Report actual PNG render tier (`tier1_*`, `tier2_matplotlib`, `tier3_pil`), inferred fields, or skipped corrupt inputs honestly.
4. For schema variants and diagnostic repair recipes, see [references/CONTRACT_AND_DIAGNOSTICS.md](references/CONTRACT_AND_DIAGNOSTICS.md).
