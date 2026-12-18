# result.json 与 output_contract 约定

## 输入侧（读）

运行时输入是 `/input/case.json`（或等价）与 `task.md`。`case.json` 通常含：

- `case_id`：本次案例标识，必须回填到 `result.json`。
- `output_contract`：结果必须包含的字段清单（可能是一个字段名数组，或「字段名 → 说明」的对象）。
- 数据文件路径、数据字典、单位/QC 规则、清洗工单的位置或内容。

**第一步永远是**：解析 `output_contract`，把它的每个字段名原样记下来，作为 `result.json` 的必填键。不得自创键名、不得漏字段。

## 输出侧（写）

`result.json` 写到哪里：`/app/output/result.json`（工作目录在 `/app/work`，最终产物放 `/app/output`）。

### 必填结构

```json
{
  "case_id": "<来自 case.json>",
  "<output_contract 要求的字段1>": "...",
  "<output_contract 要求的字段2>": "...",
  "status": "success | partial | failed",
  "sources": [{"path": "...", "sha256": "...", "role": "raw|dictionary|rules|workorder"}],
  "uncertainty": ["未决项1", "未决项2"],
  "change_records": [
    {"field": "...", "rows": [1,2], "before": "...", "after": "...", "rule": "R-...", "reason": "..."}
  ]
}
```

### 各字段含义

- `case_id`：原样回填，不能改。
- `output_contract` 字段：按题面/合同逐字段产出。数值字段给数值，结构字段给结构，路径字段给**实际写入 `/app/output` 的文件相对路径**。
- `status`：全部字段完成且数字一致 → `success`；部分完成或有未决项 → `partial`；无法完成 → `failed`。
- `sources`：每个读取到的输入文件记一行，附 SHA-256 与角色（原始数据/字典/规则/工单）。
- `uncertainty`：列出无法解释、单位不明、主键冲突、编码无法判定等未决项；没有则写空数组 `[]`。
- `change_records`：逐条改动摘要（字段、行号、改动前后、规则编号、理由）。改动很多时给摘要 + 指向完整变更记录文件。

### 常见 output_contract 字段与产出对照（示例，以实际合同为准）

| 合同字段 | 通常产出 |
|-|-|
| `cleaned_table` / `cleaned_data` | 清洗后的 CSV/TSV 文件路径，或内嵌行对象数组 |
| `quality_report` | 质量报告（Markdown 文件路径或文本） |
| `rules` / `rules_table` | 规则表（YAML/JSON/CSV 路径或内容） |
| `summary` / `statistics` | 清洗后各字段描述性统计（仅对已解析、非缺失、有效值） |
| `missing_report` | 缺失分类与计数 |
| `duplicate_groups` | 重复组清单 |
| `conversion_log` | 单位/编码/日期换算记录 |

### 硬性要求

1. 只对「有效且非缺失」的值做统计；缺失分类见 `cleaning-rules.md`。
2. 报告数字与清洗表重算结果一致。
3. 无法产出的合同字段，保留键名并写 `null` 或 `{"error": "说明"}`，同时把原因写进 `uncertainty`；**不省略键**。
4. `result.json` 必须是合法 JSON（UTF-8，无尾逗号，无 NaN/Infinity；用 `null` 表示空值）。
