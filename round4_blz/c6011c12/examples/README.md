# Example: three drafts -> one G01 series

`examples/input` is a self-contained miniature of the challenge:

| file | role |
|---|---|
| `case.json` | objects, assets, figure list and `output_contract` |
| `style-brief.json` | explicit style target (palette, font, tiers, canvas) |
| `fig1_overview.svg` | schematic; navy/orange, Arial, CJK subtitle |
| `fig2_yield.svg` | bar chart; teal/crimson, Helvetica, odd stroke widths |
| `fig3_stability.svg` | line chart; purple/green, DejaVu Sans, 10/12/13 px text |
| `assets/icon-flask.svg`, `assets/icon-light.svg` | declared icons, marked with `data-asset` in the figures |

The three drafts deliberately disagree on palette, type family, size tiers,
stroke widths and panel labels, while sharing the same canvas.

## Run it (PowerShell, from the package root)

```powershell
$py = "C:\Users\38596\AppData\Local\Programs\Python\Python313\python.exe"
$pkg = (Get-Location).Path
$work = Join-Path $env:TEMP "c6011c12-example"
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $work | Out-Null
$out  = Join-Path $work "output"
New-Item -ItemType Directory -Force $out | Out-Null

& $py "$pkg\scripts\inventory.py" --input "$pkg\examples\input" `
  --out (Join-Path $work "inventory.json") --md (Join-Path $work "inventory.md")

& $py "$pkg\scripts\style_tokens.py" extract `
  --reference "$pkg\examples\input" --brief "$pkg\examples\input\style-brief.json" `
  --name "G01-example" --out (Join-Path $work "style_spec.json")
& $py "$pkg\scripts\style_tokens.py" validate `
  --spec (Join-Path $work "style_spec.json") --strict

& $py "$pkg\scripts\apply_style.py" `
  --spec (Join-Path $work "style_spec.json") `
  --input "$pkg\examples\input" --output $out --case "$pkg\examples\input\case.json" `
  --renumber-panels

& $py "$pkg\scripts\check_consistency.py" `
  --spec (Join-Path $work "style_spec.json") --input $out `
  --change-log (Join-Path $out "change_log.json") `
  --case "$pkg\examples\input\case.json" `
  --json (Join-Path $out "consistency_report.json") `
  --md (Join-Path $out "consistency_report.md")

& $py "$pkg\scripts\assemble_result.py" `
  --case "$pkg\examples\input\case.json" --output $out `
  --style-spec (Join-Path $work "style_spec.json") `
  --consistency (Join-Path $out "consistency_report.json")

& $py "$pkg\scripts\render_preview.py" --input $out --output (Join-Path $out "preview")
```

If no SVG renderer is installed, the last command reports `SKIPPED` and writes
that limitation; it never fakes a PNG. Keep figures and reports in the same
output directory: `assemble_result.py` must see the actual figure files to fill
the contract, and it copies the spec plus `asset_mapping.json` into `$out` so
the delivery is self-contained.

## Negative test

1. Copy `fig1_overview.svg` from `$figs` to a scratch directory.
2. Change one number in a `<text>` (e.g. `78.4%` -> `88.4%`) or one path `d`.
3. Re-run `check_consistency.py` against that directory with the same
   `--change-log`. It must exit non-zero and report `content-tampered`.

`apply_style.py` has a separate, within-run gate: it re-parses its own rewrite
and aborts before writing if any path `d`, element order or non-panel text
differs from the source it was given. It is not a history check, so an already
tampered file would simply become the new source; the cross-run guarantee comes
from the `change_log.json` fingerprint used by `check_consistency.py`.
