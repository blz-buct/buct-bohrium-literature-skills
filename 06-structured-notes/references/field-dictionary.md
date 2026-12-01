# 字段字典（结构化笔记）

> 只在 `case.json` 的 `output_contract.required_fields` 与本表冲突时，以 `case.json` 为准。

## paper_card

| 键 | 类型 | 内容 | 判定 |
|---|---|---|---|
| `title` | str | 论文标题（与原文一致，不意译） | 逐字可查 |
| `authors` | list[str] | 作者 | 照原文顺序 |
| `year` / `venue` | str | 年份、期刊或会议 | 未报告写 `not_reported` |
| `research_question` | str | 研究问题（一句话，必须是论文自己提出的） | 不能是"本文研究了 X 领域"这种空话 |
| `data` | str | 数据来源、样本量、时间范围、纳入排除 | 含数字时必须有 anchor |
| `method` | str | 方法/模型/实验设计 | 含条件与对照 |
| `conditions` | list[str] | 让结论成立的前提（温度、浓度、人群、平台） | 逐条可回查 |
| `findings` | list[str] | 主要发现 | 每条对应 knowledge_points 的 finding |
| `limitations` | list[str] | 作者自述或材料可见的局限 | 区分"作者说的"与"你判断的" |
| `conclusion` | str | 论文结论 | 与 findings 区分层 |

## knowledge_points[]

| 键 | 类型 | 说明 |
|---|---|---|
| `id` | str | `kp-01` 递增 |
| `claim` | str | 单个命题，含数值时必须带单位与条件 |
| `kind` | str | `finding` / `method` / `data` / `condition` / `limitation` / `definition` / `conclusion` / `inference` |
| `section` | str | 所属章节标题（与论文一致） |
| `anchors` | list | `[{"anchor_id": "...", "quote": "..."}]`，至少一条 |
| `confidence` | str | `high` / `medium` / `low`；low 必须同时进 `uncertainties` |

## sections[]

| 键 | 说明 |
|---|---|
| `title` | 章节标题（照原文；编号保留） |
| `page_range` | `"3-5"` 形式，来自索引定位 |
| `role` | 该节在论证链中的作用（提出问题/给方法/给证据/收结论/自陈局限） |
| `key_points` | list[str]，每条可命名回 knowledge_points 的 id |

## anchors[]

只列**实际引用**的锚点：`{"id": "paper-0042", "locator": "p.3 p03-b012", "quote": "..."}`。把整个索引拷进来属于堆料，会被判为与该命题无关。

## coverage

```json
{"sections_total": 8, "sections_covered": 8, "tables": 3, "tables_parsed": 3,
 "equations": 12, "figures": 6, "scanned_pages": [], "unreadable": []}
```

数字用实际统计。`scanned_pages` / `unreadable` 非空时 `status` 不能是 `complete`，除非 task 明确允许。

## uncertainties[]

```json
[{"where": "p.7 Fig.5", "issue": "图内数值无法从文字层核验", "handling": "已在 notes.md 标注需人工读图"}]
```

`issue` 写现象，`handling` 写你怎么处置；不要写"暂无"。
