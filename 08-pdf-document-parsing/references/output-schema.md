# 字段字典（`result.json` / `doc.json` / `blocks.jsonl`）

> 只在 `case.json` 的 `output_contract.required_fields` 与本表冲突时，以 `case.json` 为准：字段名照抄契约，语义沿用本表。

## 1. `result.json`（机器契约）

| 字段（契约常见名） | 类型 | 内容 | 判定标准 |
|---|---|---|---|
| `case_id` | str | 照抄 `case.json` 的 `case_id`（或 `id`/`caseId`） | 逐字一致，`pg_contract verify` 会拦 |
| `status` | str | `complete` / `partial` / `blocked` | 见 §4 |
| `document`（或 `doc`/`parsed_document`） | obj | 题名、作者、单位、`source_file`、`pages`、`columns`、`sections_count`、`tables_detected`、`tables_verified`、`equations_numbered`、`captions`、`footnotes`、`references_count`、`body_font_size_pt`、`front_matter_block_ids` | 数字全部来自 `doc.json.coverage`，不估算 |
| `sections` | list | `{level, title, page, block_id, anchor_id, parent, path}` | 顺序 = `doc.json.structure` 深度优先，1-based |
| `tables` | list | `{index, page, rows, cols, grid_method, anchor, continuation, verdict, verdict_reason, cells}` | `verdict` 必填；`cells` 是二维数组，保留单元原文 |
| `equations` | list | `{number, page, block_id, text}` | `number` 原样保留（无编号写 `missing`） |
| `captions` | list | `{page, block_id, kind, text, verdict}` | `kind ∈ figure/table`；降级的写 `verdict: demoted` |
| `footnotes` | list | `{page, block_id, text}` | 逐字 |
| `anchors` | list | `{id, locator, kind, quote, claim}` | 只列**实际引用**的锚点，不堆全量索引 |
| `coverage` | obj | 见 §3 | 数字可复算 |
| `artifacts` | obj | `doc_json` / `blocks_jsonl` / `parse_report` / `evidence_check` / `contract_check` 的路径 | 文件真实存在 |
| `uncertainties` | list | `{where, issue, handling}` | `where` 形如 `p.7 p07-b009`；`handling` 写实际处置，不写"暂无" |
| `structure_fixes` | list（可选） | `{block_id, action: split/relevel/merge, from, to, reason}` | 每条必须有 block id |
| `change_records` | list（可选） | 改了什么、为什么、影响哪条结论 | 与 `parse_report.md` §5 一致 |

## 2. `doc.json`（结构树）

| 键 | 内容 |
|---|---|
| `source` | `{path, pages, page_width, body_font_size, has_text_layer, spans}` |
| `layout` | `{columns, dominant_gutter_pt, basis, two_column_pages, per_page[{page,spans,gutter}], reading_order, column_order_violations, violation_block_ids, block_seq_regressions}` |
| `structure` | 章节树：`{level, title, page, block_id, path, children[]}`（**深优先，不拍平**） |
| `front_matter` | 首个标题之前的块：`[{block_id, page, kind, text}]`（题名/作者/单位/摘要的事实来源） |
| `tables` | pdfmini 原始表：`{index, page, rows, cols, grid_method, bbox, anchor, cells, spans, continuation, parts}`；`spans` 是合并单元格（`row/col/rowspan/colspan/text`） |
| `equations` | `{number, page, block_id, text}` |
| `captions` | `{page, block_id, kind, text}` |
| `footnotes` | `{page, block_id, text, size}` |
| `furniture_removed` | 被当作页眉/页脚/水印过滤掉的文本（列出来，别静默丢弃） |
| `missing` | `{item, page, reason, bbox?, block_id?}`：`text layer` / `page text` / `garbled text` / `covered text` / `damaged region` / `figure text` / `unmappable text` |
| `review_queue` | 复核码表（见 `anchors-and-layout.md` §5），每项带 `decision` |
| `coverage` | 见 §3 |
| `stats` | `{parse_seconds, total_seconds, page_width_pt, body_font_size, engine}` |

## 3. `coverage` 字段（全部实测）

```
pages_total, pages_with_text_layer, pages_no_text_layer[], pages_garbled[]
blocks, block_kinds{}, text_blocks, text_blocks_with_anchor, noise_blocks
sections, tables_detected, tables_with_grid
equations_numbered, formula_blocks, formula_blocks_unnumbered
captions, footnotes, references_count, chars_text_layer, unresolved_regions
column_order_violations, block_seq_regressions
```

- `references_count` 是 pdfmini 按悬挂缩进估出的条目数（不是行数），误差方向可能是偏少：报告里写"约"或给出原始行数。
- `formula_blocks_unnumbered = formula_blocks − equations_numbered`，这些块没有锚点、不能引用。
- `text_blocks − text_blocks_with_anchor` 的差额必须能解释（前置区、参考文献块、噪声块）。

## 4. 三态语义

| status | 什么时候用 | 不许写成 |
|---|---|---|
| `complete` | 契约字段齐、全部关键结论过证据核验、版式/章节/表格/公式/题注/脚注都覆盖且无未决复核对项 | 有 `L2` 扫描页却写 `complete` |
| `partial` | 覆盖了主体，但有如实登记的缺口（真表行列未恢复、扫描页、图内信息不可读） | 用 `partial` 掩盖"根本没解析" |
| `blocked` | 材料不可读（加密、损坏、空文件）或缺失 | 把"没找到材料"写成 `complete` |

`pg_contract verify` 在 `status: complete` 且 `uncertainties` 非空时会 WARN——这条不是噪音，它在提示你该降级。

## 5. `blocks.jsonl` 每行的键

```
order           阅读顺序（1-based，行序即顺序）
block_id        pNN-bMMM
page            1-based 页号
kind            text / heading / caption / equation / formula / reference / pagenum / covered
source          text-layer / ocr
bbox            [x0, y0, x1, y1]（pt）
chars           非空白字符数
anchor_id       对应索引锚点（无则 null）
anchor_via      block-id / text-match / null
text_complete   文本是否完整（false = 只取到 400 字符摘要）
noise           ≤3 字符的公式/字形残块
text            块文本（可跨行）
```

`kind: covered` 表示被大片填充遮挡（扫描缺陷/涂抹），视觉上不可读——**不许**把它当正文。
