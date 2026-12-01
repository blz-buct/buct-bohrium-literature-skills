# 最小示例（合成材料，**示意，非正式答案**）

材料是编造的合成片段，只演示接口形状与判定顺序。正式案例一律以 `/input` 真实材料为准。

## 示意输入

`/input/paper.md`：

```markdown
# A Demo Study of Method M

## 4. Results

Method M achieves 0.87 accuracy on D1, while baseline B reaches 0.79 on the same split.
Removing module C reduces accuracy by 0.04 on D1.

## 5. Discussion

The improvement is therefore attributed to module C.
```

`/input/case.json`：

```json
{"case_id": "demo-09",
 "output_contract": {"required_fields":
   ["case_id","status","assertions","evidence","provenance","counts","trig_path","uncertainties"]}}
```

## 调用顺序（与 SKILL.md 一致）

```sh
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# scaffolded /app/output/result.json: 7 required fields (5 created now)

python3 /skills/weekly-skill/scripts/pg_index.py build /input --out /app/work/index.json
# indexed 1 sources -> 5 anchors (/app/work/index.json)

python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --grep "0.87" --limit 20
# [paper-0003] paragraph  lines 5-6  Method M achieves 0.87 accuracy on D1, while baseline B reaches 0.79 ...
```

## 拆分结果

| id | 断言 | 关系 | 限定 | 层级 | 引文 | 定位 |
|---|---|---|---|---|---|---|
| A-01 | M 在 D1 上准确率 0.87 | `has_value` | D1 split | measured | `Method M achieves 0.87 accuracy on D1` | lines 5-6 |
| A-02 | B 在同一划分上 0.79 | `has_value` | 与 A-01 同一 split | measured | `baseline B reaches 0.79 on the same split` | lines 5-6 |
| A-03 | 去掉模块 C 使 D1 准确率降 0.04 | `causes` | D1 | measured | `Removing module C reduces accuracy by 0.04 on D1` | lines 5-6 |
| A-04 | 提升归因于模块 C | `causes` | D1，作者解读 | interpreted | `The improvement is therefore attributed to module C` | lines 10-10 |

要点：A-02 的引文自身不完整（`same split` 指向前句），必须与 A-01 共用同一锚点，`qualifier` 写明。A-03 是实测差值（可标 `measured`）；A-04 是作者归因（只能标 `interpreted`），两者不可混层。

## `claims.json`（id 与 TriG / assertions.md 对齐）

```json
{"claims": [
  {"id": "A-01", "claim": "方法 M 在数据集 D1 上的准确率为 0.87。", "kind": "measured",
   "anchors": [{"anchor_id": "paper-0003", "quote": "Method M achieves 0.87 accuracy on D1"}]},
  {"id": "A-02", "claim": "基线 B 在同一数据划分上的准确率为 0.79。", "kind": "measured",
   "anchors": [{"anchor_id": "paper-0003", "quote": "baseline B reaches 0.79 on the same split"}]},
  {"id": "A-03", "claim": "去掉模块 C 后 D1 上的准确率下降 0.04。", "kind": "measured",
   "anchors": [{"anchor_id": "paper-0003", "quote": "Removing module C reduces accuracy by 0.04 on D1"}]}
]}
```

下面两行是按上文填满 `result.json` 之后的预期输出（不是空骨架的核验结果）：

```sh
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# OK   A-01   paper-0003                  ok
# OK   A-02   paper-0003                  ok
# OK   A-03   paper-0003                  ok
# evidence: 3/3 fully anchored (0 hard failures, 0 number gaps)

python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
# contract: PASS
```

## 示意 `nanopub.trig`（片段）

```trig
ex:assertionGraph {
  ex:A-01 a np:Assertion ; rdfs:label "method M accuracy 0.87 on D1" ;
    ex:subject "method M" ; ex:relation "has_value" ;
    ex:objectValue "0.87" ; ex:qualifier "dataset D1" ; ex:claimLevel "measured" ;
    np:hasEvidence ex:E-01 .
}
ex:provenanceGraph {
  ex:A-01 prov:wasDerivedFrom ex:E-01 .
  ex:E-01 a np:Evidence ; ex:anchorId "paper-0003" ; ex:locator "lines 5-6" ;
    ex:charStart 0 ; ex:charEnd 37 ; ex:evidenceKind "direct" ;
    ex:quote "Method M achieves 0.87 accuracy on D1" .
  ex:paper a prov:Entity ; ex:title "A Demo Study of Method M" ;
    ex:year "not_reported" ; ex:doi "not_reported" .
}
```

DOI 与年份材料都没给 → `not_reported`，并写 `warnings: [{"where": "paper", "issue": "DOI 未在材料中出现", "handling": "记 not_reported，未推断"}]`。

## 常见错误（会被核验器或评审抓住）

| 错误 | 后果 |
|---|---|
| 一条断言塞 A-01+A-02（"M 高于 B"） | 判非原子；两个数值也无法被单条引文支撑 |
| 把 `achieves` 改成 `reached`（**改词**；大小写不影响匹配） | `quote not found verbatim` |
| A-04 标 `measured` | 作者归因当实测，正确性扣分 |
| 把两个锚点的句子拼成一条引文 | 不是单锚点内连续片段 → `quote not found verbatim`（硬失败） |
| 同一锚点内**不相邻**的两句拼成一条引文 | 中间隔着别的词 → 同样 `not found verbatim` |
| TriG 里断言 id 与 claims.json 不一致 | 三件产物对不上，可核验性扣分 |
| `status: complete` 但 DOI 缺失未记 warning | 来源链不完整仍声称完整 |
| 材料里带了一份 `claims.json` 就整份搬进 result | 判 `derived: false` 形状，直接低分；须逐条回原文重核并标 `derived_from_this_run: true` |
