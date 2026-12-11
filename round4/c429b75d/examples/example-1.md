# 合成样例：两条折线

meta.json（示意）:
```json
{"x_label":"Time (s)","y_label":"Signal","x_ticks":[0,1,2,3],"y_ticks":[0,2,4,6],
 "x_axis":"linear","y_axis":"linear",
 "series":[{"name":"A","color":"#d62728","type":"line"},{"name":"B","color":"#1f77b4","type":"line"}]}
```
原图：matplotlib 生成，A: y=2x、B: y=x^2 的折线，四边无框（自动检测会依赖 spine 检测失败时改用 --calib）。
期望输出：data.csv 每系列约 200 行，x 在 0–3 之间、A 的 y≈2x、B 的 y≈x²（误差来自像素量化，通常 <2% 满量程）；figure.svg 含两个 `<text>` 轴名与两条可编辑 path。

已知限制：无坐标框、刻度在轴内侧、或系列颜色接近时自动检测会退化；此时用 --calib 提供锚点，或在 result.json 标 partial 并写明。
