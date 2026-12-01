# 最小示例（**示意，非正式答案**）

下面是在一份**合成**材料上跑通接口的完整轨迹，用来说明每步的输入输出形状。正式案例一律以 `/input` 下的真实材料为准；这里的所有数字都是演示值，不许当结论引用。

## 0. 示意输入

`/input/case.json`：

```json
{"case_id": "demo-08",
 "output_contract": {"required_fields":
   ["case_id","status","document","sections","tables","equations","anchors","coverage","artifacts","uncertainties"]}}
```

`/input/` 下只有一个 `demo.pdf`（2 页、双栏、1 张表、1 个编号公式、1 条图注、1 条脚注）。

## 1. 契约与索引

```sh
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# scaffolded /app/output/result.json: 10 required fields (8 created now)
python3 scripts/pg_index.py build /input --out /app/work/index.json
# indexed 1 sources -> 42 anchors (/app/work/index.json)
python3 scripts/pg_index.py show /app/work/index.json --limit 8
# [paper-0001] heading    p.1                   1. INTRODUCTION
# [paper-0002] paragraph  p.1 p01-b004          As shown in Fig. 1, the cell ...
# [paper-0008] table      p.2 p02-b001          TABLE 1. Cycling results at 25 C.
# [paper-0012] equation   p.2 eq(9)             V = V0 (9)
```

## 2. 结构化（pdfmini）

```sh
# 把 SKILL.md 附录 A 的代码写入 /app/work/docgen.py，然后
python3 /app/work/docgen.py /input/demo.pdf /app/work /app/work/index.json
# - layout: 2 column(s); gutter ~150 pt recurs on 2/2 text pages, 100% of their prose ...
# - reading order: 42 blocks; column-order violations 0; block-seq regressions 0
# - sections 2 | tables detected 1 (grid >=2x2: 1) | numbered equations 1 of 2 formula blocks
# - text layer 2/2 pages | chars 1840 | unresolved regions 0 | noise blocks 3
# - anchors joined: 38/40 text blocks
# REVIEW QUEUE (1 items)
#   [C1] p.2 p02-b003   caption candidate is a body sentence ('Fig. 1 shows ...'), not a label
```

## 3. 你做判断（机器不做）

- `doc.json.layout.columns = 2`，依据三个数字齐 → 报告 §2 写"双栏"+ 抄数字。
- `S1` 把粘连标题拆成两个节点，记 `structure_fixes[]`。
- `T1` 若有：`tables[].verdict = equation-area`，不进 `tables_verified`。
- `C1` 的题注降级为正文，`captions[].verdict = demoted`。
- 前置区（题名/作者/摘要）没有索引锚点 → 只在 `document.front_matter_block_ids` 里给 block id。

## 4. 命题与引文（形状示范）

`/app/work/claims.json`：

```json
{"claims": [
  {"id": "c1", "kind": "structure",
   "claim": "材料中含编号为 (9) 的公式。",
   "anchors": [{"anchor_id": "paper-0012", "quote": "(9)"}]},
  {"id": "c2", "kind": "structure",
   "claim": "存在 TABLE 1 的题注。",
   "anchors": [{"anchor_id": "paper-0008", "quote": "TABLE 1. Cycling results at 25 C."}]}
]}
```

```sh
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# OK   c1     paper-0012                  ok
# OK   c2     paper-0008                  ok
# evidence: 2/2 fully anchored (0 hard failures, 0 number gaps)
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
# contract: PASS
```

## 5. 常见错误（会被核验器当场抓住）

| 错误写法 | 核验器输出 | 正确做法 |
|---|---|---|
| `claim: "第 2 页 p01-b004 的公式 (9)"` | `numbers not supported by the cited passages: 01, 004, 2` | 定位放 `anchors[].locator`，`claim` 只写"含编号 (9) 的公式" |
| 引文手打 `=( RP)` 而原文是 `=(\x19RP)` | `quote not found verbatim in paper-0412` | 公式只引编号片段 `"(9)"` |
| 引文跨两个段落拼接 | `quote not found verbatim` | 跨段要引用两个锚点，不能拼成一条引文 |
| `claim` 写 `12‰` 而原文是 `12%` | `numbers not supported: 12‰` | 数值与单位逐字照抄 |
| `case_id` 自己编 | `case_id mismatch` | 照抄 `case.json` |
| `status: complete` 但有扫描页 | WARN `status=complete but N uncertainties are recorded` | 降 `partial` |
| 把 `review_queue` 原样留着不填 `decision` | 评审扣分（无 block id 的决定等于未做） | 每条复核项都写决定 + block id |
