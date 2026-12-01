---
name: citation-reconcile-ledger
description: Manage a manuscript's citations as a checkable ledger — parse in-text markers ([n], (Author, year), \cite{}) and the reference list, merge duplicate records on explicit identity keys, renumber once from first-appearance order, verify body-to-list consistency in both directions (dangling cites, uncited entries, broken or duplicated numbers), normalise to GB/T 7714-2015 or APA, and emit an editable manuscript plus machine-readable decision records with an anchor and a verbatim quote behind every judgement. Use for citation insertion, renumbering, reference deduplication, style conversion, or body-vs-bibliography consistency checks.
---

# 参考文献与引用管理：身份 → 归并 → 一次重编号 → 双向核验

这个 Skill 不替你"生成参考文献"，它把引用管理拆成一条**可机械核验的工序**：先给每条文献一个不随编号漂移的身份，再把正文标记与条目对齐，然后由身份**一次性**派生新编号，最后把每一处判断写成带 anchor 与原文引文的记录，交给两个脚本核验。评委最容易扣分的地方不是"格式好不好看"，而是"这条结论你能不能指回材料"——所以本文件里所有涉及材料的陈述都要求 `anchor_id + quote`。

三条铁律（全程适用）：

1. **骨架跟着材料走**：条目字段、标记形式、目标规范，一律以 `/input` 下的真实材料与 `task.md` 为准；材料没写的字段不许按"通常做法"补。
2. **每条结论挂 anchor + 引文**：每个缺陷（悬空引用、未引用条目、编号断裂）、每次合并决定、每处编号改动，都必须给出 `anchor_id`、人类可读定位（正文行号 / 文献表条目位置）与一段**逐字**原文片段。
3. **读不出就写 `uncertainties`，不许编**：DOI 缺失、页码缺失、刊名缩写、`[9]` 无对应条目、PDF 打不开——全部记下来，`status` 相应降级，不用猜测填空。

## 0. 先读契约，再动笔

```sh
cat /input/case.json; cat /input/task.md; ls -la /input
cd /skills/weekly-skill            # 评测环境的 Skill 根目录；不确定当前目录时脚本用绝对路径
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`case.json` 的 `output_contract.required_fields` 是硬契约：字段名与层级照抄。`scaffold` 只做三件事——抄 `case_id`、写一个诚实的 `status`、把每个必填字段建成空容器，并生成 `/app/output/result-checklist.md`。**先 scaffold 再填内容**，这样不会漏字段；它不带 `--force` 时保留已有内容、只补缺字段，带 `--force` 会重建骨架（已完成的内容会被覆盖，慎用）。

任务要求的目标规范（GB/T 7714—2015 / 指定 APA 版本 / 顺序编码制 / 著者—出版年制）从 `task.md` 读，读不出就写进 `uncertainties` 并在 `consistency_report.style_target` 里注明"task 未指定，按 XX 处理"。

## 1. 建索引：把材料变成可引用的锚点

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
python3 scripts/pg_index.py show /app/work/index.json --limit 40
python3 scripts/pg_index.py show /app/work/index.json --grep "Doyle"
python3 scripts/pg_index.py show /app/work/index.json --source manuscript --section 参考文献
```

- 每个锚点有稳定 `id`（如 `manuscript-0011`）、`kind`、`locator`（`lines 21-28` / `p.3 p03-b012` / `t.2 row 5`）与 `text`。
- Markdown / 文本材料按**行号**定位，正文一段一个锚点；文献表常常整张表被合成**一个**锚点，所以要按段内条目位置再细分（见第 2 步）。
- PDF 走 `pdfmini.py`（纯标准库）。**中文 PDF 常见 Identity-H CID 字体且无 ToUnicode**，索引会给 `WARN pdf missing content ...: unmappable text ... 该页使用 Identity-H CID 字体且无 ToUnicode，无法还原 Unicode`，某些页只解出页眉/标题；扫描件会 `WARN ... has no text layer`。这不是失败，是边界——只能引用已解出的锚点，其余写进 `uncertainties`。若 `build` 报告某文件 `failed`，记录下来并改用其他材料，别凭文件名猜内容。
- `build` 只跳过 `case.json` / `task.md` / `result.json` / `index.json`：**不要把索引文件或自己的中间产物写进 `/input`**，否则会被当成材料再索引一遍。

## 2. 抽两份清单：正文标记与文献表条目

### 2a. 正文引用标记

逐段扫描，把每一处标记记成一条（`markers[]`）：

| 标记形态 | 例子 | 记录要点 |
|---|---|---|
| 数字方括号 | `[1]` `[3,4]` `[1-3]` `[1][2]` | 展开成单个编号；范围 `[1-3]` 展开为 1,2,3 并在 `raw` 保留原文 |
| 上标 / 脚注 | `^[1]` `[1]^` 脚注 `†` | 记 `form: "superscript"` 或 `"footnote"` |
| 著者—出版年 | `(Author, 2020)` `(Author et al., 2020)` `Author 等（2020）` | 记 `author_key`、`year`、可选后缀 `2020a` |
| 叙述式 | `Author (2020) found ...` | 记 `narrative: true`，位置在主语后而非句末 |
| LaTeX | `\cite{key}` `\citep{key}` `\citet{key}` | 记 `key`，与 `.bib` 的 key 对齐 |

每条记录：`marker_id`（`M01…`）、`raw`、`numbers`/`keys`、`anchor_id`、`locator`、`sentence`（所在整句）、`placement`（`sentence_end` / `mid_sentence` / `paragraph_end` / `caption` / `footnote`）、`anchor_entry`（指向哪个 `entry_id` 或 `null`）。

### 2b. 文献表条目

对文献表所在锚点按条目边界切分，得到 `E01…En`，每条记：`entry_id`、`original_number`（若编号制）、`anchor_id`、`locator`（如 `lines 21-28 第 6 条`）、`raw_text`、以及解析出的字段（作者 / 题名 / 文献类型标识 `[J]`/`[M]`/`[C]`/`[D]`/`[EB/OL]` / 载体 / 年 / 卷 / 期 / 页 / DOI / 语言）。

**编号不是身份**：`original_number` 只是"这一条现在写成第几号"。合并与重排之后它会变，所有下游判断只认 `entry_id` 与身份键。

## 3. 给每条文献一个稳定身份

按优先级算身份键，命中即停：

1. **`doi`**：去 `https://doi.org/`、`doi:` 前缀，转小写，去尾部标点。两条 DOI 相同 → 同一文献（最高置信）。
2. **`title_key`**：题名小写、去标点与多余空格、全角转半角、保留副标题。两条 `title_key` 完全相同 → 同一文献。
3. **`cite_key3`**：`第一作者姓（小写，去点号）+ 年份 + 载体 + 卷(期):页`。四项全同 → 同一文献。
4. 以上都不命中 → 各自独立。

只作为**候选**、不能单独作为合并依据的现象（写进 `dedupe_groups[].candidate_only`）：题名高度相似但不完全相同、同一作者同一年有两篇、同一综述被多篇引用、中文题名与英文题名并存。

## 4. 归并与误合并防护

决策只允许三种：`merge`（合并为一条）、`keep_separate`（确认为不同文献）、`version_pair`（同一作品的不同版本，如预印本与正式版、期刊版与会议版）。

- `merge` 必须写 `basis`：命中了哪一条硬键（可多条），并给出 `canonical_id` 与 `dropped_ids`。
- `version_pair` **不得静默合并**：两个版本的 DOI / 载体 / 年要同时保留，正文标记指向 canonical，另一版本记在 `secondary_ids`，并在 `uncertainties` 说明"引用应指向哪一版需作者确认"。
- `keep_separate` 也要写 `basis`（例如"同姓不同名：Li M 与 Li Ming"、"同作者不同年"、"主题相近但载体与页码不同"）。

误合并自查清单（每条都要过一遍）：

| 陷阱 | 判据 |
|---|---|
| 同姓不同名 | 比较名的缩写或全名，`Li M` ≠ `Li Ming` |
| 同作者同年两篇 | 必须比对题名与页码，不能只靠作者+年 |
| 中英文题名同一篇 | 用 DOI，或作者+年+卷期页确认；**不能用题名相似度** |
| 预印本 vs 正式版 | 判 `version_pair`，不判 `merge` |
| 综述被引 vs 原始研究 | 题名含 review/survey/综述 ≠ 被引的原始工作 |
| 数据库导出差异 | 缺字段不等于不同文献；字段冲突时以页/DOI 更全的一条为准，并把冲突写进 `conflict` |

输出 `/app/output/dedupe-groups.json`：

```json
{"groups": [{"group_id": "G1", "decision": "merge",
  "members": [{"entry_id": "E02", "original_number": 2}, {"entry_id": "E06", "original_number": 6}],
  "basis": ["title_exact_after_normalization", "first_author_match", "year_match", "volume_issue_pages_match"],
  "anchor_id": "manuscript-0011", "quote": "[6] Doyle M, Fuller T F, Newman J.", "canonical_id": "E02",
  "dropped_ids": ["E06"], "conflict": "none"}]}
```

## 5. 编号连锁更新：一次生成，不手工逐条改

1. **定序**：顺序编码制按正文**首次出现**顺序；著者—出版年制不编号，按作者字母序/拼音序排列并渲染 `(Author, 2020)`。把 `order_basis` 写清楚。
2. **一次映射**：由 `entry_id` 派生 `old → new` 全表（`renumber_map.old_to_new`），正文、文献表、图注、表注、脚注、附录、交叉引用（`见文献[12]`）**全部从这张表派生**。禁止"看到一处改一处"——那必然断链。
3. **连锁面清单**（逐项勾掉，没动过的写 `not_touched_surfaces` 并说明为什么没有）：正文标记 / 文献表序号 / 图注 / 表注 / 脚注 / 附录 / 正文交叉引用（`见表 n`、`见文献[n]`）/ 上标样式。
4. **连续性自检 4 项**：`sequence` 是否 `1..N`、有无 `gaps`（跳号）、有无 `duplicates`（重号）、是否与首次出现顺序一致。四项都写进 `renumber_map.contiguity_check`。

排序与编号分两步做，别混：先归并（第 4 步）→ 再定序 → 再一次性写号。合并会让旧编号出现空洞，空洞必须在这一步闭合。

## 6. 双向一致性核验：七类缺陷码

对每一类都输出 `code / severity / anchor_id / locator / evidence / handling / decision`，并汇总进 `consistency_report`。

| code | 定义 | 检出方法 | 处置 |
|---|---|---|---|
| `DANGLING_CITE` | 正文标记指向不存在的条目或越界编号 | `markers[].numbers ⊄ entries[].original_number` | 保留占位 `[?]` 或 `[?n]`，**不新增条目**，记 `needs_human` |
| `UNCITED_ENTRY` | 条目在文献表中但正文从未引用 | 反向差集（要写"已穷举全部 N 处标记"作为依据） | 从成品文献表移出但保留记录，删除与否交作者决定 |
| `NUMBER_GAP` | 编号不连续（跳号） | 排序后差分 ≠ 1 | 由第 5 步一次性重排闭合 |
| `DUPLICATE_NUMBER` | 两个条目同一编号 | 编号计数 > 1 | 归并或改号，写 `basis` |
| `ORDER_MISMATCH` | 文献表顺序 ≠ 首次出现顺序（顺序编码制） | 两序列比对 | 若目标规范要求按首次出现排序则重排；不确定就写 `note` 留待确认，别擅自改序 |
| `MARKER_STYLE_MIXED` | 同一稿内 `[1]` 与 `(Author, 2020)` 并存、上标与行内并存 | 标记形态计数 | 统一到 task 指定制度；转换后必须重跑第 5、6 步 |
| `CITATION_PLACEMENT` | 标记挂在不承载该断言的句子（段末一句挂多源、图注附近、标题上） | `placement` 字段 + 逐句比对 | 能把标记下移到被支撑句的就下移；下移需判断支撑关系，判不了写 `needs_human` |

**"挂得对"这一条无法完全机械化**：脚本只能告诉你标记在哪、指向谁；"这句是否真的需要文献支撑、这条文献是否真的支撑这句"要靠读原文判断，并把理由写进 `citation_map[].support`。写不出理由的就不要声称"已核验"，写进 `uncertainties`。

## 7. 风格统一（GB/T 7714—2015 / APA）

字段级映射见 `references/style-and-dedupe.md`，规则要点：

- **文献类型标识**必须齐（`[J]` 期刊、`[M]` 专著、`[C]` 论文集、`[D]` 学位论文、`[EB/OL]` 电子资源）。原条目缺标识且类型可从材料判断（有卷期页→期刊）→ 补并记 `style_fix`；判断不了 → 不补，记 `needs_human`。
- **缺字段不补造**：DOI、卷、期、页、出版地缺失，一律留空 + 记 `uncertainties`，**绝不生成 DOI 或页码**。不要在 claim 里写"该文 DOI 为 ..."，除非材料里真有。
- **中英混排**：中文条目用中文标点、英文条目用英文标点；作者间用 `, `；超过 3 位作者按规范用"等"/"et al."；**刊名缩写不擅自展开**（如 `Neural Comput` 保留原样并记 `uncertainties`）。
- 统一是在**不改事实**的前提下统一：只动标点、顺序、标识、大小写规则，不动作者名、年、卷期页。

成品写 `/app/output/bibliography.md`（人读渲染表）与 `result.json` 的 `bibliography`（结构化字段）。

## 8. 结果 JSON 的字段语义

字段以 `case.json` 的 `required_fields` 为准；下表是常见默认字段，仅作语义参考。

| 字段 | 内容 | 判定标准 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 有未决悬空引用、未确认版本对、未核验数值时只能是 `partial` |
| `deliverable` | 可编辑成品的相对路径（如 `manuscript-cited.md`） | 文件真实存在且内容与 `bibliography` 一致 |
| `bibliography` | 归并 + 规范化后的条目数组：`entry_id` / `new_number` / `old_numbers` / 字段 / `rendered` / `anchor_id` | 编号与正文一致；缺字段写 `not_reported` 或空串并进 `uncertainties` |
| `citation_map` | 每处正文标记一条：`marker` / `entry_id` / `old_number` / `new_number` / `where` / `anchor_id` / `locator` / `support` / `match` | `match` 枚举：`matched` / `merged_renumbered` / `renumbered` / `placement_fixed` / `dangling_kept_as_placeholder` |
| `renumber_map` | `order_basis` / `old_to_new` / `removed` / `contiguity_check` / `touched_surfaces` | `old_to_new` 覆盖全部原编号；被删条目映射为 `null` 并写原因 |
| `consistency_report` | `style_target` / `counts` / `defects[]` / `order_check` / `placement_scan` | `defects` 每条带 `code` 与 anchor；`counts` 用实际统计 |
| `dedupe_groups` | 判重组：`members` / `decision` / `basis` / `canonical_id` / `dropped_ids` / `conflict` | 无 `basis` 的 merge 视为无效 |
| `change_log` | 逐条改动：`step` / `action` / `target` / `reason` / `anchor_id` | 每个动作可回溯到具体条目或标记 |
| `uncertainties` | `where` / `issue` / `handling` | 写现象与处置，不写"暂无" |

## 9. 交付前双核验（两条都要绿）

### 9a. 证据核验

先把你打算写进结果的结论写成 `/app/work/claims.json`，再跑：

```sh
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
```

```json
{"claims": [
  {"id": "c1", "kind": "finding",
   "claim": "文献表第 2 条与第 6 条题名与卷期页逐字相同，应合并。",
   "anchors": [{"anchor_id": "manuscript-0011", "quote": "[2] Doyle M, Fuller T F, Newman J. Modeling of galvanostatic charge and discharge"},
               {"anchor_id": "manuscript-0011", "quote": "[6] Doyle M, Fuller T F, Newman J. Modeling of galvanostatic charge and discharge"}]}
]}
```

可选：先用 `python3 scripts/pg_evidence.py draft /app/work/claims.json /app/work/index.json` 让它按关键词给每条 claim 挑两个候选锚点。注意 `draft` 给的 `quote` 是**被选锚点的前 200 字前缀**——它能通过"逐字"检查，却常常与你的命题无关、也不含你要引的数字，所以必须手工换成真正支撑该命题的那一段，别直接交付。中文材料上它多半直接打印 `(no candidate)`（一整串汉字被当成一个词），此时人工挑锚点更快。

判读规则（读源码后的实测行为，别误解）：

- **退出码 0 = 没有硬失败**（锚点不存在、引文不是原文连续片段、缺 anchor/quote）。`numbers not supported` 只计 `number gaps`，**退出码仍是 0**——但它照样要修，别只看退出码就交付。
- **引文必须逐字**：`quote` 要是锚点文本里的连续片段。核验只忽略**空白**，不忽略标点与字形——`“平静期”`（弯引号）与 `"平静期"`（ASCII 引号）会被判不同，`，` 与 `,` 也不同。改字、合并两段、补省略号都会被判 `not found verbatim`。
- **数字支撑是宽松校验**：它检查的是`claim` 里的数字能否在**所引锚点全文**里找到，不是在你的引文里。所以"数字被支撑"≠"数字就出自那句话"，引用具体数值时仍要人工确认引文本身含该数值。
- **行号、编号这类非材料事实不要写进 claim 正文**：`claim` 写"正文第 5 行…"里的 `5` 会被要求出现在所引锚点文本中。把定位写进 `locator` / `where` 字段，`claim` 正文只写材料里能查到的事实。
- 目标规范名（`GB/T 7714—2015`、`APA`）里的数字同样会触发数字校验，**不要把它写进 claim**；写进 `consistency_report.style_target`。

### 9b. 契约核验

```sh
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

退出码 0 = 字段齐、`case_id` 一致、`status` 合法。`--allow-empty` 会把空必填字段降级为通过，**不要用它掩盖缺项**；`--require complete` 可在你认为该交付 `complete` 时当门禁用。若输出 `status=complete but N uncertainties are recorded`，说明你的 `status` 该降为 `partial`。

两条都绿、且 `number gaps` 已清零，才交付。

## 10. 人读产物（除 `result.json` 外）

| 文件 | 内容 |
|---|---|
| `manuscript-cited.md` | 可编辑稿件：标记已按 `renumber_map` 重写、悬空引用已标 `[?]`、文末附编辑说明注释块（不改正文措辞） |
| `bibliography.md` | 规范化后的文献表：新号 / 原号 / 条目 / 锚点，附"未进入成品的原条目"与"字段缺口（未补造）" |
| `references-report.json` | 与 `result.json` 的 `consistency_report` + `citation_map` + `renumber_map` 同源的报告，供人读与机读 |
| `dedupe-groups.json` | 判重组与判据，含 `keep_separate` 的反例组 |

人读产物与 `result.json` 必须**同源**：先定 `result.json` 的字段，再从它派生 md/json，不要两处各写一遍（容易互相矛盾）。

## 11. 预算与失败处理

平台预算：**64 次模型请求 / 900 秒 / 单次回复 16k tokens**。策略：索引 → 两份清单 → 身份与归并 → 一次重编号 → 缺陷表 → 双核验，**每一步做完就落盘**（`/app/work` 存中间态，`/app/output` 只放成品），不要憋到最后一次性输出。

| 场景 | 处置 |
|---|---|
| 材料**没有文献表**，只有正文标记 | `bibliography` 写成空数组并在 `uncertainties` 写明"材料未提供文献表，仅能核验标记与编号"；`status: partial`；不要凭标记编号反推文献 |
| 引用格式**混杂**（`[1]` + `(Author, 2020)` + `\cite{}` 并存） | 先全部抽成 `markers[]` 再统一，不要边读边改；记 `MARKER_STYLE_MIXED`；转换后重跑第 5、6 步 |
| 输入是**PDF** | `pg_index.py build` 直接支持。CID/无 ToUnicode/扫描页会 WARN：只引用已解出锚点；文献表页解不出就在 `uncertainties` 写明"文献表所在页无文字层，编号一致性无法机械核验" |
| PDF `failed`（解析异常） | 记录文件名与报错，改用同目录其他材料或让作者提供文本；`status: partial`；**不要**用文件名推断条目内容 |
| 材料**超长**（几百条文献） | 分批：`show --section 参考文献 --limit 50` 逐段处理，中间态写 `/app/work/entries.partNN.json`；先保证编号闭合与双向一致，格式统一可后置 |
| 需要核验 **DOI 真伪** | 本 Skill **不联网**，无法查 DOI 是否存在。只能做材料内比对，并在 `uncertainties` 明确写"真实性未联网核验，仅完成材料内一致性检查" |
| 重复运行 | 脚本幂等：同一材料重跑 `build` 得到同一套锚点 id；重跑时先读已有 `result.json`（`scaffold` 不会覆盖），只补变化部分 |

`status` 三态：`complete` = 契约齐 + 双核验绿 + 无未决缺陷；`partial` = 已交付可用成品但存在未决悬空引用/未确认版本对/无法核验的页；`blocked` = 材料不可读（加密、空文件、解析失败且无替代），写出原因与人工接管点。

## 12. 最小示例（示意，非正式答案）

`examples/minimal_example.md` 给出一次完整调用轨迹。缩略版如下（合成材料，**示意，非正式答案**）：

```markdown
manuscript.md（示意节选）
锂离子电池的健康状态估计是电池管理系统的核心功能之一[1]。……
文献表：[1] 王志强. ……综述[J]. 电源技术, 2021, 45(3): 401-406.
      [2] Doyle M, ……cell[J]. J. Electrochem. Soc., 1993, 140(6): 1526-1533.
      [6] Doyle M, ……cell[J]. J. Electrochem. Soc., 1993, 140(6): 1526-1533.   ← 与 [2] 重复
      [8] 周涛. 电池组均衡控制策略研究[J]. 汽车工程, 2018, 40(9): 1024-1030.   ← 正文未引用
正文另有 [9] 标记，文献表无第 9 条。                                          ← 悬空引用
```

处理：`build` 得到 `manuscript-0003`（正文段）与 `manuscript-0011`（整张文献表）→ 判 `[2]`/`[6]` 合并（题名+首作者+年+卷期页四项全同）→ 重编号 `{1:1,2:2,3:3,4:4,5:5,6:2,7:6,8:null}` → `[9]` 改 `[?]` → `claims.json` 过 `pg_evidence` 8/8 → `pg_contract verify` PASS。

示例中的文献与数字是演示用的，正式案例一律以 `/input` 材料为准。
