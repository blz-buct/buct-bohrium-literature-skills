# 锚点、版式与复核码（08 阅读01）

> 配套 `SKILL.md`。本文只讲"信号怎么看、阈值为什么这么定、判错怎么处置"。
> 所有命令与 `python3 scripts/<script>.py --help` 一致。

## 1. 三种定位单位，不要混用

| 单位 | 形态 | 谁产生 | 用途 |
|---|---|---|---|
| 页 | `p.4` | pdfmini 的 `page`（1-based） | 人读定位、报告表格 |
| 块 block | `p04-b105` = 第 4 页第 105 个原子块 | pdfmini `blocks[]` | `doc.json` / `blocks.jsonl` 的定位单位；结构单元必须带它 |
| 锚 anchor | `paper-0042` | `pg_index.py build` | `claims.json` / `pg_evidence.py check` 唯一认的 id |

关系：一个 block 最多对应一条锚点（`paragraph`/`figure`/`table`/`equation`/`footnote`）；`heading` 锚点的 locator 只有页号，所以标题的 block id 要从 `doc.json.structure[].block_id` 取。**引文（quote）必须逐字出现在锚点文本里**，这一点 `pg_evidence.py check` 会机械核。

## 2. 锚点 kind ↔ 能支撑什么

| kind | locator | 能支撑 | 不能支撑 |
|---|---|---|---|
| `heading` | `p.<页>` | 章节存在、标题原文、层级 | 任何正文内容（标题锚点没有 block id） |
| `paragraph` | `p.<页> pNN-bMMM` | 正文句子、数值、条件 | 表格单元格（那是 table-row）、公式（equation） |
| `figure` / `table` | `p.<页> pNN-bMMM` | 图注 / 表题注原文 | 图内数值、表内单元格 |
| `table-row` | `t.<页> row <n>` | 该行单元格文本（`text` 是 `a \| b \| c`） | 行的**列归属**（见下） |
| `equation` | `p.<页> eq(<编号>)` | 公式编号 + 线性化后的公式原文 | 上下标/希腊字母的保真（已线性化） |
| `footnote` | `p.<页> footnote pNN-bMMM` | 脚注、资助号、版权行 | 正文内容 |

**table-row 的 locator 用页号不是表号**（`pg_index.py` 取 `tab["number"] or tab["page"]`，pdfmini 无 `number` 字段）。同一页有两张表时，`t.4 row 1` 会指向不同表：引用表行时**必须**同时给出表的 `anchor`（= 表区 block id，见 `doc.json.tables[].anchor`），否则定位不唯一。

## 3. 版式判定：三个信号同时成立才算双栏

`docgen.py` 的判据（全部打印在 `doc.json.layout.basis`）：

1. **中缝复现**：候选中缝 x 在 ≥ `max(3, 45% 有文字层页数)` 页上出现（±4 pt）。
2. **位置居中**：`0.28·W ≤ x ≤ 0.72·W`（离边太近的是表格/公式编号，不是分栏线）。
3. **正文变窄**：这些页上 ≥60% 的正文块窄于 `0.55·W`。

任一条不成立 → 判单栏，并把不成立的原因写进 `basis`（例如"gutter recurs on only 2/5 text pages; candidate x=154 pt is off-centre (25% of width)"）。

经验值（本机实测，供对照）：

| 文档 | 页宽 | 判定 | basis 关键数字 |
|---|---|---|---|
| IEEE 双栏论文 | 576 pt | 双栏 | gutter 278 pt，11/12 页，窄正文 100% |
| IEEE 双栏（另一篇） | 594 pt | 双栏 | gutter 294 pt，6/11 页，窄正文 94% |
| 中文单栏期刊 | 612 pt | 单栏 | 候选中缝只在 1/3 页出现 |
| 中文单栏（岩石力学） | 612 pt | 单栏 | 候选 x=154 pt（25% 宽）+ 窄正文 0% |
| 扫描件（156 页） | 595 pt | 单栏 + 无文字层 | 0/156 页有文字层 |

## 4. 阅读顺序与串栏

`blocks.jsonl` 的行序就是阅读顺序：**左栏自上而下 → 右栏 → 下一页**。串栏的机械指标是 `layout.column_order_violations`（只统计满足"在两栏页上、宽度介于 0.15W 与 0.62W 之间"的正文块——公式碎片与通栏元素不参与，避免把噪声当串栏）。

- `= 0`：可以直接写"双栏顺序无串栏"，并附页数。
- `> 0`：逐条查 `violation_block_ids`。公式区碎片 → 写"已核，不影响正文"；真正文串栏 → 在 `blocks.jsonl` 调序 + `parse_report.md` 记 change record；改不动就 `status: partial`。
- `block_seq_regressions > 0`：说明块在页内被重排过，必须查（通常是跨栏阅读顺序修正的副作用）。

`--max_pages` 不在脚本参数里；超长文档由 `docgen.py` 之外的截断策略处理（见 SKILL §11），不要伪造参数。

## 5. 复核码表（`review_queue[].code`）

| 码 | 触发（机械条件） | 为什么危险 | 处置 | 记录字段 |
|---|---|---|---|---|
| `S1` | 标题串里出现第二个编号（`… METHOD A. FEEDBACK …`） | pdfmini 的折行合并会把两个标题粘成一个 | 拆两个节点，各带 block id | `structure_fixes[]`（action=split） |
| `S2` | 标题文本重复 | 跨页续排 / 重复页眉 | 保留一个，说明另一个的性质 | `structure_fixes[]` |
| `S3` | 层级跳 > 1 | `A.`/`B.` 子节被当成一级 | 按编号重定 level | `structure_fixes[]`（action=relevel） |
| `S4` | `sections` 为空 | 扫描件或无标题版式 | 章节树标不可得，进 `uncertainties` | `uncertainties[]` |
| `T1` | `grid_method=inferred` 且单元格含 `= < > ^ ln sum exp` 或 `\u0000` | 双栏公式区会被当成表 | `verdict=equation-area` | `tables[].verdict` |
| `T2` | rows<2 或 cols<2 | 单列"表"其实是列表 | 合并进相邻块或标 needs-human | `tables[].verdict` |
| `C1` | 题注候选以 `Fig. N shows/illustrates/…` 开头 | 正文句被误判为题注 | 降级为正文 | `captions[].verdict=demoted` |
| `C2` | 题注候选无 `Fig./Table/图/表` 标签 | 可能是栏间标题/边注 | 人工确认 | `captions[].verdict` |
| `F1` | 小字号块 > 400 字符 | 正文被当成脚注 | 降级为正文 | `footnotes[].verdict` |
| `L1` | 双栏文档里某文字页无中缝 | 题名页通栏（正常）或两栏错序 | 核对 x 分布后写明 | `layout.override_reason` |
| `L2` | 页 `has_text_layer=false` | 扫描页，任何"读出"都是编造 | 该页 `missing`，进 `uncertainties` | `uncertainties[]` |
| `L3` | `degradation=garbled` | 字体无 ToUnicode，字符是乱码 | 同上，不猜字符 | `uncertainties[]` |
| `N1` | ≤3 字符块 | 公式/字形残块，正文引文里出现会显得是编的 | `noise=true`，不作引文 | `coverage.noise_blocks` |

每条复核项必须写出 **决定**（`doc.json.review_queue[].decision`）+ **block id**；没有 block id 的决定在评审眼里等于没做。

## 6. 与 `pg_evidence.py` 的两个坑

1. **页码不是数值结论**。命题（`claim`）里写 `第 4 页 p02-b021 的公式 (9)` 会被判
   `numbers not supported: 02, 021, 2, 4`——核验器把每个数字都当断言。定位放
   `anchors[].locator`，`claim` 只写内容与真实数值（如 `(9)`、`4.0`、`280.6 m2/g`）。
2. **控制字符**。公式块里常有 `\x19`、`\u0000` 私有字形占位符，手打引文会丢字符 →
   `quote not found verbatim`。公式只引编号片段 `"(9)"`，正文引文避开含控制字符的片段。

需要批量起稿时可用 `python3 scripts/pg_evidence.py draft <claims.json> <index.json> [--out X]`——它按关键词给候选锚点，但**引文是截断的候选文本，必须改成逐字子串再当作数**。
