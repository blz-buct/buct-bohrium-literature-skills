# 最小调用示例（示意）

> **本目录内容全部为示意示例（synthetic/illustrative），不是正式案例结果。** 正式案例由平台提供并在运行时执行。

这里给出一组最小输入与调用方式，说明本 Skill 的接口与完整使用流程。

- `example-input.md`：原始「脏」表 + 规则配置。
- `example-output.md`：清洗表、质量报告与 result.json 的示意输出。

## 调用方式

### 方式一：Agent 直接按 SKILL.md 流程处理

读取 `example-input.md` 中的表与字典，按 `SKILL.md` 的标准流程执行第 0–8 步，产出清洗表、质量报告与 result.json。

### 方式二：运行参考脚本

```bash
python scripts/clean.py --input <数据文件或目录> --output <输出目录> --rules <规则json>
```

对本示例（假设已把示例表存为 `raw.csv`、规则存为 `rules.json`）：

```bash
python scripts/clean.py --input raw.csv --output out/ --rules rules.json
```

运行后 `out/` 下生成：`cleaned_raw.csv`、`quality_report.json`、`quality_report.md`、`rules.json`、`change_log.json`、`run.log`、`result.json`。

## 说明

脚本为确定性参考实现：不填补缺失、不做总体统计推断；缺失/无效值只标记并在统计中显式排除计数。真实运行时请以 `SKILL.md` 的流程为准，脚本可按实际 `case.json` 结构适配。
