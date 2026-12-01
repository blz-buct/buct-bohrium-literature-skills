# 最小示例（示意，非正式答案）

下面是**合成材料**上的一次完整调用轨迹，用来展示接口形状与核验行为。文字、数字、锚点编号都是演示用的；正式案例一律以 `/input` 下的真实材料为准，索引必须重建。

## 一、示意输入

`manuscript.md`（节选，保留原文的病句）：

```markdown
## Abstract

In recent years, the problem of water pollution has become more and more serious. Tetracycline is a kind of antibiotic which is widely used, and it can not be degraded easily by the traditional treatment methods. Therefore, it is very necessary to develop an efficient catalyst. In this work, a MnO2/KOH porous carbon named as PC-3 was prepared, and the tetracycline removal performance was studied. The results show that the removal rate can reach 92.5% within 60 min when the dosage is 0.20 g/L, which is much better than the commercial activated carbon. This work provides a new idea for the treatment of antibiotic wastewater.
```

`case.json`：

```json
{"case_id": "selftest-writing-02",
 "output_contract": {"required_fields":
   ["case_id","status","polished_text","changes","preserved","diagnostics","anchors","uncertainties"]}}
```

`task.md`：全文润色、保持段序与标题、不动数值/单位/图表/引用、交付改动记录。

## 二、四步命令（真实输出）

```sh
$ python3 scripts/pg_index.py build input --out work/index.json
indexed 1 sources -> 7 anchors (work/index.json)

$ python3 scripts/pg_index.py show work/index.json --limit 10
7 matching anchors (showing 7)
[manuscript-0001] heading    line 1                 MnO2/KOH Porous Carbon for Tetracycline Removal
[manuscript-0002] heading    line 3                 Abstract
[manuscript-0003] paragraph  lines 5-5              In recent years, the problem of water pollution has become more and more serious. Tetracycline is a kind of antibiotic ...
[manuscript-0004] heading    line 7                 2. Experiments
[manuscript-0005] paragraph  lines 9-9              The sample was heated at 350 °C for 2 h in N2 atmosphere, and the heating rate is 5 °C/min. ...
[manuscript-0006] heading    line 11                3. Results and Discussion
[manuscript-0007] paragraph  lines 13-13            As can be seen from Fig. 2, the removal rate of PC-3 is obviously higher than PC-1. ...
```

`pg_index.py build` 自动跳过 `case.json` 与 `task.md`（它们是契约，不是待润色材料），所以只有手稿成为锚点来源。

```sh
$ python3 scripts/pg_contract.py scaffold input/case.json --out output/result.json
scaffolded output/result.json: 8 required fields (6 created now) -> output/result.json
  created: polished_text, changes, preserved, diagnostics, anchors, uncertainties
  checklist: output/result-checklist.md
```

## 三、诊断 → 最小编辑 → 台账（节选）

诊断出 16 条 issue（15 条 `edit` + 1 条 `keep`），每条挂锚点与规则。下面两条代表两种处置：

```json
{"id": "d-09", "rule": "G-SVA", "anchor_id": "manuscript-0005", "where": "lines 9-9 · §2 第 3 句",
 "signal": "Each experiment were repeated three times.", "severity": "critical",
 "action": "edit", "change_id": "ch-09", "note": "each + 单数主语 + 复数谓语"}
```

```json
{"id": "d-16", "rule": "H-HEDGE", "anchor_id": "manuscript-0007", "where": "lines 13-13 · §3 第 4 句",
 "signal": "候选改法想把 which may be caused by 改成 which was caused by", "severity": "minor",
 "action": "keep", "change_id": null,
 "note": "该句用 may be caused by 把机制归因降为推测，是全段唯一归因限定；改成 was caused by 会把相关提升为因果，整句保留原样（含 [12] 与 0.20 g/L）"}
```

对应的台账条目（`result.json` 的 `changes[]`）：

```json
{"id": "ch-09", "issue_id": "d-09", "anchor_id": "manuscript-0005", "where": "lines 9-9 · §2 第 3 句",
 "rule": "G-SVA", "severity": "critical",
 "before": "Each experiment were repeated three times.",
 "after": "Each experiment was repeated three times.",
 "rationale": "主语 each experiment 为单数，谓语须用 was；重复次数 three times 不变",
 "basis": "G-SVA 触发条件：each + 单数名词 + 复数谓语",
 "hedge_delta": 0, "protected_hit": [], "reversible": true, "note": ""}
```

claims 里同一 id 一条，quote 就是 `before` 的逐字副本：

```json
{"id": "ch-09", "kind": "change",
 "claim": "Each experiment were repeated three times. -> Each experiment was repeated three times. ｜规则 G-SVA｜主语 each experiment 为单数，谓语须用 was；重复次数 three times 不变",
 "anchors": [{"anchor_id": "manuscript-0005", "quote": "Each experiment were repeated three times."}]}
```

15 条改动 → 15 条 change claim；15 个保护项 → 15 条 preserved claim，共 30 条。

## 四、双核验（真实输出）

```sh
$ python3 scripts/pg_evidence.py check work/claims.json work/index.json --report output/evidence-check.json
OK   ch-01  manuscript-0003              ok
...
OK   pv-15  manuscript-0003              ok

evidence: 30/30 fully anchored (0 hard failures, 0 number gaps)
report -> output/evidence-check.json
```

```sh
$ python3 scripts/pg_contract.py verify input/case.json output/result.json --report output/contract-check.json
case_id: 'selftest-writing-02' | status: 'complete' | contract fields: 8
  case_id                      str      19
  status                       str      8
  polished_text                str      1383
  changes                      list     15
  preserved                    dict     3
  diagnostics                  dict     7
  anchors                      list     3
  uncertainties                list     4
WARN  status=complete but 4 uncertainties are recorded; use partial if they block the task
contract: PASS
```

那条 WARN 是**该有的**：4 条不确定性都不阻断任务（比较基准歧义、实验条件未给、情态两读、示例材料声明），因此保留 `complete`；若其中任一项会导致成品不可用，就必须改 `partial`。

改后方向的守恒核验（保护项不许丢）：

```sh
$ python3 scripts/pg_index.py build output --out work/index_out.json --only polished.md
indexed 1 sources -> 7 anchors (work/index_out.json)

$ python3 scripts/pg_index.py show work/index_out.json --grep "92.5%"
1 matching anchors (showing 1)
[polished-0003] paragraph  lines 5-5              In recent years, water pollution has become an increasingly serious problem. ...

$ python3 scripts/pg_index.py show work/index_out.json --grep "0.20 g/L"
2 matching anchors (showing 2)      # Abstract 与 §3 各一次，与改前一致
```

## 五、示意输出（片段）

```json
{"case_id": "selftest-writing-02", "status": "complete",
 "polished_text": "# MnO2/KOH Porous Carbon for Tetracycline Removal\n\n## Abstract\n\nIn recent years, water pollution has become an increasingly serious problem. ...",
 "preserved": {"policy": "改动前后多重集相等；位置可变，数量与写法不可变",
   "items": [{"token": "0.20 g/L", "kind": "number+unit", "before_count": 2, "after_count": 2,
              "status": "kept", "anchors": ["manuscript-0003", "manuscript-0007"]}],
   "summary": {"checked": 15, "kept": 15, "missing": [], "changed": []}},
 "uncertainties": [{"where": "manuscript-0003 §Abstract 第 5 句",
                    "issue": "much better than 的比较基准在原文不明：可能是去除率，也可能是单位质量效率",
                    "handling": "按字面理解为去除率，改为 well above that of commercial activated carbon；若作者本意为单位质量效率，该处需作者确认后重写"}]}
```

人读三件（`polished.md` / `changes.md` / `preserved.md`）与上面的 JSON 同源：同一批改动、同一批保护项、同一批数字。

## 六、一次真实返工（值得记住）

第一遍跑 `pg_evidence.py check` 时，唯一一条 FAIL 来自**理由文本里的档位编号**：

```text
FAIL ch-15  manuscript-0007              numbers not supported by the cited passages: 3
evidence: 29/30 fully anchored (0 hard failures, 1 number gaps)
```

原因：`rationale` 里写了"原句的 L3 限定由 can be attributed to 承担"，核验器把 `L3` 里的 `3` 当成一个数字断言，而原文段落里没有独立的 `3`。把档位改写成"中级限定（suggests 档）"后即通过。

三条可迁移的教训：

1. 核验器不懂语境，它只看数字；**台账文本里不要出现原文没有的数字**（档位编号、章节号、行号都算）。
2. 退出码 0 不代表通过——这条 FAIL 是"软失败"，`exit code` 仍是 0，必须读 `FAIL` 行和 `N/N fully anchored`。
3. 报错指向的是"哪条 claim 的哪个数字"，改起来是分钟级的事；这正是把判断留给 Agent、把核验交给脚本的价值。

## 七、常见错误（会被核验器抓住）

| 错误 | 核验器输出 |
|---|---|
| `before` 被顺手改写成通顺的英文 | `quote not found verbatim in manuscript-0005` |
| 把 92.5% 写成 95%（想"取整"） | `numbers not supported by the cited passages: 95%` |
| 规则编号写成 `R-03` | `numbers not supported by the cited passages: -03` |
| `case_id` 写成自定义值 | `case_id mismatch` |
| 只交一片改动、没交全文 | 契约字段 `polished_text` 为空 → `required field is empty` |
| `changes` 留空但 `status: complete` | `pg_contract.py verify` 的 `changes` 空值判定（且评委会判"未完成任务口径"） |
