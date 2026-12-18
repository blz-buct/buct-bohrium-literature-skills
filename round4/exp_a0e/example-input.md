# 示例输入（示意，非正式案例）

## 数据字典（示例）

| 字段 | 规范名 | 类型 | 单位 | 允许范围 | 缺失码 | QC 规则 | 主键 |
|-|-|-|-|-|-|-|-|
| sample_id | 样品编号 | 文本 | — | 非空 | — | 大小写不敏感、去首尾空格 | 是 |
| concentration | 浓度 | 数值 | mg/L | ≥ 0 | 空串=录入缺失；`<LOD`=低于检出限 | 换算 `mg/L × 1000 = μg/mL` | 否 |
| unit | 单位 | 分类 | — | {mg/L, μg/mL} | — | 大小写统一 | 否 |
| note | 备注 | 文本 | — | — | — | — | 否 |

## 原始表（raw.csv）

```csv
sample_id,concentration,unit,note
S01,1.5,mg/L,ok
S02,<LOD,mg/L,below detection
S03,,mg/L,missing
S01,1.5,mg/L,duplicate exact
s01,1.5,mg/l,duplicate fuzzy
S04,250,mg/L,outlier high
S05,-5,mg/L,bounds violation
S06,1.2e-3,mg/L,scientific
```

## 规则配置（rules.json，示例）

```json
{
  "primary_keys": ["sample_id"],
  "numeric_columns": ["concentration"],
  "bounds": {"concentration": [0, null]},
  "missing_codes": {
    "entry_missing": ["", " ", "NA", "-999", "null"],
    "not_detected": ["ND", "未检测"],
    "below_lod": ["<LOD", "低于检出限"]
  },
  "unit_conversions": {"concentration": {"μg/mL": 1000.0}},
  "iqr_k": 1.5,
  "keep_duplicate": "most_complete"
}
```
