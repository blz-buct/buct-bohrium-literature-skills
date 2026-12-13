# Visual verification checklist — every figure, before delivery

Run the mechanical audit first (`check_consistency.py` for SVG; it cannot see
raster figures), then this human/model visual pass. Record pass/fail per item
in the figure brief; a figure with an open FAIL is regenerated or reported in
`result.json` limitations — never silently delivered.

## A. Designated objects & assets （指定对象和素材是否用对）
- [ ] Every asset in `asset_mapping.json` for this figure is present, at the
      declared count — count them one by one, do not eyeball.
- [ ] No undeclared objects/icons were invented by the model.
- [ ] Each object matches its drawing recipe (shape, fill role color,
      outline, relative size) and looks like the same object in the other
      figures (compare side by side).
- [ ] Supplied asset files were actually used/matched, not redrawn into a
      different object; in SVG output the supplied file is embedded
      unchanged (source_file + SHA-256 recorded in `asset_mapping.json`).

## B. Series style unity （画法、配色、字体统一）
- [ ] Only palette colors appear; same category = same color as other figures.
- [ ] One typeface everywhere; size hierarchy title > panel > label > tick.
- [ ] Panel label present, correct letter in sequence, bold, same position.
- [ ] Stroke widths, arrowheads, marker shapes match the spec and siblings.
- [ ] Same canvas size/aspect, margins, background, legend position/order.

## C. Preserved content （需要保留的内容完整准确）
- [ ] Every label string character-for-character as in the brief (check
      subscripts, units, Greek letters, minus signs).
- [ ] Every number/value unchanged; bar heights / node counts / connections
      match the original.
- [ ] Layout orientation unchanged (flow direction, axis direction, order of
      stages/categories).
- [ ] Nothing scientifically meaningful was added, removed or reworded.

## D. Accessibility & print
- [ ] Categories distinguishable under color-vision deficiency (mechanical
      check in `check_consistency.py`; for raster, check the palette, not
      the pixels) and in grayscale — redundant encoding present (labels,
      shapes, line styles), color is never the only channel.
- [ ] Text contrast sufficient on colored fills; smallest text legible at
      final print size.

## E. Delivery （交付要求）
- [ ] Files actually generated and present in `/app/output` (editable SVG
      plus PNG preview where the case requires), named in series order —
      or exactly as the `output_contract` names them.
- [ ] PNG previews rendered from the final SVGs at the required size/DPI;
      dimensions verified; no tofu/missing-glyph boxes (CJK labels need a
      CJK-capable font in the locked stack).
- [ ] `style_spec.json` + `asset_mapping.json` delivered and sufficient to
      style a new figure without re-deriving anything.
- [ ] `result.json` has `case_id` and every `output_contract` field;
      status/limitations honest.
- [ ] Change log states, per figure, what was changed and why.
