# 元数据与配置字段（同义词容错）

## TIFF 内嵌（首选）
- OME-XML 位于 TIFF tag 270（ImageDescription）：`Pixels@PhysicalSizeX/Y`、`PhysicalSizeXUnit`、`Channel@Name/Color`。

## 同名 JSON（次选，`<文件名>.json`）
| 语义 | 常见键名 |
|---|---|
| 像素尺寸 | pixel_size / pixel_size_um / physical_size_x / size_x / pixel_width |
| 像素单位 | pixel_size_unit / unit / unit_x（µm/nm/mm） |
| 位深 | bit_depth / bits / depth |
| 通道名 | channels / channel_names / names |
| 通道颜色 | channel_colors / colors / palette |

## figure.json
| 语义 | 常见键名 |
|---|---|
| 布局 | layout / grid / rows / columns / order |
| 通道 | channels / channel_list / channel_order（字符串或 [{name,color}]） |
| 比例尺 | scale_bar / scalebar / scale_bar_um / bar_um |
| 图宽 | figure_width_inches / figure_width / width_inches |
| case_id | case_id / caseId / id / task_id |
