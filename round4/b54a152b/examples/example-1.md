# 合成样例（仅用于演示流程，非真实研究）

## 材料
### record.json
```json
{
  "study": "两种光照条件下拟南芥幼苗根长比较",
  "design": "随机区组，n=12/组，单盲测量",
  "results": [
    {"group": "HL", "root_mm_mean": 18.2, "sd": 2.1},
    {"group": "LL", "root_mm_mean": 15.9, "sd": 1.8}
  ],
  "negative": "未观察到根毛密度差异",
  "limitation": "仅在 14 天幼苗期测量"
}
```
### outline.json
```json
[
  {"id": "O1", "text": "强光下根长增加", "source_status": "established"},
  {"id": "O2", "text": "是否还有其他激素通路参与？", "source_status": "unverified"},
  {"id": "O3", "text": "建议后续测生长素运输", "source_status": "recommendation"}
]
```

## 合格输出要点（result.json 摘要）
- O1 → 研究发现句，evidence 引 `root_mm_mean 18.2 vs 15.9`；
- O2 → 开放问题「本文数据无法判断激素通路是否参与」；
- O3 → 展望段「后续可测生长素运输」；
- 保留阴性结果（根毛密度无差异）与 14 天边界；
- 不写「样本量小导致结果不可靠」（记录未报告）。
