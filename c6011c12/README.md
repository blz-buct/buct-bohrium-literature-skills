# G01 figure-series style unifier

A stdlib-only toolkit for unifying a series of research figures without
changing their science: one palette, one type system, one stroke ladder, one
canvas, consistent panel labels and assets.

```
SKILL.md              workflow + budget + rules (submission entry)
SUBMISSION.md         task / work / effect statement
scripts/
  common.py           JSON, colour parsing, CIE76 ΔE, SVG/text helpers, fidelity
  inventory.py        classify + hash inputs -> inventory.json/.md
  style_tokens.py     extract / validate / render a reusable style spec
  apply_style.py      deterministic restyle, hard content gate, change_log
  check_consistency.py audit palette/font/tiers/canvas/panels/assets/tamper
  assemble_result.py  build result.json from the output_contract
  render_preview.py   PNG previews only when a real renderer exists
  preflight.py        package self-check (size, text, JSON, syntax)
resources/            style/asset templates, Okabe-Ito palette, prompts, checklist
examples/input/       three deliberately inconsistent SVGs + case + brief
```

## Quick start

Python 3.8+, standard library only. From this directory:

```bash
python scripts/inventory.py --input examples/input \
  --out work/inventory.json --md work/inventory.md
python scripts/style_tokens.py extract --reference examples/input \
  --brief examples/input/style-brief.json --name demo --out work/style_spec.json
python scripts/style_tokens.py validate --spec work/style_spec.json --strict
python scripts/apply_style.py --spec work/style_spec.json \
  --input examples/input --output work/output \
  --case examples/input/case.json --renumber-panels
python scripts/check_consistency.py --spec work/style_spec.json \
  --input work/output --change-log work/output/change_log.json \
  --case examples/input/case.json \
  --json work/consistency_report.json --md work/consistency_report.md
python scripts/assemble_result.py --case examples/input/case.json \
  --output work/output --consistency work/consistency_report.json
python scripts/preflight.py
```

`examples/README.md` has the full PowerShell sequence and the tamper negative
test. Read `SKILL.md` before using the toolkit on a real case; `result.json` is
only as trustworthy as the audit behind it.

## Guarantees and limits

- `apply_style.py` never writes a figure whose path data, element structure or
  non-panel text differs from the source.
- A PNG is produced only by cairosvg, rsvg-convert or inkscape. No renderer
  means no PNG and a recorded limitation.
- Raster inputs are not silently converted to SVG.
- Fonts are declared, not embedded; CJK rendering depends on the viewer/runtime
  having one of the declared fallbacks.
