# 字段字典（文献翻译结果）

> `case.json` 的 `output_contract.required_fields` 优先；本表是"默认字段参考 + 判定口径"。
> `pg_contract.py scaffold` 只建空容器，**容器类型不代表任务语义**：`glossary` / `translation` 默认建为 `{}`，若任务要列表就填列表，`verify` 只判非空。

## 顶层

| 字段 | 类型 | 内容 | 判定 |
|---|---|---|---|
| `case_id` | str | 照抄 `case.json` 的 `case_id`（或 `id` / `caseId`） | 与契约逐字一致，否则 `verify` 直接 FAIL |
| `status` | str | `complete` / `partial` / `blocked` | 与 `coverage` / `uncertainties` 自洽；`complete` 时 uncertainties 若有内容，`verify` 会给 WARN |
| `title` | str 或 obj | 标题原文 + 译文；用对象时 `{source, target}` | 译文标题的术语与 `glossary` 一致 |
| `glossary` | list 或 obj | 术语表，见下 | 每条五字段齐，`source_term` 能在锚点里搜到 |
| `paragraphs` | list | 逐段双语对照，见下 | 段号连续、无重复、每段有 `anchor_id` |
| `translation` | str 或 obj | 译文全文（按章节），或纯译文字符串 | 与 `paragraphs[].target_text` 逐段一致 |
| `anchors` | list | 实际引用的锚点 | `{id, locator, quote}`；只列用到的 |
| `coverage` | obj | 覆盖率统计 | 全部实测计数 |
| `uncertainties` | list | 未决项 | `{where, issue, handling}`，可为空数组但字段要在 |
| `change_log` | list 或 str | 相对给定草稿或上一版的改动 | 可空；每条写 `where` / `what` / `why` |

## glossary[]

| 键 | 类型 | 说明 | 判定 |
|---|---|---|---|
| `source_term` | str | 原文写法（保留大小写与连字符，如 `state-of-charge`） | 能在某锚点文本中搜到 |
| `target_term` | str | 定稿译名，全篇唯一 | 同一 `source_term` 不得有两个译名 |
| `kind` | str | `term` / `abbr` / `formula` / `metric` | `abbr` 要同时给 `full_form` |
| `full_form` | str | 缩写全称（原文） | `kind=abbr` 时必填 |
| `anchor_id` | str | 首次出现处锚点 id | 必须存在于索引 |
| `quote` | str | 该锚点内包含该术语的连续原文片段 | 逐字命中 |
| `locked` | bool | 是否已核对并锁定 | 未核对写 `false`，同时进 `uncertainties` |
| `forbidden_variants` | list[str] | 明确不采用的译法 | 可空列表 |

## paragraphs[]

| 键 | 类型 | 说明 |
|---|---|---|
| `para_id` | str | 段落标识，优先用锚点 `locator`（`p.3 p03-b012`）或原生 JATS id |
| `anchor_id` | str | 该段来源锚点 id，必填 |
| `locator` | str | 人类可读定位（页码 + 块号 / 行号 / 表行号） |
| `section` | str | 所属章节（照原文，编号保留） |
| `kind` | str | `paragraph` / `heading` / `caption` / `table-row` / `equation` / `footnote` |
| `source_text` | str | 锚点原文，逐字（可含 `\n`） |
| `target_text` | str | 译文；未译时写 `[UNTRANSLATABLE: <原因> @ <para_id>]`，不留空串 |
| `terms_used` | list | `[{source_term, target_term}]`，本段实际命中的锁定术语 |
| `protected` | list[str] | 本段守恒项字面量：数值+单位、引用标记、公式/图表编号、URL |
| `notes` | str | 跨页续段、非自然语言段、语言混杂、译法取舍说明 |

## coverage

```json
{"paragraphs_total": 42, "paragraphs_translated": 42, "missing_ids": [],
 "terms_total": 18, "terms_locked": 16, "terms_unlocked": 2,
 "numbers_checked": 57, "numbers_matched": 57,
 "citation_markers_total": 23, "citation_markers_kept": 23,
 "captions_total": 6, "captions_translated": 6,
 "equations_total": 4, "scanned_pages": [], "unreadable": []}
```

- 数字必须来自实际统计：段数取索引里该材料的段落锚点数，而不是"大约"。
- `scanned_pages` / `unreadable` 非空时 `status` 不得为 `complete`。
- `missing_ids` 非空时必须与 `uncertainties` 的说明对应。

## uncertainties[]

```json
[{"where": "p.7 Fig. 5", "issue": "图内数值无法从文字层核验", "handling": "题注已译，图内数值标 UNTRANSLATABLE 待人工读图"}]
```

- `where` 用与 `paragraphs[].locator` 同一套定位；`issue` 写现象；`handling` 写你实际怎么处理。
- 不要写"暂无""无"；确实没有未决项就留空数组。

## 契约不一致时

- `required_fields` 里出现本表没有的字段（如 `bilingual`、`alignment`、`qa`）：名字照抄，内容按任务语义填，语义在 `translation.md` 的说明段里交代。
- `required_fields` 比本表少：少写不扣分，但多写字段 `verify` 只给 WARN，可以保留 `coverage` / `uncertainties` 这类证据字段。
