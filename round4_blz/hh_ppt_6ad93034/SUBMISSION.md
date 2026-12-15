# 提交说明（SUBMISSION）

## 好任务

学术 PPT 生成与编辑：依据科研材料生成逐页大纲与可编辑学术 PPTX，给出页级证据映射并做版式/内容校验。

## 好作品

本包是可直接执行的 Skill：`SKILL.md` 定义任务边界与执行流程，`scripts/` 提供确定性脚本管线（`scripts/extract_pdf.py` 抽取输入 PDF，`scripts/pptx_build.py`/`pptx_edit.py`/`pptx_minimal.py` 生成与编辑 PPTX，`pptx_verify.py`、`evidence_check.py`、`layout_budget.py`、`render_preview.py` 做校验与预览。），`README.md` 与 `worklog.md` 记录设计依据与实测。输入按题面读取 `/input`，产物写入 `/app/output`。

## 好效果

- 确定性管线可复跑：按 `SKILL.md` 命令依次运行即可产出契约产物与自检结果。
- 产物附自检/验证脚本输出，便于复核。
- 公开仓库：见 `GITHUB_URL.txt`（含本包目录与入口说明）。
