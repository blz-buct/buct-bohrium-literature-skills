# 科研数据可视化 Skill（challenge-9562cc8d）

## 好任务
科研数据可视化不是"画张图"，而是从原始数据表到可投稿图件的链条：数据口径、
图表选择、编码、标注、导出任何一环出错，图仍"漂亮"但结论已被改变。典型
失败包括图型与数据结构不匹配（无序分类画饼图、时间序列画并列柱）、截断
基线、误差线不写清 SD/SEM/CI、配色在灰度/色觉障碍下不可辨、导出分辨率与
栏宽不符、过程不可复核。本 Skill 把这条链做成可复跑、可逐元素核对的流水线。

## 好作品
五步流水线（详见 SKILL.md）：① profile_data.py 画像（类型/单位/缺失/重复/
异常，支持 CSV/TSV/JSON/SQLite 只读）；② recommend_chart.py 按数据结构×
分析目的（分布/比较/关系/趋势/构成/相关）推荐图型并给出不推荐清单及理由；
③ make_figure.py 按 JSON spec 作图（散点/折线/柱/箱线/直方图/相关热图），
Okabe-Ito 色盲友好配色+形状/线型双编码、柱图基线恒为零、轴标签带单位、
误差棒（SD/SEM/95%CI）必在图注定义，导出 SVG/PDF/300dpi PNG 于期刊栏宽
（89/183mm），无 matplotlib 时自动回退标准库 SVG 渲染；④ 图注自包含
（n、统计方法与效应量、误差定义、数据源与排除计数），统计含 Welch t 检验
与 Pearson r（Fisher-z CI、精确 p 值，纯标准库实现）；⑤ check_figure.py
从源数据重算每个绘图值与 plot_data.csv 比对，并检查标签/单位/图注/导出/
灰度可辨性，最后 assemble_result.py 生成含 case_id/status/sources/
uncertainty/limitations/change_records 的 result.json。

## 好效果
用自备样例（Iris 式 60 行、Concrete 式含缺失 60 行、SQLite Wine 式 80 行）
实跑六种图型，check_figure 全部 PASS（每图 8-14 项检查，含绘图值与源数据
逐项重算一致）；SVG 回退渲染亦实测通过。相比基础 Agent 常见的一次性绘图
代码，本 Skill 的增益在于：选图有据可查、误差与单位不缺失、图注可独立
阅读、交付物可被第三方按记录重跑核对。examples/ 内为真实跑出的文本输出
（样例数据为合成示例，非正式案例结果）。
