# SUBMISSION

## 好任务

面向荧光显微多通道组图：把多页 16 位 TIFF 按样品×通道排布，跨样品统一每通道显示范围，伪彩与 Merge 合成，并按真实物理像素尺寸绘制比例尺。明确不处理：细胞计数、分割、病理分析；不裁剪视野。

## 好作品

入口 `SKILL.md` 规定口径；`scripts/make_figure.py` 读取 OME-XML 或同名 JSON、统一显示窗（0.5%–99.5% 分位）、上色合成、计算比例尺、输出 svg/pdf/png(300dpi)/figure_info.json；`references/meta-schema.md` 给字段映射。

## 好效果

自测 2 样品 × 3 通道：同一通道跨样品显示窗一致；比例尺按 0.1 µm/px 计算；figure.svg 的文字是可编辑 <text>、图像是位图 <image>；figure_info.json 记录位深/显示窗/比例尺。限制：元数据缺失时省略比例尺并如实告警；未验证所有设备私有 OME 变体。
