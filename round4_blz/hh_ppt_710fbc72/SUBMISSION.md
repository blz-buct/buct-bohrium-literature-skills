# 提交说明（SUBMISSION）

## 好任务

学术 PPT 模板与格式适配：读取模板与输入材料，把内容适配进指定模板版式（字体、占位符、字号与几何），输出可编辑 PPTX、适配审计与预览。

## 好作品

本包是可直接执行的 Skill：`SKILL.md` 定义任务边界与执行流程，`scripts/` 提供确定性脚本管线（`scripts/probe_template.py` 探测模板，`scripts/fit_audit.py` 计算适配审计，`scripts/pptx_build.py` 生成 PPTX，`pptx_verify.py`/`consistency_check.py`/`render_preview.py` 自检与预览。），`README.md` 与 `worklog.md` 记录设计依据与实测。输入按题面读取 `/input`，产物写入 `/app/output`。

## 好效果

- 确定性管线可复跑：按 `SKILL.md` 命令依次运行即可产出契约产物与自检结果。
- 产物附自检/验证脚本输出，便于复核。
- 公开仓库：见 `GITHUB_URL.txt`（含本包目录与入口说明）。
