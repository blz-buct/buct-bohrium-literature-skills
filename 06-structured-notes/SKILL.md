---
name: evidence-linked-paper-notes
description: Turn a supplied research paper into section-aligned structured notes (paper card + per-section notes + checkable knowledge points) in which every finding, number, condition and limitation carries an anchor that resolves back to the paper text. Use for literature reading, structured note-taking, paper cards, or a literature-review evidence base.
---

# 文献总结与结构化笔记

这个 Skill 的目标不是"把论文压缩成一段摘要"，而是产出一份**能回到原文、能并排比较、能继续加工**的笔记。三条硬规则贯穿全程：

1. 骨架跟着论文自己的章节走（不套通用摘要模板）；
2. 每条实质结论都挂 anchor（页 / 段 / 表行 / 公式号）+ 最小原文引文；
3. 材料没给、读不出、前后冲突的，写进 `uncertainties`，**不许编**。

## 0. 先读契约，再动手

```sh
cat /input/case.json; cat /input/task.md; ls -la /input
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`case.json` 里的 `output_contract.required_fields` 是硬契约：字段名、层级一律照抄，不能改名、不能少。scaffold 已经把每个必填字段建成空容器并生成 `result-checklist.md`；接下来你要做的是**用材料里的真实内容把它填满**，而不是留下 scaffold 的空值。

若 `required_fields` 与本文件第 4 节的默认字段不同，以 `case.json` 为准，第 4 节只作字段语义参考。

## 1. 建索引：先把材料变成可引用的锚点

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
python3 scripts/pg_index.py show /app/work/index.json --limit 40
python3 scripts/pg_index.py show /app/work/index.json --grep "关键词" --limit 20
python3 scripts/pg_index.py show /app/work/index.json --source <材料名> --section Methods
```

索引给每个 PDF 段落、表格行、公式、图注、脚注分配一个稳定 id（如 `paper-0042`）和人类可读定位（`p.3 p03-b012`）。**后面所有引文都只能引用索引里存在的 id**。

- PDF 无文字层（扫描件）：索引会给出 WARN 并把该页标进去；此时只能在 `uncertainties` 里如实说明"第 N 页为扫描页，无法机械核验"，不要凭猜测写内容。
- 材料是 Markdown / 纯文本 / JSON / JATS XML / DOCX 时索引同样可用（按行号 / 字段路径 / 元素 id 定位）。

## 2. 读论文骨架，再决定笔记边界

先看 `sections`（章节顺序、层级、页码），确认论文自身的论证顺序；再逐节处理。**不要**先写一段通读摘要再往回贴标签。

对每一节回答四件事：这一节要解决什么、用了什么材料/方法/条件、得到了什么结果、留下了什么限制。章节之间的承接关系（前一节结论如何成为后一节前提）写进 `sections[].role` 或 `summary` 的对应句。

## 3. 一条知识点 = 一个可核验命题

写 `knowledge_points` 时按下面的粒度拆：

- **一条只放一个命题**。含"A 且 B"的句子拆成两条。
- 每条必须带：`claim`（命题）、`kind`（`finding` / `method` / `data` / `condition` / `limitation` / `definition` / `conclusion`）、`anchors`（至少一条 `{anchor_id, quote}`）。
- `quote` 必须是索引锚点文本里的**连续片段**（大小写、空格会被规范化，但词序和数值必须一字不差）。**数值、单位、比较符、样本量必须出现在引文里**——`p < 0.05` 不能支撑 `p > 0.05`，引文里的 `5 mg` 不能支撑 `15 mg`。
- 区分三层：作者实测结果（`finding`）、作者的解读（`conclusion`）、你的推断（`kind: inference` 且必须在 `claim` 里写明"推断"）。

## 4. 结果 JSON 的字段语义

| 字段 | 内容 | 判定标准 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 覆盖全部要求且自检通过才 complete |
| `paper_card` | 标题、作者、年份、期刊/来源、研究问题、数据、方法、条件、主要发现、局限、结论 | 字段齐备；确实未报告才写 `not_reported`，不能用空串逃检查 |
| `summary` | 3–6 句：论文做了什么、怎么做、结论是什么、边界在哪 | 每句都能追到 anchor |
| `sections` | 按论文真实顺序，每节 `title` / `page_range` / `role` / `key_points` | 顺序与 `sections` 索引一致，1-based |
| `knowledge_points` | 见第 3 节 | 每条有 anchor + 数值可回溯 |
| `anchors` | 你实际引用到的锚点清单（`id` / `locator` / `quote`） | 只列真实用到的，不堆全部索引 |
| `findings` | 主要发现（可与 knowledge_points 同源，但按发现聚合） | 条件、对照、误差一并记录 |
| `coverage` | 章节覆盖率、表格/公式/图注处理情况、扫描页数量 | 数字用实际统计，不写形容词 |
| `uncertainties` | 读不出/冲突/需人工确认的项，逐条说明位置与原因 | 诚实优先；空数组也可，但必须有字段 |

## 5. 交付前核验（两步，都必须绿）

```sh
# 5a. 证据核验：把要写进笔记的命题先写成 claims.json
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# 5b. 契约核验：字段齐、case_id 一致、status 与证据相符
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

`claims.json` 的最小形状：

```json
{"claims": [
  {"id": "c1", "claim": "在 25 °C、5 min 条件下容量衰减 12%。", "kind": "finding",
   "anchors": [{"anchor_id": "paper-0042", "quote": "a 12% decrease after 5 min at 25 C"}]}
]}
```

`check` 会逐条告诉你：锚点是否存在、引文是否真的在那段文本里、命题里的数字有没有被引文支撑。**有 FAIL 就先改笔记，不要改核验结果。**

## 6. 人读版笔记

除了 `result.json`，在 `/app/output` 再写一份 `notes.md`：

```markdown
# <论文标题>
> 来源：<文件名> ｜ 页数：N ｜ 章节数：M ｜ 状态：complete/partial

## 一句话结论（带页码）

## 论文卡片
| 字段 | 内容 | 出处 |

## 分节笔记
### 2. Methods（p.3–5）
- 命题（p.3 p03-b012）：「原文引文」

## 关键数值表
| 指标 | 数值 | 条件 | 出处 |

## 局限与不确定
```

`notes.md` 是给人/评审看的，`result.json` 是给机器看的；两者内容必须一致（同一命题、同一 anchor）。

## 7. 预算与失败处理

平台预算：64 次模型请求 / 900 秒 / 单次回复 16k tokens。

- **先粗后细**：索引 → 章节骨架 → 每节 3–5 条命题 → 关键数值表 → 补全。任何一步做完就落盘，别憋到最后。
- 材料过大时按节分批处理（`pg_index.py show --section`），不要一次把所有段落塞进上下文。
- 遇到加密 PDF / 无文字层 / 非目标语言 / 材料缺失：写清原因到 `uncertainties`，把已能确认的部分以 `status: partial` 交付，并在 `coverage` 记录未覆盖章节。
- 任何一步失败都要留下可人工接管的痕迹（哪一步、哪份材料、什么报错）。

## 8. 最小示例（示意，不是正式答案）

输入：一份含 `Results` 节、正文写着 `At 25 C, the cell lost 12% capacity after 5 min.` 的 Markdown 论文。
做法：`pg_index.py build` → 得到该段 anchor（如 `paper-0017`，定位 `lines 88-92`）→ 命题"25 °C、5 min 后容量下降 12%"引用该 anchor 与原文整句 → `pg_evidence.py check` 通过 → 写入 `knowledge_points` 与 `notes.md`。

示例里的数字是演示用的，正式案例一律用实际材料。
