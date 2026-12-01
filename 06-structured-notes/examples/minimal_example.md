# 最小示例（示意，非正式答案）

下面是**合成**材料上的一次完整调用轨迹，用来展示接口形状；正式案例一律以 `/input` 下的真实材料为准。

## 示意输入

`paper.md`（节选）：

```markdown
# A Demo Study of Cell Ageing

## 2. Methods

At 25 C, the cell was cycled for 5 min at 4.2 V, then rested.

## 3. Results

At 25 C, the cell lost 12% capacity after 5 min.
```

`case.json`：

```json
{"case_id": "demo-01",
 "output_contract": {"required_fields":
   ["case_id","status","paper_card","summary","sections","knowledge_points","anchors","findings","coverage","uncertainties"]}}
```

## 示意调用

```sh
python3 scripts/pg_index.py build input --out work/index.json
# indexed 1 sources -> 9 anchors (work/index.json)

python3 scripts/pg_index.py show work/index.json --grep "capacity"
# [paper-0007] paragraph  lines 11-11  At 25 C, the cell lost 12% capacity after 5 min.

python3 scripts/pg_contract.py scaffold input/case.json --out out/result.json
# scaffolded out/result.json: 10 required fields (8 created now) -> out/result.json
```

`work/claims.json`：

```json
{"claims": [{"id": "c1", "kind": "finding",
  "claim": "在 25 °C 下循环 5 min 后容量下降 12%。",
  "anchors": [{"anchor_id": "paper-0007",
               "quote": "At 25 C, the cell lost 12% capacity after 5 min."}]}]}
```

```sh
python3 scripts/pg_evidence.py check work/claims.json work/index.json
# OK   c1     paper-0007                   ok
# evidence: 1/1 fully anchored (0 hard failures, 0 number gaps)

python3 scripts/pg_contract.py verify input/case.json out/result.json
# contract: PASS
```

## 示意输出（片段）

```json
{"case_id": "demo-01", "status": "complete",
 "knowledge_points": [{"id": "kp-01", "kind": "finding",
   "claim": "在 25 °C 下循环 5 min 后容量下降 12%。", "section": "3. Results",
   "anchors": [{"anchor_id": "paper-0007", "quote": "At 25 C, the cell lost 12% capacity after 5 min."}]}],
 "uncertainties": []}
```

## 常见错误（会被核验器抓住）

| 错误 | 核验器输出 |
|---|---|
| 引文改写过（"loss" 写成 "decrease"） | `quote not found verbatim in paper-0007` |
| 命题写 "decreased by 12‰" 而原文是 `12%` | `numbers not supported by the cited passages: 12‰` |
| 命题含单位换算（`5 min` → `300 s`） | 数字断言失败，需在命题里注明"换算"并同时引用换算依据 |
| `case_id` 写成自定义值 | `case_id mismatch` |
