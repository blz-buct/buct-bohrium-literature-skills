# 示例：把「温度 (°C)」标签改成双语

输入 case.json：

```json
{
  "case_id": "G04-DEMO",
  "terms": [{"source": "温度", "target": "Temperature"}],
  "labels": [{"text": "温度 (°C)", "bbox": [40, 40, 240, 80]}]
}
```

运行：

```bash
python scripts/relabel_g04.py --input-dir /input --out-dir /app/output --work-dir /app/work
```

输出：`figure.png` 中该处文字变为「温度（Temperature） (°C)」，`labels_check.md` 记录这一条，`result.json.mode="inplace"`、`status="PASS"`。