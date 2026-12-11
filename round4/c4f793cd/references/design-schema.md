# design.json 字段映射表（同义词容错）

按「语义」而不是「字面名」匹配。第一列是语义，后面是常见写法（大小写、下划线/驼峰都视为同一）。

| 语义 | 常见键名 |
|---|---|
| 组别 | groups / group / conditions / condition / treatments / treatment / categories |
| 独立个体标识 | individuals / individual / subject / sample_id / specimen / biological_replicate / id |
| 技术重复标识 | technical_replicate / technical_replicates / replicate / replicate_id / repeat / reps / tech_rep |
| 配对关系 | paired / pairing / pair_ids / pair / matched / blocking |
| 误差线类型 | error_bar / error_bars / error_type / err / sd / sem / ci |
| 口径 | scale / log / transform / data_scale / linear_or_log |
| 取值列 | value / measure / measurement / count / concentration / signal / intensity / y |
| case_id | case_id / caseId / id / task_id / sample_case |

读取顺序：脚本内置候选表 → design.json 顶层显式字段 → 大小写/分隔符归一化后匹配；仍找不到时，脚本报错并打印 design 的全部键名，交给人/Agent 决定映射。
