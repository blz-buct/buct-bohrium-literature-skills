# G04 Prompt Templates, Symbol Fidelity & Bilingual Typesetting Rules

Reference guide for `build_edit_plan.py` and iterative prompt refinement during Step 3–4.

---

## 1. Four Scenario Prompt Templates

### Template A — `targeted_typo` (e.g., `MAPs → MMPs`)
- **Goal**: Replace 1–3 misspelled tokens in-place while leaving 99%+ of the image untouched.
- **Prompt anchor**:
  > Edit ONLY the label `"<ORIG>"` located at `<LOCATION>` to `"<TARGET>"`. Match the exact font weight, size, letter spacing, color, and local background fill of surrounding labels. Do NOT modify any other text, icon, arrow, color, or layout element. Keep the entire figure in its original language (`<LANG>`).
- **Expected `verify_g04.py` signature**: `grid_corr >= 0.92`, `color_hist_cosine >= 0.94`, `changed_pixel_ratio <= 0.20`, 1–3 tight `changed_regions`.

### Template B — `glossary_translate` (e.g., Flowchart EN → ZH via `terms.json`)
- **Goal**: Convert English labels to Simplified Chinese (or Chinese-English bilingual) strictly following `/input/terms.json`.
- **Prompt anchor**:
  > Convert the figure labels strictly according to the confirmed glossary below. Use clean sans-serif Simplified Chinese typography (Source Han Sans / Noto Sans CJK / Microsoft YaHei style) consistent with `font_rules.json`. Keep all flowchart boxes, arrows, node positions, colors, icons, numbers, and mathematical symbols identical to the reference image. Wrap longer Chinese phrases cleanly across 2 balanced lines inside their boxes with comfortable padding; never overflow box borders or overlap arrows.
- **Glossary discipline**:
  - Never invent synonyms when `/input/terms.json` provides an exact Chinese term.
  - Keep standard acronyms/symbols (e.g., `CNN`, `MLP`, `GPU`, `p < 0.05`, `α`, `N = 100`) verbatim unless `terms.json` explicitly maps them.
- **Expected `verify_g04.py` signature**: `grid_corr >= 0.80`, `color_hist_cosine >= 0.85`, `changed_pixel_ratio <= 0.45`.

### Template C — `formula_fix` (Multi-spot Text & Scientific Formula/Symbol Correction)
- **Goal**: Fix 2–6 text spans containing mathematical formulas, Greek letters, subscripts/superscripts, or physical units in a landscape flowchart/diagram.
- **Prompt anchor**:
  > Apply ONLY the listed text and formula corrections at their exact positions in the landscape diagram. Render all Greek letters, subscripts, superscripts, inequalities, and SI units sharply and accurately. Keep the original language (`<LANG>`), arrow topology, box borders, and color palette unchanged.
- **Expected `verify_g04.py` signature**: `grid_corr >= 0.90`, `color_hist_cosine >= 0.92`, `changed_pixel_ratio <= 0.25`.

### Template D — `long_title_and_delete` (Long Title Wrapping & Threshold/Annotation Deletion)
- **Goal**: Replace a short heading with a longer scientific title (preserving all qualifiers) and cleanly remove unwanted threshold/annotation text (e.g., `p < 0.05`, `> 0.8`).
- **Prompt anchor**:
  > 1) Replace the title `"<ORIG_TITLE>"` with `"<LONG_TITLE>"`, wrapping cleanly across 2 balanced lines inside the header/box. Keep EVERY scientific qualifier intact—do NOT shorten or omit words. Slightly reduce font size if needed to preserve generous inner margins.
  > 2) Completely remove `"<DELETED_TEXT>"` at `<LOCATION>` and cleanly fill the erased region with the exact local background color/gradient so no ghost strokes, boxes, or artifacts remain.
- **Expected `verify_g04.py` signature**: `grid_corr >= 0.88`, `color_hist_cosine >= 0.90`, `changed_pixel_ratio <= 0.30`.

---

## 2. Scientific Symbol, Formula & Unit Anti-Garble Rules

Image-generation models frequently distort dense notation unless explicitly spelled out in the prompt:
1. **Spell out ambiguous symbols parenthetically** in the prompt when needed, e.g. `μm (micro-meter, Greek mu + m)`, `α-SMA (Greek alpha + hyphen + SMA)`, `CO₂ (CO with subscript 2)`, `R² (R with superscript 2)`, `≤ (less-than-or-equal)`.
2. **Separate numeric value and unit** with a clean half/thin space (`10 mg/mL`, `37 °C`, `50 μm`), except `%` (`95%`).
3. **Preserve case sensitivity**: `mL` vs `ML`, `pH`, `MMPs` vs `MAPs`, `kDa`, `mM` vs `μM`.
4. **Never convert equations into decorative strokes**: explicitly request crisp, high-contrast, legible upright/italic scientific typography.

---

## 3. Chinese–English Bilingual Typesetting & Line-Wrapping Hierarchy

1. **Font pairing**:
   - Chinese: clean sans-serif HeiTi (`Noto Sans CJK SC` / `Source Han Sans SC` / `Microsoft YaHei` / `SimHei`) for figures and flowcharts.
   - English & numbers: clean sans-serif (`Arial` / `Helvetica` / `DejaVu Sans`), matching stroke weight with CJK glyphs.
2. **Hierarchy & relative sizing**:
   - Main title: `1.25x–1.40x` body label size, bold.
   - Section / panel headers: `1.10x–1.20x` body label size, semibold/bold.
   - Node / axis labels: `1.0x` base size.
   - Bilingual secondary line (when both languages appear): `0.80x–0.90x` primary line size, placed cleanly underneath with `1.15x–1.25x` line-height.
3. **Wrapping & overflow prevention**:
   - Prefer 2 balanced lines over 1 cramped line or 3 tall lines.
   - Break at semantic phrase boundaries (never split a chemical formula, unit, or number from its unit across lines).
   - Maintain at least `6–10 px` inner padding inside rounded rectangles/boxes and at least `4 px` clearance from arrows and borders.
4. **Language lock checklist (before running Step 3)**:
   - Did `capability_scope.json` or `task.md` ask to keep English? → Lock `en`, forbid Chinese characters in output.
   - Did `terms.json` or `task.md` ask to convert to Chinese? → Lock `zh`, verify every glossary key is mapped.
   - Did `task.md` ask for bilingual? → Lock `bilingual`, verify every target node has both languages without overlap.
