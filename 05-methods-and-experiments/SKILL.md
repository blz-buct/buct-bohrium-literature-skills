---
name: methods-repro-provenance
description: Write a reproducible Methods/Experimental chapter from raw case materials (protocol, config, run log, code, data notes) so that every parameter, version and condition carries an anchor plus a verbatim quote back to the material; elements the material never states become a confirmation checklist instead of invented values. Use for methods sections, experimental setups, parameter provenance tables, and reproducibility audits.
---

# 方法与实验章节写作：可溯源、可复做

这个 Skill 不写"读起来顺"的方法段，而是把散落的实验材料先压成**六类要素 + 参数溯源表**，再据此写章节；写不出来的一律进"待补清单"。

判分的关键词是 `genuinely-derived`：**产物里每个数值、版本、条件、统计量，都必须能在本次运行建立的索引锚点文本里找到**。看起来完整但追不回材料，比"明确写缺口"分更低。

三条铁律：

1. **骨架跟材料**：章节顺序、要素取舍由材料里真实存在的工序决定，不套通用模板（材料是电化学就写电化学，是训练实验就写训练实验）。
2. **每条结论挂 anchor + 引文**：参数/版本/样本量/条件/统计量都要 `{anchor_id, quote}`；`quote` 必须是锚点文本里的**连续片段**，数值、单位、比较符一字不差。
3. **读不出写 uncertainties，不许编**：缺要素 → 待补清单（写成可回答的具体问题）；两处冲突 → `conflicts`（不取平均、不猜默认）；材料只有协议没有执行记录 → 只写"预定方法"，不能写成"已执行"。

本 Skill 的四个落点与题目要求的对应关系：

| 题目要求 | 本 Skill 的落点 |
|---|---|
| 写得全（步骤/设置/参数/数据/对照/重复都写到） | 第 2 节六类要素逐类判定 + 第 8 节字段语义（漏哪类，哪个字段就空） |
| 写得准（参数与配置/日志/代码一致，不补数值） | 第 3 节参数溯源表 + 第 4 节生效性阶梯 + 第 9 节证据核验 |
| 做得着（读者能照做复现） | 第 5 节正文写法（每步 I/O/判据）+ 第 6 节复现体检 12 问 |
| 说得住（缺口与限制显式交作者） | 第 7 节待补清单（具体问题 + 已查位置）+ `uncertainties` |

## 0. 先读契约，再动手

```sh
ls -la /input; cat /input/case.json; cat /input/task.md
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`case.json` 的 `output_contract.required_fields` 是硬契约：字段名照抄，不改名、不删字段。`scaffold` 同时生成 `result-checklist.md`，那是你的交付清单。若 `required_fields` 和本文第 8 节的默认字段不同，**以 `case.json` 为准**，用第 8 节的"字段名 → 语义"映射表对应。

先看清材料到底有哪几类（用 `ls` 与文件头几行判断）：协议/方法文档、配置文件、运行日志、代码、数据说明、作者底稿、已有论文段落。**不同类材料的证据力不同**，第 4 节的生效性阶梯就建立在这上面。

## 1. 建索引：把材料变成可引用的锚点

```sh
python3 /skills/weekly-skill/scripts/pg_index.py build /input --out /app/work/index.json
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --limit 40
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --grep "0.1 M" --limit 20
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --source protocol --section Methods
```

索引给每段正文、每个表行、每条图注、每个公式分配稳定 id（如 `paper-0042`）与人类可读定位（`p.3 p03-b012` / `lines 88-92` / `t.2 row 5`）。

**后面所有引文只能引用索引里存在的 id。** 引文过不了核验，说明你读的不是材料——改产物，不要改核验结果。

- 文件被跳过或报 WARN 时，WARN 会打印在 build 的输出里，也存进 `index.json` 的 `warnings`。**逐条记下来**，第 11 节规定每种 WARN 怎么处置。
- PDF 无文字层（扫描件）：WARN `no text layer`，该页没有锚点。不要凭猜测补这一页的方法内容。
- 一份材料里段落很多时，用 `--grep` 按参数名/仪器名/试剂名精确定位，比通读省 budget。

## 2. 六类要素抽取（逐类做，不要混着做）

对每一类，先在索引里找回**该类要素的候选句**，再判定"材料是否真的说了"。判据是：**能不能回答该类下面的具体问题**。答不上就是缺口，不是"写得简洁"。

### E1 材料、设备与软件版本

要回答：用了什么（名称/牌号/纯度/规格/供应商/批号/用量）、什么仪器（型号/关键附件/量程）、什么软件（名称+版本号、运行环境、依赖、随机种子）。

- 版本号必须**逐字**来自材料（`v2.3.1` 不能写成 `2.3`，`Python 3.9` 不能升格为 `3.11`）。
- "国产某型号""常规设备"这类模糊词要标记：`element=E1, status=ambiguous`，并进待补清单。
- 软件版本写法：`<名称> <版本>（来源：<锚点定位>）`；同一软件多处版本冲突 → `conflicts`。

### E2 样本与分组

要回答：样本来源、样本量 n、纳入/排除标准、分组方式与随机化、每组处理、**对照对象是什么及其条件是否同预算/同批次**、独立样本与技术重复各是多少。

- `n=3` 必须能回答"3 个独立样本还是 3 次测量"。材料没区分就写 `n=3（重复类型未说明）` 并进待补清单——这是复现失败的高频原因。
- 对照要写清"基线是什么版本/什么条件"；只写"与基线比较"是断言，不是方法。

### E3 参数设置

要回答每个参数的：`名称 / 取值 / 单位 / 作用对象(scope) / 来源(哪份材料的哪一处) / 是否确认生效`。

- 一个参数一行，**不同 scope 不合并**（train 与 test 的学习率是两行；dry 与 wet 的活化温度是两行）。
- 取值写法保留原文形态（`1 A/g`、`0.5- and 10.5-Ah`），不要在正文里换算（见第 3 节单位规则）。
- 参数一律进参数溯源表，正文引用表里的同一值，二者必须逐字一致。

### E4 步骤序列

要回答：按真实执行顺序的每一步——**输入 / 操作 / 输出 / 判据（什么时候算这步完成或失败）**。

- 一步只放一个动作。`"样品经洗涤、干燥后在 700 °C 活化 2 h"` 至少是三步：洗涤（介质/次数/终点）、干燥（温度/时长/气氛）、活化（升温速率/终温/保温时长/气氛/冷却方式）。材料没写的子条件进待补清单，不要合并吞掉。
- 写清规模与容器（`在 100 mL 三口烧瓶中加入…`），否则无法复做。
- 循环/批处理要写清迭代次数与终止条件。

### E5 测量与统计方法

要回答：指标定义与计算式、测量装置与采样设置、重复次数、误差表示（SD/SEM/95% CI，并写 n）、统计检验名称与显著性阈值、是否多重比较校正、软件与版本。

- `p < 0.05` 写成 `p > 0.05` 是事实错误；`mean ± SD (n=3)` 不能写成 `mean ± SEM`。
- 只写"进行了统计学分析"= 缺口，进待补清单。

### E6 重复与盲法

要回答：独立重复次数、技术重复次数、是否随机化（怎么随机）、是否盲法（谁盲、盲什么）、异常值/失败样本如何处理。

- 三者（重复、随机化、盲法）在材料里常常只提到一个。**没提到就是没提到**，写进待补清单，不要写"实验重复三次以保证可靠性"这种通用句——那是补造。
- 若材料明确写了"单次实验"，如实写单次，并在限制条件里说明它对结论的影响。

## 3. 参数溯源表（核心交付物，先于正文写）

表在 `/app/output/parameter_provenance.md`，一行一个参数：

| id | 名称 | 取值 | 单位 | scope | 生效性 | 来源材料 | 锚点 | 原文引文 | 冲突 |
|---|---|---|---|---|---|---|---|---|---|

- `id` 用 `P-01` 递增；**同一个 id 必须同时出现在 `claims.json` 与 `result.json` 的参数数组里**，这样 `pg_evidence.py check` 的逐行输出就是这张表的验收单。
- `生效性` 取第 4 节的 L1–L6。
- `原文引文` 是锚点文本里的连续片段，含数值与单位；空引文的行不允许存在。

**单位与有效数字规则**（会被人工复核，也会被数字核验抓住）：

1. 表格"取值"列保留材料原文的数值+单位，**不做静默换算**；需要统一单位时另开"归一值"列，并写明换算因子与依据锚点。
2. 不要擅自加精度：原文 `25 °C` 不写 `25.0 °C`；原文 `0.5 A` 不写 `500.0 mA`。
3. 正文里的数字必须与表内**同一行、同一值**；正文出现表里没有的数字 = 编造。
4. 数字核验只认引文里出现过的数：如果你在命题里写换算后的值（如把 `0.5 A` 写成 `500 mA`），核验会报 `WARN ... numbers not supported`——这是**软失败**（退出码仍为 0，但会写进 `evidence-check.json`，评审可见）。**换算值只放表格"归一值"列，不进命题文本**；命题写原文数值。

## 4. 取值生效性阶梯（同一参数多来源时用）

材料里同一个参数常出现在多处，按下面顺序取"最有效"的一个写进正文：

| 级别 | 来源 | 说明 |
|---|---|---|
| L1 | 运行日志/执行记录里的实测值 | 最高，代表真实发生 |
| L2 | 命令行覆盖、环境变量、启动脚本里的显式赋值 | 次高 |
| L3 | 配置文件中被实际引用的键值（键名精确匹配） | 需要能指到"哪个配置文件的哪个键" |
| L4 | 协议/方法文档写的期望值 | 只能证明"计划" |
| L5 | 论文正文/摘要的叙述值 | 转述，可能四舍五入 |
| L6 | 代码默认值 | 最低，且必须注明"默认值（未确认生效）" |

处理规则：

- 正文写 L1–L5 中级别最高者；若 L1 与 L3 不一致，正文写 L1，同时写"配置为 X，运行日志实测为 Y"，并把该参数记入 `conflicts`。
- 只有 L6 时，正文写"默认值（材料未确认实际生效）"，并进待补清单。
- **禁止**：取平均、取"看起来更合理"的值、把 L4 的期望值写成已执行值。

## 5. 写 methods 正文（`/app/output/methods.md`）

顺序跟材料里的真实工序走，一般形如：

```markdown
# <章节标题，与任务要求一致>
## <小节 1：材料与设备>      # E1
## <小节 2：样品制备/数据准备>  # E4 的步骤序列
## <小节 3：实验设置与参数>    # E2 + E3
## <小节 4：测量与统计>        # E5 + E6
## <小节 5：对照与重复>
```

写作规则：

- 每句只放一个可核验事实；含数值的句子在句末标 `<sup>[P-07]</sup>` 指回参数表 id，或标 `(p.3 p03-b012)` 指回锚点定位。**读者应能从正文任何一个数字跳到溯源表再到原文。**
- 时态与事实层：材料有执行记录 → 过去时"加入/测得"；只有协议 → "按协议，样品将…"或"协议规定…"，不得写成已执行。
- 不写通用套话（"严格按照标准操作""以确保实验的准确性"）——它们既不可核验也不增加信息量，还稀释真实要素。
- 正文不写参数表里没有的数值、版本、条件。写不出就写 `<待补 G-03>` 并在缺口清单里展开。
- 长度服从任务要求；任务给了字数上限时，先删套话，**不删参数**。

## 6. 可复现性体检（"陌生人测试"）

写完正文，假装你是没见过这套实验的读者，只读 `methods.md` + 参数表，逐条打分（✅有据 / ❌缺 / ⚠️有歧义）：

1. 材料能买到/能获得吗（名称、规格、供应商）？
2. 仪器型号与关键附件齐吗？
3. 软件名称与版本、运行环境齐吗？
4. 随机种子与重复次数写了吗？
5. 样本量 n 与排除规则写了吗？
6. 分组/随机化方式写了吗？
7. 每步的输入、操作、输出、判据齐吗（E4）？
8. 关键中间量（温度/时间/浓度/压力/流量/升温速率）齐吗？
9. 数据划分（训练/验证/测试）与防泄漏条件写了吗？
10. 统计方法与误差表示（SD/SEM/CI + n）写了吗？
11. 对照是否同条件/同预算写了吗？
12. 代码版本、命令、数据获取方式写了吗？

12 问里任何 ❌/⚠️ 必须在 `repro_checklist`（或契约对应字段）里留一行，并指向缺口 id 或冲突 id。**体检结果不许写成"整体良好"**，要写成 12 行三态。

"做得着"的判定落在这 12 问上；答不上第 4、5、7、8 条时，即使正文通顺，也应把 `status` 降为 `partial` 并说明。

## 7. 缺口清单（`/app/output/gaps.md`）——不是"信息不足"，是具体问题

每条缺口：

```markdown
### G-03 活化升温速率
- 要素：E4（步骤序列）
- 现状：材料只写"700 °C 活化 2 h"，未给升温速率
- 为什么需要：升温速率决定孔结构与比表面积，缺它无法复做
- 待确认问题：以多少 °C/min 从室温升到 700 °C？（作者/设备手册）
- 已查位置：protocol.md p.2；params.cfg（无该键）；run.log（无该行）
```

规则：

- 问题必须**可被一句话回答**（"KOH 与炭的质量比是多少？"），不许写"信息不足""请补充细节"。
- 每条缺口写清"已查过哪些位置"，证明是材料缺，不是你没找。
- 缺口数量与 `coverage`/`counts` 里的数字一致；缺口清单与 `uncertainties` 内容一致（前者面向作者，后者面向机器）。

## 8. 结果 JSON 的字段语义

以 `case.json` 的 `required_fields` 为准；字段名不一致时按下表最近的语义映射。

| 字段（默认） | 内容 | 判定标准 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 六类要素全有据且双核验全绿才 `complete`；有缺口或冲突 → `partial` |
| `methods_chapter`（或 `methods` / `text`） | 正文全文（也可给路径+摘要） | 每个数值可追到参数表与锚点 |
| `parameters` | 参数溯源表数组 | 每项含 `id/name/value/unit/scope/anchor_id/quote`；与 `parameter_provenance.md` 一致 |
| `steps` | 步骤数组 | 每步含 `step/input/action/output/criterion/anchor_id` |
| `materials` / `instruments` / `software` | E1 要素 | 名称+规格/版本；未报告写 `not_reported` 并进缺口 |
| `samples` / `groups` | E2 要素 | 含 n、纳入排除、对照对象与条件 |
| `statistics` | E5 | 指标、误差类型、检验名、阈值 |
| `replication` / `blinding` | E6 | 独立重复/技术重复/随机化/盲法四问 |
| `repro_checklist` | 12 问三态 | 每行含 `question/state/anchor_id_or_gap` |
| `gaps`（或 `missing` / `confirmations`） | 缺口清单数组 | 每项 `id/element/question/why/how_to_confirm/checked[]` |
| `conflicts` | 冲突数组 | 每项含两处来源锚点与各自取值 |
| `anchors` | 实际被引用的锚点 | `{id, locator, quote, used_by[]}`，不堆全量索引 |
| `coverage` | 要素覆盖率、材料数、表格/扫描页统计 | 数字用实际统计 |
| `uncertainties` | 读不出/需人工确认 | 每条 `where/issue/handling` |

字段名映射：含 `param` → 参数表；`step|procedure` → 步骤；`material|reagent` → E1 材料；`instrument|equipment|software|env` → E1 设备；`sample|group|cohort` → E2；`statistic|analysis|test` → E5；`repeat|blind|random` → E6；`gap|missing|confirm|todo` → 缺口；`conflict` → 冲突；`anchor|evidence|source` → 锚点；`coverage|count` → 统计；`repro|checklist` → 体检；`limit` → 限制条件。

## 9. 交付前双核验（全绿才交付）

```sh
# 9a. 证据核验：把正文里每个含事实的句子写成一条 claim（id 与参数表 id 对齐）
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json --report /app/output/evidence-check.json
# 9b. 契约核验：字段齐、case_id 一致、status 与证据相符
python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json --report /app/output/contract-check.json
```

`claims.json` 最小形状：

```json
{"claims": [
  {"id": "P-07", "claim": "活化温度为 700 °C，保温 2 h。", "kind": "parameter",
   "anchors": [{"anchor_id": "protocol-0012", "quote": "activated at 700 C for 2 h"}]}
]}
```

- `pg_evidence.py check` 逐条判：锚点存在吗、引文逐字在锚点里吗、命题里的数字被引文支撑吗。**有 FAIL 先改产物**（改引文、改命题、降级为缺口），不要改核验结果。
- `pg_contract.py verify` 判：`case_id` 一致、必填字段不空、`status` 与证据相符（`complete` 但有缺口会被 WARN）。
- 两个退出码都是 0 才算交付完成；任何一个非 0，在 `uncertainties` 写清哪条没过、为什么。
- 注意两种失败级别：`quote not found verbatim` / `anchor does not exist` 是**硬失败**（exit 1，必须修）；`numbers not supported` 是**软失败**（exit 0，输出 `WARN`，但会留在报告里）。交付前应把 number gaps 也清到 0——留着等于在自检报告里写"这里有个数没有出处"。

## 10. 人读产物（`/app/output`）

| 文件 | 内容 |
|---|---|
| `methods.md` | 方法正文（第 5 节），数值带 `[P-xx]` 指回溯源表 |
| `parameter_provenance.md` | 参数溯源表（第 3 节），含锚点与原文引文 |
| `gaps.md` | 待补清单（第 7 节） |
| `result.json` | 机器契约 |
| `evidence-check.json` / `contract-check.json` | 两份自检报告 |

三份人读文件之间、以及与 `result.json` 之间，**同一事实必须同值同源**。评审会拿正文里的一句话回查溯源表，再回查原文。

## 11. 预算与失败处理

预算：**64 次模型请求 / 900 秒 / 单次回复 16k tokens**。落盘节奏：索引→参数表→正文→体检→缺口→核验，每步做完就写文件，别憋到最后。

| 现象 | 处置 |
|---|---|
| PDF 页 WARN `no text layer`（扫描页） | 该页无锚点。仅用有锚点的材料写正文；`uncertainties` 记录"第 N 页为扫描页，无法机械核验"，`status` 至少 `partial` |
| build 报 `WARN <file> failed: ...`（某些 PDF 结构异常） | 该文件的锚点可能只建了一半：先 `show <index> --source <name> --limit 5` 看能否命中，能命中就继续用；`coverage` 记录 WARN 原文与被跳过的锚点类型 |
| 需要引用表内数值 | `table-row` 锚点是否存在取决于 PDF 结构（有时只有表注 `kind: table`）。引用前先 `--grep` 该数值，确认它落在某个锚点文本里；不在就**不得引用**，`coverage.tables_parsed` 如实记 0 |
| 引文里出现丢字/断行空格（`in uence`、`1 mol/L 盐酸 超声`） | 这是 PDF 抽取产物，**引文照抄**，不许顺手补字或重排空格；补字会导致 `quote not found verbatim`。需要说明时写进 `uncertainties` |
| 材料只有协议/无执行记录 | 只写"预定方法"，用"协议规定/计划"措辞；生效性标 L4；进 `uncertainties` |
| 同一参数多处冲突 | 按第 4 节取 L1 并在正文注明配置值；该参数进 `conflicts`；不取平均 |
| 完全无材料 / 全部不可读 | `status=blocked`（或 `partial`），正文只写材料清单与六类缺口，不生成任何数值；`uncertainties` 写人工接管点 |
| 材料超长（几十页/上百段） | 用 `--section` / `--grep` 局部读取，先写六类骨架再补细节；不要一次把索引灌进上下文 |
| 时间不够 | 先保 `result.json` + `parameter_provenance.md` + `gaps.md`（可核验的部分），正文标 `status=partial` 并写清未完成小节 |

任何失败都要留下"哪一步、哪份材料、什么报错"的痕迹，便于人工接管。

## 12. 最小示例（合成材料，**示意，非正式答案**）

输入 `protocol.md`（合成）：

```markdown
## 2.1 Sample preparation
Lotus-pod carbon (2.0 g) was mixed with KOH at a mass ratio of 1:3 and activated at 700 C for 2 h.
```

`case.json`：`{"case_id": "demo-05", "output_contract": {"required_fields":
["case_id","status","methods_chapter","parameters","gaps","anchors","uncertainties"]}}`

调用顺序与预期输出：

```sh
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold input/case.json --out out/result.json
# scaffolded out/result.json: 7 required fields (5 created now)
python3 /skills/weekly-skill/scripts/pg_index.py build input --out work/index.json
# indexed 1 sources -> 2 anchors (work/index.json)
python3 /skills/weekly-skill/scripts/pg_index.py show work/index.json --grep "KOH"
# [protocol-0002] paragraph  lines 2-2  Lotus-pod carbon (2.0 g) was mixed with KOH at a mass ratio of 1:3 ...
```

参数表得到 4 行（P-01 炭质量 2.0 g、P-02 质量比 1:3、P-03 活化 700 °C、P-04 保温 2 h），**升温速率没有来源 → G-01 待补**。正文只写这四条 + `<待补 G-01>`；`claims.json` 四条全部过核验；`status` 写 `partial`（有缺口）。

示例数值仅用于演示接口形状，正式案例一律以 `/input` 真实材料为准。
