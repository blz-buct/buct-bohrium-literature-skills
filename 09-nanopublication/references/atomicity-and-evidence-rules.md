# 原子性判据 · 证据最小充分性 · 受控关系词表

> 本文件是 `SKILL.md` 第 2–5 节的展开依据。冲突时以 `case.json` 的 `output_contract` 为准。

## 1. 原子断言的五问闸门

一条断言合格的条件（五问全过）：

| # | 闸门 | 反例 | 处理 |
|---|---|---|---|
| 1 | 可判真假（含可检验的谓词与对象） | "该工作具有重要意义" | 丢弃（评价不是断言） |
| 2 | 主语唯一 | "A 与 B 均优于基线" | 拆成 A 一条、B 一条 |
| 3 | 关系唯一 | "M 提高了准确率并降低了方差" | 拆两条（`higher_than` / `lower_than`） |
| 4 | 限定词归位 | "在 25 °C、5 min 下 A 与 B 均下降 12%" | 条件进每条 qualifier |
| 5 | 数值齐（值+单位+比较符+条件） | "准确率显著提升" | 无阈值则降级 `insufficient` |

补充判据：

- **单句可支撑**：一条断言应能被一个锚点内的一段连续文本支撑。需要三段拼起来的不是原子断言，应拆。
- **不重复**：两条断言语义相同（同主体同关系同对象，仅措辞不同）→ 去重，保留引文更精确的一条。
- **层级分明**：`measured`（作者实测）/ `interpreted`（作者解读）/ `inferred`（你的推断）。`inferred` 必须在 `claim` 文本里出现"推断"字样，且不得进入结论段。

## 2. 拆分演示

原文（一个锚点内两句话）：

> Method M achieves 0.87 accuracy on D1, while baseline B reaches 0.79 on the same split. Removing module C reduces accuracy by 0.04 on D1.

| 断言 | subject | relation | object | qualifier | 层级 | 引文 |
|---|---|---|---|---|---|---|
| A-01 | method M | `has_value`（accuracy） | 0.87 | D1 split | measured | `Method M achieves 0.87 accuracy on D1` |
| A-02 | baseline B | `has_value`（accuracy） | 0.79 | same split as A-01 | measured | `baseline B reaches 0.79 on the same split` |
| A-03 | module C removal | `causes`（accuracy decrease） | −0.04 | D1 | interpreted | `Removing module C reduces accuracy by 0.04 on D1` |

三处要点：

1. A-02 的引文**自身不完整**（"same split" 依赖前句），必须与 A-01 一起引用同一锚点，`qualifier` 里写明"与 A-01 同一划分"。
2. A-03 作者用的是因果动词，但只给了一次对比 → 标 `interpreted`，`confidence_reason` 写明"单次对比、未给方差"。
3. 不能把两句话合成一条"方法 M 优于基线且模块 C 有贡献"——那是摘要，不是断言。

## 3. 证据最小充分性

| 维度 | 要求 | 检查方法 |
|---|---|---|
| 逐字 | 引文是锚点 `text` 的连续子串 | `quote in anchor_text`（核验器自动做） |
| 最短 | 去掉首尾任一句仍能支撑 | 人工问：删掉这句还够吗？够就删 |
| 充分 | 引文本身含断言的所有数值/条件 | 断言里的数字必须出现在引文里 |
| 定位 | 锚点 id + locator（+ 字符偏移） | `text[char_start:char_end] == quote` |
| 方向 | 引文里的主客体方向与断言一致 | 逐条读 `A increases B` 的语序 |

**PDF 丢字必须照抄**：`in uence`、`signi cant`、`Modiﬁ ed`（连字）都是抽取产物。修正它们会让 `quote` 不再逐字匹配，直接硬失败。正确做法是照抄丢字形态，在 `warnings` 里记一句"原文该处为排版丢字"。

**多证据组合**（合法）：

- 表内数值：`t.3 row 2`（数据行）+ `t.3 row 1`（表头，给单位/列名）。
- 带脚注的限定：数据行 + 脚注 `p.4 footnote f2`。
- 图结论：图注 `p.5 figure 3` + 正文引用句（分别两条证据，不合拼）。

**非法**：把两个锚点各取半句拼成一串 quote（会 `not found verbatim`）；把表头文字塞进数据行 quote。

## 4. 证据四态

| kind | 什么时候 | 附加要求 |
|---|---|---|
| `direct` | 原文直接陈述该断言 | 无 |
| `indirect` | 需一步推理（如由两数相减得差值） | `reasoning` 写清一步推理，且推理用的两个数都在引文里 |
| `conflicting` | 原文别处有相反/不同陈述 | 两处都引，`handling` 写"并列不裁决" |
| `insufficient` | 找不到支撑片段 / 片段不足以支撑 | 该断言不进结果，进 `uncertainties`，写清 grep 过什么 |

## 5. locator 规范

| 材料 | locator 形态 | 例 |
|---|---|---|
| PDF | `p.<页> <块 id>` | `p.3 p03-b008` |
| Markdown/纯文本 | `lines <起>-<止>`（1-based，含首含尾） | `lines 88-92` |
| 表格行 | `t.<表号> row <行号>`（1-based，含表头行） | `t.2 row 5` |
| JATS XML | `JATS id=<元素 id>` | `JATS id=Par21` |
| 字符偏移 | `char_start` / `char_end` 相对锚点 `text` | `0 / 88` |

偏移必须能自证：`anchor_text[char_start:char_end] == quote`。核验器不查偏移（它查逐字包含），但人工/下游会查，**偏移错了等于定位错**。

## 6. 受控关系词表

只允许以下 relation（或它们的 `not_` 形式）；需要新词时必须在 `warnings` 里登记并给出定义。

| relation | 语义 | 方向要求 | 典型 AIDA/ASSOC |
|---|---|---|---|
| `has_value` | 主体在某指标上的取值 | 主体=被测对象，object=值+单位 | AIDA (Attribute-Value) |
| `measured_as` | 测量得到的量 | 同上，附方法限定 | AIDA |
| `has_property` | 具有某性质 | 主体=对象 | AIDA |
| `higher_than` | 高于比较对象 | subject=较高者 | ASSOC + 比较 |
| `lower_than` | 低于比较对象 | subject=较低者 | ASSOC + 比较 |
| `no_significant_difference` | 无显著差异 | 需带检验与阈值 | ASSOC |
| `associated_with` | 相关（不主张因果） | 对称但保留表述顺序 | ASSOC |
| `correlates_with` | 相关（含方向/系数） | 附相关系数与 n | ASSOC |
| `causes` | 因果 | 需实验/机制证据，否则标 `interpreted` | ASSOC |
| `contributes_to` | 部分贡献 | 同上 | ASSOC |
| `uses_method` | 使用某方法 | subject=研究/系统 | ASSOC |
| `evaluated_on` | 在某数据集/材料上评测 | 附划分与版本 | ASSOC |
| `contains` / `part_of` | 组成关系 | 方向不可反 | AIDA |
| `not_<relation>` | 显式否定 | 否定必须显式，不靠"未提及"暗示 | — |

禁止：`improves`（语义过宽，无法判真假）、`is_better`（缺指标）、`related`（不指明关联类型）。

## 7. 反模式清单（评委会逐条扣分）

| 反模式 | 表现 | 正确做法 |
|---|---|---|
| 整段当一条断言 | `claim` 是 200 字摘要 | 按第 2 节拆 |
| 外部清单搬运 | `"derived": false`、`"source": "provided_claims"` | 回原文重核，逐条标 `derived: true` + 本次 locator，核不过的丢弃 |
| 引文润色 | 补了丢字、改了大小写、把 `~` 改成 `≈` | 照抄 |
| 证据过宽 | 引整段 800 字支撑一句 | 缩到最小充分片段 |
| 断言过宽 | 样本 n=3 写成"普遍成立" | 限定写进 qualifier |
| 主体混淆 | 把对照组结果写成实验组 | 回查引文主语 |
| 关系方向反了 | `B higher_than A` 而原文 A 高 | 逐条核方向 |
| 来源缺失 | 无 DOI 也写一个 | `not_reported` + warning |
| 置信度无依据 | `confidence: 0.9` 无 reason | 写依据（直接数值+重复次数→高） |
| 数值精度幻觉 | 原文 `~90%` 写 `90.0%` | 同精度 |
