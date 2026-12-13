# Verification checklist

Run in this order. A FAIL stops the delivery; do not write `status: complete`
over a failed audit.

## 1. Inputs

- [ ] `/input/case.json` parsed; `case_id` recorded.
- [ ] `task.md` read; explicit instructions override assumptions.
- [ ] every figure/reference/asset path in the case exists or is reported missing.
- [ ] `output_contract` required fields and files extracted.

## 2. Style lock

- [ ] `style_tokens.py extract` ran against the reference or the brief.
- [ ] `style_tokens.py validate` is PASS (strict for submission).
- [ ] palette has a role per colour; background is not in the data palette.
- [ ] font family + CJK fallback recorded.
- [ ] size/stroke tiers recorded; no off-tier values in the spec.
- [ ] canvas and viewBox recorded.

## 3. Assets

- [ ] every required object has an asset and a destination figure.
- [ ] counts match the case; no look-alike substitution.
- [ ] unused/missing assets have a written reason.
- [ ] `data-asset` markers present where the audit can count them.

## 4. Per-figure generation / re-layout

- [ ] only colour, font, size, stroke width, panel letter and margins changed.
- [ ] `apply_style.py` exited 0 for every figure.
- [ ] hard fidelity check passed (path `d`, element count/order, text).
- [ ] canvas unchanged (or mismatch explicitly allowed and documented).
- [ ] SVG text is real text; no `<foreignObject>`, no embedded raster, no
      external href.

## 5. Mechanical audit

- [ ] `check_consistency.py` is PASS for every figure.
- [ ] every colour is within ΔE tolerance of the palette; nearest colour and
      ΔE reported for any outlier.
- [ ] one font family across the series.
- [ ] sizes/widths on the tiers; canvas identical across unrelated figures.
- [ ] panel labels are a clean a, b, c sequence.
- [ ] asset counts match.
- [ ] tamper check: the fidelity fingerprint still matches `change_log.json`.
      Change one text/value/path and confirm the audit exits non-zero.

## 6. Visual audit

- [ ] open every SVG (or PNG preview when a renderer exists).
- [ ] no clipped text, collision, overlapping arrows or off-canvas element.
- [ ] typography hierarchy reads consistently.
- [ ] colour-blind safety: colour is not the only encoding.
- [ ] series reads as one system.

## 7. Delivery

- [ ] `assemble_result.py` exited 0 and `result.json` parses.
- [ ] `case_id` correct; every required field filled.
- [ ] `outputs` lists the files actually written; no phantom file.
- [ ] `style_spec.json` and `asset_mapping.json` are reusable and published.
- [ ] `limitations` are honest (renderer absent, raster input, font missing).
- [ ] no PNG exists unless a renderer produced it.
- [ ] `preflight.py` PASS: frontmatter, ≤50 files, ≤500KB/file, ≤2MB total,
      UTF-8 text only, no credentials.
