# 字段字典与核验对照（润色题）

> 只在 `case.json` 的 `output_contract.required_fields` 与本表冲突时，以 `case.json` 为准。
> 本表的作用是：当契约用了别名（`revised_text` 而不是 `polished_text`）时，你知道该把什么内容放进去。

## 一、默认字段语义

| 字段 | 类型 | 内容 | 判定标准 | 常见别名（按语义映射） |
|---|---|---|---|---|
| `case_id` | str | 照抄 `case.json` 的 `case_id`/`id`/`caseId` | 逐字一致，否则 `verify` 直接 FAIL | `id` `case` |
| `status` | str | `complete` / `partial` / `blocked` | 见第三节三态语义 | `state` `run_status` |
| `polished_text` | str | 润色后**全文** | 段落与标题与原文一一对应；未改动段落原样保留；不能是片段或摘录 | `revised_text` `edited_text` `polished` `manuscript_polished` `final_text` `output_text` |
| `changes` | list | 改动台账 | 一条 = 一个连续片段的单规则改动，见第四节 | `change_records` `revision_table` `edit_log` `modifications` `edits` `revisions` |
| `preserved` | obj | 保护项前后对照 | `summary.kept == summary.checked`；`missing`/`changed` 必须为空才能 `complete` | `protected` `protected_items` `invariants` `preservation` `conservation` |
| `diagnostics` | obj | 文体/范围/统计/问题清单/术语表 | 每个 issue 有规则、锚点、处置（`edit`/`keep`/`escalate`） | `issues` `analysis` `report` `diagnosis` `findings` |
| `anchors` | list | 实际引用的锚点 | `{id, locator, quote}`，只列用到的不堆全索引 | `evidence` `sources` `citations` `anchor_list` |
| `uncertainties` | list | 读不出/冲突/需人工确认 | `{where, issue, handling}`；空数组可以，字段必须在 | `uncertainty` `limitations` `gaps` `open_questions` `notes` |

契约里出现**表外字段**时：按字段名的语义找最接近的一项填进去（例如要 `register` 就填 `diagnostics.register` 的值，要 `word_count` 就填真实统计），并在 `uncertainties` 里记一行"契约字段 X 按语义 Y 映射"。不要留空，也不要凭空造一个同义顶层字段。

## 二、`changes[]` 单条结构

```json
{"id": "ch-05",
 "issue_id": "d-03",
 "anchor_id": "manuscript-0003",
 "where": "lines 5-5 · Abstract 第 2 句",
 "rule": "W-LITERAL",
 "severity": "major",
 "before": "Tetracycline is a kind of antibiotic which is widely used, and it can not be degraded easily by the traditional treatment methods.",
 "after": "Tetracycline, a widely used antibiotic, resists conventional treatment.",
 "rationale": "拆 'a kind of ... which is' 直译框；名词化被动 can not be degraded easily by 改为动词 resist；否定范围与 'easily' 的弱化含义不变",
 "basis": "同段第 4 句已用 resists 描述同一性质，术语与动词形态统一",
 "hedge_delta": 0,
 "protected_hit": [],
 "reversible": true,
 "note": ""}
```

| 键 | 必填 | 说明 |
|---|---|---|
| `id` | 是 | `ch-01` 递增；claims.json 里用同一个 id，方便对照 |
| `issue_id` | 是 | 指向 `diagnostics.issues[].id`；没有诊断的改动说明诊断漏了，回去补 |
| `anchor_id` | 是 | 索引里真实存在的锚点 |
| `where` | 是 | 人类可读位置（行号 / 字段路径 / 页码块 + 段内第几句） |
| `rule` | 是 | 16 条规则之一，**纯字母编号** |
| `severity` | 是 | `critical`（硬错）/ `major`（影响可读性或准确性）/ `minor`（风格） |
| `before` | 是 | 原文连续片段，逐字；核验器会做 `quote not found verbatim` 检查 |
| `after` | 是 | 改后片段，与 `before` 等义；改写后长度可比原文短 |
| `rationale` | 是 | 机制性理由；禁止"更地道/更学术"这类无依据评价 |
| `basis` | 是 | 依据来源：规则触发条件、同段/全篇一致性证据、目标文体的规范 |
| `hedge_delta` | 是 | `0` / `+1` / `-1`；非 0 必须同时进 `uncertainties` |
| `protected_hit` | 是 | 该改动涉及的受保护项列表（如 `["92.5%"]`）；改动中**触及但未改变**也要列 |
| `reversible` | 是 | `true` 表示按 `after` → `before` 可无损退回 |

## 三、`status` 三态

| status | 什么时候用 | 必须同时满足 |
|---|---|---|
| `complete` | task 指定范围全部处理、每条改动有锚点、两项核验全绿 | `uncertainties` 里没有阻断项；`preserved.summary.missing` 为空 |
| `partial` | 覆盖了一部分（扫描页、截断、超范围未处理、术语冲突待裁定、整段需重写） | `uncertainties` 逐条写位置与处置；`diagnostics.scope.untouched` 写清没做的部分 |
| `blocked` | 没有可读稿件（`/input` 空、加密、全页无文字层） | 不写 `polished.md`，不编正文；`uncertainties` 写原因与人工接管点 |

`partial` + 诚实说明，永远优于 `complete` + 编造。评分表里"结果可核验性"和"异常处理"都按这一条打分。

## 四、claims.json 的写法（与 `changes` 一一对应）

```json
{"claims": [
  {"id": "ch-05", "kind": "change",
   "claim": "<before> -> <after> 规则 W-LITERAL；数值与限定强度不变",
   "anchors": [{"anchor_id": "manuscript-0003", "quote": "<before 的逐字副本>"}]},
  {"id": "pv-02", "kind": "preserved",
   "claim": "保护项 92.5% 在改后文本中出现 1 次，与原文一致",
   "anchors": [{"anchor_id": "manuscript-0003", "quote": "the removal rate of tetracycline can reach 92.5% within 60 min"}]}
]}
```

要点：

- 每条 claim 的 `quote` 必须是该锚点文本里的**连续片段**；引文改写、跨段拼接、省略号衔接都会硬失败。
- claim 文本里出现的**每个数字**都要能在所引锚点里找到。所以 `claim` 里不要写行号、不要写带数字的规则编号（要写就写 `§` 与规则字母编号）。
- 数字守恒是双向的：`changes` 里出现原文没有的数字 → `numbers not supported`；原文有而改后丢了的数字 → 靠 `preserved` 条目 + 第 5 节的改后索引 grep 抓。
- 不是每条改动都必须做 claim——**但你交付的每一条 `changes` 都应该有一条同 id 的 claim**，否则台账里就有一部分是"只有你说过、没有证据"的。

## 五、核验报错对照表（实测行为）

| 输出 | 含义 | 处置 |
|---|---|---|
| `quote not found verbatim in <anchor>` | `before`/`quote` 不是原文连续片段（改写过、拼接过、错字） | 换成逐字原文；空格会被规范化，词序与标点不会 |
| `anchor <id> does not exist in the index` | 锚点 id 拼错或索引不是这份材料建的 | 用 `pg_index.py show --grep` 找正确 id |
| `numbers not supported by the cited passages: 95%` | 改了数值，或 claim 里有原文没有的数字，或规则编号带数字 | 恢复原值；把编号改纯字母 |
| `no anchor cited` / `has no quote` | claim 缺锚点或引文 | 补锚点与逐字引文 |
| `evidence: N/M fully anchored` 中 N<M | 有 FAIL 行 | **逐行看输出找 FAIL**，不要只信退出码 |
| `required field is empty: changes` | 台账没填（或被 `MAY_BE_EMPTY` 之外的空容器逃过） | 填真实台账 |
| `case_id mismatch: contract=... result=...` | `case_id` 没照抄 | 照抄 `case.json` |
| `status=complete but N uncertainties are recorded`（WARN） | 状态与证据不符 | 要么处置完不确定性，要么改 `partial` |
| `extra fields beyond the contract (allowed)`（WARN） | 多写了顶层字段 | 一般可接受；同义重复字段要合并 |

## 六、退出码（实测）

| 命令 | 0 | 1 | 2 |
|---|---|---|---|
| `pg_index.py build` | 已建索引（有 WARN 仍为 0） | — | 参数错误 |
| `pg_index.py show` | 正常（0 命中也是 0） | — | 索引文件不可读 |
| `pg_contract.py scaffold` | 骨架已写 | — | 参数错误 |
| `pg_contract.py verify` | 契约通过 | 有缺项/`case_id` 不符 | 结果文件不存在或不是对象 |
| `pg_evidence.py check` | **没有硬失败**（仍可能有数字缺口） | 引用/锚点硬失败 | claims 结构不对 |

**关键提醒**：`pg_evidence.py check` 的数字缺口（`numbers not supported`）只算软失败，退出码仍是 0。所以"退出码 0"不等于"核验通过"——必须读输出里的 `FAIL` 行与 `N/N fully anchored` 两个数字。

## 七、人读三件的字段对应

| 人读文件 | 来自 `result.json` 的 | 一致性检查 |
|---|---|---|
| `polished.md` | `polished_text` + 标题 | 全文逐字相同 |
| `changes.md` | `changes[]` 的 `where/rule/before/after/basis/hedge_delta` | 条数与 `len(changes)` 相同 |
| `preserved.md` | `preserved.items[]` 的 `token/kind/before_count/after_count/status` | 行数 = `summary.checked` |
