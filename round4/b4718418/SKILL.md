---
name: microscopy-montage-scalebar
description: 把 16 位多通道荧光显微 TIFF 排成对比组图：同一通道跨样品统一显示范围、伪彩合成与 Merge、按物理像素尺寸绘制比例尺，输出 figure.svg/figure.pdf/figure.png(300dpi)/figure_info.json/result.json。适用于荧光显微组图；不做细胞计数、分割或病理分析。
---

# 荧光显微组图与比例尺

## 1. 适用任务与边界

- 输入目录：多页 16 位灰度 TIFF（每页一个通道）+ 元数据（OME-XML 或同名 JSON）+ figure.json 组图要求。
- 产出：`figure.svg`（图像为位图、文字保持可编辑文本）、`figure.pdf`、`figure.png`（300 dpi）、`figure_info.json`、`result.json`。
- 运行：`python scripts/make_figure.py <输入目录> <输出目录>`。
- 不处理：细胞计数/图像分割/病理诊断；不得裁剪视野、不得非等比拉伸、严禁用生图模型重绘显微结构。

## 2. 规则（必须遵守）

1. **通道一致**：同一通道在所有样品中使用同一个显示范围（脚本取全体样品该通道的 0.5%–99.5% 分位），不允许各图单独拉伸。
2. **伪彩与 Merge**：按配置或元数据的通道配色上色；Merge 为各通道彩色图逐像素取最大值。
3. **比例尺**：用物理像素尺寸（µm/px，nm/mm 自动换算）计算：`像素长度 = 比例尺长度 / 像素尺寸`；比例尺长度取 1/2/5/10/20/50/100/200/500 µm 中接近画面 1/5 宽度的值，每张通道图都画。
4. **位深与信息**：figure_info.json 记录每个样品的像素尺寸、位深、各通道显示范围与色彩、比例尺长度。
5. **排版**：行=样品，列=通道+Merge；标签为「样品 | 通道」。

## 3. 执行步骤

1. 读 figure.json（布局、通道、比例尺、图宽，同义词见 `references/meta-schema.md`）。
2. 读元数据：优先 TIFF 内嵌 OME-XML（ImageDescription），否则同名 `.json`；确认 PhysicalSizeX 单位与通道名/颜色。
3. 运行脚本，核对打印的 `samples/channels/svg_text_elements`；`figure_info.json` 的像素尺寸必须与元数据一致。
4. 打开 figure.svg 确认 <text> 标签存在、图像是 <image> 位图；figure.png 为 300 dpi。
5. 元数据缺失时脚本会警告并省略比例尺：必须在 result.json 的 warnings 与 uncertainties 中如实说明，不得编造像素尺寸。

## 4. 失败模式红线

- 各样品各通道单独调窗 -> 荧光强弱不可比，直接失分。
- 比例尺用固定像素长度 -> 与物理尺寸不符。
- 裁剪视野/非等比拉伸 -> 结构失真。
- 编造缺失的像素尺寸或通道信息 -> 真实性失分。
