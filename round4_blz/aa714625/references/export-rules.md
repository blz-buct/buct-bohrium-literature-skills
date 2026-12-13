# 稿约字段与预检项对照

| 要求字段 | 常见取值 | 检查方法 |
|---|---|---|
| file_name | 如 `fig1.tif` | 扩展名决定导出格式；文件名必须与要求完全一致 |
| 物理尺寸 | 单栏 8.3 cm、双栏 17.1 cm、高 6 cm 等 | TIFF 用 PIL 读 `size` 与 `info["dpi"]`；PDF 读 MediaBox（pt/72=inch）；EPS 读 BoundingBox |
| 分辨率 dpi | 300/600/1200 | 像素数 ≈ 物理英寸 × dpi（允许 ±1 px 舍入） |
| 颜色模式 | RGB / CMYK / 灰度 | TIFF `mode`；PDF 看 `/DeviceRGB`、`/DeviceCMYK`、`/DeviceGray` |
| 压缩 | LZW / Deflate / 无压缩 | TIFF `info["compression"]`（1 无、5 LZW、8 Deflate） |
| 字体 | Arial / Times / 思源宋体 等 | PDF 含 `/FontFile` 表示嵌入；SVG 用 text 元素；查不到就标 unknown，不写 pass |
| 透明度 | 保留/不保留 | TIFF `mode == RGBA` / `info["transparency"]`；PDF 含 `/CA` 或 `/ExtGState` |
| 线宽下限 | ≥0.5 pt 等 | 由作图脚本 rcParams 控制；无法从成品反推时写 note「依赖图稿脚本」 |
| 大小上限 | 如 ≤10 MB | `os.path.getsize` |

单位换算：1 inch = 2.54 cm = 25.4 mm。像素 = 英寸 × dpi。
