# 提交说明（SUBMISSION）

## 好任务

从材料中提取数据、核对统计口径，产出带证据定位的报告型 result.json，无法从材料判断的写入 uncertainties。

## 好作品

本包是一个可直接执行的 Skill：`SKILL.md` 说明任务边界与执行流程，`scripts/` 为确定性脚本（入口 `scripts/run_skill.py`），`assets/`、`docs/` 为规则与契约说明，`examples/` 提供可复现的演示输入。运行时读取 `/input/case.json` 与同目录材料，严格按 `output_contract` 回填 `result.json`；证据不足处写入 `uncertainties`，不编造。

## 好效果

- 一条命令完成「读材料 → 判定 → 产出契约文件 → 自检」：`scripts/run_skill.py`。
- 结果字段由运行时 `output_contract` 驱动，契约缺失时采用本包预置的公开样例键位并显式标注。
- 交付前自检：契约字段齐全、JSON 可解析、证据定位可在材料中逐字命中。
- 公开仓库：见 `GITHUB_URL.txt`（含本包目录与入口说明）。

## 运行方式

```bash
python scripts/run_skill.py --input /input --work /app/work --out /app/output
```
