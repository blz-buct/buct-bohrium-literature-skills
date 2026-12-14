# Contract Schemas, Diagnostics & Repair Reference

This reference supplements `SKILL.md` with supported input schemas, diagnostic field meanings, and targeted troubleshooting steps.

## 1. Supported Input Schema Variants

### `style.json` Variants (Parsed by `styleir.py`)
`styleir.parse_style()` normalizes heterogeneous style JSON formats into a unified Style IR:
- **Flat token dict**: `{"primary_color": "#2563eb", "accent_color": "#f97316", "font_family": "Arial", "stroke_width": 1.5}`
- **Nested sections**: `{"palette": {...}, "colors": {...}, "typography": {"font_family": ..., "title_size": ..., "label_size": ...}, "stroke": {"node_width": ..., "connector_width": ...}, "shape": {"corner_radius": 8}}`
- **Role-based / theme object**: `{"theme": {"roles": {"node_fill": ..., "node_stroke": ..., "connector": ..., "text": ..., "background": ...}}}`
- **Categorical palette list**: `{"palette": ["#1f77b4", "#ff7f0e", "#2ca02c"]}` or `{"categorical": [...]}`
- **Explicit color remapping**: `{"color_map": {"#ff0000": "#d62728"}}`
- **Missing `style.json`**: automatically inferred from majority/consensus colours, fonts, and stroke widths across the input series, and logged under `inferred_fields`.

### `assets_map.json` Variants (Parsed by `apply_assets.py`)
- **Stage-to-asset dict**: `{"Sample Prep": "sample_tube.svg", "Incubation": {"asset": "incubator", "count": 2}}`
- **List of binding objects**: `{"bindings": [{"figure": "series_a.svg", "target": "step_1", "asset": "sample_tube", "count": 1}]}`
- **Per-figure mapping**: `{"series_a.svg": {"stage_1": "sample_tube", "stage_2": "plate_reader"}}`
- **Implicit SVG placeholders**: `<rect data-asset="sample_tube" .../>` or `<g class="placeholder" data-asset="...">`.

### `terms.csv` Variants (Parsed by `apply_terms.py`)
- Auto-sniffs delimiter (`,`, `;`, `\t`, `|`) and UTF-8 BOM.
- Recognizes header aliases:
  - Source column: `source`, `src`, `from`, `old`, `original`, `variant`, `alias`, `aliases`, `wrong`, `before`, `find`, `legacy`, `deprecated`, `old_term`
  - Target column: `target`, `to`, `new`, `canonical`, `preferred`, `standard`, `replacement`, `after`, `correct`, `canonical_term`, `preferred_term`
  - Optional boolean flag columns: `case_sensitive`, `whole_word`, `regex`
- Headerless 2-column CSV (`old,new`) is also supported.
- Uses longest-first single-pass matching with ASCII alphanumeric boundaries (`(?<![A-Za-z0-9])` / `(?![A-Za-z0-9])`), avoiding partial corruption (e.g., `nan` will not corrupt `nanoparticle`; `RT-qPCR` matches before `qPCR` and `PCR`).

### `case.json` `output_contract` Variants (Parsed by `check_contract.py`)
Recognizes required fields and expected output files from any of:
- `output_contract.required_fields` (list of field names or `{name, required}` dicts)
- `output_contract.fields` (list or dict of field definitions)
- `output_contract.schema.required` / `output_contract.schema.properties`
- `output_contract.expected_outputs` / `artifacts` / `outputs` / `deliverables` / `required_files`

## 2. Diagnostic Report Interpretation

All reports are saved under `<out-dir>/reports/`:
- `inspect_report.json`: baseline viewBox, node/edge counts, layout axis, text inventory, colours, fonts, CSS/SVG features.
- `terms_report.json`: per-figure term replacement counts and matched pairs.
- `assets_report.json`: symbol IDs, expected vs. actual instance counts per binding, placement bounding boxes.
- `unify_report.json`: full `(old_color, role_bucket) -> new_color` mapping table, contrast fixes, and final Style IR.
- `verify_report.json`: per-figure and cross-figure PASS/WARN/FAIL checks with offending element IDs.
- `png_report.json`: rasterization tier, pixel dimensions, `non_bg_ratio`, `edge_non_bg_ratio`, and top-6 colour histogram.

### Key Check Thresholds
- `xml_valid`, `no_image_elements`, `no_external_href`, `unique_ids`: must be `PASS`.
- `node_count`, `node_shapes_untouched`, `edge_count`, `layout_axis`: must be `PASS` (node centroids drift ≤ 1.0 px, axis and ordering inversions unchanged).
- `text_preserved`: multiset of visible texts must match input (after applying `terms.csv`).
- `colors_in_palette`: all non-mask leaf & declared colours must belong to the unified Style IR palette (excluding neutral `#ffffff`/`#000000`).
- `fonts_unified` & `series_fonts_identical`: all text elements across the entire series must share the target font family.
- `non_bg_ratio` (PNG): should be `> 0.01` (confirms non-blank render); `edge_non_bg_ratio > 0.25` suggests possible clipping at the viewBox boundary.

## 3. Targeted Repair Recipes

| Symptom in `verify_report.json` / `check_contract.py` | Root Cause & Action |
|---|---|
| `colors_in_palette FAIL` on specific element ID | Check if element was misclassified (e.g., `other` vs `node`). Re-run `run_case.py --role-override <id>=node`. |
| `asset:<name> FAIL expected N actual 0` | Target label in `assets_map.json` did not match any node text/id/ordinal. Inspect `inspect_report.json` texts and verify target spelling or placeholder `data-asset`. |
| `text_fits_box WARN` | Unified font size is slightly wider than a narrow box. Usually harmless; confirm PNG `non_bg_ratio` and visual margins. |
| `CONTRACT FAIL missing required contract fields` | Run `check_contract.py --case /input/case.json --out-dir /app/output --set <field>=<json_value>`. |
| `PNG rendered via tier2_matplotlib` / `tier3_pil` | No system SVG CLI (`rsvg-convert`/`resvg`/`inkscape`) installed; fallback renderer succeeded. Keep this note in `result.json["limitations"]`. |
