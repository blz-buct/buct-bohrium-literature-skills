# 提交说明（SUBMISSION）

## 好任务

系列图素材风格统一：把多张系列图的配色、字体、线宽、图例与坐标轴风格统一为同一套视觉规范，并输出渲染脚本与示例产物。

## 好作品

本包是可直接执行的 Skill：`SKILL.md` 定义任务边界与执行流程，`scripts/` 提供确定性脚本管线（先用 `scripts/style_unify.py` 生成统一风格 token 与重绘参数，再用 `scripts/render_svg.py` 渲染统一风格 SVG；`examples/example-case.json` 给出可复跑样例。），`README.md` 与 `worklog.md` 记录设计依据与实测。输入按题面读取 `/input`，产物写入 `/app/output`。

## 好效果

- 确定性管线可复跑：按 `SKILL.md` 命令依次运行即可产出契约产物与自检结果。
- 产物附自检/验证脚本输出，便于复核。
- 公开仓库：见 `GITHUB_URL.txt`（含本包目录与入口说明）。
