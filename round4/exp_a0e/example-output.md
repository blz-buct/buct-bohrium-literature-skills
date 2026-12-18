# 示例输出（示意，非正式案例）

> 以下为对 `example-input.md` 的示意输出，只说明格式，不冒充正式案例结果。

## 清洗表（cleaned_raw.csv，示意）

```csv
sample_id,concentration,unit,note,__missing_type__concentration
S01,1.5,mg/L,ok,
S02,<LOD,mg/L,below detection,below_lod
S03,,mg/L,missing,entry_missing
S01,1.5,mg/L,duplicate exact,
s01,1.5,mg/l,duplicate fuzzy,
S04,250,mg/L,outlier high,
S05,-5,mg/L,bounds violation,
S06,0.0012,mg/L,scientific,
```

说明：`<LOD` 保留原记号并归类 `below_lod`，空串归类 `entry_missing`；两者均未当作 0、未填补。`1.2e-3` 解析为数值 0.0012（原始值在快照中保留）。`S05=-5` 命中界限违例（浓度应 ≥0），保留原值并标记待确认。

## 质量报告（quality_report.md，示意）

```markdown
# 数据质量报告 · 示例
## raw.csv
- 行数：8；清洗表：`cleaned_raw.csv`
- 缺失（按字段）：
  - `concentration`：缺失 2（below_lod=1，entry_missing=1），缺失率 0.25
- 异常：共 1 条（界限违例 1，分布离群 0）
- 重复：1 组（精确 0，近似 1）
- 换算：共 6 笔
## 数字一致性自检
- 本报告所有数字均由清洗表实时重算得到，未手写。
```

注：`S01`/`s01` 因主键大小写规范化后一致、值一致，判为近似重复 1 组；`S04=250` 因样本量 n=6<8 未做分布诊断，仅做界限判定（未越界），故不误报。

## result.json（示意，字段以实际 output_contract 为准）

```json
{
  "case_id": "example-case",
  "cleaned_table": "cleaned_raw.csv",
  "quality_report": "quality_report.md",
  "rules": "rules.json",
  "change_log": "change_log.json",
  "status": "partial",
  "sources": [{"path": "raw.csv", "sha256": "<hash>", "role": "raw"}],
  "uncertainty": ["S05=-5 越界，保留原值待人工确认"],
  "change_records": [
    {"field": "concentration", "rows": [6], "before": "-5", "after": "-5", "rule": "R-OUT-1", "reason": "浓度不应为负，保留原值并标记 bounds_violation"}
  ]
}
```
