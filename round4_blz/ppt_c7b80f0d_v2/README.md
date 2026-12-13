# Paper → Academic Slides Skill — Usage & Method

**Challenge:** Bohrium 北化分站赛 Period 2 — `ppt-c7b80f0d`
论文转学术幻灯片 (From Research Paper to Academic Presentation).

## What this skill does

Turns a paper into an editable, claim-evidence deck. It targets the
failure modes named in the task statement:

| Failure | Countermeasure (executed, not just prompted) |
|---|---|
| Paragraphs sliced into pages, spine lost | Spine-first workflow (problem→gap→idea→key evidence→limits); titles must be claims, validator rejects section-label titles |
| Figure numbers misaligned / invented | `extract_paper.py` inventories every Fig./Table; `validate_outline.py` fails any slide citing a ref absent from the inventory |
| Schematic shown as data; values altered in transit | Caption/placeholder rules; every number on a slide must appear in its evidence quote or the source text (checked twice: outline and re-opened deck) |
| Text overflow / unreadable shrink | ≤6 bullets, ≤110 chars, body ≥18pt floor; geometric overflow risk per box + rendered PNG inspection |
| Template branding overwritten | Template mode builds into the template's master/layouts/placeholders |
| Notes missing or copying bullets | Notes ≥60 chars enforced; copy-of-bullets warned; notes structure prescribed (transition/emphasis/conditions/Q&A) |
| Export/render breakage | LibreOffice render to PDF/PNG, every page inspected; absence recorded as limitation |

## Files

| File | Role |
|---|---|
| `SKILL.md` | The skill: hard rules, workflow, exception handling, limits |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 statement |
| `scripts/preflight.py` | Dependencies, required files, text-only + platform limits |
| `scripts/extract_paper.py` | Paper PDF/text → `source.txt` + `paper_inventory.json` (sections, figures, tables, numbers) |
| `scripts/validate_outline.py` | Outline gate: claim titles, bullet discipline, evidence, number traceability, budget |
| `scripts/build_pptx.py` | Outline → editable `.pptx` (blank 16:9 or into a given template), `evidence_map.csv`, SVG contact sheet |
| `scripts/verify_pptx.py` | Re-opens the deck: titles/bullets/notes/fonts/bounds/overflow/number traceability |
| `scripts/render_preview.py` | LibreOffice → PDF + per-slide PNG previews |
| `scripts/assemble_result.py` | Computes `result.json` from artifacts (status never asserted) |
| `scripts/runlog.py` | Per-step run log: model calls, verify iterations, elapsed time |
| `resources/outline-schema.json` | `outline.json` shape |
| `resources/narrative-playbook.md` | Spine extraction, duration→slide budget, claim/bullet/figure/notes rules |
| `resources/review-checklist.md` | Listener + auditor + rendered-deck second pass |
| `examples/sample-paper.md` | SAMPLE fictional paper written for local testing (not a real paper, not an official case) |
| `examples/minimal-example.md` | Minimal call example, labelled EXAMPLE |
| `examples/sample-outputs/` | Text outputs of the local sample run (outline, evidence map, checks, result, SVG preview, notes). The built `.pptx`/PDF/PNG are binary runtime artifacts and deliberately not in this text-only package; rebuild them with the commands below |
| `GITHUB_URL.txt` | Public repository link (+ `SKILL.md` on line 2) |
| `CHANGELOG.md`, `LICENSE` | Version history; MIT |

## Run it (sample, exactly as verified locally)

Requires Python ≥3.8 and `pip install python-pptx`; `pdftotext`,
LibreOffice `soffice` and `pdftoppm` for PDF input/rendering.

```bash
python3 scripts/preflight.py
mkdir -p /tmp/demo
python3 scripts/extract_paper.py --input examples/sample-paper.md --out-dir /tmp/demo
cp examples/sample-outputs/outline.json /tmp/demo/outline.json
python3 scripts/validate_outline.py --outline /tmp/demo/outline.json \
  --inventory /tmp/demo/paper_inventory.json --source /tmp/demo/source.txt \
  --out /tmp/demo/outline_check.json
python3 scripts/build_pptx.py --outline /tmp/demo/outline.json \
  --out /tmp/demo/deck.pptx --evidence-map /tmp/demo/evidence_map.csv \
  --preview-svg /tmp/demo/preview.svg --report /tmp/demo/build_report.json
python3 scripts/verify_pptx.py --pptx /tmp/demo/deck.pptx \
  --outline /tmp/demo/outline.json --source /tmp/demo/source.txt \
  --out /tmp/demo/verification_report.json
python3 scripts/render_preview.py --pptx /tmp/demo/deck.pptx --out-dir /tmp/demo/render
```

On a real case, follow `SKILL.md` Steps 0–8: discover `/input/case.json`
+ `task.md`, extract, spine, outline, validate, build (template mode if
a template/starting deck is given), verify, render+inspect, assemble
`result.json` into `/app/output/`.

## Verified locally (2026-12-11, sample paper)

- Inventory: 9 sections, Fig. 1–3, Table 1 extracted from the sample.
- Outline: 10 slides (8 content) for a 12-minute talk, timing sum 695s;
  validation PASS, 0 warnings.
- Build: editable 10-slide 16:9 deck, no overflow-risk slides;
  template mode (rebuilding into an existing deck's master) also PASS.
- Verify: PASS — titles/bullets/notes present, body ≥18pt, all printed
  numbers traceable to the source.
- Render: LibreOffice PDF + 10 PNGs produced and visually inspected.
- Negative test: an outline with a "Results" title, an invented
  "Fig. 7" and an untraceable "99.9%" fails validation on all three.
