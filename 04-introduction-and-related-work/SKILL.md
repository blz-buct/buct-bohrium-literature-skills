---
name: evidence-anchored-introduction
description: Draft a paper's Introduction and Related Work from supplied materials only — four-part structure (concrete background, route-grouped comparison of prior work, gap derived from what the cited work actually lacks, contributions mapped one-to-one to manuscript evidence). Every statement about another work carries an anchor plus a verbatim quote, no reference outside the given materials is ever introduced, and contributions are checked against method/figure/result anchors before delivery. Use for writing or restructuring an introduction, related work, research-gap statement, or contribution list.
---

# 引言与相关工作写作：按路线分组比较 → 由缺口推空白 → 贡献对证据

这个 Skill 写的不是"一段综述式铺垫"，而是一条**能被逐句复盘的论证链**：背景要收敛到一个可操作的问题，相关工作要按路线分组并在同一组维度上比较取舍，空白要由"已引工作到底缺什么"推出，贡献要能指回稿件里的方法、图表与数字。三条铁律：

1. **骨架跟材料走**：四段结构、分组维度、比较轴，全部由 `/input` 材料里实际存在的工作与证据决定，不套通用模板；材料只够支撑两段就写两段并说明。
2. **每条对他人工作的陈述挂 anchor + 引文**：`anchor_id` + 材料原文的连续片段，转述必须是这段文字支撑得住的；**不许引入材料里没有的文献**，也不许凭常识补一篇"经典工作"。
3. **读不出就写 `uncertainties`**：材料没给刊名/年份/结论、PDF 只解出部分文字、空白推导缺少依据——记下来并降级 `status`，不编、不"合理推测"。

## 0. 先读契约，再动笔

```sh
cat /input/case.json; cat /input/task.md; ls -la /input
cd /skills/weekly-skill            # 评测环境的 Skill 根目录；不确定当前目录时脚本用绝对路径
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`output_contract.required_fields` 是硬契约：字段名与层级照抄。`scaffold` 抄 `case_id`、写诚实的 `status`、把每个必填字段建成空容器并生成 `/app/output/result-checklist.md`。**先 scaffold 再写内容**，避免漏字段；不带 `--force` 时保留已有内容只补缺字段，`--force` 会重建骨架。

从 `task.md` 读出硬约束并记在 `/app/work/task_constraints.json`：语言（中/英）、篇幅、引用制度（顺序编码制 / 著者—出版年制 / 脚注）、目标期刊格式、是否需要相关工作单独成节。读不出的写 `uncertainties`，不要默认。

## 1. 建索引：把材料变成可引用的锚点

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
python3 scripts/pg_index.py show /app/work/index.json --limit 40
python3 scripts/pg_index.py show /app/work/index.json --grep "声发射"
python3 scripts/pg_index.py show /app/work/index.json --source related_work
python3 scripts/pg_index.py show /app/work/index.json --section 结果
```

- 每个锚点有 `id`（如 `related_work-0007`）、`kind`、`locator`（`lines 13-13` / `p.1 p01-b012`）与 `text`。
- 提供给"相关工作"的材料通常是**每篇一段摘要/要点**：一段一个锚点，正好一条工作一个锚点。
- 稿件本体也是材料：方法、结果、图注、局限各是锚点，**贡献只能挂到这些锚点上**。
- PDF 走 `pdfmini.py`（纯标准库）。中文 PDF 常见 Identity-H CID 字体无 ToUnicode，会 WARN 且只解出页眉/标题；扫描页 WARN 无文字层。此时只引用已解出的锚点（题名、作者、年期往往可解出），其余写 `uncertainties`。`build` 报告某文件 `failed` 时如实记录，别按文件名猜内容。
- 不要把索引或中间产物写进 `/input`（`build` 只跳过 `case.json`/`task.md`/`result.json`/`index.json`）。

## 2. 三张台账：动手写之前先把材料摆平

### 2a. 文献台账 `works[]`
材料里每一篇（或每一组）外部工作一条：`work_key`（如 `W1`）、`anchor_id`、`title`、`authors`、`year`、`venue`（材料没给就写 `not_reported`）、`route`（属于哪条技术路线）、`claim`（它的核心结论，一句话）、`conditions`（适用条件）、`limitations`（材料明说的局限）。**局限必须来自材料的原文陈述**，不是你的推断；你自己归纳出来的评价另存 `my_note`（写 `my_note: true`），并在 `uncertainties` 里声明"这句是本文归纳，不是材料原话"。

### 2b. 稿内证据台账 `manuscript_evidence[]`
方法模块、试验设置、结果数值、图、表、局限各一条：`anchor_id`、`kind`（`method`/`data`/`result`/`figure`/`table`/`limitation`）、`summary`、`numbers[]`（原文里出现的数）。这张台账是贡献对齐（第 3 节第 4 段、第 5 节 `contribution_evidence`）**唯一**的合法证据源。

### 2c. 任务约束 `task_constraints`
语言、篇幅、引用制度、章节命名。三者齐了才动笔。

## 3. 四段结构：每段的工序与验收

四段不是四个标题，而是一条链：**背景收敛出问题 → 相关工作在当前解法上分组 → 空白从组的缺口里推出来 → 贡献正好填那个缺口**。

### 第 1 段 · 研究背景（收敛到可操作的问题）
- 必须回答三件事：这个问题的**具体场景**是什么、现有做法的**操作约束**是什么、为什么现在值得做（不是"近年来受到广泛关注"）。
- **禁止句式**：`近年来受到广泛关注`、`具有重要意义`、`尚无统一定论`、`随着…的快速发展`。出现即改。
- 段落收尾要落到一个**可测量的问题**（例：不是"b 值能否预警"，而是"b 值能降多少、能提前多久、误报多高"）。这个问题将成为第 3 段空白的靶子。
- 验收：段内每句要么是材料支撑的事实（带 anchor），要么是明确的问题陈述（不含他人工作断言）。

### 第 2 段 · 相关工作（按维度分组，组内比较）
- **先分组，再写句子**。分组依据写进 `related_work_matrix[].route`，常见三种：按方法路线（力学判据 / 室内试验 / 数据驱动）、按问题设定、按数据与评价方式。**不允许按时间顺序罗列**。
- 组内必须在**同一组维度**上比较，维度固定为：`问题设定 / 方法 / 数据与尺度 / 评价指标 / 适用条件 / 局限`。每组至少两条工作共享同一维度，否则不构成比较。
- 每个"取舍句"（谁在什么上强、谁在什么上弱）都要有出处；材料没有明说的比较，写成"本文归纳"并进 `uncertainties`，不要伪装成文献原话。
- 转述要准确到**结论、条件、局限**三件套：写"该文报告了什么、在什么条件下成立、作者自己说哪里不行"。禁止把摘要首句抄成一句"某某提出了 X"。
- 工程/临床/产业尺度的材料若与室内工作尺度不同，**必须点明尺度差异**，不能混在同一组里比精度。
- 验收：通读这一段，如果删掉所有引用标记后读起来像"文献清单"，就是罗列，重写；合格的段落删掉标记后仍然有**比较逻辑**。

### 第 3 段 · 空白与张力（由缺口推出）
按链式写，每一步都要有依据，并写进 `gap_derivation[]`：

```
target_scene        → 目标场景（承接第 1 段的问题）
coverage[]          → 已有工作各自覆盖了什么（每条带 anchor）
unresolved_constraint → 这些覆盖叠加后仍然缺什么（一句话，可测量）
why_existing_fails  → 为什么现有方案不能直接补上（要归因到具体的缺口，不是"效果不够好"）
scope               → 把结论限定在材料给定的条件内
```

- 空白的合法性判据：**它必须是若干条已引工作局限的交集**，不是"没人做过"。材料里出现"未涉及/未考虑/限于/未报告"这类原话，就是空白的一手依据，直接引用。
- 禁止：`首次提出`、`填补空白`、`据我们所知尚无`——除非材料原文这么写；否则改写为"在材料给定的范围内，还没有同时给出 A、B、C 的工作"。
- 验收：`gap_derivation` 每一步都能指到一个 `anchor_id` 或前一步的 `step` 名（`depends_on`）。

### 第 4 段 · 本文主张与贡献
- 一条贡献 = 一个**可核对的量**（方法做了 X、在 Y 条件下得到 Z、给出图/表 W）。禁止"显著提升性能""具有重要价值"。
- 每条贡献挂 `evidence_anchor` 指向第 2b 步的稿内证据；`status` 只能是 `completed`（稿件已有数据/图/表）或 `planned`（还没有数据）。**计划不得写成已验证结果**。
- 贡献条数 2–4 条为宜；超过 4 条说明在罗列而不是在提炼。
- 结尾必须写**边界**，且照抄稿件局限节（不改写、不弱化、不夸大）。
- 验收：`contribution_evidence` 里每条贡献至少 1 条证据；反向检查每条贡献都能找到一个 `anchor_id`，找不到就删掉这条贡献。

## 4. 引用纪律（"不许引入材料外文献"怎么落地）

- 正文 `[n]` / `(Author, year)` **只能**指向第 2a 步 `works[]` 里的条目；`citation_map` 的每个 `label` 必须有 `material_anchor`。
- **稿内位置不占用文献编号**：引用自己的方法/结果/图表要写 `（见 §3）`、`（见图 1）`，不要写成 `[6]`、`[7]`——那会变成没有条目的悬空引用，是评委会直接抓的错。
- 编号按**首次出现**顺序给，且与 `citation_map` 一致；若 task 要求著者—出版年制，则不编号、渲染 `(Author, year)`，并在 `citation_map.style` 写明。
- 题录元数据只能来自材料：刊名没给就写"材料未给刊名"；**不得为了凑格式生成 DOI、卷期页、出版社**。
- 引用制度、`[n]` 形态、上标与否，以 task 为准。

## 5. 结果 JSON 的字段语义

字段以 `case.json` 的 `required_fields` 为准；下表是常见默认字段，仅作语义参考。

| 字段 | 内容 | 判定标准 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 有未确认转述、材料缺口、PDF 部分不可读 → `partial` |
| `introduction` | 四段正文（或指向 `/app/output/introduction.md` 的摘要句） | 段落数与 `sections[]` 对应 |
| `sections` | 每段一条：`id` / `name` / `function` / `text` / `anchors[]` / 分组或比较轴 | `anchors` 至少 1 条；`function` 写这段在论证链里干什么 |
| `contributions` | `id` / `kind`（`method`/`result`/`dataset`/`analysis`）/ `text` / `evidence_anchor` / `status` | 每条可回查；`status` 只有 `completed`/`planned` |
| `contribution_evidence` | 贡献 ↔ 证据逐行对照：`contribution_id` / `evidence` / `anchor_id` / `locator` / `available` | 一条贡献可多条证据；`available:false` 必须同时进 `uncertainties` |
| `related_work_matrix` | 每篇工作一行 × 比较维度列 + `anchor_id` + `compare_axis` | 每行都有 anchor；维度列不为空 |
| `gap_derivation` | 链式步骤：`step` / `content` / `anchor_id` / `depends_on` | 含 `target_scene`、至少一条 `coverage`、`unresolved_constraint`、`why_existing_fails`、`scope` |
| `citation_map` | `label` / `work` / `material_anchor` / `locator` / `first_use` / `style` | 每个 label 都能指回 `works[]` |
| `uncertainties` | `where` / `issue` / `handling` | 写现象与处置，不写"暂无" |

## 6. 交付前双核验（两条都要绿）

### 6a. 证据核验：每条对外部工作的陈述都要能被机械复核

先写 `/app/work/claims.json`（一条实质陈述 = 一条 claim），再跑：

```sh
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
```

```json
{"claims": [
  {"id": "w1-condition", "kind": "condition",
   "claim": "该理论解适用于围岩均质、断面为圆形的理想情形，且未给出时间维度的预警指标。",
   "anchors": [{"anchor_id": "related_work-0003",
                "quote": "适用于围岩均质、断面为圆形的理想情形。未考虑节理、层理等结构面，也未给出时间维度的预警指标"}]}
]}
```

可选：先用 `python3 scripts/pg_evidence.py draft /app/work/claims.json /app/work/index.json` 让它按关键词给每条 claim 挑两个候选锚点。注意 `draft` 给的 `quote` 是**被选锚点的前 200 字前缀**——它能通过"逐字"检查，却常常与你的命题无关、也不含你要引的数字，所以必须手工换成真正支撑该命题的那一段，别直接交付。中文材料上它多半直接打印 `(no candidate)`（一整串汉字被当成一个词），此时人工挑锚点更快。

判读规则（读源码后的实测行为，别误解）：

- **退出码 0 = 没有硬失败**（锚点不存在、引文不是原文连续片段、缺 anchor/quote）。`numbers not supported` 只计 `number gaps`，**退出码仍是 0**，但一样要修。
- **引文必须逐字**：只忽略空白，不忽略标点与字形。`“平静期”`（弯引号）与 `"平静期"`（ASCII 引号）会被判不同；跨段拼接、加省略号都会判 `not found verbatim`。中文材料里引号混用是最常见的失分点，抄引文时用原文的那一种。
- **数字支撑是宽松校验**：它只在**所引锚点全文**里找数字，不看你的引文。所以"通过"不等于"这个数字出自这句"，凡引用他人报告的具体数值，必须让引文本身含该数值。
- **行号、编号、章节号不要写进 claim 正文**（`第 5 行`、`§3`），否则会被要求出现在材料文本里；把定位放进 `locator` / `where`，`claim` 只写材料可查的事实。
- **文献台账里的条目也要过一遍**：把"材料给出了哪篇工作、它的结论/条件/局限是什么"写成 claim，是防止把材料里没有的工作写进来的最有效办法。

### 6b. 契约核验

```sh
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

退出码 0 = 字段齐、`case_id` 一致、`status` 合法。`--allow-empty` 不要把空字段洗成通过；`--require complete` 可作门禁。若出现 `status=complete but N uncertainties are recorded`，把 `status` 降为 `partial`。

### 6c. 交付前自检清单（人工过一遍，脚本查不了）

| 检查 | 不合格的样子 |
|---|---|
| 四段齐全且有承接 | 背景没有落到具体问题；空白与背景不是同一个问题 |
| 分组不是罗列 | 删掉引用标记后段落立刻变成"某某提出了 X"的一串句子 |
| 每条局限来自材料 | 局限是"一般认为该方法的缺点是…"这类无出处断言 |
| 空白由缺口交集推出 | 空白是"目前还没有人研究…"式断言 |
| 贡献可核对 | 出现"显著提升""具有重要价值""首次"而材料无对应表述 |
| 引用只在材料内 | 出现材料里没有的作者/年份，或稿内位置用了 `[n]` |
| 边界照抄局限节 | 把自己的局限弱化或删掉 |

## 7. 人读产物（除 `result.json` 外）

| 文件 | 内容 |
|---|---|
| `introduction.md` | 四段成稿（可直接进论文）+ 仅材料内文献的题录表 + 题录说明（缺什么、为什么留空） |
| `related-work-matrix.md` | 按路线分组的比较矩阵：工作 × 问题设定/方法/数据与尺度/评价指标/适用条件/局限 + 锚点；附"分组依据"与"比较轴为什么是这几条" |
| `contribution-evidence.md` | 贡献—证据对照表：贡献 / 证据原文 / 锚点 / 可核验；附边界 |
| `evidence-map.json` | 每条陈述与每条贡献的 `anchor_id` + `quote`，供机读复核 |

人读产物与 `result.json` 必须同源：先定 `result.json`，再从它派生 md/json，避免两处矛盾。

## 8. 预算与失败处理

平台预算：**64 次模型请求 / 900 秒 / 单次回复 16k tokens**。策略：台账（三张清单）→ 分组与比较轴 → 空白链 → 贡献对齐 → 成稿 → 双核验。每步落盘（`/app/work` 中间态、`/app/output` 成品），不要憋到最后。

| 场景 | 处置 |
|---|---|
| **材料不足**（只有 1 篇相关工作） | 不做分组伪装；写成"单一路线 + 该路线的局限"，空白改为"该路线在给定条件下不足以支撑 X"；`status: partial` |
| **文献库为空 / 没有相关工作材料** | 相关工作段仍可写"本文所处路线"，但**不得引入任何外部文献**；在 `uncertainties` 写明"材料未提供相关工作，无法完成比较与缺口推导" |
| **引用查不到原文**（材料只有摘要/要点） | 只陈述摘要能支撑的部分；把"摘要未涉及"写进 `works[].limitations` 与 `uncertainties`，不假装读过全文 |
| **目标期刊格式未知** | 用任务给的制度；都没给就用顺序编码制并在 `citation_map.style` 注明"未指定，按顺序编码制处理" |
| **语言切换**（中文材料写英文引言 / 反之） | 术语表先定：`/app/work/terms.json` 固定中英对照，全文一致；数字与单位不改写 |
| **空白缺乏依据** | 不写空白，改写为"材料范围内未见同时给出 A、B、C 的工作"，并把该限制写进 `uncertainties` |
| **PDF 只解出部分文字** | 只引用已解出锚点（题名/作者/年期常可解出）；正文不可读就写"该文正文无文字层，未核验"，不据页眉猜结论 |
| **重复运行** | 脚本幂等；重跑时先读已有 `result.json`（不带 `--force` 的 `scaffold` 不会覆盖），只更新变化部分 |

`status` 三态：`complete` = 四段齐 + 双核验绿 + 无未确认转述；`partial` = 成稿可用但存在材料不足/未确认转述/部分 PDF 不可读；`blocked` = 材料不可读或无可用证据（例如稿件的 Methods/Results 全缺），写明原因与人工接管点。

## 9. 最小示例（示意，非正式答案）

`examples/minimal_example.md` 给出一份真实 PDF + 合成摘要材料上的完整调用轨迹。缩略版如下（合成材料，**示意，非正式答案**）：

```markdown
manuscript.md（示意节选）        related_work.md（示意节选，每篇一段）
§2 用 b 值与前兆提前时间做指标   W1 给出临界应力判据；适用于均质圆形硐室，未给出时间维度预警指标
§3 20 MPa 下 b 值 0.32→0.18，   W2 用累计撞击数与能量，未计算 b 值，未比较围压差异
   提前 42 s；准确率 0.87，     W3 使用 b 值，但证据限于实验室尺度，未涉及实时识别
   误报率 0.11                  W4 以 7 个勘察指标预测等级，输入不含实时监测信号
§4 仅一种岩性，未考虑温度        W5 工程尺度试验研究回顾，未涉及 b 值等前兆量化指标
```

处理：三条路线（力学判据 / 室内试验 + 声发射指标 / 数据驱动）建 `related_work_matrix` → 空白 = `W3 限于实验室尺度` ∩ `W2 未算 b 值` ∩ `W4 无实时信号` ∩ `W5 无前兆量化` → 三条贡献分别挂 `manuscript-0004`（方法）、`manuscript-0008`（结果）、`manuscript-0009`（图/表）→ `claims.json` 过 `pg_evidence` 11/11 → `pg_contract verify` PASS。稿内位置一律写"见 §3"，不占文献编号。

示例材料是演示用的，正式案例一律以 `/input` 为准。
