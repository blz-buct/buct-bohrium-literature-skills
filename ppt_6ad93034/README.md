# academic-evidence-deck

Turn a paper (Markdown / TXT / DOCX / text-layer PDF) into a **reviewable** academic
slide deck: every bullet keeps a verbatim quote and a line locator, the deck is
self-checked at the OPC level, and the deliverable is a contract-conformant
`result.json` next to `deck.pptx`.

Built for the Bohrium Playground "academic PPT generation & editing" track.
Zero required dependencies: it uses `python-pptx` when available and otherwise writes
a minimal OOXML presentation with the standard library (`zipfile` + `xml`).
No network, no API keys, no pip install.

## Quick start

```bash
python scripts/build_deck.py --input /input --work /app/work --out /app/output
```

That single command runs the whole pipeline and prints one JSON line:

```json
{"ok": true, "status": "PASS", "slides": 8, "backend": "python-pptx",
 "mode": "generate", "pptx_bytes": 55226, "unfilled_contract_fields": [], "duration_s": 1.17}
```

`/input` may contain `case.json` (with `output_contract`, `materials`, `template`,
`starting_deck`, `edits`, `requirements`) and the paper/material files.
If there is no `case.json`, every readable material under `/input` is used and a
default contract is applied.

## Pipeline

```
case.json + materials
   │  extract_outline.py   headings, bullets, figure/table refs, numeric claims
   ▼  outline.json
plan_deck.py               slide order, takeaway, evidence ids, trimming to target count
   ▼  deck_plan.json + evidence_map.json
renderer                  python-pptx  |  pure-stdlib OOXML writer
   ▼  deck.pptx
render_preview.py         LibreOffice/PDF -> PNG, else Pillow schematic (labelled honest)
check_deck.py             OPC structure + per-slide text/notes/overflow/traceability
   ▼  check_report.json
assemble_result.py        output_contract fields + custom keys + limitations
   ▼  result.json, summary.md
```

## Outputs (`/app/output`)

| File | What it is |
| --- | --- |
| `deck.pptx` | the deliverable deck |
| `result.json` | contract-conformant result: `case_id`, `status`, `slides`, `outputs`, `evidence_map`, custom contract keys, `unfilled_contract_fields`, `limitations`, `verification`, `quality_checks`, `usage` |
| `summary.md` | human-readable report of the run |
| `deck_plan.json` | the exact plan consumed by the renderer (hand-editable) |
| `evidence_map.json` | claim → verbatim quote → source section → line locator |
| `outline.json` | extraction result (headings, bullets, figures, tables, numbers) |
| `check_report.json` | each check with pass/fail and the numbers behind it |
| `change_log.json` | backend, materials, template/starting deck, applied edits |
| `usage.json` | requests used (1) and wall time against the 64 / 900 s budget |
| `preview/` | `manifest.json` + slide PNGs |

## Backends

| | python-pptx | stdlib OOXML |
| --- | --- | --- |
| installed | any recent version | always |
| design | designed layout: cover, number cards, takeaway band, picture, footer | same text-first layout |
| pictures | embedded from the plan | skipped (documented limitation) |
| theme | python-pptx default theme | minimal embedded theme |
| speed | ~1 s for 8 slides | ~0.2 s |

`--backend auto` prefers python-pptx; `--backend ooxml` forces the fallback, and
`PPTX_FORCE_STDLIB=1` makes `auto` behave as if python-pptx were missing (used by the
package's own tests).

## Editing and templates

- **Edit** — `case.json` with `starting_deck` + `edits` (`{"slide": 3, "find": "...",
  "replace": "..."}`). Mode auto-detects; runs are replaced in place, every instruction
  is logged as applied/skipped, and no slide is regenerated.
- **Template** — `case.json` with `"template": "template.pptx"`: the deck is filled into
  the template's title/body placeholders and keeps the template theme. Templates must
  start empty (the tool appends slides); apply the template's master yourself for
  pixel-perfect branding.

## Self-check

`check_deck.py` verifies: zip integrity, OPC parts, presentation slide list vs. parts,
slide count vs. plan, non-empty titles, no leftover placeholders, notes, estimated
overflow, bullet traceability to the evidence map, numbers present in the source, and
the existence/field-shape of `result.json`. Exit codes: `0` pass, `1` fail, `2` bad
arguments. `--strict` turns warnings into failures.

## Budget

One run = 1 request, 0 model calls, well under 64 requests / 900 s. The pipeline is
deterministic: same input → same deck (timestamps aside).

## Known limitations

- Stdlib backend has no native charts, SmartArt, animations or embedded pictures.
- PDF extraction needs a text layer; scanned PDFs produce no text and are reported.
- Formula-heavy material loses symbols at extraction time.
- Template mode fills placeholders only; it does not redesign the master.
- Preview without LibreOffice is a schematic drawing, never a PowerPoint render.

## Layout

```
SKILL.md  SUBMISSION.md  GITHUB_URL.txt  README.md
scripts/  build_deck.py extract_outline.py plan_deck.py check_deck.py
          assemble_result.py render_preview.py ooxml_writer.py
          make_negatives.py _util.py
resources/ deck-plan-template.md evidence-map-template.json verification-checklist.md
examples/ short-paper.md case.json RUN.md
```
