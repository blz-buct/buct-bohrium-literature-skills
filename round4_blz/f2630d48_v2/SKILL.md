---
name: scientific-figure-bilingual-labels
description: >-
  Fix spelling errors, scientific symbols, formulas, long titles, threshold
  deletions, and Chinese/English bilingual label typesetting on scientific
  figures while preserving original diagram structure, layout, and locked
  language version. Produces figure.png, labels_check.json, and result.json.
---

# Scientific Figure Text Correction & Bilingual Label Typesetting (G04)

This skill guides an AI agent (including text-only terminal harnesses) through a deterministic 5-step closed loop for editing labels on scientific raster figures (`/input/original.png`) without altering non-target graphics, colors, or relationships.

All helper scripts live under `/skills/weekly-skill/scripts/` (or `./scripts/` relative to this file) and rely strictly on Python stdlib + `PIL + numpy + scipy` (**zero `cv2`**).

## Mandatory Step 0 — Read All Inputs & Environment Resources First

Before making any decision or calling any model, read:
1. `/input/task.md` — exact label corrections, symbol/formula fixes, deletions, or layout requests.
2. `/input/case.json` — `case_id`, `input_files`, `output_root` (`/app/output`), and `output_contract`.
3. `/input/capability_scope.json` — allowed operations and language/scope boundaries.
4. `/input/font_rules.json` — required font families, hierarchy, sizing, and language rules.
5. `/input/terms.json` (if present) — confirmed English-to-Chinese or bilingual glossary.
6. `environment/resources.yaml` (check `/app/environment/resources.yaml` or `environment/resources.yaml`) — declared image-editing / image-generation APIs or CLIs and VLM / OCR verification tools.

## Non-Negotiable Scientific & Language Rules

- **Lock the target language version**: NEVER translate an English figure into Chinese merely because `/input/task.md` is written in Chinese. Only translate when `capability_scope.json`, `terms.json`, or `task.md` explicitly requests Chinese or bilingual output. Conversely, when `terms.json` is given for Chinese conversion, translate **100%** of mapped terms with zero omissions.
- **Never drop scientific qualifiers**: When a replacement label or title is longer than the original, use balanced 2-line wrapping and slight font-size scaling—NEVER omit qualifiers, units, statistical conditions, or chemical/biological prefixes to make text fit.
- **Exact symbol & formula fidelity**: Preserve Greek letters (`α, β, γ, μ, Δ`), subscripts/superscripts (`CO₂`, `R²`, `10⁻⁶`), inequalities (`≤, ≥, ±`), and SI units verbatim.
- **Preserve non-target graphics**: Arrows, boxes, icons, curves, color palettes, canvas aspect ratio, and untouched labels must remain identical to `/input/original.png`.
- **Honor `output_contract`**: Always generate actual files under `/app/output/` (`figure.png`, `labels_check.json`, and `result.json` with `case_id` + all contract fields).

---

## 5-Step Closed-Loop Workflow

### Step 1 — Inspect Inputs, Original Image & Runtime Resources
Run `inspect_g04.py` to measure image dimensions, aspect ratio, dominant palette, available system CJK/Latin fonts, parsed JSON specs, and available tools in `environment/resources.yaml`:

```bash
python3 /skills/weekly-skill/scripts/inspect_g04.py \
  --input-dir /input \
  --out /app/work/inspect_report.json
```

Review the JSON output: confirm `image.width`, `image.height`, `image.orientation`, `image.estimated_bg_hex`, `resources.image_edit_tools`, `resources.vlm_ocr_tools`, `terms_summary`, `font_rules`, and `capability_scope`.

### Step 2 — Build Locked Edit Plan & Numbered Precision Prompt
Parse every requested edit from `/input/task.md` (and `/input/terms.json` if present). If `task.md` contains prose edits not captured by `terms.json` or arrow patterns, save the complete list to `/app/work/edits.json` (`id, action, original_text, target_text, location_hint`), then run `build_edit_plan.py`:

```bash
python3 /skills/weekly-skill/scripts/build_edit_plan.py \
  --input-dir /input \
  --inspect-report /app/work/inspect_report.json \
  --out /app/work/edit_plan.json \
  --prompt-out /app/work/image_edit_prompt.txt
```
*(Pass `--edits-json /app/work/edits.json` when supplying explicit parsed edits, and `--target-language en|zh|bilingual|preserve_original` only if overriding auto-detection.)*

`build_edit_plan.py` locks `target_language`, selects one of 4 scenario templates (`targeted_typo`, `glossary_translate`, `formula_fix`, `long_title_and_delete`), and writes numbered checklists for **every glossary term, formula/symbol/unit, and deletion item** into both `edit_plan.json` and `image_edit_prompt.txt`. Consult `references/PROMPT_AND_RULES.md` for scenario wording and bilingual wrapping norms.

### Step 3 — Generate `/app/output/figure.png`
1. **Primary path (platform image-edit model)**: Use the image-editing / image-generation tool declared in `environment/resources.yaml`.
   - Pass `/input/original.png` as the reference input image.
   - Pass the locked prompt from `/app/work/image_edit_prompt.txt`.
   - Match the original canvas aspect ratio / resolution (`inspect_report.json`).
   - Save the output to `/app/output/figure.png`.
2. **Surgical fallback path (`patch_label_pil.py`)** — distinguish the two input bases carefully:
   - **No image-edit tool available** (pure fallback from original):
     ```bash
     python3 /skills/weekly-skill/scripts/patch_label_pil.py \
       --input /input/original.png \
       --output /app/output/figure.png \
       --patches-json /app/work/patches.json
     ```
   - **Touching up a residual single typo/deletion on an already model-edited `/app/output/figure.png`** (NEVER use `/input/original.png` as `--input`, or you will wipe out all prior successful edits!):
     ```bash
     python3 /skills/weekly-skill/scripts/patch_label_pil.py \
       --input /app/output/figure.png \
       --output /app/work/figure_patched.png \
       --patches-json /app/work/patches.json
     ```
     Run Step 4 (`verify_g04.py` against `/input/original.png` + VLM/OCR read-back) on `/app/work/figure_patched.png`, and ONLY after full verification passes, promote it via `cp /app/work/figure_patched.png /app/output/figure.png`.
   *(Each patch item: `{"id": "E01", "action": "replace"|"delete", "bbox": [x0, y0, x1, y1], "text": "...", "align": "center"}`.)*

### Step 4 — Quantitative Pixel Audit & Mandatory VLM/OCR Per-Label Read-Back
First run `verify_g04.py` (zero `cv2`) to audit `/app/output/figure.png` against `/input/original.png`:

```bash
python3 /skills/weekly-skill/scripts/verify_g04.py \
  --original /input/original.png \
  --candidate /app/output/figure.png \
  --scenario <scenario_from_edit_plan> \
  --out /app/work/verify_report.json
```

Confirm `status == "PASS"` (aspect ratio preserved, non-blank, `grid_corr` & `color_hist_cosine` above threshold so the figure was not redrawn, `changed_pixel_ratio` within range, `changed_regions` localized, no 2px edge clipping).

**Mandatory VLM/OCR Per-Label Read-Back (whenever `resources.vlm_ocr_tools` is non-empty)**:
Call the declared VLM or OCR tool on `/app/output/figure.png` and verify **every single target label** against `edit_plan.json`:
1. **Text & symbol accuracy**: zero typos, zero missing Greek letters, subscripts/superscripts (`CO₂`, `R²`, `10⁻⁶`), inequalities (`≤, ≥, ±`), or units.
2. **Strict language version match**: zero accidental EN→ZH translation on English-locked figures; zero untranslated `terms.json` entries on Chinese/bilingual figures.
3. **Layout & clean deletion**: long titles wrapped cleanly with zero overlap/clipping against borders or arrows; deleted threshold/annotations completely erased with zero ghost residue.
4. **Immediate feedback & retry (up to 3 rounds)**: If ANY single check above fails, list the exact failing label(s) and visual defect(s) explicitly in the next image-edit prompt (or apply a surgical `patch_label_pil.py` fix), regenerate `/app/output/figure.png`, and re-run both `verify_g04.py` and VLM/OCR read-back. Record per-label verification results truthfully in `/app/work/labels_verified.json`.

### Step 5 — Write `labels_check.json` & Contract-Validated `result.json`
Once `/app/output/figure.png` passes verification, run `write_g04_outputs.py`:

```bash
python3 /skills/weekly-skill/scripts/write_g04_outputs.py \
  --case-json /input/case.json \
  --edit-plan /app/work/edit_plan.json \
  --verify-report /app/work/verify_report.json \
  --edit-method image_edit_model
```
*(Pass `--labels-json /app/work/labels_verified.json` and/or `--vlm-notes "..."` with your actual VLM/OCR read-back results.)*

Confirm exit code `0` and `"status": "OK"`, verifying:
- `/app/output/figure.png` exists and is non-empty.
- `/app/output/labels_check.json` is valid UTF-8 JSON (`allow_nan=False`) containing `case_id`, `target_language`, `all_verified`, `total_labels`, `verified_count`, `edit_method`, `pixel_audit`, and per-label `labels[]` (`id`, `original_text`, `target_text`, `action`, `language_mode`, `verified`, `verification_method`, `notes`).
- `/app/output/result.json` exists, contains `case_id`, and satisfies every required field in `/input/case.json`'s `output_contract`.
