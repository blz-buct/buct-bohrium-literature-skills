# 系列图素材与风格统一 Skill（G01）

把一组科研插图统一到同一套视觉风格，同时严格保留原始科学内容。

## 用途
指导 Agent 调用生图模型，对系列图稿做素材复用与风格统一：统一对象画法、图标、配色、字体；新增或替换图稿时沿用已确认的样式配置。

## 输入
- /input/case.json：图稿列表 + 素材映射（对象→素材）+ 样式规则 + output_contract
- task.md、artifacts/ 素材

## 输出
- /app/output/{figure_id}.svg：风格统一后的可编辑 SVG
- /app/output/{figure_id}.png：PNG 预览（300dpi）
- /app/output/style_config.json：可复用样式配置
- /app/output/result.json：满足 output_contract 的结构化结果

## 核心纪律
- 科学内容守恒：统一只改视觉，节点数/布局方向/科学标签/数值逐字保留。
- 样式配置先立后改，全系列统一引用同一份 palette/fonts/icons/object_styles。

## 脚本
- scripts/style_unify.py：样式配置构建 + 一致性机械校验（节点数守恒/颜色字体命中）。
- scripts/render_svg.py：SVG 多渲染器回退渲染 + PNG 像素校验。

## 最小调用示例
```bash
python3 scripts/style_unify.py build --case examples/example-case.json --out /tmp/style_config.json
python3 scripts/style_unify.py check --config /tmp/style_config.json --svg-dir examples/unified --out /tmp/check.json
python3 scripts/render_svg.py examples/unified/fig1.svg --outdir /tmp --png --dpi 300
```
examples/ 为合成示意（虚构），非正式答案。
