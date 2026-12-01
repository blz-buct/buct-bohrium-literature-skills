# 图谱 schema、核验错误码与质量指标

> 配套 `SKILL.md`。`case.json` 的 `output_contract.required_fields` 优先于本表：字段名照契约，语义照本表。

## 1. `graph.json` 顶层

| 键 | 类型 | 内容 |
|---|---|---|
| `graph_version` | str | 版本号 |
| `case_id` | str | 与 `result.json` 一致 |
| `policy` | obj | 实体类型、关系词表、禁止共现边、证据要求（写给人看，也给评审看） |
| `papers` | list | `{source_id, file, position_basis}`；**根 DOI/title/authors 不放在这里扩散** |
| `nodes` | list | 见 §2 |
| `edges` | list | 见 §3 |
| `merge_log` | list | `{into, aliases[], basis, sources[]}` |
| `do_not_merge` | list | `{a, b, reason}` |
| `comparisons` | list | 跨篇同指标比较裁决：`{metric, source_a, value_a, source_b, value_b, verdict}`，`verdict ∈ comparable / incomparable / conflicting`；**判 `incomparable` 必须指出哪一步不匹配** |
| `unreported` | list[str] | 材料里确实没有的信息 |

## 2. 节点

```json
{"id": "n005", "type": "metric", "label": "state of charge (SOC)",
 "aliases": ["SOC", "SoC", "state of charge"],
 "evidence": [{"source_id": "s1", "paragraph_id": "s1-p004",
               "anchor_id": "primary-material-0016", "quote": "accu- rate SOC estimation"}]}
```

- `label` 写**纯名称**：不要 `s1:` 前缀、不要 `-->` 箭头。`kgcheck --claims` 会用
  `<head label> || <relation> || <tail label>` 生成命题，标签里的数字/`>` 会被当成数值断言。
- 节点可无 `evidence`（只存在于图中），但**不能**用它支撑结论；`kgcheck` 报 `G7`。
- 同一篇材料的多种格式共用同一个 `source_id`。

## 3. 边（三元组）

```json
{"id": "e07", "head": "n006", "relation": "has_parameter", "tail": "n008",
 "direction": "head->tail", "strength": "direct", "condition": "",
 "evidence": [{"source_id": "s2", "paragraph_id": "s2-p005",
               "anchor_id": "secondary-material-0017", "quote": "R0, Rct, W, and CPE denote in- ductance"}]}
```

- `condition`：让这条关系成立的前提（温度、SOC 区间、样品、版本）。`outperforms`/`improves` 必填。
- `evidence[]` 可以有多条（跨段支撑），但每条都要四件套齐全。

## 4. `kgcheck.py` 错误码

| 码 | 含义 | 严重度 |
|---|---|---|
| `G2` | 边引用了不存在的节点 / 缺 `direction` | ERROR |
| `G3` | 边没有 evidence，或 evidence 缺 `source_id`/`paragraph_id`/`anchor_id`/`quote` | ERROR |
| `G4` | 引用的 `anchor_id` 不存在，或 `quote` 不是该锚点的逐字子串 | ERROR |
| `G5` | 重复三元组（同 head+relation+tail） | ERROR |
| `G6` | 自环（head == tail） | ERROR |
| `G7` | 孤立节点（没有任何边）/ 节点无证据 | WARN |
| `G8` | 节点 id 重复、类型不在 9 类内、无 label、缺 `source_id` | ERROR |
| `G9` | 关系不在词表内 / 合并缺 `basis` / 不合并缺 `reason` | ERROR（合并部分为 WARN） |
| `G10` | `strength` 非法 / `outperforms`·`improves` 缺 `condition` / 已存查询引用弱边 | ERROR |
| `G11` | `paragraph_id` 写成页码（`p.3`、`page 3`） | ERROR |
| `G12` | 查询引用不存在的节点，或 `kind` 不在 `entity`/`relation`/`cross_paper` 内 | ERROR |

退出码：`0` = 无 ERROR（WARN 不阻塞），`1` = 有 ERROR（图仍写出，逐条列出），`2` = 输入不是对象。

## 5. 查询（`queries.json`）

```json
{"queries": [
  {"id": "q1", "question": "电化学模型与哪些实体相连？", "kind": "entity", "entity": "n003"},
  {"id": "q2", "question": "哪些模型把 Rct 作为参数？", "kind": "relation", "relation": "has_parameter"},
  {"id": "q3", "question": "SOC 是否两篇都有直接证据？", "kind": "cross_paper", "entity": "n005"},
  {"id": "q4", "question": "s2 用了哪些方法？", "kind": "entity", "entity": "n006"}
]}
```

- `entity`：返回与该节点相连的边 + 每条边的来源与段落 id。
- `relation`：返回该关系类型的全部边（按 `source_id` 可再过滤）。
- `cross_paper`：返回该节点的证据按来源分布；只有 1 个来源时输出
  `cross-paper claim NOT supported`——这是**否定答案**，不是失败。
- `answered: true` 表示"执行后得到确定答案（可以是否定）"；`false` 表示语料里没有匹配的边。
- 所有查询都排除 `inferred_weak` 边，并在 `weak_edges_excluded` 里列出被排除的边 id。

执行：`python3 /app/work/kgcheck.py graph.json index.json --queries queries.json`。

## 6. 质量指标（`result.json.metrics`，全部可复算）

| 指标 | 定义 | 健康值 |
|---|---|---|
| `nodes` / `edges` | 节点数 / 三元组数 | 与 `result.json` 数组长度一致 |
| `edges_with_complete_evidence` / `evidence_coverage` | 四件套齐全且引文逐字命中的边数 / 占比 | `1.0`（低于 1 必须逐条解释） |
| `duplicate_triples` / `duplicate_rate` | 同 head+relation+tail 的重复条数 / 占比 | `0` |
| `orphan_nodes` | 没有任何边相连的节点数 | `0`（有就说明图没连起来） |
| `edges_inferred_weak` | 推断边数 | 越少越好；不得进查询答案 |
| `edges_per_source` | 每个 `source_id` 贡献的边数 | 两篇都非 0（否则不成跨篇） |
| `relations_used` | 关系分布 | 不应只有 1 种 |
| `merges` / `do_not_merge` | 合并 / 拒绝合并条目数 | 两者都非 0（说明真的做过对齐判断） |
| `queries` / `queries_answered` | 查询数 / 有确定答案的数 | ≥3 条，且至少 1 条覆盖跨篇 |

## 7. `result.json` 字段

见 `SKILL.md` §6。补充两条硬要求：

- `papers[]` 的 `position_basis` 必须写清是 **JATS 段落 id** 还是 **PDF 页码**；两者不能混。
- `validation` 建议带 `{graph_check, errors, warnings, evidence_check}`，让评审不用重跑也能看到门禁结果。
