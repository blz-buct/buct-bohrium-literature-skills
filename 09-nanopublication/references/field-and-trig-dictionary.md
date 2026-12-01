# 字段字典与 TriG 导出规范

> `case.json` 的 `output_contract.required_fields` 优先；字段名不同按第 5 节映射。

## 1. 顶层字段

| 字段 | 类型 | 内容 | 判定 |
|---|---|---|---|
| `case_id` | str | 照抄 `case.json` | 逐字一致 |
| `status` | str | `complete` / `partial` / `blocked` | `complete` 需：每条断言过核验 + 三件产物齐 + 无未处理 `insufficient` |
| `assertions` | array | 断言数组 | 见第 2 节；每条至少一条证据 |
| `evidence` | array | 证据数组 | 见第 3 节；`quote` 逐字、`anchor_id` 存在 |
| `nanopub` | object | `assertion` / `evidence` / `provenance` / `pubinfo` | 四个子块齐全（可为对象或数组） |
| `provenance` | object | 来源链 | `paper{...}`、`extraction{...}`、`chain[]` |
| `pubinfo` | object | 记录元数据 | `creator`/`created_at`/`license`/`confidence_reason` |
| `counts` | object | 计数 | `assertions`/`evidence`/`warnings`/`errors`，实际统计 |
| `validation` | object | 自检 | `valid`/`defects[]`/`coverage{...}` |
| `coverage` | object | 覆盖 | `paragraphs_total`/`paragraphs_used`/`uncovered[]`/`tables_parsed`/`scanned_pages` |
| `trig_path` | str | `/app/output/nanopub.trig` | 文件必须真实存在 |
| `anchors` | array | 实际引用的锚点 | `{id, locator, quote}`，不堆全量 |
| `warnings` | array | 缺元数据/降级 | `{where, issue, handling}`；DOI 缺失必须在此 |
| `uncertainties` | array | 无法判断 | 同 `warnings` 形状，语义更重（影响结论） |

## 2. `assertions[]`

```json
{"id": "A-07",
 "claim": "方法 M 在数据集 D1 上的准确率为 0.87。",
 "subject": "method M",
 "relation": "has_value",
 "object": {"value": "0.87", "unit": "1", "metric": "accuracy"},
 "qualifier": {"dataset": "D1", "cv": "5-fold", "repeats": 10},
 "claim_level": "measured",
 "evidence_ids": ["E-07"],
 "confidence": 0.95,
 "confidence_reason": "正文直接给出数值，并注明 5 折交叉验证重复 10 次",
 "derived": true,
 "derived_from_this_run": true}
```

- `id`：`A-01` 递增，与 `claims.json`、`nanopub.trig`、`assertions.md` 同 id。
- `derived` 必须为 `true`，且 `derived_from_this_run` 为 `true`；若材料里夹带现成清单，重核后保留的断言要在 `recheck` 字段写 `{from: "materials/assertions.json#3", checked_against: "paper-0066", result: "quote matched"}`。
- `object` 是对象或标量：单纯取值用 `{value, unit, metric}`，实体用 `{entity: "..."}`。
- `claim_level`：`measured` / `interpreted` / `inferred`；`inferred` 的 `claim` 文本必须含"推断"。

## 3. `evidence[]`

```json
{"id": "E-07", "anchor_id": "paper-0066", "locator": "p.3 p03-b008",
 "quote": "The maximum capacity of these cells is 31.7 Ah, while the minimum one is 18.7 Ah.",
 "char_start": 0, "char_end": 88, "kind": "direct", "source_id": "paper"}
```

- `id` 用 `E-01` 递增；一条断言可挂多条证据（表头+数据行）。
- `kind`：`direct` / `indirect`（须带 `reasoning`）/ `conflicting`（须带相反证据 id）/ `insufficient`（不进结果）。
- `char_start/char_end` 必须满足 `anchor_text[start:end] == quote`；核验器不查，人工会查。

## 4. TriG 规范

### 4.1 图结构

| 图 | 装什么 | 关键三元组 |
|---|---|---|
| `ex:Head` | 入口 | `np:hasAssertion` / `np:hasProvenance` / `np:hasPublicationInfo` |
| `ex:assertionGraph` | 断言本体 + 证据指针 | `a np:Assertion`、`ex:subject/relation/objectValue/qualifier/claimLevel`、`np:hasEvidence` |
| `ex:provenanceGraph` | 证据节点、来源实体、抽取活动 | `prov:wasDerivedFrom`、`ex:anchorId/locator/quote`、`prov:wasQuotedFrom`、`prov:startedAtTime` |
| `ex:pubinfoGraph` | 本记录元数据 | `pav:createdBy`、`pav:createdAt`、`ex:confidence`、`ex:license` |

### 4.2 完整骨架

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
  ex:A-01 a np:Assertion ; rdfs:label "..." ;
    ex:subject "..." ; ex:relation "has_value" ;
    ex:objectValue "0.87" ; ex:objectUnit "1" ;
    ex:qualifier "dataset D1" ; ex:claimLevel "measured" ;
    np:hasEvidence ex:E-01 .
}
ex:provenanceGraph {
  ex:A-01 prov:wasDerivedFrom ex:E-01 .
  ex:E-01 a np:Evidence ;
    ex:anchorId "paper-0066" ; ex:locator "p.3 p03-b008" ;
    ex:charStart 0 ; ex:charEnd 88 ; ex:evidenceKind "direct" ;
    ex:quote "..." .
  ex:E-01 prov:wasQuotedFrom ex:paper .
  ex:paper a prov:Entity ;
    ex:sourceId "paper" ; ex:title "..." ; ex:year "2024" ;
    ex:doi "not_reported" ; ex:sha256 "..." .
  ex:extraction a prov:Activity ;
    prov:startedAtTime "2026-12-01T09:40:00+08:00"^^xsd:dateTime ;
    prov:used ex:paper ; prov:wasAssociatedWith "dsh-agent" ;
    ex:method "pg_index.py build /input --out /app/work/index.json" .
}
ex:pubinfoGraph {
  ex:NP pav:createdBy "dsh-agent" ;
    pav:createdAt "2026-12-01T09:40:00+08:00"^^xsd:dateTime ;
    pav:createdWith "scripts/pg_index.py" ;
    ex:license "CC0-1.0" .
}
```

### 4.3 一致性规则（人工也会查）

1. `ex:A-xx` 的 id 集合 == `claims.json` 的 id 集合 == `assertions.md` 的表行号集合。
2. 每个 `ex:quote` 与 `claims.json` 里已过核验的 `quote` 逐字相同。
3. 每个 `ex:anchorId` 在 `index.json` 的 `anchors[].id` 里存在。
4. 引文里的数值 == `ex:objectValue`（或断言文本里的数值）。
5. 缺 DOI/年份用 `"not_reported"`，不留空、不编造。

## 5. 字段名 → 语义映射

| 字段名里出现 | 映射到 |
|---|---|
| `assert` / `claim` / `statement` / `triple` | `assertions` |
| `evidence` / `proof` / `span` / `support` | `evidence` |
| `proven` / `source` / `meta` / `paper` / `attribut` | `provenance` + `nanopub.provenance` |
| `trig` / `rdf` / `export` / `serial` / `artifact` | `trig_path` |
| `valid` / `check` / `defect` / `error` / `quality` | `validation` |
| `count` / `stat` / `summary` | `counts` |
| `coverage` / `paragraph` / `section` | `coverage` |
| `anchor` / `locat` / `position` | `anchors` |
| `warn` / `gap` / `missing` / `not_report` | `warnings` |
| `uncertain` / `unresolved` / `conflict` | `uncertainties` |

## 6. `assertions.md` 模板

```markdown
# <论文标题> — 断言清单
> 来源：<文件名> ｜ 锚点：N ｜ 断言：M ｜ 状态：complete
> 抽取：<时间> ｜ 方法：<本次实际命令>

## 来源元数据
| 项 | 值 | 出处 |
|---|---|---|
| 标题 | ... | 锚点 paper-0001 |
| DOI | not_reported | 材料未给（warning W-01） |

## 断言
| # | 断言 | 关系 | 限定 | 层级 | 证据定位 | 引文 | 置信 |
|---|---|---|---|---|---|---|---|

## 覆盖与缺口
## 复核记录（本次实际执行的 grep）
```

评审看这份清单时，会挑一行回查原文——所以**引文列必须能直接 Ctrl+F 命中原文**。

## 7. 三态判定

| status | 条件 |
|---|---|
| `complete` | 所有断言 `direct/indirect` 且过核验；四图 TriG 齐；无 `insufficient`；warning 仅限缺元数据 |
| `partial` | 有扫描页未抽、材料只有片段、表行未结构化、或缺 DOI 导致来源链不完整（已记 warning） |
| `blocked` | 材料完全不可读（扫描全篇/加密/空文件）——写清人工接管点，不输出伪造断言 |
