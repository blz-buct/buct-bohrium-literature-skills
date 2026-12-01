---
name: nanopub-atomic-provenance
description: Split a supplied paper into atomic assertions that each carry exactly one checkable claim, bind every assertion to a verbatim quote with an exact locator (page / paragraph / table row / character offset), attach provenance, and export a machine-readable nanopublication (TriG + result.json + assertion ledger). All assertions must be extracted from the material during this run; a pre-existing claim list is never accepted as the answer.
---

# Nanopublication：原子断言 + 逐字证据 + 可解析导出

这个 Skill 不写"论文摘要"，而是把论文压成**一条条能各自判断真假的断言**，每条挂一段**逐字**原文和**精确定位**，再导出可被下游程序直接解析的 nanopublication。

判分关键词同样是 `genuinely-derived`：断言必须**本次从材料抽取**。看到 `"derived": false`、`"source": "provided_claims"` 这类"别人给了清单"的形状，评委会直接判非派生。

三条铁律：

1. **骨架跟材料**：拆多少条断言、按什么顺序，由论文自己的论证结构决定，不套"每段三条"的模板。
2. **每条断言挂 anchor + 逐字引文 + 定位**：`quote` 必须是锚点文本里的连续片段；定位精确到页/段/表行/字符偏移。
3. **读不出写 uncertainties，不许编**：原文没写的年份、DOI、阈值一律 `not_reported` + warning，不推断、不补全。

> **附加硬约束（违反即被判非派生）**：材料里若夹带一份 `assertions.json` / `claims.json` 之类的现成断言表，它**只是线索**，不是结果。每条都要回原文重新核对引文与定位，核对不过就丢弃；不许整份搬运，不许把 `derived` 标成 `false` 交付，不许出现 `"source": "provided_claims"` 这种形状。

本 Skill 的四个落点与题目要求的对应关系：

| 题目要求 | 本 Skill 的落点 |
|---|---|
| 拆得细（一段结论拆成若干可判断真假的断言） | 第 2 节五问闸门 + 单句支撑判据 |
| 对得上（最小证据片段 + 可指出的原文位置） | 第 3 节最小充分片段 + locator/字符偏移 + 四态 |
| 追得回（断言→证据→论文→版本链路完整） | 第 5 节 provenance + 第 6 节四图 TriG |
| 读得懂（导出结构可被下游直接解析） | 第 6 节 TriG 规范 + 第 8 节字段语义（`references/field-and-trig-dictionary.md` 给完整骨架） |

## 0. 先读契约，再动手

```sh
ls -la /input; cat /input/case.json; cat /input/task.md
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`output_contract.required_fields` 是硬契约，字段名照抄。`scaffold` 会生成 `result-checklist.md`——那是你的交付清单。字段名与第 8 节不同以 `case.json` 为准，用第 8 节的映射表对应。

同时确认输入形态：PDF、Markdown、JATS XML、DOCX、JSON 都支持索引；**先看 `ls` 与首个文件头**，不要凭文件名猜材料类型。

## 1. 建索引：论文 → 锚点

```sh
python3 /skills/weekly-skill/scripts/pg_index.py build /input --out /app/work/index.json
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --limit 40
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --grep "0.87" --limit 20
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --source paper --section Results
```

每个锚点有稳定 id（`paper-0066`）、类型（`paragraph` / `table-row` / `caption` / `equation` / `heading`）与定位：

| 定位形态 | 含义 |
|---|---|
| `p.3 p03-b008` | 第 3 页第 8 个文本块 |
| `lines 88-92` | Markdown/纯文本的行区间（1-based，含首含尾） |
| `t.2 row 5` | 第 2 张表的第 5 行（1-based，含表头行） |
| `JATS id=Par21` | XML 元素 id |

**断言只能引用索引里存在的 id**；引文只能引用该锚点 `text` 里的连续片段。

## 2. 原子拆分：一条断言 = 一个可判断真假的主张

**原子判据**：一条断言只含一个主张，且能被**单句**（同一锚点内的一段连续文本）支撑。需要两句话拼起来才成立的，是两条断言或一条过宽的断言。

### 2.1 拆分算法（逐步执行）

1. 先定位"含结论的锚点"：`--grep` 结果里的 Results / Discussion / Abstract 段，与含数字、比较词、因果词的句子。
2. 按句切；单句里含并列（`and` / `；` / `以及`）、因果（`因此` / `导致` / `because`）、条件（`在…条件下` / `when`）的，继续按分句切。
3. 每个候选过一次五问闸门：

| # | 闸门 | 不过就 |
|---|---|---|
| 1 | 能否被判真或假（不是"值得关注"这种评价） | 丢弃或改写为可判形式 |
| 2 | 主语唯一（一个主体；`A 与 B 均…` 拆两条） | 拆 |
| 3 | 关系唯一（一个谓词；`提高且稳定` 是两个关系） | 拆 |
| 4 | 限定词归位（温度/条件/时间点/剂量只作用于它管辖的那条） | 拆或补 qualifier |
| 5 | 数值齐（值 + 单位 + 比较符 + 条件同时出现或可指向同一锚点） | 补引文或降级为 gap |

4. 给每条定层级：`measured`（作者实测结果）/ `interpreted`（作者解读）/ `inferred`（你的推断，必须在文本里写明"推断"，且不进结论）。

### 2.2 常见拆分陷阱

| 原句形态 | 错误做法 | 正确做法 |
|---|---|---|
| `A 组准确率为 0.87，B 组为 0.79` | 一条断言塞两个数 | 两条断言，各自引文 |
| `M 优于基线，因为去掉了模块 C` | 一条断言含比较+因果 | 两条：比较（measured）+ 因果（interpreted） |
| `在 25 °C 下循环 5 min 后容量下降 12%` | 把条件丢掉只留 `下降 12%` | 条件进 qualifier，引文必须含 `25 C` 与 `5 min` |
| `未观察到显著差异（p > 0.05）` | 写成"无差异" | 断言写"未见显著差异"，引文含 `p > 0.05`；不得改写为 `p < 0.05` |
| `如表 3 所示，A 高于 B` | 只引表注 | 引表行（值）+ 表头（单位/列名）两条证据 |

### 2.3 数量与覆盖

- 断言数量由材料决定，**不要凑数**：一段只支持一条就写一条；一段支持五条就写五条。
- 但要做覆盖自检：Abstract/Results 里的每个数值结论至少对应一条断言；未抽的段落要在 `coverage` 里说明原因（纯背景、纯方法、图内信息）。

## 3. 证据绑定：最小充分片段 + 精确定位

每条断言至少一条证据：

```json
{"evidence_id": "E-07",
 "anchor_id": "paper-0066",
 "locator": "p.3 p03-b008",
 "quote": "The maximum capacity of these cells is 31.7 Ah, while the minimum one is 18.7 Ah.",
 "char_start": 0, "char_end": 88,
 "kind": "direct"}
```

规则：

- **逐字**：大小写、空格会被规范化，但**词序、数值、单位、符号必须一字不差**。原文 `in uence`（PDF 丢字）就照抄，不要好心补成 `influence`——补了就 `quote not found verbatim`。
- **最小充分**：够支撑这条断言的最短连续片段；不要把整段贴上来（评委会判"证据不精确"）。
- **位置精确**：`locator` 用索引给的定位；`char_start/char_end` 是该引文在锚点 `text` 里的字符偏移（可用 Python 切片自证：`text[start:end] == quote`）。
- **多证据组合**：表内数值需要"表头/单位"与"数据行"两条证据；跨图表的结论要分别引用图注与正文，**不许把两段拼成一条引文**。
- **四态标注**：`direct`（原文直接陈述）/ `indirect`（需一步推理，说明推理步）/ `conflicting`（原文有相反陈述，两处都引）/ `insufficient`（证据不足，该断言不进结果，进 `uncertainties`）。

一个引文存在 ≠ 断言被支持。例：原文说"A 在 D1 上 0.87"，你写"A 在 D2 上 0.87"——引文在，但支撑错了对象，这类必须靠第 5 节的复核抓出来。

## 4. 结构化：subject / relation / object / qualifier

```json
{"subject": "method M", "relation": "has_accuracy",
 "object": {"value": "0.87", "unit": "1"},
 "qualifier": {"dataset": "D1", "repetition": "5-fold CV, 10 repeats"}}
```

关系用受控词表（选最贴近的一个，不自由造词）：

| 语义类 | 可用 relation | 对应 AIDA/ASSOC |
|---|---|---|
| 比较 | `higher_than` / `lower_than` / `no_significant_difference` | ASSOC + 比较限定 |
| 因果 | `causes` / `leads_to` / `contributes_to` | ASSOC（因果需谨慎，多为 interpreted） |
| 关联 | `associated_with` / `correlates_with` | ASSOC |
| 取值 | `has_value` / `measured_as` | AIDA（Attribute-Value） |
| 归属 | `has_property` / `contains` / `part_of` | AIDA |
| 方法 | `uses_method` / `evaluated_on` | ASSOC |
| 否定 | 用 `not_` 前缀 + 原 relation（`not_associated_with`） | 否定必须显式 |

- **方向性**：`A increases B` ≠ `B increases A`。有方向的关系必须在 `subject`/`object` 上体现，不能靠引文顺序暗示。
- **否定与限定跟随其管辖断言**：`not` 作用在哪条就写在哪条，不能提到父级。
- **置信度**：`confidence` 是 0–1 的数，`confidence_reason` 必须写**依据**（直接数值 + 重复次数 → 高；间接推理/单次 → 低），不许写"合理估计"。

## 5. 来源与 provenance（链路必须完整）

每个 nanopublication 要能回答：这条断言来自哪篇论文的哪一段、谁在什么时候用什么方法抽的、能不能回到原文。

```json
{"paper": {"source_id": "paper", "title": "…", "authors": ["…"], "year": 2024,
           "doi": "not_reported", "sha256": "<index 里锚点的 sha，或材料文件哈希>"},
 "extraction": {"extractor": "dsh-agent", "extracted_at": "2026-12-01T09:40:00+08:00",
                "method": "pg_index.py build /input --out /app/work/index.json; 见 assertions.md 的 grep 记录"},
 "chain": ["paper:paper", "anchor:paper-0066", "evidence:E-07", "assertion:A-07"]}
```

- `doi` / `year` / `authors` 材料没写 → `not_reported`，并在 `uncertainties` 记 warning。**不许按标题猜 DOI，不许按期刊猜年份。**
- `extracted_at` 用本次运行的时间（取系统时间，不写死）。
- `method` 写清"本次运行实际用了什么命令/索引"，不要写"依据领域知识"。

## 6. 导出：`nanopub.trig`（TriG，四图）

四个命名图：`Head`（入口）/ `assertion`（断言本体）/ `provenance`（证据与来源）/ `pubinfo`（本记录自身的出版信息）。断言与证据的指向关系放 assertion 图，证据节点、来源实体、抽取活动放 provenance 图。

```trig
@prefix np:   <http://www.nanopub.org/nschema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix pav:  <http://purl.org/pav/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
@prefix ex:   <https://example.org/case/> .

ex:Head {
  ex:NP a np:Nanopublication ;
    np:hasAssertion ex:assertionGraph ;
    np:hasProvenance ex:provenanceGraph ;
    np:hasPublicationInfo ex:pubinfoGraph .
}

ex:assertionGraph {
  ex:A-07 a np:Assertion ;
    rdfs:label "method M has accuracy 0.87 on D1" ;
    ex:subject "method M" ;
    ex:relation "has_accuracy" ;
    ex:objectValue "0.87" ;
    ex:objectUnit "1" ;
    ex:qualifier "dataset D1; 5-fold CV, 10 repeats" ;
    ex:claimLevel "measured" ;
    np:hasEvidence ex:E-07 .
}

ex:provenanceGraph {
  ex:A-07 prov:wasDerivedFrom ex:E-07 .
  ex:E-07 a np:Evidence ;
    ex:anchorId "paper-0066" ;
    ex:locator "p.3 p03-b008" ;
    ex:charStart 0 ; ex:charEnd 88 ;
    ex:evidenceKind "direct" ;
    ex:quote "The maximum capacity of these cells is 31.7 Ah, while the minimum one is 18.7 Ah." .
  ex:E-07 prov:wasQuotedFrom ex:paper .
  ex:paper a prov:Entity ;
    ex:sourceId "paper" ; ex:title "…" ; ex:year "2024" ; ex:doi "not_reported" ;
    ex:sha256 "…" .
  ex:extraction a prov:Activity ;
    prov:startedAtTime "2026-12-01T09:40:00+08:00"^^xsd:dateTime ;
    prov:used ex:paper ;
    prov:wasAssociatedWith "dsh-agent" ;
    ex:method "pg_index.py build /input --out /app/work/index.json" .
}

ex:pubinfoGraph {
  ex:NP pav:createdBy "dsh-agent" ;
    pav:createdAt "2026-12-01T09:40:00+08:00"^^xsd:dateTime ;
    pav:createdWith "scripts/pg_index.py" ;
    ex:confidence "0.95" ;
    ex:confidenceReason "正文直接给出数值，且注明 5 折交叉验证重复 10 次" ;
    ex:license "CC0-1.0" .
}
```

导出规则：

- 断言节点 id 用 `ex:A-01` 递增，**与 `claims.json` 的 `id`、`assertions.md` 的行号一一对应**。三处同 id，`pg_evidence.py check` 的逐行输出就是 TriG 的验收单。
- `ex:quote` 里的引文必须与 `claims.json` 里已过核验的 `quote` **逐字相同**（含 PDF 丢字），不改写、不截断、不补字。
- TriG 里出现的每个 `ex:anchorId` 必须在 `index.json` 里存在；出现的每个数值必须在该引文里。
- 缺 DOI/年份用 `"not_reported"`，不要留空、不要编一个像样的 DOI。

## 7. 双核验（全绿才交付）

```sh
# 7a. 证据核验：每条断言一条 claim，id 与 TriG / assertions.md 对齐
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json --report /app/output/evidence-check.json
# 7b. 契约核验
python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json --report /app/output/contract-check.json
```

`claims.json`：

```json
{"claims": [
  {"id": "A-07", "claim": "方法 M 在数据集 D1 上的准确率为 0.87。", "kind": "measured",
   "anchors": [{"anchor_id": "paper-0066", "quote": "method M achieves 0.87 accuracy on D1"}]}
]}
```

- `check` 逐条判：锚点存在吗、引文逐字在锚点里吗、命题数字被引文支撑吗。**有 FAIL 改断言/引文，不要改核验结果。**
- 两种失败级别：`quote not found verbatim` / `anchor does not exist` 是**硬失败**（exit 1，必须改）；`numbers not supported` 是**软失败**（exit 0 + `WARN`，写进报告）。交付前把两者都清到 0。
- `quote not found verbatim` 的常见原因：你"顺手修正"了 PDF 丢字（`in uence` → `influence`）、改了大小写数值、跨段拼接。照原文抄。
- `verify` 判 `case_id` 与必填字段。两码皆 0 才算完成。

## 8. 结果 JSON 的字段语义

以 `case.json` 为准；字段名不同按下表映射。

| 字段（默认） | 内容 | 判定 |
|---|---|---|
| `case_id` | 照抄 | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 全断言过核验、导出齐、无未处理缺口才 `complete` |
| `assertions` | 断言数组 | 每项 `id/claim/subject/relation/object/qualifier/claim_level/evidence_ids/confidence` |
| `evidence` | 证据数组 | 每项 `id/anchor_id/locator/quote/char_start/char_end/kind` |
| `nanopub` | 打包对象 | `assertion`（或 `assertions`）、`evidence`、`provenance`、`pubinfo` 四个子块 |
| `provenance` | 来源链 | `paper{...}` / `extraction{...}` / `chain[]` |
| `pubinfo` | 记录元数据 | `creator/created_at/license/confidence_reason` |
| `counts` | 计数 | `assertions/evidence/warnings/errors`，数字用实际统计 |
| `validation` | 自检结果 | `valid`、`defects[]`、`coverage{...}` |
| `coverage` | 覆盖 | 抽了哪些段落、未抽的段落及原因、图表处理情况 |
| `trig_path` | TriG 路径 | `/app/output/nanopub.trig` |
| `anchors` | 实际引用的锚点 | `{id, locator, quote}`，只列用到的 |
| `warnings` / `uncertainties` | 缺元数据/读不出 | 每条 `where/issue/handling`；DOI 缺失必须在此 |

字段名映射：含 `assert|claim|statement` → `assertions`；`evidence|proof|span` → `evidence`；`proven|source|meta|paper` → `provenance`；`trig|rdf|export|serial` → `trig_path`；`valid|check|defect|error` → `validation`；`count|stat` → `counts`；`coverage|paragraph` → `coverage`；`anchor|locat` → `anchors`；`warn|uncertain|gap|missing` → `warnings`。

## 9. 人读产物：`/app/output/assertions.md`

```markdown
# <论文标题> — 断言清单
> 来源：`paper.pdf` ｜ 锚点：163 ｜ 断言：12 ｜ 状态：complete
> 抽取：2026-12-01T09:40+08:00 ｜ 方法：pg_index.py build /input（486 锚点）

## 断言
| # | 断言 | 关系 | 限定 | 证据（定位） | 引文 | 层级 | 置信 |
|---|---|---|---|---|---|---|---|
| A-01 | 电池组最大容量 31.7 Ah、最小 18.7 Ah | has_value | 25 °C，实测 | paper-0066（p.3 p03-b008） | "The maximum capacity…" | measured | 0.95 |

## 覆盖与缺口
- 已抽段落：p.1 p01-b005 …；未抽：p.6 表 3（表行未结构化，见 warnings）
- 缺元数据：DOI `not_reported`（材料未给）

## 复核记录（本次实际执行的检索）
    pg_index.py show index.json --grep "capacity" --limit 20   # 命中 18 条，采用 5 条
```

`assertions.md` 与 `result.json`、`nanopub.trig` 必须同 id、同引文；评审会拿清单里一行回查原文。

## 10. 预算与失败处理

预算：**64 次模型请求 / 900 秒 / 单次回复 16k tokens**。落盘节奏：索引→断言草表→逐条引文→TriG→核验，每步做完就写文件。

| 现象 | 处置 |
|---|---|
| 扫描页 / 无文字层（WARN `no text layer`） | 该页无锚点。不抽该页断言；`warnings` 记"第 N 页无文字层"，`coverage` 记 `scanned_pages`，`status` 至少 `partial` |
| build 报 `WARN <file> failed`（某些 PDF 结构异常） | 锚点可能只建了一半：`show --source` 验证能否命中。注意 `counts.sources` 可能为 0 而 `counts.anchors` 仍有数百——以 `show` 能否命中为准 |
| 需要引用表内数值 | `table-row` 锚点是否存在取决于 PDF 结构（有时只有表注）。引用前 `--grep` 该数值确认落在锚点里；不在就不得引用，`coverage` 记 `tables_parsed=0` |
| 引文含排版丢字（`in uence`、`signi cant`、`Identi er`） | 照抄丢字形态，这是抽取产物；补字会让 `quote not found verbatim` 硬失败。需要说明时写 `warnings` |
| 无 DOI / 无年份 / 无作者 | `not_reported` + `warnings` 一条，**不编** |
| 材料是片段（只有 Results） | 只抽该片段支持的断言；`coverage` 写"材料仅含 X 节"，`status=partial` |
| 材料里夹带现成断言清单 | 当线索：逐条回原文核对 `quote` 与 `locator`；核不过的丢弃并在 `warnings` 记"provided claim N rejected: quote not found" |
| 断言找不到支撑片段 | 该断言标 `insufficient`，不进结果，进 `uncertainties`（写清找了哪些 grep） |
| 断言与证据冲突（原文说反了） | 两条都引（`kind: conflicting`），断言写"材料内存在相反陈述"，不二选一 |
| 超长（百页 / 上千锚点） | 用 `--section` / `--grep` 局部读，先抽 Abstract+Results，再补 Discussion；不一次灌全索引 |
| 时间不够 | 先保 `result.json` + `nanopub.trig` + `assertions.md`（已核验部分），`status=partial` 并写清未抽范围 |

## 11. 最小示例（合成材料，**示意，非正式答案**）

材料 `paper.md`（合成）：

```markdown
## Results
Method M achieves 0.87 accuracy on D1, while baseline B reaches 0.79 on the same split.
Removing module C reduces accuracy by 0.04 on D1.
```

`case.json`：`{"case_id": "demo-09", "output_contract": {"required_fields":
["case_id","status","assertions","evidence","provenance","counts","uncertainties"]}}`

拆出 3 条断言：

| id | 断言 | 关系 | 层级 | 引文 |
|---|---|---|---|---|
| A-01 | M 在 D1 上准确率 0.87 | `has_value` | measured | `Method M achieves 0.87 accuracy on D1` |
| A-02 | B 在同一划分上准确率 0.79 | `has_value` | measured | `baseline B reaches 0.79 on the same split` |
| A-03 | 去掉模块 C 使 D1 准确率下降 0.04 | `causes` | interpreted | `Removing module C reduces accuracy by 0.04 on D1` |

A-02 的引文单独不成立（缺主语），需与 A-01 同一锚点一起引用；A-03 是作者的解释性表述，标 `interpreted` 而不是 `measured`。DOI 缺失 → `not_reported` + warning。

示例数值仅用于演示接口形状，正式案例一律以 `/input` 真实材料为准。
