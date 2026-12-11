---
name: curve-digitizer
description: 从 PNG/JPG 曲线图或竖棒图中恢复可辨认数据（series,x,y），并按 meta.json 的轴与系列信息重绘为文字/数据对象可编辑的 SVG；当 /input 提供曲线图片与 meta.json、需要在 /app/output 交付 data.csv + figure.svg + result.json 时使用。
---

# 曲线图片的数据恢复与可编辑重绘（S05）

## 1. 输入与边界
- 读取 `/input/case.json`、题面指定图片（PNG/JPG）、`/input/meta.json`：坐标刻度、轴类型（线性/对数/按坐标框高度比例）、轴名、系列名/颜色/类型（line/bar）。
- 交付 `/app/output/data.csv`（表头固定 `series,x,y`）、`/app/output/figure.svg`（文字为文本、数据为真实矢量图元）、`/app/output/result.json`。
- 恢复 = 对图像估读，不是找回原始记录；禁止把原图位图整体嵌入 SVG 冒充矢量；只处理二维折线/竖棒图。

## 2. 执行流程
1) 先看图：确认绘图区（坐标框）、刻度位置、系列颜色与类型；若 meta 缺少像素锚点，用视觉判断刻度对应的像素坐标，写入 `calib.json`（可选 `--calib` 传给脚本）。
2) 运行 `python3 scripts/digitize.py <图片> <meta.json> <输出目录> [--calib calib.json]`：
   - 自动找坐标框（最深的长横线/竖线作为 spine），沿 spine 找刻度短线段；
   - 按 meta 的刻度值列表与轴类型（线性/对数/高度比例）建立「像素→数值」映射；
   - 按系列颜色分离像素，折线取每列均值、竖棒取每列顶端，映射成 data.csv；
   - 用 matplotlib 重绘 figure.svg（文字保留为 text，曲线为 path/line）。
3) 校准优先级：meta 显式像素锚点 > --calib > 自动检测刻度。用了哪一级、哪些点不确定，都写进 result.json 的 `uncertainties`。
4) 核对：CSV 行数合理（每系列 ≥3 点）、轴范围与刻度数一致、SVG 里每个 text 元素仍是文本（不要转路径）、每个系列对应一个可编辑对象。
5) 写 result.json：`{"case_id","status":"ok|partial|failed","artifacts":["data.csv","figure.svg"],"uncertainties":[...]}`；标定不确定或系列未分离干净时写 partial，不写 ok。

## 3. 常见失败与判断规则
- 轴类型误判：对数轴按线性映射会让曲线严重变形；先读 meta 的轴类型，再用相邻刻度间距验证。
- 横轴恒线性；纵轴才可能对数或高度比例。
- 反锯齿/压缩噪点：颜色容差要按像素采样调（脚本允许 `--tol`），不要把背景白或黑色轴误当系列。
- 多系列颜色接近：按 meta 给出的颜色集合聚类，无法分离时如实报告并给出最近似的单系列结果。
- 不要平滑/插值出原图没有的形状；点数过少时如实标注。

## 4. 资源
- `references/digitize-rules.md`：标定公式（线性/对数/比例）、颜色分离与柱/线提取规则。
- `examples/example-1.md`：合成样例（两条线、已知数据）与期望 data.csv 形状。
