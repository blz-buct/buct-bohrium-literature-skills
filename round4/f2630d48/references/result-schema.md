# result.json 结构

```json
{
  "case_id": "<case_id>",
  "status": "complete|partial|failed",
  "changes": ["<改动1>", "<改动2>"],
  "uncertainties": ["<仍不确定或未完成处>"],
  "summary": "<一两句说明>"
}
```

补充字段见各 SKILL.md 的输出契约。`/app/output/` 下同时放实际修改后的图片（文件名与输入一致或在此声明）。
