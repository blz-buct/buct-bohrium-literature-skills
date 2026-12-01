# 最小示例（合成材料，**示意，非正式答案**）

下面是一次完整调用轨迹，材料是**编造的**合成片段，只用来展示接口形状与判定顺序。正式案例一律以 `/input` 下的真实材料为准。

## 示意输入

`/input/protocol.md`（节选）：

```markdown
# 2. Experimental

## 2.1 Sample preparation
Lotus-pod carbon (2.0 g) was mixed with KOH at a mass ratio of 1:3 and activated at 700 C for 2 h.

## 2.2 Electrochemical measurement
Cyclic voltammetry was performed on a CHI760E workstation in 6 M KOH. Specific capacitance was calculated from the discharge curves.
```

`/input/case.json`：

```json
{"case_id": "demo-05",
 "output_contract": {"required_fields":
   ["case_id","status","methods_chapter","parameters","steps","gaps","anchors","coverage","uncertainties"]}}
```

## 调用顺序（与 SKILL.md 一致）

```sh
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# scaffolded /app/output/result.json: 7 required fields (5 created now)

python3 /skills/weekly-skill/scripts/pg_index.py build /input --out /app/work/index.json
# indexed 1 sources -> 5 anchors (/app/work/index.json)

python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --grep "KOH" --limit 20
# [protocol-0003] paragraph  lines 4-4  Lotus-pod carbon (2.0 g) was mixed with KOH at a mass ratio of 1:3 ...
```

## 抽取结果

| id | 名称 | 取值 | 单位 | scope | 生效性 | 锚点 | 引文 |
|---|---|---|---|---|---|---|---|
| P-01 | 炭质量 | 2.0 | g | 样品制备 | L4 | protocol-0003 | `Lotus-pod carbon (2.0 g)` |
| P-02 | 炭/KOH 质量比 | 1:3 | — | 样品制备 | L4 | protocol-0003 | `at a mass ratio of 1:3` |
| P-03 | 活化终温 | 700 | °C | 活化段 | L4 | protocol-0003 | `activated at 700 C` |
| P-04 | 活化保温时长 | 2 | h | 活化段 | L4 | protocol-0003 | `for 2 h` |
| P-05 | 电解液浓度 | 6 | M | 电化学测试 | L4 | protocol-0005 | `in 6 M KOH` |
| P-06 | 工作站型号 | CHI760E | — | 电化学测试 | L4 | protocol-0005 | `CHI760E workstation` |

缺口（材料真的没写，不补造）：

- **G-01**（E4）活化段升温速率是多少 °C/min？已查：protocol.md 第 4 行、无配置/日志文件。
- **G-02**（E1）KOH 的纯度与供应商？
- **G-03**（E5）比电容按放电曲线的哪一段、用什么公式计算？
- **G-04**（E6）重复次数、是否随机化、是否盲法？材料均未提。

## `claims.json`（id 与参数表对齐）

```json
{"claims": [
  {"id": "P-01", "claim": "样品制备使用莲蓬基炭 2.0 g。", "kind": "parameter",
   "anchors": [{"anchor_id": "protocol-0003", "quote": "Lotus-pod carbon (2.0 g)"}]},
  {"id": "P-02", "claim": "炭与 KOH 的质量比为 1:3。", "kind": "parameter",
   "anchors": [{"anchor_id": "protocol-0003", "quote": "at a mass ratio of 1:3"}]},
  {"id": "P-03", "claim": "活化终温为 700 °C。", "kind": "parameter",
   "anchors": [{"anchor_id": "protocol-0003", "quote": "activated at 700 C"}]},
  {"id": "P-05", "claim": "电化学测试在 6 M KOH 中进行。", "kind": "parameter",
   "anchors": [{"anchor_id": "protocol-0005", "quote": "in 6 M KOH"}]}
]}
```

下面两行是按上文填满 `result.json` 之后的预期输出（不是空骨架的核验结果）：

```sh
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# OK   P-01   protocol-0003                ok
# OK   P-02   protocol-0003                ok
# OK   P-03   protocol-0003                ok
# OK   P-05   protocol-0005                ok
# evidence: 4/4 fully anchored (0 hard failures, 0 number gaps)

python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
# contract: PASS
```

## 示意输出片段

```markdown
### 2.1 样品制备
莲蓬基炭 2.0 g 与 KOH 按质量比 1:3 混合，于 700 °C 活化并保温 2 h<sup>[P-01][P-02][P-03][P-04]</sup>。
升温速率 <待补 G-01：升温速率>。
```

```json
{"case_id": "demo-05", "status": "partial",
 "gaps": [{"id": "G-01", "element": "E4", "question": "活化段升温速率是多少 °C/min？",
           "checked": ["protocol.md line 4"]}],
 "coverage": {"elements_found": {"E1": 2, "E2": 0, "E3": 6, "E4": 1, "E5": 1, "E6": 0},
              "elements_total": 6, "sources": 1}}
```

`status` 写 `partial` 而不是 `complete`：E2（样本与分组）、E6（重复与盲法）为 0，且存在 4 条缺口。

## 常见错误（会被核验器或评审抓住）

| 错误 | 后果 |
|---|---|
| 把 `700 C` 写成 `700 °C` 并作为引文 | `quote not found verbatim`（引文必须逐字；`°` 不能自己加） |
| 命题写"升温速率 5 °C/min" | 材料没有 → 编造，评审直接判非 derived；应写 G-01 |
| 正文写 `973.15 K` | 核验报 `WARN ... numbers not supported: 973.15`（软失败，退出码仍 0，但报告里留痕）；换算值只能进表 `normalized` 列 |
| 引文跨两段拼接 | 引文不是连续片段 → `not found verbatim` |
| `status: complete` 但有 4 条缺口 | `verify` WARN + 评审判过度声称 |
