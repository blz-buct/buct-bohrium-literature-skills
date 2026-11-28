# Demo: real runs, not mocked

## Self-tests (one line each)

```console
$ bash verify.sh
01-literature-translation/data/xlate.py        SELF-TEST OK 40/40
02-academic-language-polishing/data/lint.py    SELF-TEST OK 33/33
03-reference-and-citation/data/refs.py         SELF-TEST OK 41/41
04-introduction-and-related-work/data/ledger.py SELF-TEST OK 43/43
05-methods-and-experiments/data/repro.py       SELF-TEST OK 65/65
06-structured-notes/data/notes.py              SELF-TEST OK 72/72
07-latex-writing-and-build/data/latex_lint.py  SELF-TEST OK 28/28
08-pdf-document-parsing/data/extract.py        SELF-TEST OK 21/21
09-nanopublication/data/nanopub.py             SELF-TEST OK 24/24
10-knowledge-graph/data/kg.py                  SELF-TEST OK 31/31
```

## paper-parse on a two-column fixture

```console
$ cd 08-pdf-document-parsing
$ python3 data/extract.py --pdf ../samples/case01.pdf --out /tmp/r.json --case-id case01
wrote /tmp/r.json (status=partial, sections=7, tables=1, equations=2, missing=1,
                   ocr=rapidocr, elapsed_ms=53)
$ python3 data/extract.py --self-test
SELF-TEST OK 21/21
```

`status=partial` with `missing=1` is the point of the exercise: page 3 carries a
figure with no text layer, so the Skill reports it as unreadable instead of
inventing a caption.

## latex-preflight compiling a real PDF

```console
$ python3 data/latex_lint.py --in fixtures/minimal.tex --bib fixtures/refs.bib --json report.json --compile
compile: {"engine": ".../pdflatex.EXE", "pdf_bytes": 180244, "rc": 0, "status": "ok"}
```

With no TeX engine installed the same call reports
`{"engine": null, "status": "skipped"}` . The Skill never reports `ok` for a
compile that did not happen.

## One-line output for an agent (`--brief`)

```console
$ python3 data/extract.py --pdf ../samples/case01.pdf --out /tmp/r.json --brief
{"case_id": "case-01", "elapsed_ms": 38, "equations": ["1", "2"], "has_text_layer": true,
 "missing": 1, "pages": 4, "references": 6, "sections": ["Case Study...", "Abstract",
 "1 Introduction", "2 Methods", "3 Results", "4 Conclusion", "References"],
 "status": "complete", "tables": [{"cols": 3, "page": 2, "rows": 6}]}
wrote /tmp/r.json (status=complete, sections=7, tables=1, equations=2, missing=1)
```

The agent gets headings, table shapes and gap counts in one line, and only opens
the full JSON when it needs block ids.

## A scanned thesis, before and after OCR

| Pages fed | chars recovered | sections | paragraphs | missing |
|---|---|---|---|---|
| 30 (程时富, 168 pp scan) | 24,204 | 38 | 100 | 0 |
| 30 (杜宝攀, 99 pp scan) | 24,417 | 42 | 112 | 0 |
| 30 (林志红, 85 pp scan) | 27,243 | 38 | 62 | 0 |

Without OCR those pages report `has_text_layer: false` and land in `missing`; with
OCR the text arrives as `source: "ocr"` and the hierarchy is rebuilt — but the page
still says it has no native text layer, so the provenance stays honest.

## Exit codes

| Code | Meaning |
|---:|---|
| 0 | ran, no findings |
| 1 | ran, findings reported |
| 2 | usage or input rejected (also `E_TIMEOUT`, `E_SCHEMA`) |
| 3 | internal error: one stderr line, never a traceback |
