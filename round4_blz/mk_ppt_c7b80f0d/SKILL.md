---
name: paper-to-academic-slides
description: Turn a research paper into an editable academic presentation where every slide makes one claim, the title is the conclusion, and every number/figure traces back to the paper. Use when the task is to convert a paper or research material into slides/PPT for a talk, with a given audience, duration, slide count or template, and the result must be verifiable page by page.
---

# Paper → Academic Slides — claim-evidence deck, verifiable per page

**Version 1.0.1** (2026-12-12). A paper argues linearly for a reader who
can flip back; a deck argues one claim per slide for a listener who
cannot. This skill does that structural rewrite — it does not slice
paragraphs into bullets — and proves the result mechanically: outline
validation, deck re-opening verification, rendered preview inspection.

## When to use

Use when a paper/research material must become a talk deck: fixed or
free audience, duration, slide count, and possibly a provided template
or starting deck. The deliverable is an **editable** `.pptx` (native
shapes/placeholders, never a picture of slides) plus a page-level
evidence map and speaker notes.

Not this skill: writing the paper itself, designing/redrawing figures,
or polishing academic prose. Figures are cited and placed, not redrawn.

## Hard rules (never break)

1. **One claim per slide; the title is the conclusion.** "BIC removes
   92.4% in 30 min", never "Results". Titles read in sequence must
   reconstruct the argument.
2. **Every number, unit, method name verbatim from the paper.** No
   rounding, no unit conversion, no "improved" values in transit.
3. **Figure/table numbering is the paper's.** Never renumber, never
   cite a figure that does not exist, never present a schematic as
   measured data or another group's result as this paper's.
4. **Every content slide carries evidence**: source ref (Fig./Table/§/
   page) + a verbatim quote backing its numbers. The footer on the
   slide shows the source; `evidence_map.csv` is the full record.
5. **Layout floor**: body ≥18pt, title ≥24pt, caption/footer ≥10.5pt,
   ≤6 bullets/slide, ≤110 chars/bullet. Overflow is fixed by splitting
   or shortening, never by shrinking below the floor.
6. **Notes ≠ bullets.** Notes carry transition, emphasis, conditions/
   limits, and the likely question with its backup evidence.
7. **A limitations/conditions slide is mandatory**, spoken before Q&A.
8. **Template given → template kept.** Build into its master/layouts/
   placeholders; never paint over branding, footers or colour rules.
9. **Missing artwork → labelled placeholder** with caption and
   insertion instruction. Never invent or redraw data to fill a box.
10. **Honest status.** Anything not done (no renderer, figure not
    extractable, encrypted PDF) is recorded in `result.json`
    limitations; never claim a check that did not run.

## Inputs to discover (Step 0 — never assume)

1. Read `/input/case.json` and `task.md`. Record `case_id` verbatim and
   copy every `output_contract` field into `/app/work/contract.json`
   (field name → value, or null to fill) — they must reappear in
   `result.json` verbatim (Step 8).
2. Find the actual material: paper PDF/text, template `.pptx`,
   starting deck, figure images, audience, duration, fixed slide
   count, language. Read the files; do not trust labels/filenames.
3. Create `/app/work/` and `/app/output/` immediately; save
   `case-notes.md` (case_id, inputs, audience, duration, template)
   and a first `result.json` skeleton — partial deliverables early.
4. Start the run log (efficiency evidence):
   `python3 scripts/runlog.py init --case <case_id> --out /app/work/run_log.json`
   Record every step (`record --step <name> --model-calls <n>`).

## Dependencies

- Python ≥3.8, `python-pptx` (`pip install python-pptx`).
- `pdftotext` for PDF papers; LibreOffice `soffice` + `pdftoppm` for
  rendered previews (optional but expected; absence = limitation).
- Run `python3 scripts/preflight.py` before spending model budget.

## Workflow

### Step 1 — Extract the paper into an evidence inventory

```bash
python3 scripts/extract_paper.py --input <paper.pdf|paper.txt|paper.md> --out-dir /app/work
```

Produces `source.txt` (page-marked) and `paper_inventory.json`:
sections, every Fig./Table reference with caption line and pages, and
every number token. This inventory is the ground truth the validators
check against. Exit 2 `NO_TEXT_LAYER` (scanned/encrypted PDF): route
to OCR if available; otherwise record `status: partial`, name the
unreadable material, and build only from what is actually readable —
never fabricate the missing content.

### Step 2 — Extract the spine (before any slide)

Write five lines with locators (see `resources/narrative-playbook.md`):
problem (with §1 numbers) → gap → one-sentence idea → 2–4 key evidence
results pinned to figures/tables → limits. Results that do not serve
the spine go to backup slides or are cut. If the task fixes audience/
duration/slide count, they override the playbook budget table
(≈1 content slide per 1.5–2 min; title/closing free).

### Step 3 — Write outline.json (the deck's source of truth)

Schema: `resources/outline-schema.json`. Per slide: `id`, `kind`
(title/claim/figure/table/limitations/closing/backup), `kicker`,
`claim_title`, `bullets[]`, optional `figure{ref,caption,image_path}`,
`table{ref,headers,rows,caption}`, `evidence[]` (source_ref, locator,
verbatim quote), `notes`, `timing_seconds`. Copy numbers from the
inventory/quotes, not from memory. If figure images were provided or
extracted, set `image_path`; otherwise omit it for a labelled
placeholder. Match the task language; keep paper terms verbatim.

### Step 4 — Validate the outline (gate; fix FAILs, justify WARNs)

```bash
python3 scripts/validate_outline.py --outline /app/work/outline.json \
  --inventory /app/work/paper_inventory.json --source /app/work/source.txt \
  --out /app/work/outline_check.json
```

Fails on: generic section-label titles, >6 bullets, over-long bullets,
content slides without evidence, figure/table refs absent from the
inventory (invented Fig. 7), numbers not in the evidence quote or
source, missing/short notes, no limitations slide, wrong fixed slide
count. Warns on budget/timing drift and notes copying bullets.

### Step 5 — Build the editable deck

```bash
# No template: clean 16:9 claim-evidence deck
python3 scripts/build_pptx.py --outline /app/work/outline.json \
  --out /app/output/deck.pptx --evidence-map /app/output/evidence_map.csv \
  --preview-svg /app/work/preview.svg --report /app/work/build_report.json

# Template / starting deck given: keep its master, layouts, branding
python3 scripts/build_pptx.py --outline /app/work/outline.json \
  --template <template.pptx> --out /app/output/deck.pptx \
  --evidence-map /app/output/evidence_map.csv \
  --report /app/work/build_report.json
# add --keep-template-slides only when the task says edit/adapt in place
```

Template mode picks layouts by placeholder type (title+body > title >
blank) and enforces the 18pt body floor inside placeholders. Check
`build_report.json` overflow-risk slides; fix the outline and rebuild.

### Step 6 — Verify by re-opening the deck

```bash
python3 scripts/verify_pptx.py --pptx /app/output/deck.pptx \
  --outline /app/work/outline.json --source /app/work/source.txt \
  --out /app/output/verification_report.json
```

Re-opens the `.pptx`: slide count/titles/bullets match the outline,
notes present, body font ≥18pt, no shape outside the slide, overflow
risk per box, every printed number traceable to the source text,
placeholders labelled. FAIL → fix outline/build, re-run Steps 4–6.

### Step 7 — Render and look at every page

```bash
python3 scripts/render_preview.py --pptx /app/output/deck.pptx --out-dir /app/output/render
```

LibreOffice → PDF + PNG per slide. **Inspect every PNG** (overflow,
overlap, placeholder labels, footer legibility, template intact) and
run `resources/review-checklist.md` (listener pass + auditor pass).
Exit 2 `RENDER_UNAVAILABLE`: record it as a limitation; do not claim
a render check. Keep the PDF/PNG previews in `/app/output` as the
inspection record alongside the editable deck.

### Step 8 — Assemble result.json

```bash
python3 scripts/assemble_result.py --case-id <case_id> \
  --outline /app/work/outline.json --build-report /app/work/build_report.json \
  --verification /app/output/verification_report.json \
  --outline-check /app/work/outline_check.json \
  --render-report /app/output/render/render_report.json \
  --deck deck.pptx --run-log /app/work/run_log.json \
  --contract-fields /app/work/contract.json \
  --uncertainty "<each real uncertainty>" --out /app/output/result.json
```

Status/metrics are computed from artifacts, never asserted. Fill any
null contract values with the real deliverable names before assembling;
`--contract-fields` merges them in without overwriting computed fields. Copy
`outline.json` to `/app/output/` too.

## Outputs (per case, in /app/output)

| File | What |
|---|---|
| `deck.pptx` | Editable presentation: claim titles, bullets, figures/tables, source footers, speaker notes in the notes pane |
| `outline.json` | Page-level structure: claims, bullets, evidence, notes, timing |
| `evidence_map.csv` | Every slide → paper Fig./Table/§/page + verbatim quote |
| `verification_report.json` | Re-opened-deck checks, verdict PASS/FAIL |
| `render/deck.pdf` + `render/slide-*.png` | Rendered preview for inspection |
| `result.json` | `case_id`, `status`, outputs, per-slide claims, evidence map, sources, computed metrics, `uncertainty`, `limitations`, change record |

## Exception handling

| Situation | Action |
|---|---|
| PDF encrypted / no text layer | `NO_TEXT_LAYER` path (Step 1); OCR or partial status with named gap |
| Figure artwork not extractable | Labelled placeholder + caption + insertion instruction; listed in limitations |
| Formula as image | Quote it as text only if legible in source; else placeholder + note, never retype a guessed formula |
| Template has too few placeholders | Best-matching layout, then native text boxes inside the template master; footer/branding untouched |
| Fixed slide count < spine needs | Merge support into backup; never drop limitations or key evidence |
| Duration very short | Playbook lightning budget; one evidence slide, rest backup |
| Font missing on render machine | Calibri/YaHei fallbacks set by builder; check rendered PNGs; note substitutions |
| Numbers conflict within paper | Show the figure/table value, flag the conflict in notes + uncertainty; do not silently pick |

## Limits

- Figure *content* is not redrawn or beautified; artwork quality is
  the paper's. Placeholder slides need the original figure inserted.
- Overflow estimation is geometric, not a renderer; the PNG inspection
  in Step 7 is the deciding check.
- Claim quality (is this the paper's real contribution?) is judged by
  the spine step and review checklist, not by the validators, which
  enforce traceability and discipline only.
