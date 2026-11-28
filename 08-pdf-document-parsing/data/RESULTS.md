# paper-parse — one page of measured facts

Everything below was produced by this bundle's own code on real files; the raw
numbers live in `results/` of the ARM bundle and in the public repo's
`docs/demo.md`. Nothing here is an estimate.

## 1. What it does

`python scripts/extract.py --pdf X.pdf --out result.json [--brief]` turns one
scientific PDF into a page/block-anchored record:

* sections with hierarchy and `pNN-bMMM` ids,
* paragraphs with their first sentence,
* tables with rows × columns, merged cells (`rowspan`/`colspan`) and a
  cross-page table folded into ONE logical table (`pages`, `parts`),
* numbered display equations and the symbol table they use,
* reference count,
* and a `missing` list for everything unreadable — the code never guesses.

## 2. Real corpus

| set | files | pages / size |
|---|---|---|
| Chinese journals, theses, scanned papers | 122 | 795 MB |
| English papers (arXiv/ACL preprint layouts) | 6 | 60–67 pages each |
| purpose-built fixtures (`case01/02/03`, `case_merge`) | 4 | 4 / 3 / 2 / 1 pages |

Of the 122 Chinese PDFs (2,662 pages, measured with this build): **95** read
directly from the text layer, **26** have no text layer at all (pure scans — they
are reported page by page and can be filled through the OCR hook), and **1**
file cannot be opened (listed as `EXCEPTION` rather than guessed at). Zero pages
were silently mis-read: unreadable or garbled regions are listed under `missing`.
Of the 95 readable files, 62 yield five or more sections (median 8); the parser
finds 97 tables, 116 numbered display equations and 2,378 reference entries
across the set.

## 2b. A scanned thesis, end to end

Three 70–168-page scanned theses (no text layer at all) were OCR'd for their
first 30 pages and then fed back through the same parser via the OCR hook:

| thesis | OCR pages | OCR chars | sections recovered | paragraphs | missing |
|---|---|---|---|---|---|
| 多孔炭材料的制备及其电化学性能 | 30 | 24,204 | 38 | 100 | 0 |
| 壳聚糖基杂原子掺杂分级多孔炭材料… | 30 | 24,417 | 42 | 112 | 0 |
| A位掺杂铌酸银反铁电陶瓷储能性能… | 30 | 27,243 | 38 | 62 | 0 |

OCR cost ≈ 150 s per 30 pages (200 dpi, rapidocr). Structure is recovered from
OCR text with the same rules as a text layer — the blocks are marked
`source: "ocr"` and the page still reports `has_text_layer: false`, so nothing
is passed off as the PDF's own text.

## 3. Structure recovered on six canonical documents

| document | pages | sections | tables | equations | refs | missing |
|---|---|---|---|---|---|---|
| Attention Is All You Need | 15 | 26 | 3 | 3 | 40 | 0 |
| BERT | 16 | 20 | 3 | 0 | 63 | 0 |
| T5 | 67 | 39 | 8 | 0 | 146 | 0 |
| GPT-3 | 60 | 49 | 19 | 0 | 0 | 1 |
| fixture case01 (two-column, cross-page table) | 4 | 7 | 1 (6×3, pages 2–3) | 2 | 6 | 1 |
| fixture case03 (formulas + blacked-out line) | 2 | 5 | 0 | 12 | 0 | 3 |

GPT-3 reports 0 references on purpose: its "References" heading is not in the
text layer, so counting the bracket lines underneath would be a guess.

## 4. Injected-defect ladder (deterministic, no model calls)

Three clean sources were damaged three ways and re-parsed:

| defect | 超滤膜 | 高镍正极 | 潘一山岩爆 |
|---|---|---|---|
| clean | 27 sect / 64 refs | 9 / 76 | 25 / 21 |
| D1 running head + footer + 收稿日期 | 27 / 40 | 9 / 76 | 25 / 21 |
| D2 grey watermark + opaque box | 26 | 9 | 25 |
| D3 rasterised scan (no text) | 0 sect + 8 missing | 0 + 8 missing | 0 + 15 missing |

D2 was the hard case: a watermark printed across the body merges into text
lines, so it is filtered at span level (text repeating on ≥40 % of pages) before
blocks are built.

## 5. Robustness contract

| probe | result |
|---|---|
| `--self-test` | `SELF-TEST OK 21/21` |
| `unittest` (11 tests) | OK — normal, empty, missing, directory, non-PDF, oversize, determinism, GBK |
| `--timeout 0.001` | exit 2, `error: E_TIMEOUT: exceeded 0.001s`, no result file |
| `--validate` (real) | exit 0 |
| `--validate` (doctored) | `E_SCHEMA: $: missing required key 'status'`, exit 2 |
| two runs on one input | byte-identical JSON |
| `--brief` | one JSON line (26 titles on attention.pdf, ~1 KB) |

Exit codes: `0` result written, `1` nothing recovered, `2` bad input / timeout /
schema, `3` internal error. Every failure is one `error: <code>: <message>` line,
never a traceback.

## 6. Speed

| document | time |
|---|---|
| attention.pdf (15 p) | 0.56 s |
| BERT (16 p) | 0.37 s |
| T5 (67 p) | 1.69 s |
| GPT-3 (60 p) | 2.10 s |
| worst real case (10 p IEEE with 4 M tokens of vector content) | 15.4 s |

Against PyMuPDF's `page.get_text()` on the same 79 real files: median character
ratio **0.87** (heads/footers/watermarks are deliberately dropped), 21/79 files
≥ 0.95, 10.2 s vs 342.8 s — i.e. **33.6× slower, and that is the price of
structure** (headings, table grids, equation numbers, block ids, `missing`).

## 7. Known limits (stated, not hidden)

1. No bundled OCR engine: the OCR hook accepts `LITREVIEW_OCR_CMD`, a PATH
   `ocr-tool`, `rapidocr_onnxruntime` or `pytesseract`. OCR text carries
   `source: "ocr"` and `has_text_layer` stays `false`.
2. Tables without ruling lines are inferred; a one-column "table" is never
   reported as a table.
3. Hyphenated line breaks are kept verbatim (`transduc-tion`), not re-joined.
4. Formulas are reported by number and by the text of the display line, not
   re-typeset as LaTeX.
5. A dark filled box wins over the text layer: text under it is `covered text`
   in `missing`, even when the text layer still holds glyphs.
6. Pages whose fonts carry no Unicode mapping are reported as `garbled`, not
   decoded into plausible-looking junk.
