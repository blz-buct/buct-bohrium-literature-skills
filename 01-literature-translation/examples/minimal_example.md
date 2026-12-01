# 最小示例（示意，非正式答案）

下面是**合成材料**上的一次完整调用轨迹，用来展示接口形状；正式案例一律以 `/input` 下的真实材料为准，不得套用本文的数字或译名。

## 示意输入

`/input/demo.md`：

```markdown
# A Demo Study of Cell Ageing

## 2. Method

At 25 C the cell was cycled for 5 min at 4.2 V, then rested. Capacity was not measured in this run [7].

## 3. Results

At 25 C, the cell lost 12% capacity after 5 min (Eq. 3), as listed in Table 2.
```

`/input/case.json`：

```json
{"case_id": "demo-01", "direction": "en->zh",
 "output_contract": {"required_fields":
   ["case_id","status","title","glossary","paragraphs","translation","anchors","coverage","uncertainties","change_log"]}}
```

## 示意调用（四条命令，顺序固定）

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
# indexed 1 sources -> 9 anchors (/app/work/index.json)

python3 scripts/pg_index.py show /app/work/index.json --grep "capacity" --limit 5
# 2 matching anchors (showing 2)
# [demo-0006] paragraph  lines 12-12              At 25 C, the cell lost 12% capacity after 5 min (Eq. 3), as listed in Table 2.
# [demo-0007] paragraph  lines 10-10              Capacity was not measured in this run [7].

python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# scaffolded /app/output/result.json: 10 required fields (8 created now) -> /app/output/result.json
```

`/app/work/claims.json`（**把每段译文当命题、原文当引文**）：

```json
{"claims": [
  {"id": "P1", "kind": "translation",
   "claim": "在 25 C 下，电池于 5 min 内以 4.2 V 循环，随后静置。本次运行未测容量 [7]。",
   "anchors": [{"anchor_id": "demo-0005",
                "quote": "At 25 C the cell was cycled for 5 min at 4.2 V, then rested."}]},
  {"id": "P2", "kind": "translation",
   "claim": "在 25 C 下，电池 5 min 后容量下降 12%（式 3），见表 2。",
   "anchors": [{"anchor_id": "demo-0006",
                "quote": "At 25 C, the cell lost 12% capacity after 5 min (Eq. 3), as listed in Table 2."}]}
]}
```

```sh
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json --report /app/output/evidence-check.json
# OK   P1     demo-0005                    ok
# OK   P2     demo-0006                    ok
#
# evidence: 2/2 fully anchored (0 hard failures, 0 number gaps)
# report -> /app/output/evidence-check.json
# exit 0

python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json --report /app/output/contract-check.json
# case_id: 'demo-01' | status: 'complete' | contract fields: 10
#   case_id                      str      7
#   ...
# contract: PASS
# exit 0
```

## 示意输出（片段）

```json
{"case_id": "demo-01", "status": "complete",
 "glossary": [{"source_term": "cell", "target_term": "电池", "kind": "term",
               "anchor_id": "demo-0005", "quote": "At 25 C the cell was cycled for 5 min",
               "locked": true, "forbidden_variants": ["电芯"]}],
 "paragraphs": [{"para_id": "P2", "anchor_id": "demo-0006", "locator": "lines 12-12",
                 "kind": "paragraph",
                 "source_text": "At 25 C, the cell lost 12% capacity after 5 min (Eq. 3), as listed in Table 2.",
                 "target_text": "在 25 C 下，电池 5 min 后容量下降 12%（式 3），见表 2。",
                 "terms_used": [{"source_term": "capacity", "target_term": "容量"}],
                 "protected": ["25 C", "5 min", "12%", "Eq. 3", "Table 2"]}],
 "coverage": {"paragraphs_total": 3, "paragraphs_translated": 3, "missing_ids": [],
              "terms_total": 3, "terms_locked": 3, "numbers_checked": 5, "numbers_matched": 5},
 "uncertainties": []}
```

`/app/output/translation.md` 片段：

| 段 | 原文 | 译文 | 守恒项 |
|---|---|---|---|
| P2（lines 12-12） | At 25 C, the cell lost 12% capacity after 5 min (Eq. 3), as listed in Table 2. | 在 25 C 下，电池 5 min 后容量下降 12%（式 3），见表 2。 | `25 C` / `5 min` / `12%` / `Eq. 3` / `Table 2` |

## 常见错误（核验器会当场抓住）

| 错误 | 核验器输出 |
|---|---|
| 引文改写过（`important role` 写成 `crucial role`） | `FAIL ... quote not found verbatim in paper-0019` → 退出码 1 |
| 译文把 `2%` 抄成 `5%` | 行首 `WARN ... numbers not supported by the cited passages: 5%` → 计入 number gaps，**不是 FAIL** |
| 只犯数字错、引文都对 | 末行 `(0 hard failures, 1 number gaps)`，**退出码仍是 0** —— 必须自己读这一行 |
| `case_id` 写成自定义值 | `FAIL case_id mismatch: contract='demo-01' result='xxx'` |
| 必填字段留空 | `FAIL required field is empty: paragraphs` → `contract: 3 problem(s)`，退出码 1 |
| 单位换算（`5 min` → `0.08 h`） | 数字断言失败，需保留原单位或另引换算依据 |

## 本次构建的安装态自测（真实运行，不是正式答案）

在临时目录用一篇真实 IEEE 论文（`Joint Estimation ... Neural Network`，10 页，双栏）当材料，按 SKILL.md 顺序跑：

| 命令 | 退出码 | 实测 |
|---|---|---|
| `pg_index.py build` | 0 | `indexed 1 sources -> 369 anchors`、13 个章节；对第 6 页受损区域逐块给出 `WARN pdf missing content`（page + bbox），据此写进 `coverage.unreadable` |
| `pg_contract.py scaffold` | 0 | 10 个必填字段，建出 8 个空容器 + `result-checklist.md` |
| `pg_evidence.py check` | 0 | `3/3 fully anchored (0 hard failures, 0 number gaps)`；改写引文 → `FAIL` + 退出码 1；只犯数字错 → 行首 `WARN`、退出码 0 |
| `pg_contract.py verify` | 0 | `contract: PASS`；空骨架时为 `7 problem(s)`、退出码 1 |

同一篇论文还验证了两条真实降级规则：双栏排版让索引把左右栏交替排出（锚点变行碎片，需按 `blocks[].bbox` 分栏复原），以及连字丢失（`simplified` 抽成 `simplied`）。两条都写进了 `uncertainties`，没有靠猜补全。
