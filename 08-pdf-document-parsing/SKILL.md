---
name: pdf-structure-parser
description: Parse a supplied scientific PDF into a page-and-block-locatable structure (layout verdict, reading order, section tree, table grids, numbered equations, captions, footnotes, reference count) written as doc.json + blocks.jsonl + parse_report.md, with every structure unit carrying its page and block id and every unreadable region reported instead of guessed. Use when a paper must be turned into machine-usable structure rather than a wall of text.
---

# 文献文档解析：把 PDF 变成可索引的结构，而不是一段"看起来像全文"的文本

本 Skill 交付三件人/机可读的产物 + 一份契约结果：`doc.json`（结构树）、`blocks.jsonl`（一行一个可索引块，行序即阅读顺序）、`parse_report.md`（版式判断、覆盖率、未解析区域、耗时）、`result.json`（按 `output_contract` 填）。

它刻意**不做**两件事：不预生成答案；不把自造样例/夹具当交付。材料是唯一事实来源。

## 三条铁律

1. **骨架跟材料走**：章节层级、表号、公式号、参考文献数一律取材料实测统计，不套通用模板，不补造论文里没有的章节。
2. **每个结构单元带定位**：任何写进 `result.json` 的结构单元（标题、段落、表行、公式、图注、脚注）都必须带 `page` + `block_id`；引文只从索引锚点里取，且是锚点文本的**连续片段**。
3. **读不出就写 `uncertainties`**：无文字层、字体乱码、图内文字、被遮挡区域，一律如实登记"需 OCR/人工"，不许用常识补齐。

## 0. 先读契约（不要跳过）

```sh
cat /input/case.json; cat /input/task.md; ls -la /input
mkdir -p /app/work /app/output
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`case.json` 的 `output_contract.required_fields` 是硬契约：字段名照抄，一个都不能少。`scaffold` 已把每个必填字段建成空容器并写了 `result-checklist.md`；后面是用材料把空容器填满。

## 1. 建索引：先把材料变成可引用的锚点

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
python3 scripts/pg_index.py show /app/work/index.json --limit 40
python3 scripts/pg_index.py show /app/work/index.json --grep "specific capacity" --limit 20
python3 scripts/pg_index.py show /app/work/index.json --section Results --limit 30
python3 scripts/pg_index.py show /app/work/index.json --source paper --limit 60
```

索引给每个结构单元一个稳定 id（`paper-0042`）和人类可读 locator，**后面所有引文只能引用索引里真实存在的 id**。锚点 kind 与它能支撑什么（`pdfmini.py` 没有命令行入口，只被 `pg_index.py` import；下表就是它的输出被索引后的形态）：

| anchor kind | locator 形态 | 来自 pdfmini | 可支撑的结论 |
|---|---|---|---|
| `heading` | `p.<页>` | `sections[]` | 章节存在、标题原文（**locator 无 block id，block id 到 `doc.json.structure[].block_id` 取**） |
| `paragraph` | `p.<页> pNN-bMMM` | `paragraphs[]` | 正文句子引文（**首选引文来源**） |
| `figure` / `table` | `p.<页> pNN-bMMM` | `captions[]` | 图注 / 表题注原文 |
| `table-row` | `t.<页> row <n>` | `tables[].cells` | 单元格文本（locator 用**页号不是表号**：同页多表时必须同时写表的 anchor block id） |
| `equation` | `p.<页> eq(<编号>)` | `equations[]` | 公式编号 + 公式原文 |
| `footnote` | `p.<页> footnote pNN-bMMM` | `footnotes[]` | 脚注、资助、版权行 |

题注（caption）在索引里落成 **`figure`** 与 **`table`** 两个 kind——pdfmini 用 caption 的 `kind` 字段区分"图注/表注"，索引照搬。所以查图注用 `--grep` 或直接看 `doc.json.captions[]`，不要去找叫 `caption` 的锚点。

**block 的概念**：`pNN-bMMM` = 第 N 页的第 MMM 个原子块，是 `doc.json` / `blocks.jsonl` 的定位单位；anchor 是 block 的可索引投影。所以"每个结构单元带页码与 block id"落地为：`page` + `block_id`（PDF 块）+ `anchor_id`（索引锚点）三者同时给出。

**单元格文本的兜底**：`table-row` 锚点是否存在，取决于 `pg_index.py` 能否从 `tables[].cells` 取到网格（本包已修好；若你在别的环境里看到表存在但没有 `table-row` 锚点，说明那一版只读了行数）。此时不要编造 locator——直接引用 `doc.json.tables[].cells` 的二维数组 + 表的 `anchor`（block id）作为定位，并在 `parse_report.md` 里写明"表格行文本取自 doc.json，索引层无 table-row 锚点"。

若 build 打印 `WARN`（无文字层页、字体无 Unicode 映射、图形区域无文本层），把这些页号直接搬进 `uncertainties`，**不要**在正文里"补"它们的内容。

## 2. 调 pdfmini 出 `doc.json` + `blocks.jsonl`（唯一的机械抽取步）

`pdfmini.py` 是纯标准库 PDF 抽取后端（列感知阅读顺序、章节层级、表格行列、公式编号、图注、脚注、页内 block id），只提供 `parse(path)` 接口、**没有命令行入口**。所以用下面这段"只搬结构、不做判断"的胶水调用它：把**附录 A 的代码块原样**写入 `/app/work/docgen.py`（不含 Markdown 围栏），然后

```sh
python3 /app/work/docgen.py <PDF 路径> /app/work /app/work/index.json
```

它在 `/app/work` 下生成 `doc.json` 与 `blocks.jsonl`，并向 stdout 打印 `PARSE_REPORT FACTS`（实测事实，直接进报告）与 `REVIEW QUEUE`（必须逐条处置的复核清单）。

产物语义：

| 产物 | 内容 | 谁写 |
|---|---|---|
| `doc.json` | `layout`（列数/中缝/依据/逐页投票）、`structure`（章节树，含 block_id）、`front_matter`、`tables`/`equations`/`captions`/`footnotes`、`pages_inventory`、`missing`、`review_queue`、`coverage`、`stats` | docgen 初稿，**第 3–6 步由你补判断** |
| `blocks.jsonl` | 一行一块：`order`（= 阅读顺序）、`page`、`block_id`、`kind`、`bbox`、`chars`、`anchor_id`、`text` | docgen |
| `parse_report.md` | 版式判断、覆盖率、未解析区域、修正记录、耗时 | **你写**（不要用生成器凑） |

## 3. 判断版式（机械证据 + 你的结论）

`doc.json.layout` 已经给了**证据**，不是结论：

- `basis`：中缝位置、在几页上复现、这些页的正文块有多窄——三个数字同时支持才算双栏。
- `two_column_pages`：逐页投票通过的页；`per_page` 是原始投票。
- `reading_order`：`blocks.jsonl` 的行序（左栏自上而下，再右栏，逐页）。
- `column_order_violations`：正文块里"右栏后又出现左栏"的次数（**串栏的机械指标**）；`block_seq_regressions`：同页 block 序号倒退次数。

版式判断还包括另外三件必须写进报告的事（都在 `doc.json` 里，别靠感觉）：

- **有无文字层 / 扫描页**：`pages_inventory[].has_text_layer`、`degradation`（`text-layer` / `garbled` / `ocr-failed` / `reported-missing`）、`coverage.pages_no_text_layer[]`。
- **页宽与正文字号**：`stats.page_width_pt`、`stats.body_font_size`（判断"这页为什么像单栏"的依据）。
- **页眉页脚与栏间边注**：`furniture_removed` 列出被剔除的重复文本，报告里要点名它们没混进正文。

要求：

1. 在 `parse_report.md` 写一句结论 + 抄三个数字（例：`gutter ~278 pt on 11/12 text pages; 100% of their prose < 0.55 page width → 双栏`）。
2. 若 `layout.columns` 与你的视觉判断不一致（例如单栏期刊的中缝误报），改 `doc.json.layout.columns` 并写 `layout.override_reason`，**同时**把这个分歧写进 `uncertainties`。不许只改数不写理由。
3. `column_order_violations > 0`：把 `violation_block_ids` 逐条查一遍——若确实是公式碎片/图注错位，写清"已核，属公式区碎片，不影响正文顺序"；若是正文串栏，必须修（在 `blocks.jsonl` 调整顺序并在 `parse_report.md` 记 change record）；实在修不了降 `status: partial`。

## 4. 重建章节树

`doc.json.structure` 是 pdfmini 的层级猜测，必须复核：

| 检查 | 机械信号 | 处置 |
|---|---|---|
| S1 标题被折行/双标题粘连 | `review_queue` 里 `S1` | 拆成两个节点，各自带 `block_id` 与 `page`，写 `structure_fixes[]` |
| S2 重复标题 | `S2` | 说明是跨页续排还是重复页眉，保留一个并记录 |
| S3 层级跳级 | `S3` | 按编号（`I. / A. / 1.` 或 `1 / 1.1`）重定 `level` |
| S4 无标题 | `S4` | 扫描件或无标题版式：改用索引 `--section` 为空的事实 + `pages_inventory`，把"章节树不可得"写进 `uncertainties` |

每条修正写成 `{"block_id": "...", "action": "split|relevel|merge", "from": "...", "to": "...", "reason": "..."}` 进 `doc.json.structure_fixes`。**没有 block id 的修正视为未发生。**

## 5. 表格：行列 + 单元格文本 + 是否真的是表

1. 对 `doc.json.tables[]` 每张表，先判 `review_queue` 的 `T1`（网格是 `inferred`，且单元格里出现 `= < > ln sum exp`、`\u0000` 等公式残留）——这类"表"多半是双栏排版里对齐的**公式区**。
2. 处置三选一并写进 `doc.json.tables[].verdict`：`table`（真表）/ `equation-area`（公式区，降级到 `equations` 或仅记 block id）/ `needs-human`（网格不可信）。
3. 真表必须给出 `rows × cols`、每行单元格文本、`grid_method`（`ruled` = 有框线，`inferred` = 靠对齐推断）、`continuation`/`parts`（跨页续表合并信息）、`anchor`（表区所在 block id）。
4. 表题注（`kind: table` 的 caption）与表体可能不相邻（题注在页首、表在页中）：用题注的 `block_id` + 表的 `anchor` 成对记录，**不要**把不相关的表挂到题注上。

## 6. 公式、图注、脚注：单独列，不混进正文

- **公式**：`doc.json.equations[]` 只含 pdfmini 认出的**带编号**公式（`number`/`page`/`block_id`/`text`）。`coverage.formula_blocks_unnumbered` 是未被编号的公式块数——它们没有锚点，只在 `doc.json` 以 block id 存在，**不可作为引文来源**。`number: "missing"` 表示行内公式没有编号，不是缺失。
- **图注/表注**：`captions[]` 带 `kind: figure|table`。`C1`（正文句"Fig. N shows …"被误判为题注）必须降级为正文；`C2`（无 `Fig./Table/图/表` 标签）需人工确认。图**内部**的文字与数值一律不可读 → `uncertainties`。
- **脚注**：`footnotes[]` 是"小字号 + 页底"的启发式结果；`F1`（>400 字符）多为正文误判，要降级。资助号、版权行、作者单位脚注都算脚注覆盖，别丢。

## 7. 覆盖率与未解析区域

`doc.json.coverage` 全部是实测计数，直接进 `result.json.coverage` 和 `parse_report.md`：

```
pages_total / pages_with_text_layer / pages_no_text_layer / pages_garbled
blocks / block_kinds / text_blocks / text_blocks_with_anchor / noise_blocks
sections / tables_detected / tables_with_grid / equations_numbered
formula_blocks / formula_blocks_unnumbered / captions / footnotes / references_count
chars_text_layer / unresolved_regions / column_order_violations / block_seq_regressions
```

`noise_blocks`（≤3 字符的公式/字形残块）与 `text_blocks_with_anchor` 的差额必须在报告里解释：前者不可作为正文引文，后者是无索引锚点的前置区/参考文献块。

`missing[]` + `review_queue` 里未决项 → `result.json.uncertainties`，每条写 `{where, issue, handling}`；`where` 用 `p.<页> <block_id>`，`handling` 写你实际怎么处置（降级/标 missing/待人工），不写"暂无"。

## 8. `result.json` 字段语义（以 `case.json` 的 required_fields 为准）

| 字段（契约名以 case 为准） | 内容 | 判定 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 有未决 `uncertainties` 阻塞任务时不许 `complete` |
| `document` 或 `doc` | 标题、作者、单位、摘要、**pages / columns / sections_count / tables / equations / references** 等实测统计 | 数字来自 `doc.json.coverage`，不得估算 |
| `sections` | 章节树拍平：`level` / `title` / `page` / `block_id` / `anchor_id` / `parent` | 顺序与 `structure` 一致，1-based |
| `tables` | `index` / `page` / `rows` / `cols` / `grid_method` / `verdict` / `anchor` / `cells` | `verdict` 必须存在 |
| `equations` | `number` / `page` / `block_id` / `text` | 编号不丢，`missing` 保留原样 |
| `captions` / `footnotes` | `page` / `block_id` / `kind` / `text` | 逐字来自材料 |
| `blocks` 或 `block_stats` | 块计数与 `blocks.jsonl` 路径 | 指向真实文件 |
| `anchors` | 你**实际引用**的锚点 `{id, locator, quote}` | 不堆全量索引 |
| `coverage` | 第 7 节那张表的实测值 | 数字可复算 |
| `artifacts` | `doc.json` / `blocks.jsonl` / `parse_report.md` 的路径 | 文件真实存在 |
| `uncertainties` | 第 7 节 | `where` 可定位 |

字段名若与上表不同（如 `document_structure` / `parsed_document`），照契约名填，内容语义不变。

## 9. 交付前双核验（两个都必须绿）

```sh
# 9a. 证据核验：把要写进 result.json 的每条关键结论写成 claims.json
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# 9b. 契约核验：字段齐、case_id 一致、status 与证据相符
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

`claims.json` 最小形状（一条 = 一个可核验命题）：

```json
{"claims": [
  {"id": "c1", "kind": "structure",
   "claim": "材料中含编号为 (9) 的公式。",
   "anchors": [{"anchor_id": "paper-0412", "quote": "(9)"}]},
  {"id": "c2", "kind": "structure",
   "claim": "论文正文说明电池模型由多孔负极、多孔正极、隔膜与电解液构成。",
   "anchors": [{"anchor_id": "paper-0006",
                "quote": "consists of a porous negative electrode"}]}
]}
```

`check` 会逐条报：锚点存在吗、引文是否逐字在该锚点里、命题中的数字是否被引文支撑。**有 FAIL 就改命题或改引文，不许改核验结果。**

**两条实战规则（不做会必 FAIL）**：

1. **定位不进命题**。`claim` 里只写科学内容；`p.4`、`p02-b021`、`TABLE 1` 的行号这类定位一律放 `anchors[].locator` / `result.json` 的字段里。因为核验器会把命题里每个数字都当成断言——写 `第 4 页 p02-b021 的公式 (9)` 会被判 `numbers not supported: 02, 021, 2, 4`。这不是误报，它在替评委问你"页码凭什么算数值结论"。
2. **引文要躲开控制字符**。公式/字形块里常有 `\x19`、`\u0000`（原文的私有字形占位符），手打会丢字符 → `quote not found verbatim`。公式只引编号 `"(9)"`，正文引文取不含控制字符的连续片段。

前置区（题名/作者/单位/摘要，位于首个标题之前）在索引里没有锚点——它们的定位依据是 `blocks.jsonl` 的 `block_id`，因此不要放进 `claims.json`，在 `result.json.document` 里给 `block_id` 并在报告里说明"前置块无索引锚点，定位靠 block id"。

## 10. `parse_report.md`（人读产物，硬要求）

```markdown
# 解析报告：<文件名>
> 状态：complete/partial ｜ 页数：N ｜ 列数：C ｜ 耗时：index X.Xs + parse X.XXs + 复核 X.Xs

## 1. 实测事实（从 PARSE_REPORT FACTS 原样粘贴，不许改数）

## 2. 版式判断
- 结论：双栏/单栏 + 三个数字依据（中缝 x、复现页数、窄正文占比）
- 阅读顺序：block 行序策略；column_order_violations = N（逐条处置见 §4）

## 3. 未解析区域
| 位置 | 现象 | 处置 | 能否人工接管 |
|---|---|---|---|

## 4. 复核队列处置（REVIEW QUEUE 逐条：S1/S2/S3/S4/T1/T2/C1/C2/F1/L1/L2/L3/N1）
| 代码 | 位置 | 现象 | 决定 | block id |

## 5. 覆盖率与修正记录
- coverage 表（第 7 节字段全列）
- structure_fixes：N 条（逐条列 block_id）
- change records：改了什么、为什么、影响哪条结论

## 6. 已知限制
```

## 11. 预算与失败处理

预算：**64 次模型请求 / 900 秒 / 单次回复 16k tokens**。

- **先粗后细**：索引 → docgen → 版式与章节 → 表格 verdict → 覆盖率 → 报告。每步落盘，别憋到最后。
- 每页只读需要的：`pg_index.py show --section` / `--grep` / `--limit`；`blocks.jsonl` 用 `head`/grep 采样，不要整份打印（1100 块 ≈ 数万 token）。
- `docgen.py` 在本机 12 页 IEEE 论文上 0.6 s；156 页扫描件 0.9 s。超长文档（>200 页）先 `--max_pages` 思路分页处理并在报告里写明只处理了前 N 页。

| 情况 | 识别 | 处置 |
|---|---|---|
| 无文字层/扫描页 | `pages_inventory[].has_text_layer=false`、`L2` | 该页文字一律 `missing`；`status: partial`；报告写明需 OCR/人工与页号 |
| 字体乱码（无 ToUnicode） | `degradation=garbled`、`L3` | 同上，不猜字符 |
| 加密 PDF | `pg_index.py build` 打印 `pdf parse failed` / `WARN` | `status: blocked`，写 `uncertainties` 说明加密、需要密码/解密件，给出人工接管位置 |
| 材料不是 PDF（md/json/JATS/DOCX） | `ls /input`、`sources[].kind` | `doc.json` 的 `layout` 填 `"not_applicable"`（无版式），章节树取 md 标题/JSON 字段路径；在报告里说明"无 PDF 版式信息"，其余流程照跑 |
| 图内信息不可读 | `missing[].item == "figure text"` | 登记 `uncertainties`；不得从图里"读出"数字 |
| 多份 PDF | `ls /input` 有多个 | 逐份跑 docgen，`doc.json` 各存一份，`result.json` 里按材料分组；不要合并成一个 doc |
| 超时/请求耗尽 | 步骤未完成 | 先落 `status: partial` 的 `result.json`，报告写明停在哪一步、哪份材料 |

## 12. 最小示例（示意，非正式答案）

合成材料 `demo.pdf`（2 页、双栏、1 表 1 公式）：

```sh
python3 scripts/pg_index.py build input --out work/index.json
# indexed 1 sources -> 42 anchors (work/index.json)
python3 scripts/pg_contract.py scaffold input/case.json --out out/result.json
# scaffolded out/result.json: 8 required fields (6 created now)
python3 /app/work/docgen.py input/demo.pdf work work/index.json
# - layout: 2 column(s); gutter ~150 pt recurs on 2/2 text pages, 100% of their prose ...
# - reading order: 42 blocks; column-order violations 0; block-seq regressions 0
# - sections 2 | tables detected 1 (grid >=2x2: 1) | numbered equations 1 of 3 formula blocks
# REVIEW QUEUE (1 items): [C1] p.2 p02-b007 caption candidate is a body sentence ...
python3 scripts/pg_evidence.py check work/claims.json work/index.json
# evidence: 2/2 fully anchored (0 hard failures, 0 number gaps)
python3 scripts/pg_contract.py verify input/case.json out/result.json
# contract: PASS
```

示例数字是演示用的；正式案例一律用实际材料实测值。

## 附录 A：docgen.py 全文（Step 2 用，原样写入 `/app/work/docgen.py`）

```python
import collections
import json
import os
import re
import sys
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

for _p in (os.path.join(os.getcwd(), "scripts"), os.getcwd(),
           os.path.join(os.environ.get("SKILL_DIR", ""), "scripts"),
           "/skills/weekly-skill/scripts",
           os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts")):
    if _p and os.path.exists(os.path.join(_p, "pdfmini.py")):
        sys.path.insert(0, _p)
        break
try:
    import pdfmini
except ImportError:
    sys.exit("cannot import pdfmini: run this from the Skill directory (it reads scripts/pdfmini.py) "
             "or set SKILL_DIR to the Skill directory")

PDF, OUTDIR = sys.argv[1], sys.argv[2]
INDEX = sys.argv[3] if len(sys.argv) > 3 else ""
os.makedirs(OUTDIR, exist_ok=True)
T0 = time.time()
doc = pdfmini.parse(PDF)
T_PARSE = time.time() - T0
pdf = pdfmini.PDF(PDF)
pages = pdf.pages()
W = float(doc["source"]["page_width"] or 612.0)


def norm(text):
    return " ".join((text or "").split())


# ---------- 1. layout vote: a gutter only counts when it recurs ----------
votes = []
for i in range(len(pages)):
    try:
        spans = pdfmini.extract_spans(pdf, pages[i])
    except Exception:
        spans = []
    g = pdfmini.page_gutters(spans, W)
    votes.append({"page": i + 1, "spans": len(spans),
                  "gutter": round(g[0][0] + 1.0, 1) if g else None})
usable = [v for v in votes if v["spans"] >= 8]
bucket = collections.Counter(int(v["gutter"] // 4) * 4 for v in usable if v["gutter"])
dominant, columns, basis = None, 1, "single-column (no recurring gutter)"
two_col_pages = set()
if bucket:
    gx, cnt = bucket.most_common(1)[0]
    cand = gx + 2.0
    need = max(3, int(0.45 * len(usable)))
    centred = 0.28 * W <= cand <= 0.72 * W
    pages_hit = {v["page"] for v in usable if v["gutter"] and abs(v["gutter"] - cand) <= 4}
    prose = [b for b in (doc.get("blocks") or [])
             if b["page"] in pages_hit and b["kind"] in ("text", "reference")
             and b["bbox"][2] - b["bbox"][0] >= 0.15 * W]
    narrow = sum(1 for b in prose if b["bbox"][2] - b["bbox"][0] < 0.55 * W)
    share = (narrow / len(prose)) if prose else 0.0
    if cnt >= need and centred and share >= 0.6:
        dominant, columns = cand, 2
        two_col_pages = pages_hit
        basis = ("gutter ~%d pt recurs on %d/%d text pages, %d%% of their prose is narrower than "
                 "0.55 page width: two-column" % (dominant, cnt, len(usable), int(share * 100)))
    else:
        why = []
        if cnt < need:
            why.append("gutter recurs on only %d/%d text pages" % (cnt, len(usable)))
        if not centred:
            why.append("candidate x=%d pt is off-centre (%.0f%% of width)" % (cand, 100.0 * cand / W))
        if share < 0.6:
            why.append("only %d%% of prose on those pages is narrow" % int(share * 100))
        basis = "single-column (%s)" % "; ".join(why)

# ---------- 2. reading order + column purity on two-column pages only ----------
full_text, excerpt = {}, {}
for p in doc.get("paragraphs") or []:
    full_text[p["block_id"]] = p["text"]
for c in doc.get("captions") or []:
    full_text.setdefault(c["block_id"], c["text"])
for f in doc.get("footnotes") or []:
    full_text.setdefault(f["block_id"], f["text"])
for e in doc.get("equations") or []:
    full_text.setdefault(e["block_id"], e["text"])

blocks = doc.get("blocks") or []
violations, seq_bad, prev_seq = [], 0, {}
for b in blocks:
    m = re.match(r"p(\d+)-b(\d+)", b["block_id"])
    if m:
        pg, seq = int(m.group(1)), int(m.group(2))
        if pg in prev_seq and seq <= prev_seq[pg]:
            seq_bad += 1
        prev_seq[pg] = seq
if dominant:
    last_side = {}
    for b in blocks:
        if b["page"] not in two_col_pages or b["kind"] not in ("text", "heading", "caption", "reference"):
            continue
        x0, _, x1, _ = b["bbox"]
        if x1 - x0 > 0.62 * W:
            continue                                   # full-width element: spans both columns
        if x1 - x0 < 0.15 * W:
            continue                                   # formula / glyph fragment, not prose
        side = "L" if (x0 + x1) / 2 < dominant else "R"
        if side == "L" and last_side.get(b["page"]) == "R":
            violations.append(b["block_id"])
        last_side[b["page"]] = side

# ---------- 3. join index anchors (by block id, else by identical text) ----------
anchor_of, anchor_by_text = {}, {}
if INDEX and os.path.exists(INDEX):
    for a in json.load(open(INDEX, encoding="utf-8"))["anchors"]:
        m = re.search(r"(p\d+-b\d+)", a["locator"])
        if m:
            anchor_of.setdefault(m.group(1), a["id"])
        anchor_by_text.setdefault(norm(a["text"]).lower(), a["id"])

rows, noise = [], 0
for i, b in enumerate(blocks, start=1):
    has_full = b["block_id"] in full_text
    txt = full_text[b["block_id"]] if has_full else b["text"]
    aid = anchor_of.get(b["block_id"]) or anchor_by_text.get(norm(txt).lower())
    key = anchor_of.get(b["block_id"]) or anchor_by_text.get(norm(txt).lower())
    if b["chars"] <= 3:
        noise += 1
    rows.append({"order": i, "block_id": b["block_id"], "page": b["page"], "kind": b["kind"],
                 "source": b["source"], "bbox": b["bbox"], "chars": b["chars"],
                 "anchor_id": aid, "anchor_via": "block-id" if anchor_of.get(b["block_id"]) else
                 ("text-match" if key else None),
                 "text_complete": has_full or b["chars"] <= 400,
                 "noise": b["chars"] <= 3, "text": txt})
with open(os.path.join(OUTDIR, "blocks.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
    for r in rows:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")

# ---------- 4. structure tree + review queue ----------
secs = doc.get("sections") or []
tree, stack = [], []
EMBED = re.compile(r"^(?:[IVXLC]+\.|\d+\.?)\s+\S.*?\s(?:[A-Z]\.|\d+\.\d+)\s+\S")
for s in secs:
    node = {"level": s.get("level"), "title": s.get("title"), "page": s.get("page"),
            "block_id": s.get("block_id"), "children": []}
    while stack and (stack[-1]["level"] or 1) >= (node["level"] or 1):
        stack.pop()
    node["path"] = " > ".join([x["title"][:40] for x in stack] + [node["title"][:40]])
    (stack[-1]["children"] if stack else tree).append(node)
    stack.append(node)

queue = []
for s in secs:
    if EMBED.search(s["title"] or ""):
        queue.append({"code": "S1", "where": "%s p.%s" % (s["block_id"], s["page"]),
                      "issue": "heading carries a second label inside one string: two headings were "
                               "fused (wrap-merge) and must be split with their own block ids",
                      "evidence": (s["title"] or "")[:90], "decision": None})
lv = [s.get("level") or 1 for s in secs]
for a, b in zip(lv, lv[1:]):
    if b - a > 1:
        queue.append({"code": "S3", "where": "level %d -> %d" % (a, b),
                      "issue": "section level jumps by more than one", "evidence": "", "decision": None})
dup = collections.Counter(norm((s.get("title") or "")).lower() for s in secs)
for t, n in dup.items():
    if n > 1:
        queue.append({"code": "S2", "where": t[:60], "issue": "duplicate heading title x%d" % n,
                      "evidence": t[:60], "decision": None})
if not secs:
    queue.append({"code": "S4", "where": "whole document", "issue": "no heading detected: scanned or "
                  "unusual typography; build the tree from the index instead",
                  "evidence": "sections=0", "decision": None})

SUSPICIOUS = re.compile(r"[=<>≤≥^]|\bln\b|\bsum\b|\u0000|\x19|\bexp\b")
for t in doc.get("tables") or []:
    flat = " ".join(str(c) for row in (t.get("cells") or []) for c in row)
    hit = SUSPICIOUS.findall(flat)[:6]
    if t.get("grid_method") == "inferred" and hit:
        queue.append({"code": "T1", "where": "table#%s p.%s anchor %s" % (t["index"], t["page"], t.get("anchor")),
                      "issue": "inferred grid whose cells look like formula rows: probably an equation "
                               "area, not a table; demote instead of delivering it as a table",
                      "evidence": "operators %s in %r" % (hit, flat[:60]), "decision": None})
    if (t.get("rows") or 0) < 2 or (t.get("cols") or 0) < 2:
        queue.append({"code": "T2", "where": "table#%s p.%s" % (t["index"], t["page"]),
                      "issue": "fewer than 2 rows or columns", "evidence": str(t.get("rows")),
                      "decision": None})

CAP_VERB = re.compile(r"^(?:fig(?:ure)?\.?)\s*\.?\s*[0-9]+\s+(?:shows?|illustrates?|depicts?|presents?|lists?)",
                      re.I)
CAP_OK = re.compile(r"^(?:fig(?:ure)?\.?|tab(?:le)?\.?|图|表)\s*\.?\s*[0-9IVX]+", re.I)
for c in doc.get("captions") or []:
    txt = (c.get("text") or "").strip()
    if CAP_VERB.match(txt):
        queue.append({"code": "C1", "where": "p.%s %s" % (c["page"], c["block_id"]),
                      "issue": "caption candidate is a body sentence ('Fig. N shows ...'), not a label: "
                               "demote it to body text",
                      "evidence": txt[:80], "decision": None})
    elif not CAP_OK.match(txt):
        queue.append({"code": "C2", "where": "p.%s %s" % (c["page"], c["block_id"]),
                      "issue": "caption candidate carries no figure/table label", "evidence": txt[:80],
                      "decision": None})
for f in doc.get("footnotes") or []:
    if len(f.get("text") or "") > 400:
        queue.append({"code": "F1", "where": "p.%s %s" % (f["page"], f["block_id"]),
                      "issue": "small-type block longer than 400 chars: probably body text",
                      "evidence": (f.get("text") or "")[:80], "decision": None})

inv = doc.get("pages_inventory") or []
no_layer = [p["page"] for p in inv if not p.get("has_text_layer")]
garbled = [p["page"] for p in inv if p.get("degradation") == "garbled"]
if no_layer:
    queue.append({"code": "L2", "where": "pages %s" % no_layer,
                  "issue": "no text layer: OCR or visual check required, content must not be guessed",
                  "evidence": "has_text_layer=false", "decision": None})
if garbled:
    queue.append({"code": "L3", "where": "pages %s" % garbled,
                  "issue": "font lacks a Unicode map (glyph noise); page reported as missing",
                  "evidence": "degradation=garbled", "decision": None})
if columns == 2 and any(v["gutter"] is None for v in usable):
    queue.append({"code": "L1", "where": "pages %s" % sorted({v["page"] for v in usable if not v["gutter"]}),
                  "issue": "text page without a gutter inside a two-column document (title page / "
                           "full-width figure): verify it is not two mis-ordered columns",
                  "evidence": "%d of %d text pages" % (sum(1 for v in usable if not v["gutter"]), len(usable)),
                  "decision": None})
big = [r for r in rows if r["kind"] == "text" and r["chars"] <= 3]
if big:
    queue.append({"code": "N1", "where": "%d short fragments (e.g. %s)" % (len(big), ", ".join(
        repr(r["text"][:8]) for r in big[:4])),
                  "issue": "equation/glyph residue blocks of <=3 chars: noise, never cite them as prose",
                  "evidence": "first block %s p.%s" % (big[0]["block_id"], big[0]["page"]), "decision": None})

first_head = next((i for i, b in enumerate(blocks) if b["kind"] == "heading"), len(blocks))
front = [{"block_id": b["block_id"], "page": b["page"], "kind": b["kind"],
          "text": norm(full_text.get(b["block_id"], b["text"]))[:600]}
         for b in blocks[:first_head] if b["kind"] in ("text", "heading") and b["chars"] > 3][:14]

kinds = collections.Counter(b["kind"] for b in blocks)
formulaish = kinds.get("equation", 0) + kinds.get("formula", 0)
covered = {"pages_total": len(pages), "pages_with_text_layer": len(pages) - len(no_layer),
           "pages_no_text_layer": no_layer, "pages_garbled": garbled,
           "blocks": len(blocks), "block_kinds": dict(kinds),
           "text_blocks_with_anchor": sum(1 for r in rows if r["kind"] == "text" and r["anchor_id"]),
           "text_blocks": kinds.get("text", 0), "noise_blocks": noise,
           "sections": len(secs), "tables_detected": len(doc.get("tables") or []),
           "tables_with_grid": sum(1 for t in doc.get("tables") or [] if (t.get("rows") or 0) >= 2),
           "equations_numbered": len(doc.get("equations") or []),
           "formula_blocks": formulaish, "formula_blocks_unnumbered": max(0, formulaish - len(doc.get("equations") or [])),
           "captions": len(doc.get("captions") or []), "footnotes": len(doc.get("footnotes") or []),
           "references_count": doc.get("references_count"),
           "chars_text_layer": sum(p.get("chars") or 0 for p in inv),
           "unresolved_regions": len(doc.get("missing") or []),
           "column_order_violations": len(violations), "block_seq_regressions": seq_bad}

out = {"source": doc.get("source"),
       "layout": {"columns": columns, "dominant_gutter_pt": dominant, "basis": basis,
                  "two_column_pages": sorted(two_col_pages), "per_page": votes,
                  "reading_order": "line %d of blocks.jsonl = read order: left column top->bottom, "
                                   "then right column, page by page",
                  "column_order_violations": len(violations),
                  "violation_block_ids": violations[:10],
                  "block_seq_regressions": seq_bad},
       "structure": tree, "front_matter": front,
       "tables": doc.get("tables") or [], "equations": doc.get("equations") or [],
       "captions": doc.get("captions") or [], "footnotes": doc.get("footnotes") or [],
       "furniture_removed": (doc.get("furniture") or {}).get("removed"),
       "missing": doc.get("missing") or [], "pages_inventory": inv,
       "review_queue": queue, "coverage": covered,
       "stats": {"parse_seconds": round(T_PARSE, 2), "total_seconds": round(time.time() - T0, 2),
                 "page_width_pt": round(W, 1), "body_font_size": doc["source"].get("body_font_size"),
                 "engine": "pdfmini.py (stdlib only)"}}
json.dump(out, open(os.path.join(OUTDIR, "doc.json"), "w", encoding="utf-8", newline="\n"),
          ensure_ascii=False, indent=1)

print("PARSE_REPORT FACTS (measured here; paste into parse_report.md section 1)")
print("- file: %s | pages: %d | page width: %.1f pt | body font: %s pt"
      % (os.path.basename(PDF), len(pages), W, doc["source"].get("body_font_size")))
print("- layout: %d column(s); %s" % (columns, basis))
print("- reading order: %d blocks; column-order violations %d; block-seq regressions %d"
      % (len(blocks), len(violations), seq_bad))
print("- blocks by kind: %s" % dict(kinds))
print("- sections %d | tables detected %d (grid >=2x2: %d) | numbered equations %d of %d formula blocks | "
      "captions %d | footnotes %d | references %s"
      % (len(secs), covered["tables_detected"], covered["tables_with_grid"], covered["equations_numbered"],
         formulaish, covered["captions"], covered["footnotes"], covered["references_count"]))
print("- text layer %d/%d pages | chars %d | unresolved regions %d | noise blocks (<=3 chars) %d"
      % (covered["pages_with_text_layer"], covered["pages_total"], covered["chars_text_layer"],
         covered["unresolved_regions"], noise))
print("- anchors joined: %s" % (
    "%d/%d text blocks" % (covered["text_blocks_with_anchor"], covered["text_blocks"])
    if anchor_by_text else "not attempted (no index path given)"))
print("- elapsed: parse %.2fs, this step %.2fs" % (T_PARSE, time.time() - T0))
print("\nREVIEW QUEUE (%d items; each needs a decision recorded in doc.json.review_queue + "
      "parse_report.md section 3)" % len(queue))
for q in queue:
    print("  [%s] %-44s %s" % (q["code"], str(q["where"])[:44], q["issue"][:76]))
print("\nwrote doc.json + blocks.jsonl into %s" % OUTDIR)
```
