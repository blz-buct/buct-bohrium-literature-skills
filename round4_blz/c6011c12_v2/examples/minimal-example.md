# Minimal example — SAMPLE local run (author-made, invented values)

`examples/input/` holds three SVG figures about one fictional photocatalytic
CO2-reduction study, deliberately drawn in three clashing styles (Times New
Roman + primary colors + panel "A"; Comic Sans MS + neon bars + panel "2";
Verdana + teal/pink + panel "(C)"), plus `case.json` and the target
`style-brief.json` (Okabe–Ito subset palette, Arial, 16/14/12/10 pt tiers,
2.0/1.2/0.8 stroke tiers, bold lowercase panel labels). Regenerate the input
any time with `python3 scripts/make_sample_series.py --out examples/input`.

Exact commands run (from the package root):

```bash
python3 scripts/inventory.py --input examples/input \
    --out examples/output/inventory.json --md examples/output/inventory.md
python3 scripts/style_tokens.py validate --spec examples/input/style-brief.json
cp examples/input/style-brief.json examples/output/style_spec.json
# audit BEFORE restyling (expected FAIL)
python3 scripts/check_consistency.py --spec examples/output/style_spec.json \
    --input examples/input --mapping examples/output/asset_mapping.json \
    --out examples/output/consistency_report_before.json
python3 scripts/apply_style.py --spec examples/output/style_spec.json \
    --input examples/input --out examples/output \
    --change-log examples/output/change_log.json
# audit AFTER restyling
python3 scripts/check_consistency.py --spec examples/output/style_spec.json \
    --input examples/output --mapping examples/output/asset_mapping.json \
    --out examples/output/consistency_report.json \
    --md examples/output/consistency_report.md
python3 scripts/assemble_result.py --out-dir examples/output \
    --case examples/input/case.json \
    --consistency examples/output/consistency_report.json \
    --change-log examples/output/change_log.json \
    --mapping examples/output/asset_mapping.json \
    --spec examples/output/style_spec.json \
    --inventory examples/output/inventory.json \
    --limitation "SAMPLE local run ..."
```

Note: in the real run above, the SVG inputs were copied to a scratch dir for
the before/after audit so `examples/input` stayed pristine; pointing
`--input` at `examples/input` also works (the audit only reads `.svg` files),
but `apply_style.py --input examples/input` would also try to restyle any
other SVGs there — here there are exactly the three figures.

## Actual results (this run, not illustrative)

- Inventory: 5 files (3 figures, 2 config), 0 warnings.
- Spec validation: PASS with 1 warning — palette pair `#0072b2`/`#009e73`
  is only ΔE 6.7 apart under tritanopia simulation.
- Before audit: **FAIL** — 7 fails (17/12/12 off-palette colors per figure,
  3 different typefaces, panel sequence `A, 2, C`), 10 warnings (off-tier
  sizes/strokes, color-vision and grayscale collisions, grayscale ΔE 0.0).
- `apply_style.py`: 3 figures restyled, panel labels a/b/c, text and element
  counts verified unchanged for every figure.
- After audit: **0 fails**, 2 warnings remain (tritanopia ΔE 6.7 for
  blue/green; grayscale ΔE 0.7 for `#56b4e9`/`#e69f00`) — mitigated in this
  series by direct text labels on every colored element, and recorded in
  `result.json` limitations rather than hidden.
- Token extraction round-trip: `style_tokens.py extract` on the unified
  series recovers exactly the locked palette (6 categorical colors), Arial,
  size tiers 16/14/12/10.
- `result.json`: `case_id` SAMPLE-c6011c12-local, status `complete`,
  3 figures delivered/checked, 0 consistency fails, 2 warnings.
