# 提交说明（SUBMISSION）

## 好任务

论文转学术 PPT：把论文内容转成学术汇报 PPT：按章节抽取要点、规划页级结构、生成可编辑 PPTX 并附证据映射与验证。

## 好作品

本包是可直接执行的 Skill：`SKILL.md` 定义任务边界与执行流程，`scripts/` 提供确定性脚本管线（`scripts/extract_pdf.py` 读取论文，`scripts/pptx_build.py`/`pptx_minimal.py` 生成 PPTX，`fit_audit.py`、`pptx_verify.py`、`gain_evidence.py`、`render_preview.py` 做适配审计、验证与预览。），`README.md` 与 `worklog.md` 记录设计依据与实测。输入按题面读取 `/input`，产物写入 `/app/output`。

## 好效果

- 确定性管线可复跑：按 `SKILL.md` 命令依次运行即可产出契约产物与自检结果。
- 产物附自检/验证脚本输出，便于复核。
- 公开仓库：见 `GITHUB_URL.txt`（含本包目录与入口说明）。
