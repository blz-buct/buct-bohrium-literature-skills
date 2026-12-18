# paper-slide-ledger

A Skill that turns a research paper (PDF) into an **editable academic slide deck built inside a given PowerPoint template**, with a **page-level evidence map**
(each slide statement -> figure / table / section / page of the paper), **speaker notes that do not repeat the slide**, a **real rendered preview** (PDF + PNG per slide)
and an **honest `result.json`**. The model decides the storyline; scripts make it checkable. No model calls, no network, no prepared answers.

See `SKILL.md` for the step-by-step use (written for the agent that runs it); this file explains the method, the limits and the self-checks.

## Rendering in 1.2

Result slides can plot a named source-table column as an editable PowerPoint bar chart. The evidence map carries the original cells and a readback check covering the saved chart and its workbook. The chart sample runs through the public `prepare`, `ingest` and `make` commands. Run `python examples/check_paper_chart.py --output chart-demo` in an environment with LibreOffice to inspect the PPTX and the actual PDF preview.

The template builder checks inherited text boxes and footer placeholders. After PDF export, overflow checks can trigger up to two fitting passes. Each accepted repair is rendered again and recorded in the result. Review the final previews alongside the scientific evidence.

## Why it exists (the failure it targets)
A paper is continuous prose; a talk is a sequence of single claims, each hanging on a figure or table. The usual failures are not "no slides" but slides that look right and are not usable:
paragraphs pasted into boxes (no storyline), figure numbers that do not match the text, a schematic shown as data, numbers and units drifting in transit, text overflowing narrow boxes,
the template's footer and fonts overwritten, notes that repeat the slide, and an export whose fonts differ from the source. This Skill makes each of those either impossible or **visible in `result.json`**.

## Install / dependencies
Python 3.9+, `python-pptx`, `pymupdf`, `Pillow`; LibreOffice (`soffice`) for the real render. Optional: `rapidocr_onnxruntime` or `tesseract` for scanned PDFs.
`python3 scripts/pslide.py probe` prints what is available and what is lost without it (it tries `pip install python-pptx` once if that module is missing; set `PSLIDE_NO_PIP=1` to forbid).
Pure scripts, no build step. Versions used for the tests below: python-pptx 1.0.2, pymupdf 2.1, Pillow 13, LibreOffice 26.8.3.

## Use (summary; `SKILL.md` has the full flow)
```bash
python3 scripts/pslide.py prepare            # parse, evidence, template, auto-draft deck + result.json saved immediately
python3 scripts/pslide.py read --sec sec:3   # read the paper (also --ids, --page, --fig, --tab) ; cues ; outline
python3 scripts/pslide.py ingest --drop-auto < slides.txt     # your storyline and slides (references/plan-format.md)
python3 scripts/pslide.py make               # build + render + finalize
```
Inputs (runtime layout): `/input/case.json` (with `output_contract`), `/input/artifacts/slide-workorder.json`, the paper PDF, `target-template.pptx` or `.potx`.
Outputs: `/app/output/presentation.pptx|pdf`, `preview/slide-NN.png`, `plan.json`, `slide_evidence_map.json|md`, `change_log.md`, `result.json`.

## How it works
| stage | module | what it does |
|-|-|-|
| read | `parse_pdf.py`, `evid.py` | PDF -> blocks (pymupdf, pdfplumber/pypdf fallbacks, OCR) -> evidence units `E012.3`, sections with roles (abstract / intro / method / result / discussion / conclusion), figures and tables keyed by their **caption number** (`Fig. 3`, `Table II`, `图2`, `表1`), continuation paragraphs re-joined, strongest result / limitation sentences ranked |
| plan | `plan.py` | block format parser; per-slide verification (anchors exist, quotes verbatim, numbers + units occur in the cited text, figure kind vs caption, notes not a copy, density), plan-level checks (roles, count, coverage) |
| template | `template.py` | master / layouts / placeholders / theme fonts + colours / footer rules; role -> layout; `.potx` accepted |
| build | `build.py` | slides from the template's layouts, text measured and fitted, figures cropped from the PDF page, tables native or excerpted, Source line, notes, footer + slide number kept, deterministic bytes |
| render | `render.py` | soffice -> PDF -> PNG; page count, **blank glyphs** (text layer vs pixels), **overflow** (rendered words vs box), pictures, fonts substituted |
| finish | `finalize.py` | read the delivered .pptx back, build the evidence map, fill `result.json` from the runtime contract, status only `success` if everything passed |
| draft | `autodraft.py` | extractive, clearly flagged first deck so that something real is saved within ~20 s |

## What was tested (all on the developer machine; the evaluation machine may differ)
* three open-access papers (CC BY): a 10-page two-column physics-style paper with vector figures, a 26-page biology paper with large tables and brain-map figures, a 27-page geoscience paper with appendices;
  a fictional Chinese paper and a fictional English paper (generated, in `examples/`); a scanned (image-only) copy of four pages through OCR.
* four templates: python-pptx default 4:3, a 16:9 custom-theme template (Georgia / Songti SC), a minimal template with only title + content layouts, a `.potx`.
* failure paths: no PDF, corrupt PDF, encrypted PDF, no template, no renderer, python-pptx missing, wrong slide count, scanned PDF - each gives the status and reason in `references/failure-modes.md`.
* determinism: two builds of the same plan have identical SHA-256.
* time on the dev machine: `prepare` (parse + draft + render) 16-19 s for 10-27 page papers; `make` 10-12 s.

Self-made comparison (naive baseline = first paragraph of each section pasted into the template's content placeholder; same render checks; **not a benchmark and not an organiser result**;
the "authored plan" was written by the developer with the tools, so it shows what the pipeline guarantees, not what any model will write):

| deck | slides | slides with overflow | slides with notes | slides with figure/table | slides with Source line | bullets with a valid evidence anchor |
|-|-|-|-|-|-|-|
| arxiv paper, naive baseline | 6 | 1 | 0 | 0 | 0 | 0 |
| arxiv paper, Skill + authored plan | 9 | 0 | 9 | 3 | 8 | 20 / 20 |
| eLife paper, naive baseline | 10 | 7 | 0 | 0 | 0 | 0 |
| eLife paper, Skill auto-draft only (no model) | 11 | 0 | 11 | 7 | 10 | 21 / 21 |
| Copernicus paper, naive baseline | 10 | 7 | 0 | 0 | 0 | 0 |
| Copernicus paper, Skill auto-draft only (no model) | 10 | 0 | 10 | 6 | 9 | 16 / 16 |
Bugs found only by changing the input are listed in `references/failure-modes.md` and fixed: figure regions polluted by neighbouring captions, tables dropped because their block has empty text,
Chinese captions, CJK glyphs blank in the render, footers wrapping, placeholders with zero width after a height-only edit.

## Limits (read before relying on it)
* Checks prove **traceability and layout**, not that the storyline is the best one. A number that appears in the cited sentence but belongs to another quantity passes.
* The auto-draft is extractive (verbatim sentences, generic notes). It is flagged and keeps `status: partial`.
* Wide or very long tables cannot be shown legibly in half a slide: excerpt or reference (stated).
* Equations and figures that exist only as images are cropped or cited, never transcribed.
* Section detection depends on the parser: unusual headings may be mis-typed (the outline shows what was found).
* The renderer is LibreOffice; PowerPoint may lay text out slightly differently (fonts are inherited from the template, not embedded).
* Two-column pages where a paragraph is split by a figure can still produce an extra unit; anchors remain valid.
* Not tested: other renderers, very long PDFs (> 60 pages), right-to-left scripts, password-protected PDFs (reported, not opened), real organiser cases.

## Self-check list before trusting a run
1. `result.json` -> `status` and every line of `exceptions`. 2. Open `preview/slide-NN.png` for a figure slide and a table slide. 3. `slide_evidence_map.md`: pick two headline numbers and read the cited sentence.
4. `change_log.md` shows what was ingested and built. 5. `python3 scripts/pslide.py check` returns no errors.

## Maintenance
Module map above; every check code is in `references/checks.md`; thresholds live in `plan.py` (`DEFAULT_LIMITS`) and can be set per case through the workorder keys `max_bullets`, `bullet_words`, ...
License MIT (`LICENSE.txt`). Issues and extensions (new caption languages, new roles) are welcome.

## Changes in 1.1 (after the first evaluated run)
* Numbers written right after Chinese characters (`精度达到93.5%`) were not recognised, so every number on a Chinese deck failed `NUMBER_NOT_IN_EVIDENCE`: fixed (ASCII-only look-behind), checked on a fictional Chinese paper.
* `Figure 2c` / `图2b` (a panel) was reported as `REF_MISSING`: a panel now counts as its figure.
* Footer / slide-number placeholders copied from the layout reused the layout's shape id (duplicate ids on a slide): fixed.
* `ingest` now rebuilds, renders and writes `result.json` after every batch (5-20 s), so the saved deck is always the latest one even if the budget ends before `make`; `--no-make` skips it.
* Leftover auto-draft slides are dropped automatically once the model's own slides contain problem, method, result and conclusion (or reach the slide count).
* Auto-draft: ethics / consent / funding sentences are no longer picked; result slides get a claim-style title from the paper's own result sentence (statistics stay in the bullets).
