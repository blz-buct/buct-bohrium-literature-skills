---
name: battery-cycle-plotting
description: 从电池充放电测试记录生成循环性能图：识别充放电工步、按活性物质量换算比容量、按配置计算循环编号/保持率/库仑效率、处理缺失数据，输出 figure.svg 与 result.json。适用于锂电/钠电等循环测试记录；不处理私有仪器格式的深度解析。
---

# 电池充放电与循环性能作图

## 1. 适用任务与边界

- 输入：CSV 测试记录 + JSON 作图配置（活性物质量及单位、目标循环、保持率基准、容量类型、库仑效率定义、图宽）。
- 产出：`figure.svg`（+ `figure.png` 预览）、`result.json`。
- 运行：`python scripts/plot_cycles.py <data.csv> <config.json> <outdir>`。
- 不处理：仪器私有二进制格式、未在配置中声明的指标口径、凭空补造缺失测量。

## 2. 口径（严格按配置）

1. **工步识别**：优先用工步/状态列（charge/discharge/充电/放电）；没有该列时用电流符号（正=充电、负=放电）；再不行按容量列顺序推断。
2. **比容量换算**：配置给活性物质量（mg/g/kg）与容量单位（mAh/Ah/µAh/mAh·g⁻¹）。mAh → mAh/g：`q / mass_g`；已是 mAh/g 不换算；Ah → mAh 再除；µAh → mAh 再除。
3. **循环编号**：取数据中的循环列，整数化；重复行按「同循环同工步取均值」聚合。
4. **保持率**：`retention = capacity(target_cycle) / capacity(baseline_cycle) × 100%`；基准循环取配置值，缺省第一循环；目标循环缺失时用最近的可用循环并在 result.json 说明。
5. **库仑效率**：默认 `CE = discharge/charge × 100%`；配置另有定义时按配置。
6. **容量类型**：按配置选 charge / discharge / both；保持率默认用 discharge。
7. **缺失数据**：跳过缺容量的循环，不插值、不补造；在 result.json 的 uncertainties 中列出。

## 3. 执行步骤

1. 读配置，推断字段（同义词见 `references/config-schema.md`）；确认 mass/mass_unit/capacity_unit/target/baseline/capacity_type。
2. 读 CSV，确认循环列、工步列（或电流列）、容量列（两列写法或单列+工步列表写法都支持）。
3. 运行脚本，核对脚本打印的 `target_cycles / retention / n_cycles` 与配置是否一致；不一致先查单位与基准循环。
4. 打开 figure.svg 确认坐标轴、单位、保持率标注与 CE 曲线正确。
5. 若列名/键名不识别：看脚本打印的候选，把显式列名加入脚本候选表或改写映射，不要删口径检查。

## 4. 失败模式红线

- 比容量没除活性物质量（或单位换算错）→ 数值整体偏移。
- 把充电容量当放电容量算保持率 → 保持率虚高。
- 缺数据插值/补造 → 真实性失分。
- 目标循环或基准循环对不上 → 指标与标注失分。
