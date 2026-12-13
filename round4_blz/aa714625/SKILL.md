---
name: figure-export-preflight
description: 把 matplotlib 图稿按稿约（TIFF/PDF/EPS、物理尺寸、dpi、颜色模式、压缩、字体、透明度、线宽、大小上限）导出，并对真实文件逐项实测生成 preflight.json 与 result.json。当 /input 提供作图脚本与 requirements.json、需要在 /app/output 交付规范图稿与预检报告时使用。
---

# 规范导出与文件检查（S06）

## 1. 输入与边界
- 读取 `/input/case.json` 与题面指定的技术要求文件（通常 `requirements.json`），以 case.json 的 `input_contract` 为准；作图脚本提供 `make_figure()`，返回 matplotlib Figure。
- 交付到 `/app/output/`：按 `file_name` 命名的目标格式文件（TIFF/PDF/EPS）、`preflight.json`、`result.json`。
- 只处理脚本给出的图稿：不新增科学数据、不重做分析、不改造图表内容；预检报告只写真实读过文件得到的值。

## 2. 执行流程（按此顺序，别跳步）
1) 逐项抄录要求：`file_name`（扩展名即目标格式）、物理尺寸（单位可能是 inch/cm/mm）、dpi、颜色模式（RGB/CMYK/灰度）、压缩方式、字体、是否保留透明度、最小线宽、文件大小上限。任何缺省项写进 `notes`，不要猜。
2) 运行 `python3 scripts/export_artwork.py <requirements.json> <draw.py> <输出目录>`：脚本用 Agg 后端导入作图脚本、调用 `make_figure()`、按「物理尺寸 × dpi」设置图幅并直接导出目标格式（不做中转转换）。
3) 字体：把要求字体写入 `rcParams["font.family"]`；导出后检查目标文件是否含字体嵌入标记。环境没有该字体时，如实记录 `pass=false` 与原因，不得声称已验证兼容。
4) 预检必须重新打开真实文件实测：TIFF 用 PIL 读尺寸/dpi/mode/压缩；PDF 读 MediaBox（pt→inch）与 `/FontFile` 标记；EPS 读 `%%BoundingBox`；同时核对像素数 = dpi × 英寸、文件字节数 ≤ 上限、颜色模式、透明度（TIFF alpha 或 PDF `/CA`）。
5) 写 `preflight.json`：`{"all_pass": bool, "checks": {name: {"required","measured","pass"}}, "notes": [...]}`；每个 required 字段都要有对应 check。
6) 写 `result.json`：`{"case_id", "status": "ok|partial|failed", "artifacts": [文件名...], "preflight": "preflight.json", "uncertainties": [...]}`。status 如实反映：全部检查通过才写 ok；有未通过项写 partial 并列出。

## 3. 常见失败与判断规则
- 为省事把 PDF 栅格化成 TIFF：会丢矢量与字体，禁止。
- 只改 dpi 标签或插值放大：不是原生分辨率；若原图是内嵌位图，标 `pass=false` 并写明「位图，无法恢复原生细节」。
- 尺寸单位不换算：cm/mm/inch 必须先换算为英寸再乘 dpi（脚本已处理，改代码时保留）。
- 预检里写「已验证某软件兼容」而实际没跑过：禁止；没跑就不写。
- CMYK：PIL 不支持直接存 CMYK TIFF，遇到时保存 RGB 并将 color_mode 检查标 false、notes 说明限制（诚实优先）。

## 4. 资源文件
- `references/export-rules.md`：格式/颜色模式/压缩/单位换算/预检项对照。
- `examples/example-1.md`：合成 requirements + 样例图稿，展示 preflight.json 的形状与合法取值。
