# config.json 字段映射表（同义词容错）

| 语义 | 常见键名 |
|---|---|
| 活性物质量 | active_mass / active_material_mass / electrode_mass / mass / mass_mg / m_active |
| 质量单位 | mass_unit / active_mass_unit / unit_mass |
| 容量单位 | capacity_unit / unit_capacity / cap_unit |
| 目标循环 | target_cycles / target_cycle / n_cycles / cycles_target |
| 保持率基准循环 | retention_baseline / baseline_cycle / retention_base / base_cycle |
| 容量类型 | capacity_type / capacity_used / which_capacity / capacity_mode |
| 库仑效率定义 | coulombic_efficiency / ce_definition / ce / ce_def |
| 图宽 | figure_width_inches / figure_width / width_inches / fig_width |
| case_id | case_id / caseId / id / task_id |

匹配顺序：精确名（归一化大小写/分隔符）→ 子串包含；仍找不到时脚本打印警告并回落到缺省值（缺省值在 SKILL.md 第 2 节写明）。
