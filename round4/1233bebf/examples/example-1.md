# 示例：把「箭头方向乱」的流程图重画正确

## 输入

`/input/case.json`：

```json
{
  "case_id": "G02-DEMO",
  "nodes": [
    {"id": "a", "label": "收集数据"},
    {"id": "b", "label": "清洗与校验"},
    {"id": "c", "label": "统计与出图"}
  ],
  "edges": [
    {"source": "a", "target": "b", "kind": "arrow"},
    {"source": "b", "target": "c", "kind": "dashed", "label": "回退修正"}
  ],
  "output_contract": {"status": "PASS|PARTIAL", "notes": "结构与缺失说明"}
}
```

`/input/task.md` 只补充一句：「原图箭头方向不可靠，按关系表重画；回退边用虚线」。

## 执行

```bash
python scripts/inspect_g02.py --input-dir /input --out /app/work/inspect.json
python scripts/plan_g02.py --inspect-report /app/work/inspect.json --out /app/work/layout.json
python scripts/render_g02.py --layout /app/work/layout.json --out-dir /app/output
python scripts/check_g02.py --layout /app/work/layout.json --image /app/output/figure.png --out /app/work/check_report.json
python scripts/write_g02.py --case-json /input/case.json --layout /app/work/layout.json --check-report /app/work/check_report.json --render-dir /app/output --out-dir /app/output
```

## 结果

- `figure.png`：三个节点横排，a→b 实线箭头，b→c 虚线箭头，标签「回退修正」在线上方。
- `result.json`：

```json
{
  "case_id": "G02-DEMO",
  "status": "PASS",
  "checks": {"nodes": 3, "edges": 2, "image_size": {"width": 738, "height": 152}},
  "problems": [],
  "notes": []
}
```

## 评审怎么核对

1. 数量：`checks.nodes/edges` 与关系表逐行对得上；
2. 方向：每条箭头的终点在关系表的 `target` 节点上（SVG 可放大看 marker）；
3. 诚实：若输入缺关系数据，`notes` 会写「输入未提供关系数据，图中未绘制连线」，而不是补画。
