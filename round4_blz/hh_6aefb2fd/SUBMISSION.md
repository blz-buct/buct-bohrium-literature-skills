# 提交说明（SUBMISSION）

## 好任务

多步骤科学数据分析：对科研数据表执行「导入→清理→统计→可视化→报告」的多步分析链路，逐步留痕、中间产物校验并做结论-证据对齐。

## 好作品

本包是可直接执行的 Skill：`SKILL.md` 定义任务边界与执行流程，`scripts/` 提供确定性脚本管线（`scripts/build_skeleton.py` 先落骨架与步骤图，`scripts/pipeline_run.py` 执行步骤并产出 result.json，`scripts/schema_guard.py` 与 `scripts/verify_check.py` 校验字段与数字回填，`scripts/gain_probe.py` 生成实测增益证据。），`README.md` 与 `worklog.md` 记录设计依据与实测。输入按题面读取 `/input`，产物写入 `/app/output`。

## 好效果

- 确定性管线可复跑：按 `SKILL.md` 命令依次运行即可产出契约产物与自检结果。
- 产物附自检/验证脚本输出，便于复核。
- 公开仓库：见 `GITHUB_URL.txt`（含本包目录与入口说明）。
