# 最小示例（**示意，非正式答案**）

合成语料（两篇短 md）上的一次完整调用轨迹，只展示接口与产物形状。正式案例一律用 `/input` 下的真实材料；这里的两段"论文"是编的。

## 0. 示意输入

`/input/corpus-manifest.json`：

```json
{"papers": [{"source_id": "s1", "title": "Impedance study of a demo cell", "doi": "10.0000/demo.1",
             "authors": ["A. Demo"], "file": "primary-material.md"},
            {"source_id": "s2", "title": "An ECM fitted from EIS", "doi": "10.0000/demo.2",
             "authors": ["B. Sample"], "file": "secondary-material.md"}]}
```

`primary-material.md`（节选）：`The cell was characterised by EIS at 25 C.`
`secondary-material.md`（节选）：`EIS was used to fit an equivalent circuit model (ECM).`

`case.json`：

```json
{"case_id": "demo-10",
 "output_contract": {"required_fields":
   ["case_id","status","papers","nodes","edges","alignment","queries","metrics","sources","uncertainties"]}}
```

## 1. 索引 → 台账 → 抽取

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
# indexed 3 sources -> 40 anchors (/app/work/index.json)
python3 scripts/pg_index.py show /app/work/index.json --grep "EIS" --limit 5
# [primary-material-0003] paragraph  lines 3-3  The cell was characterised by EIS at 25 C.
# [secondary-material-0003] paragraph lines 3-3 EIS was used to fit an equivalent circuit model (ECM).
```

台账要点（写进 `/app/work/inventory.json`）：两篇各 1 段、全部访问、`suspects` 为空；根 DOI `10.0000/demo.1` 只属于 `s1`。

抽取结果（人工写的 `graph.json` 片段，**不是生成器产出**）：

```json
{"nodes": [
  {"id": "n001", "type": "paper", "label": "Impedance study of a demo cell", "aliases": [],
   "evidence": [{"source_id": "s1", "paragraph_id": "manifest:s1",
                 "anchor_id": "corpus-manifest-0002", "quote": "Impedance study of a demo cell"}]},
  {"id": "n003", "type": "method", "label": "electrochemical impedance spectroscopy (EIS)", "aliases": ["EIS"],
   "evidence": [{"source_id": "s1", "paragraph_id": "s1-p001",
                 "anchor_id": "primary-material-0003", "quote": "characterised by EIS at 25 C"}]},
  {"id": "n006", "type": "method", "label": "equivalent circuit model (ECM)", "aliases": ["ECM"],
   "evidence": [{"source_id": "s2", "paragraph_id": "s2-p001",
                 "anchor_id": "secondary-material-0003", "quote": "fit an equivalent circuit model (ECM)"}]}],
 "edges": [
  {"id": "e01", "head": "n001", "relation": "uses", "tail": "n003", "direction": "head->tail",
   "strength": "direct", "condition": "25 C",
   "evidence": [{"source_id": "s1", "paragraph_id": "s1-p001",
                 "anchor_id": "primary-material-0003", "quote": "characterised by EIS at 25 C"}]}],
 "merge_log": [{"into": "n003", "aliases": ["EIS", "electrochemical impedance spectroscopy"],
                "basis": "两篇都用同一缩写指同一测量方法；只合并方法概念，不合并样品", "sources": ["s1","s2"]}],
 "do_not_merge": [{"a": "n003", "b": "n006", "reason": "EIS 是测量手段，ECM 是模型，不是同一对象"}]}
```

## 2. 门禁 + 查询（真跑）

```sh
python3 /app/work/kgcheck.py /app/work/graph.json /app/work/index.json \
    --queries /app/work/queries.json --claims /app/work/claims.json \
    --report /app/output/graph-check.json
# derived 4 claims -> /app/work/claims.json (now run pg_evidence.py check on it)
# graph: 6 nodes, 4 edges | evidence coverage 4/4 | duplicates 0 | orphans 0 | weak 0
# query q1  电化学阻抗谱与哪些实体相连？                answered=True rows=1
# query q2  哪些边声明了 has_parameter？               answered=True rows=1
# query q3  EIS 是否两篇都有直接证据？                  answered=True rows=2
# graph check: PASS
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# OK e01 ... evidence: 4/4 fully anchored (0 hard failures, 0 number gaps)
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
# contract: PASS
```

## 3. 常见错误（会被门禁当场抓住）

| 错误 | 门禁输出 | 正确做法 |
|---|---|---|
| 边没有 evidence | `G3 e05 has no evidence: it must not enter the graph` | 要么补四件套，要么别建这条边 |
| 引文手打靠近似（`EIS at 25oC`） | `G4 e01 quote not verbatim in primary-material-0003` | 逐字复制，连断行连字符一起 |
| 共现关系 `related_to` | `G9 ... relation 'related_to' not in the vocabulary` | 找到真正的方向型关系，或放弃这条边 |
| `paragraph_id: "p.3"` | `G11 ... is a page number, not an organiser paragraph id` | 用组织方段落 id |
| 两篇都提 SOC 就建"同一数据"结论 | `cross-paper claim NOT supported: evidence from only 1 source(s)` | 合并概念，不合并数据；结论降级 |
| 节点标签写成 `s1: EIS` | `pg_evidence`: `numbers not supported: 1` | 标签写纯名称，来源交给 `source_id` |
| 弱边被写进查询答案 | `G10 ... stored query cites a weak edge` | 弱边只用于说明，不进答案 |
