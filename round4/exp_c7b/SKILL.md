---
name: paper-slide-ledger
description: "Turn a research paper (PDF) into an editable academic slide deck built INSIDE a given PowerPoint template, with a page-level evidence map (every slide claim points to a figure, table, section and page of the paper), speaker notes that do not repeat the slide, a real rendered PDF/PNG preview and an honest result.json. Use whenever a task asks to convert, organise or present a paper or research material as academic slides / PPT / a talk and the result must be editable, template-bound, checkable against the source and rendered. Works for English and Chinese papers; the model writes the storyline, scripts verify it."
---

# paper-slide-ledger

You decide the **storyline** and write each slide. The scripts make the result **checkable**: they cut the PDF into addressable evidence
(`E012.3` sentence, `fig:3`, `tab:2`, `p:5`), check every slide you submit against it (quotes verbatim, numbers and units present in the cited
text, figure kind, notes not a copy of the slide), build the deck inside the template's own layouts, render it for real (soffice -> PDF -> PNG),
and write `result.json` from what was actually delivered. Nothing calls a model or the network.

Not for: summarising a paper in chat, drawing new figures, polishing prose, or inventing results. If the paper cannot be read, say so (status `cannot_determine`).

## Rendering in 1.2

### Compare a measured outcome across groups

On a results slide, use the table's first column as category labels and choose one numeric column by its exact header. Example slide fields:

```text
table: tab:1 chart
measure: Recall / %
```

The delivered PowerPoint contains a native bar chart with an editable workbook. The evidence map records the PDF page, table anchor, one-based source row and column, original cell text and value for each bar. `make` reopens the saved chart and checks both its plotted cache and its workbook against the source table. Use this mode for two to eight distinct categories with one measured value per category. For intervals, uncertainty columns, censored values or incomplete cells, keep `table: tab:1 native`. A rejected chart request is reported in the checks and the source table is retained where feasible. You can reproduce the fictional comparison with `python examples/check_paper_chart.py`.

The template builder checks inherited text boxes and footer placeholders. After PDF export, overflow checks can trigger up to two fitting passes. Each accepted repair is rendered again and recorded in the result. Review the final previews alongside the scientific evidence.

## Budget: 64 model requests, 900 seconds - plan for about 20 requests
| step | requests | what |
|-|-|-|
| 1 | 1 | `prepare` (parse + evidence + template + an **auto-draft deck saved at once**) |
| 2 | 4-7 | read the workorder printout, then `read` the paper's key sections (not all of it) |
| 3 | 3-5 | `ingest` the storyline and the slides in batches of 3-5 slides - **every `ingest` also rebuilds, renders and saves the deck** (5-20 s), so `/app/output` always holds your latest version |
| 4 | 2-4 | `make`, then fix what it reports (errors first) |
| 5 | 0-1 | `status`, stop |
Every script call is one request. **After ~600 s run `make` and stop editing.** The auto-draft in `/app/output` is a real, openable deck from second ~20 on (status `partial`): partial results are saved early on purpose.

## Quick start (`SK` = directory of this file)
```bash
SK=/skills/weekly-skill
python3 $SK/scripts/pslide.py prepare                  # inputs /input -> work /app/work/pslide -> outputs /app/output (override: --input --work --out)
python3 $SK/scripts/pslide.py read --sec sec:3         # read part of the paper; also --ids E010-E030 | --page 5 | --fig fig:3 | --tab tab:2
python3 $SK/scripts/pslide.py cues --kind result,limitation --top 12
python3 $SK/scripts/pslide.py ingest <<'EOF'               # slides in the block format below; verified on arrival, then the deck is rebuilt + rendered + result.json written
...
EOF
python3 $SK/scripts/pslide.py make                     # build + render + finalize (result.json, evidence map, change log)
```
`prepare` prints: the **raw workorder and case.json** (read them first: they fix slide count, mode, audience, language), the paper's section outline with ids, figures (with a kind hint) and tables, the template's layouts, and the strongest result/limitation sentences.

## The workflow
1. **Read the printout of `prepare`.** Follow the workorder for slide count, audience, duration, mode, language and footer. Respect an exact count and stay within any stated maximum. For a one- to three-slide brief, give the main result a page and carry the remaining narrative in anchored speaker notes. If the workorder gives no count, aim at 8-12 slides for a 10-15 minute talk.
2. **Find the paper's own line**, not its table of contents: the problem (and why it matters), the approach, the 2-4 pieces of evidence that carry the claim, the limits the authors state, the conclusion. Read `cues` first, then `read` the sections they sit in. Read the figure captions you plan to show (`read --fig fig:3`).
3. **Send the storyline** (`=== story`, 5 lines) so the plan has an explicit spine, then the slides.
4. **One claim per slide.** The title IS the claim (a sentence with a verb, <= 20 words), 2-4 bullets (<= 26 words each) that support it, one figure *or* one table. Move the rest to notes or a backup slide.
5. **Every bullet carries `@anchors`** (`@E050.1`, `@fig:3`, `@tab:2`, `@sec:3`, `@p:7`). Copy numbers and units **exactly** as the cited text has them. A value you computed yourself gets `!derived` (it is then listed as an exception).
6. **Say what kind each figure is**: `figure: fig:5 own` (data from this paper) | `schematic` (design/pipeline drawing) | `prior` (taken from earlier work). A schematic or prior-work figure can never be the evidence on a `result` slide. Show the paper's own figure (it is cropped from the PDF), not a redrawn one.
7. **Notes are not the slide.** 40-90 words: what to say that the slide does not (why it matters, how to read the figure, what to emphasise), plus a `transition:` to the next slide, plus `qa:` for the question you expect, with its evidence. Notes that repeat the slide text are rejected.
8. **Required story roles**: `problem`, `method`, `result`, `limitation` (use the paper's own limitation sentences), `conclusion`; `title` first. Keep the limitation honest: it is a scored part of the story.
9. `make` (final). Fix every `ERROR`; fix warnings if cheap. Re-send a slide with the **same id** to replace it; `=== drop sN` removes one.
   Leftover auto-draft slides are dropped automatically as soon as your own slides contain `problem`, `method`, `result` and `conclusion` (or reach the slide count); `--drop-auto` drops them at once. If time runs out after an `ingest`, the saved deck is already your latest one.

## Block format (details: `references/plan-format.md`)
```
=== meta
title: <paper title>          subtitle: <speaker / venue / date line>     language: en|zh     footer: <optional>
=== story
problem: ... @E003.1
approach: ... @E004.2
finding: ... @E005.2          (repeat finding: for each key result)
limit: ... @E006.2
conclusion: ... @E007.1
=== slide s4
role: result            (title|problem|method|result|limitation|conclusion|backup|section)
title: The fused model reaches 91.2% accuracy, above both baselines
- Fused model: 91.2% overall accuracy @E005.2 || "The fused model reaches 91.2%"      (|| "quote" is optional and must be verbatim)
- Optical-only baseline: 84.7% @E005.2
figure: fig:2 own        (or  table: tab:1   [native|image])
notes: Read the bars left to right ... (what the slide does not say)
transition: Does it also find the landslides?
qa: Is the gap significant? ?? The paper reports no test, so treat it as indicative. @E005.2
order: 3.5               (optional; default = append)
===
```

## What the checks mean (`references/checks.md` has every code)
| code | fix |
|-|-|
| NUMBER_NOT_IN_EVIDENCE / UNIT_MISMATCH | the number or unit is not in the text you cited: fix the value, fix the anchor, or mark `!derived` |
| QUOTE_NOT_VERBATIM | the `||` quote is not word-for-word in the anchor: copy it again |
| NO_ANCHOR / BAD_ANCHOR | add or correct the `@anchor` (ids come from `outline` / `read`) |
| REF_MISSING | the text names a figure / table number the paper does not have (panels such as `Figure 2c` count as `fig:2`) |
| SCHEMATIC_AS_DATA / NOT_A_RESULT / PRIOR_AS_OWN | wrong figure kind or wrong slide role for that figure: pick a data figure or change the role |
| NOTES_REPEAT_SLIDE / NO_NOTES | rewrite the notes: what to say, not what is written |
| TOO_MANY_BULLETS / LONG_BULLET / PASTED_SENTENCE | shorten: a bullet is a statement, not the paper's sentence |
| SLIDE_COUNT / MISSING_ROLE | match the workorder's count; add the missing role |
| render: OVERFLOW / OFF_PAGE | text outgrew its box: shorten the bullets (do not rely on tiny fonts) |
| render: GLYPH_BLANK | the renderer lacks a font for part of the text (often CJK): reported, cannot be fixed by editing text |

## Template rules (done by `build`, you only choose roles and figures)
Slides come from the template's layouts (title / content / two-content); titles and bullets fill the layout's placeholders, so theme fonts, colours,
footers and slide numbers are inherited, never overridden. Text is measured against the box; the size steps down at most to 60% of the template's size, beyond
that the slide is reported (`overflow_risk`) - shorten the text. Figures and tables are cropped from the PDF region of their caption; small tables become native
editable tables (excerpt of the first 8 rows for long ones, stated on the slide); a table too large to read is referenced instead. Each slide gets a
`Source:` line (figure / section / page) and speaker notes. `layout: title_only` gives a figure the whole content area (bullets are then dropped: use for wide figures).
If the template lacks a layout the fallback is recorded in `result.json` -> `exceptions`.

## Outputs (`/app/output`)
`presentation.pptx` (editable), `presentation.pdf`, `preview/slide-NN.png` (real renders), `plan.json`, `slide_evidence_map.json|md` (read back from the .pptx),
`change_log.md`, `result.json` (every `output_contract` field of `/input/case.json`, plus `case_id`; fields it cannot fill are `null` and listed in `_meta.unfilled_fields`).
`status`: `success` requires a saved deck that matches the plan and an export verified against that same PPTX. `partial` lists remaining draft slides, failed checks, missing or stale exports and other gaps in `exceptions`.
`failed` (no deck could be built); `cannot_determine` (no readable paper: missing / encrypted / no text even after OCR). Never report success you did not verify.

## Exceptions you must report instead of hiding
no template given (plain master used) - template layout missing - figure not extractable (text reference shown) - table too large (excerpt / reference) - equation or figure only as an image
(not transcribed) - scanned PDF (OCR, lower confidence) - encrypted / unreadable PDF - fonts substituted at render - no renderer - python-pptx missing - values marked `!derived` -
slide count differs from the workorder. All of them already land in `result.json` -> `exceptions`; add your own judgement calls in a `=== slide` note if needed.

## Dependencies
Python 3.9+, `python-pptx` (build; `probe` tries `pip install python-pptx` once if missing), `pymupdf` (PDF text, figure crops, render read-back; pdfplumber/pypdf as parser fallbacks),
`Pillow`, LibreOffice `soffice` (render; `PSLIDE_SOFFICE=/path` overrides, `none` disables), optional `rapidocr_onnxruntime` / `tesseract` for scanned PDFs. `pslide.py probe` reports what exists and what is lost without it.
Environment: `PSLIDE_INPUT`, `PSLIDE_WORK`, `PSLIDE_OUT`, `PSLIDE_SOFFICE`, `PSLIDE_NO_PIP`.

## Minimal example and honesty notes
`examples/` holds a fictional paper generator, the plan used on it and the real outputs of that run (marked as examples, not organiser cases, not scores). `README.md` lists what was tested
(three open-access papers, four templates, a fictional Chinese paper) and what was not. Self-made comparisons are not benchmark results.
