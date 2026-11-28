# BUCT Playground Period 1 — literature reading & academic writing Skills

**Reviewing in a hurry?** Open [`SUMMARY.md`](SUMMARY.md) — one page, all ten Skills,
what each does, its self-test line and the files that prove it.

Agent-callable Skills built for the Bohrium Playground "Bohrium AI Product Weekly Contest · BUCT station · Period 1"
(11.23–11.29, theme: AI literature reading and academic writing).

Each directory is one Skill: a `SKILL.md` (frontmatter + usage), its scripts, the fixtures it was
verified against, and `REPORT.md` — the method write-up produced by the run (results, evidence, limits).

Every Skill speaks the same CLI contract, so a caller never has to special-case one of them:

```text
python <skill-dir>/<entry>.py --in INPUT --out OUTPUT.json   # normal run
python <skill-dir>/<entry>.py --self-test                   # prints SELF-TEST OK n/n
python <skill-dir>/<entry>.py --json M.json --strict        # machine copy + fail on warnings
python <skill-dir>/<entry>.py --version | --help            # identification and usage
```

Exit codes are shared: `0` success, `1` nothing extractable but a result was written,
`2` usage or input error, `3` internal error. Failures print exactly one
`error: <code>: <message>` line — never a traceback.

| # | Challenge | Skill | Entry point | Self-test |
|---|---|---|---|---|
| 01 | 阅读03 文献翻译 | `xlate-term-lock` | `data/xlate.py` | `SELF-TEST OK 40/40` |
| 02 | 写作02 学术语言润色 | `academic-lint` | `data/lint.py` | `SELF-TEST OK 33/33` |
| 03 | 写作04 参考文献与引用管理 | `cite-loom` | `data/refs.py` | `SELF-TEST OK 41/41` |
| 04 | 写作08 引言与相关工作 | `intro-ledger` | `data/ledger.py` | `SELF-TEST OK 43/43` |
| 05 | 写作09 方法与实验章节 | `method-repro` | `data/repro.py` | `SELF-TEST OK 65/65` |
| 06 | 阅读10 文献总结与结构化笔记 | `note-anchor` | `data/notes.py` | `SELF-TEST OK 72/72` |
| 07 | 写作13 LaTeX 写作与编译 | `latex-preflight` | `data/latex_lint.py` | `SELF-TEST OK 28/28` |
| 08 | 阅读01 文献文档解析 | `paper-parse` | `data/extract.py` | `SELF-TEST OK 21/21` |
| 09 | 阅读14 Nanopublication | `nanopub-builder` | `data/nanopub.py` | `SELF-TEST OK 24/24` |
| 10 | 阅读15 文献知识图谱构建 | `lit-kg-builder` | `data/kg.py` | `SELF-TEST OK 31/31` |

## Evaluator contract (`/input/case.json` → `/app/output/result.json`)

Each directory also carries the three files the platform's runtime contract asks for:

- `SKILL.md` at the directory root — YAML `name`/`description` frontmatter plus the call line,
  which is what gets installed under `/skills/weekly-skill`;
- `src/run_case.py` — reads `/input/case.json` (and `task.md`), finds the raw material, calls the
  Skill's CLI, maps every field named in the case's `output_contract` into
  `{case_id, status, fields, missing_fields, skill_result, evidence, uncertainty}`, and writes
  `/app/output/result.json`. It writes a `status=partial` result **before** the heavy work and
  again on timeout, so a 900 s budget never ends with nothing on disk; the remaining time is
  handed to the Skill CLI via `--timeout`, whose per-page guard fires first;
- `environment/resources.yaml` — the resource entry point: every bundled file with a relative
  path and a kind (`script`/`fixture`/`schema`/`doc`), plus `network: false` and the CLI line.

Any field the contract asks for that the Skill cannot produce is listed in `missing_fields`
instead of being guessed. Try it without the platform:

```bash
python <skill-dir>/src/run_case.py --case /tmp/case.json --out /tmp/result.json --budget 60
```

Format notes: `09-nanopublication` emits `results/nanopub.trig` (TriG with `np:` assertion /
provenance / pubinfo named graphs) next to its human-readable JSON and Markdown, and
`07-latex-writing-and-build` really compiles with MiKTeX when an engine is present
(`status: ok`, measured PDF size) and reports `status: skipped` when it is not.

## Verify locally

Nothing needs installing: every script uses the Python standard library only and makes no
network calls, so a reviewer can reproduce any row above on a bare interpreter.

```bash
bash verify.sh            # every Skill's self-test + unit tests, one line each
pwsh -File verify.ps1     # same, on Windows
```

Or one Skill at a time:

```bash
cd <skill-dir>
python <entry> --self-test          # the table's Self-test column comes from this
python -m unittest discover -s tests -q   # where the Skill ships tests
```

## Demo: one real run

```console
$ cd 08-pdf-document-parsing
$ python3 data/extract.py --pdf ../samples/case01.pdf --out /tmp/r.json --case-id case01
wrote /tmp/r.json (status=partial, sections=7, tables=1, equations=2, missing=1,
                   ocr=rapidocr, elapsed_ms=53)
$ python3 data/extract.py --self-test
SELF-TEST OK 21/21
```

The machine-readable file is byte-stable (`--json` always equals `--out`), and every
section, paragraph, table anchor and equation carries a `pNN-bMMM` block id so a
reviewer can jump back to the page it came from.

## Real corpus (122 Chinese + 6 English papers)

Beyond the synthetic fixtures, 08 was profiled on 122 real Chinese papers
(795 MB: journals, theses and scans, downloaded through the campus library by the
author) plus 6 English papers on arXiv/ACL preprint layouts. The three-state result:

| Outcome | Papers | Note |
|---|---:|---|
| text layer read directly | 95 | RC4-encrypted PDFs decrypt transparently; 62 of them yield 5+ sections (median 8) |
| no text layer at all (scans) | 26 | reported page by page; fillable through the OCR hook (`source: "ocr"`) |
| cannot be opened | 1 | listed as an `EXCEPTION` row rather than guessed at |

Detected across those 2,662 pages: 97 tables, 116 numbered display equations,
2,378 reference entries. Garbled CID-font pages are reported as `garbled`, never
decoded by guesswork.

A scanned thesis, end to end (first 30 pages of a 168-page博士论文, OCR at 200 dpi):

| thesis | OCR pages | chars | sections | paragraphs | missing |
|---|---:|---:|---:|---:|---:|
| 多孔炭材料的制备及其电化学性能 | 30 | 24,204 | 38 | 100 | 0 |
| 壳聚糖基杂原子掺杂分级多孔炭材料… | 30 | 24,417 | 42 | 112 | 0 |
| A位掺杂铌酸银反铁电陶瓷储能性能… | 30 | 27,243 | 38 | 62 | 0 |

OCR blocks carry `source: "ocr"` and the page keeps `has_text_layer: false`,
so OCR text is never passed off as the PDF's own text layer.

Seeded-defect benchmark (`D1` running head/footer, `D2` watermark + opaque box,
`D3` rasterised scan) on three clean sources, measured as sections found:

| Source | clean | D1 | D2 | D3 |
|---|---:|---:|---:|---:|
| 超滤膜抗污染策略研究进展 | 27 | 27 | 26 | 0 (8 missing) |
| 锂离子电池高镍层状正极材料改性研究进展 | 9 | 9 | 9 | 0 (8 missing) |
| 圆形硐室岩爆临界应力研究 | 25 | 25 | 25 | 0 (15 missing) |

`D3` reporting zero sections is the correct behaviour: a rasterised page has no text
layer, so the Skill says `missing` with page and bbox rather than inventing headings.

## Native baseline (PyMuPDF `get_text()`)

Same 78 papers / 1351 pages, characters compared against `page.get_text()`:

| Metric | `get_text()` | paper-parse |
|---|---:|---:|
| Characters (median ratio) | 1.00 | 0.87 |
| Wall time, same pages | 10.2 s | 342.8 s |
| Sections / tables / refs | not provided | 2086 / 72 / 2089 |

This Skill is **about 34x slower** than `get_text()` and returns ~87% of its
characters, because running heads, page numbers and watermarks are filtered out.
The slower path buys structure (heading levels, table grids, equation numbers,
`pNN-bMMM` traceability, explicit `missing`); for plain text, call PyMuPDF.

## Demo (docs/demo.md)

`docs/demo.md` is a checked-in transcript of real runs: one self-test line per
Skill, a real `paper-parse` invocation with its summary, a real `pdflatex`
compile from `latex-preflight`, and the shared exit-code table.

The pipeline is drawn once in [`docs/pipeline.svg`](docs/pipeline.svg):
bytes → decrypt → spans → columns → blocks → structure → evidence → `result.json`.

## Benchmark set (`benchmark/`)

`benchmark/` is a licence-safe regression set: four synthetic fixtures drawn by
code in this repository plus `inject_defects.py`, which builds D1/D2/D3 damaged
variants from a PDF you already own (no third-party article is redistributed).

| File | What it is | Expected (asserted on every build) |
|---|---|---|
| `case01.pdf` | two columns, cross-page ruled table, 2 numbered equations | 7 sections, 1 table 6×3 over pages 2–3, refs 6 |
| `case02.pdf` | scan without text layer, one covered region | 0 sections, `has_text_layer: false`, ≥5 `missing` |
| `case03.pdf` | 12 numbered equations, one covered | 5 sections, 12 equations, 20 symbols |
| `case_merge.pdf` | merged cells | 4×3 grid, one `rowspan=2`, one `colspan=2` |

Measured on three real papers, the injector's ladder keeps structure under D1/D2
(27/27/26, 9/9/9, 25/25/25 sections) and D3 correctly yields 0 sections with
8/8/15 honest `missing` records instead of invented text.

## Table detection vs PyMuPDF `find_tables()`

Same files, both tools, no tuning (`results/table_compare.json` in the 08 bundle):

| File | `find_tables()` | this Skill |
|---|---:|---:|
| case01 (cross-page ruled) | 2 tables / 2.35 s | **1 merged 6×3** / 0.14 s |
| case_merge | 1 / 0.63 s | 1 (4×3 + spans) / 0.04 s |
| Attention (booktabs) | 4 / 10.65 s | 3 / 0.95 s |
| GPT-3 (no vertical rules) | **0** / 0.00 s | 19 inferred / 0.96 s |
| 潘一山 (19 Chinese tables) | 4 / 11.13 s | 18 / 2.72 s |

Cross-page continuations are merged here and split by `find_tables()`; unruled
tables are found here and missed there (at the cost of some over-detection in
appendices); and on ruled layouts this Skill is 8–17× faster.

## Notes

- Fixtures are reconstructions written for verification, not the organiser's hidden cases;
  every report says so in its first section and marks synthetic identifiers explicitly.
- Where a document is unreadable the output says `missing` (with page and bbox) instead of guessing.
- Reports are the unedited output of each Skill's own run inside the submission bundle.
