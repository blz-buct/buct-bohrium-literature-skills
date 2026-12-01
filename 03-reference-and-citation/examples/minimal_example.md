# 最小示例（示意，非正式答案）

下面是**合成**材料上的一次完整调用轨迹，用来展示接口与工序；正式案例一律以 `/input` 下的真实材料为准。示例里的文献、数字与结论都是演示用的，不是任何真实论文的内容。

## 示意输入

`case.json`：

```json
{"case_id": "demo-03",
 "output_contract": {"required_fields":
  ["case_id","status","deliverable","bibliography","citation_map","renumber_map",
   "consistency_report","dedupe_groups","change_log","uncertainties"]}}
```

`manuscript.md`（节选；含 6 处标记、8 条文献，故意埋了 4 个缺陷）：

```markdown
## 1 引言

锂离子电池的健康状态（SOH）估计是电池管理系统的核心功能之一[1]。……等效电路模型则以较低的计算成本被广泛用于在线场景。数据驱动方法在标签充足时可以取得较高精度。综上所述，三类方法各有取舍[3,4,5]。

## 2 电化学模型方法

电化学模型由固相扩散方程与Butler-Volmer方程耦合而成[2]。有研究利用该模型在0.5 C放电条件下将SOH估计误差控制在3%以内[6]。

## 参考文献

[1] 王志强. 锂离子电池健康状态估计综述[J]. 电源技术, 2021, 45(3): 401-406.
[2] Doyle M, Fuller T F, Newman J. Modeling of galvanostatic charge and discharge of the lithium/polymer/insertion cell[J]. Journal of the Electrochemical Society, 1993, 140(6): 1526-1533.
...
[6] Doyle M, Fuller T F, Newman J. Modeling of galvanostatic charge and discharge of the lithium/polymer/insertion cell[J]. Journal of the Electrochemical Society, 1993, 140(6): 1526-1533.
[7] Hochreiter S, Schmidhuber J. Long short-term memory. Neural Comput, 1997, 9(8): 1735-1780.
[8] 周涛. 电池组均衡控制策略研究[J]. 汽车工程, 2018, 40(9): 1024-1030.
```

埋的四个缺陷：`[2]` 与 `[6]` 是同一文献（重复条目）；`[8]` 从未被引用；`[7]` 与 `[3]` 缺文献类型标识；第 5 行段末 `[3,4,5]` 一次性堆引用，而被支撑的两句本身没有标记。

## 示意调用（真实输出）

```sh
$ python3 scripts/pg_index.py build /input --out /app/work/index.json
indexed 1 sources -> 11 anchors (/app/work/index.json)

$ python3 scripts/pg_index.py show /app/work/index.json --grep "Doyle"
1 matching anchors (showing 1)
[manuscript-0011] paragraph  lines 21-28   [1] 王志强. 锂离子电池健康状态估计综述[J]. 电源技术, 2021, 45(3): 401-406. [2] Doyle M, ...

$ python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
scaffolded /app/output/result.json: 10 required fields (8 created now) -> /app/output/result.json
  created: deliverable, bibliography, citation_map, renumber_map, consistency_report, dedupe_groups, change_log, uncertainties
  checklist: /app/output/result-checklist.md
```

注意文献表整张表是**一个**锚点（`lines 21-28`），所以条目定位要写"第几条"：`locator: "lines 21-28 第 6 条"`。

## 示意判断（缺陷表节选）

| code | anchor | evidence | handling |
|---|---|---|---|
| `DUPLICATE_ENTRY` | `manuscript-0011` | 第 2 条与第 6 条题名、第一作者、年、卷(期):页逐字相同 | 合并为 `R02`，保留原 `[2]` 位置 |
| `UNCITED_ENTRY` | `manuscript-0011` | 正文 12 处标记穷举比对后无一处指向 `[8]` | 移出成品文献表，保留在 `change_log` |
| `DANGLING_CITE` | `manuscript-0009` | 正文出现 `[9]`，文献表最大序号为 `[8]` | 改为 `[?]` 占位，不新增条目 |
| `CITATION_PLACEMENT` | `manuscript-0003` | 段末总结句挂 `[3,4,5]`，被支撑的两句无标记 | `[3]`/`[5]` 下移，总结句保留 `[3-5]` |

重编号结果：`old_to_new = {1:1, 2:2, 3:3, 4:4, 5:5, 6:2, 7:6, 8:null}`，`sequence = [1,2,3,4,5,6]`，`gaps=[]`、`duplicates=[]`。

## 示意 claims 与核验

```json
{"claims": [
 {"id": "c1", "kind": "finding",
  "claim": "文献表第 2 条与第 6 条题名与卷期页逐字相同，应合并为一条。",
  "anchors": [
   {"anchor_id": "manuscript-0011", "quote": "[2] Doyle M, Fuller T F, Newman J. Modeling of galvanostatic charge and discharge of the lithium/polymer/insertion cell[J]"},
   {"anchor_id": "manuscript-0011", "quote": "[6] Doyle M, Fuller T F, Newman J. Modeling of galvanostatic charge and discharge of the lithium/polymer/insertion cell[J]"}]}
]}
```

```sh
$ python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
      --report /app/output/evidence-check.json
OK   c1     manuscript-0011,manuscript-0 ok
OK   c2     manuscript-0009,manuscript-0 ok
...
evidence: 8/8 fully anchored (0 hard failures, 0 number gaps)
report -> /app/output/evidence-check.json

$ python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
      --report /app/output/contract-check.json
case_id: 'demo-03' | status: 'partial' | contract fields: 10
  bibliography                 list     6
  citation_map                 list     12
  consistency_report           dict     5
contract: PASS
```

## 示意输出（片段）

```json
{"case_id": "demo-03", "status": "partial",
 "deliverable": "manuscript-cited.md",
 "renumber_map": {"order_basis": "first_appearance_in_body",
   "old_to_new": {"1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 2, "7": 6, "8": null},
   "contiguity_check": {"sequence": [1,2,3,4,5,6], "gaps": [], "duplicates": [], "pass": true}},
 "uncertainties": [{"where": "文献表全部条目", "issue": "8 条均无 DOI",
   "handling": "改用题名+作者+年+卷期页作为合并判据；未编造 DOI"}]}
```

`status` 取 `partial` 的原因写在 `uncertainties`：`[2]` 被用来支撑"误差 3% 以内"，而该条目是模型论文，数字是否出自该文需人工核对原文。

## 常见错误（会被核验器抓住）

| 错误 | 核验器输出 | 正确做法 |
|---|---|---|
| 引文改写（`loss` 写成 `decrease`） | `quote not found verbatim in manuscript-0011` | 从锚点文本原样复制 |
| 引文用了弯引号而原文是 ASCII 引号 | `quote not found verbatim` | 核验只忽略空白，不忽略标点字形 |
| 把两段拼成一条引文 | `quote not found verbatim` | 拆成两个 `anchors` 条目，各引一段 |
| claim 写"正文第 5 行…" | `numbers not supported by the cited passages: 5` | 行号写进 `locator`，claim 只写材料事实 |
| claim 写 `GB/T 7714—2015` | 同上（`7714`、`2015` 不在材料里） | 规范名写进 `consistency_report.style_target` |
| 只改正文没改文献表 | 手检（`sequence` 与 `[n]` 对不上） | 从 `old_to_new` 全表派生，禁止逐条改 |
| `case_id` 写成自定义值 | `case_id mismatch` | 照抄 `case.json` |
