---
name: paper-parse
description: 阅读01｜文献文档解析
---


# paper-parse（阅读01｜文献文档解析）

challenge: `product-arena-08-3027d350`

## 什么时候用
paper-parse：标准库实现的科研 PDF 结构化解析 Skill，覆盖多栏阅读序、有线/无线表格网格与跨页续表、行尾公式编号与符号表、扫描件三档降级（text-layer→OCR→missing）；三个重建夹具 + 四篇真实论文上运行并断言 page+block_id 可回溯。

## 怎么调用
```bash
python3 data/extract.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/extract.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# paper-parse

> **TL;DR — one command, one file.** `python scripts/extract.py --pdf X.pdf --out result.json --brief`
> prints one compact JSON line (titles, table shapes, equation numbers, missing count)
> so you do not have to read the full result. Exit 0 = complete, 1 = partial (see
> `uncertainty.missing`), 2 = bad input, 3 = internal error. Never parse the PDF yourself.

## 评测时怎么用（Agent 照做）

1. 读 `/input/case.json` 和 `task.md`，确认 `output_contract` 要哪些字段（没有就按本文 §产物结构 全给）。
2. `python scripts/extract.py --scaffold --out /app/work/draft.json` —— 拿到空骨架，**结构不要自己发明**。
3. `python scripts/extract.py --pdf <材料> --out /app/work/parsed.json --brief --timeout 600`
   —— 解析结果先落盘；`--brief` 打一行摘要，不必读全文。
4. 把 `parsed.json` 里真实的 `sections` / `paragraphs` / `tables` / `equations` /
   `captions` / `footnotes` / `furniture` 填进 `draft.json` 的对应字段，逐字照抄，不改写、不补写。
5. `python scripts/extract.py --validate --in /app/work/draft.json` —— 有 `E_SCHEMA` 就按报错改到通过
   （骨架的 `status` 是空的，先填 `complete` 或 `partial`）。
6. `python scripts/extract.py --review --in /app/work/draft.json` —— 目标是 `review: 5/5 PASS`。
7. `python src/run_case.py --case /input/case.json --out /app/output/result.json`
   —— 由它把契约字段映射成最终产物；中途超时也会留下 `partial`。
8. 报告里写清楚 `status` 与 `missing` 条数：`partial` 不是失败，隐瞒才是。

## 产物结构

```json
{
  "case_id": "case-01",
  "status": "partial",
  "result": {
    "sections":   [{"level": 1, "title": "2 Methods", "page": 2, "block_id": "p02-b000"}],
    "paragraphs": [{"section": "2 Methods", "first_sentence": "…", "text": "…",
                    "page": 2, "block_id": "p02-b001", "chars": 812}],
    "tables":     [{"index": 1, "page": 2, "rows": 6, "cols": 3, "cells": [["Case","Columns","Items"]],
                    "spans": [], "pages": [2, 3], "parts": [{"page": 2, "rows": 2, "anchor": "p02-b011"}],
                    "grid_method": "ruled", "continuation": true}],
    "equations":  [{"number": "1", "page": 3, "block_id": "p03-b002", "text": "score = correct / total (1)"}],
    "references_count": 6,
    "symbols": [], "captions": [], "footnotes": [],
    "furniture": {"removed": ["第 44 卷 第 6 期"], "rule": "span text repeating on >=40% of pages"}
  },
  "evidence":    {"page_count": 4, "has_text_layer": true, "block_ids": "pNN-bMMM", "pages_inventory": []},
  "uncertainty": {"missing": [{"item": "figure text", "reason": "…", "page": 3, "block_id": "p03-b004"}], "notes": []}
}
```

`_todo` 只是骨架里的施工清单，交付前删掉或留着都不影响评审（schema 允许它）。

## 质量红线

- 每一条 `sections` / `paragraphs` / `tables` / `equations` / `captions` / `footnotes` **必须**带 `page` 与 `block_id`；没有定位的条目等于不可核验。
- 数字、单位、编号一律逐字照抄：`18.4%` 不写成 `18`，`(4-1)` 不改成 `(1)`。
- 读不到就写 `missing`（带 `page` 与原因），**绝不猜测**；`status` 随之变 `partial`。
- 术语与大小写保持原文；连字符断行 `transduc-tion` 保留连字符，不合并成一个词。
- 不编造作者、DOI、参考文献条目：`references_count` 只数真实条目。

## 缺材料怎么办

材料不存在或是空文件：`error: not-found` / `error: empty-input`，退出码 2，不产出假结果。
材料存在但某页无文字层：该页进 `missing`（`degradation: reported-missing`），有 OCR 引擎时标 `ocr-hook`
并在 `ocr_engine` 里写明引擎；OCR 文本 `source: "ocr"`，`has_text_layer` 仍为 `false`。
任何情况下都先写 `partial` 再重活，宁可交半成品也不交编造品。

## 退出码（0/1/2/3）

| 码 | 含义 | 例子 |
|---|---|---|
| `0` | 成功（可能 `status=partial`） | 7 个章节、1 张跨页表、6 条参考文献解析完成 |
| `1` | 有结果但无可恢复正文 | 整本扫描件：`missing` 逐页记录 |
| `2` | 用法或输入错误 | `--pdf` 指向目录 → `error: not-a-file`；`--timeout 0.001` → `error: E_TIMEOUT: exceeded 0.001s` |
| `3` | 内部错误 | 未预期异常，单行 `error: internal: …`，不抛栈 |


Turn one scientific PDF into a structured record that a reviewer can re-check
line by line: every item carries `page` and `block_id` (form `pNN-bMMM`,
1-based page, reading order per page), and every unreadable region is listed
under `missing` with a reason — never filled in by guessing.

## When to use this Skill

- The task needs the *layout* of a paper, not its prose: section headings and
  their hierarchy, the first sentence of each paragraph, how many rows and
  columns each table has (including a table that continues across pages),
  which display equations are numbered and with which number, how many
  references the paper carries.
- The paper may be two-column, may carry ruled or unruled (booktabs) tables,
  and may have pages with no text layer at all (scans).
- The reviewer will ask "where did this come from?" — the answer must be a
  page plus a block id, not a sentence of justification.

Do **not** use it for: full-text RE-typing, figure content extraction, or
chemical structure recognition. Figures are reported as unreadable regions.

## How to call it

```bash
python scripts/extract.py --pdf /input/case.pdf --out /app/output/result.json
```

Optional flags (all stable, exit codes documented below):

| flag | meaning |
|---|---|
| `--pdf` / `-i` / `--in` | input PDF (required unless `--self-test`) |
| `--out` / `-o` | result JSON (required unless `--self-test`) |
| `--json PATH` | extra machine-readable copy, byte-identical to `--out` |
| `--case-id ID` | override `case_id` (default: the file stem) |
| `--no-ocr` | never call an OCR engine even if the host has one |
| `--max-pages N` | stop after N pages (0 = whole file) |
| `--strict` | a page with no text layer becomes an error (exit 2) |
| `--self-test` | run the bundled fixtures, print `SELF-TEST OK n/n` |
| `--version` | print `paper-parse <semver>` |

Exit codes: `0` ok (may still be `status=partial` with `missing` entries) ·
`1` nothing recoverable but the result document was written · `2` usage or
input error (missing/empty/non-PDF/directory/over 80 MiB, or `--strict` on a
scan) · `3` internal error. Every failure prints exactly one line
`error: <code>: <message>` on stderr and never a traceback.

Determinism: two runs over the same PDF produce byte-identical JSON (no
timestamps in the payload, sorted keys), so results can be diffed in review.

That is the whole contract. The CLI loads `scripts/pdfmini.py` (stdlib only:
`re` + `zlib`), parses the PDF and writes:

```json
{
  "case_id": "case",
  "status": "complete | partial",
  "result": {
    "sections":    [{"level": 1, "title": "2 Methods", "page": 2, "block_id": "p02-b000"}],
    "paragraphs":  [{"section": "2 Methods", "first_sentence": "...", "page": 2, "block_id": "p02-b001"}],
    "tables":      [{"index": 1, "page": 2, "rows": 3, "cols": 3, "grid_method": "ruled",
                     "anchor": "p02-b011", "continuation": true}],
    "equations":   [{"number": "1", "page": 3, "block_id": "p03-b002", "text": "score = correct / total (1)"}],
    "references_count": 6
  },
  "evidence":    {"page_count": 4, "has_text_layer": true, "pages_inventory": [...]},
  "uncertainty": {"missing": [...], "notes": [...]}
}
```

`status` is `partial` when anything is missing, so a downstream consumer can
branch on it without reading the prose.

## The four quality goals it is built around

| Goal | What it means here | How it is enforced |
|---|---|---|
| 提得全 (get everything) | verbatim text, captions and references included, no running heads | blocks are classified, running heads are not promoted to headings, references are counted from their own class |
| 排得对 (order right) | column-major reading order, no cross-column splicing | lines are cut at real gutters only, then blocks are emitted column by column |
| 拆得清 (structure clear) | section hierarchy, table row/col counts, equation numbers | numbering dots give the heading level, ruling lines give the grid, a trailing `(n)` gives the equation number |
| 核得回 (traceable) | page + block id on every item | block ids are assigned per page in reading order and travel with every record |

## What it does not do (honest limits)

1. **OCR is a hook, not a bundled engine.** A page with no text layer is
   reported under `missing` unless an OCR engine is wired in. Three adapters
   ship and are tried in order: `LITREVIEW_OCR_CMD` (a command template with
   `{pdf}` and `{page}`, which is how the container's `ocr-tool` is wired
   without guessing its flags), `ocr-tool` on `PATH`, then `rapidocr` or
   `tesseract` when installed. Text that comes from OCR is marked
   `source: "ocr"` on its blocks and its page keeps `has_text_layer: false`,
   so OCR output is never confused with the PDF's own text layer; a page that
   OCR cannot read stays `reported-missing`.
2. **Unruled tables** (booktabs, no vertical rules) only get an *inferred*
   row count; the record says `grid_method: "inferred"` so the number is never
   mistaken for a measured one.
3. **Hyphenation is kept verbatim** (`transduc-tion` stays as printed). Joining
   it would be a guess about the original word.
4. **Formula internals** are recorded as the text layer has them; a real
   superscript that already collapsed to `sigma^2` is not re-typeset to LaTeX.
5. **Figures** are reported as unreadable boxes, not described.
6. **A dark filled box wins over the text layer.** Text under a blacked-out
   rectangle is reported as `covered text` with its block id and a `text_hint`,
   because it is visually unreadable even when the glyphs are still in the file.

## Files

- `scripts/pdfmini.py` — the parser (lexer, xref/ObjStm recovery, content-stream
  interpreter, line/block builder, column splitter, table grid counter,
  equation and symbol extraction, degradation ladder). No third-party imports.
- `scripts/extract.py` — the CLI shown above, and the minimal call example.
- `scripts/litreview/ocr.py` — the OCR adapters (`LITREVIEW_OCR_CMD`,
  `ocr-tool`, `rapidocr`, `pytesseract`) and the `--no-ocr` switch.
- `data/case01.pdf`, `data/case02.pdf`, `data/case03.pdf` — the three fixtures
  used for the run in this bundle (two-column with a cross-page ruled table;
  scanned with no text layer; single column with 12 numbered equations).
  They are reconstructions built by `data/gen_cases.py`, not the organiser's
  hidden cases.

## Reading order, briefly

1. Decode objects, walk `/Pages`, concatenate page content streams.
2. Interpret `q/Q/cm/Tm/Td/TD/T*/Tf/Tc/Tw/Tz` and `Tj/TJ/'/"` into spans with
   glyph widths from `/W` or `/Widths` (standard-14 fonts fall back to a sane
   default width, which is what keeps geometry usable on Helvetica pages).
3. Group spans into lines by baseline, then cut a band wherever a gap larger
   than 1.6 em appears (this is what keeps the two columns of a page apart).
4. Cut the page into columns only at a gutter no line crosses, with a real
   share of lines on both sides — so a right-aligned equation number does not
   invent a second column on a single-column page.
5. Emit blocks in column-major order, classify each one, and hand every record
   a `pNN-bMMM` id.
