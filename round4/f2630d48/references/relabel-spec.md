# 输入格式（G04）

## 术语表

```json
{"terms": [{"source": "温度", "target": "Temperature"}]}
```

也接受 `{"中文": "English"}` 映射、`translations` 字段。

## 文字位置（可选）

```json
{"labels": [{"text": "温度 (°C)", "bbox": [40, 40, 240, 80], "font_size": 24}]}
```

`bbox=[x0,y0,x1,y1]` 为像素坐标；`font_size` 可省略（按 bbox 高度估算）。

## 允许修改范围

仅标签文字。刻度数值、单位、图例符号、图形、配色不动；术语表未覆盖的专有名保留原文并记入 uncertainties。

## 输出

`figure.png`（改后图）、`labels_check.md`（原文字 → 处理后）、`result.json`（case_id/status/mode/terms/changes/uncertainties/summary）。