# Minimal example (everything here is FICTIONAL or generated from fictional input; none of it is an organiser case or a score)

1. Make the input paper (a 3-page invented study; needs pymupdf):
   `python3 examples/make_example_paper.py /tmp/ex/example-paper.pdf`
2. Lay out an input directory the way the runtime does (`/input/case.json`, `/input/artifacts/slide-workorder.json`, the PDF, a template `.pptx`):
   `case.json` = `{"case_id": "SYN-ex", "output_contract": ["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"]}`,
   `slide-workorder.json` = `{"total_slides": 8, "audience": "a geoscience journal club", "language": "en"}`.
3. Run (paths shown for a local test; in the runtime the defaults `/input`, `/app/work/pslide`, `/app/output` apply):
```bash
SK=/path/to/this/skill
python3 $SK/scripts/pslide.py --input /tmp/ex/in --work /tmp/ex/work --out /tmp/ex/out prepare
python3 $SK/scripts/pslide.py --input /tmp/ex/in --work /tmp/ex/work --out /tmp/ex/out read --sec sec:3
python3 $SK/scripts/pslide.py --input /tmp/ex/in --work /tmp/ex/work --out /tmp/ex/out ingest --drop-auto < $SK/examples/example-plan.txt
python3 $SK/scripts/pslide.py --input /tmp/ex/in --work /tmp/ex/work --out /tmp/ex/out make
```
4. Files here:
   * `example-plan.txt` - the storyline and 8 slides written for the example paper (what a model would send to `ingest`)
   * `example-result.json` - the real `result.json` of that run (`status: success`, one info exception about a theme font the renderer substituted)
   * `example-slide-evidence-map.md` - the evidence map read back from the delivered .pptx
   * `example-render-report.json` - the render checks of that run (0 errors)
   * `make_example_paper.py` - regenerates the input PDF

What a first `prepare` leaves in `/app/output` before you write anything: an **auto-draft** deck (verbatim sentences, generic notes) with `status: partial` and the reason
"slides s1..sN are an extractive auto-draft". It is a safety net, not an answer.
