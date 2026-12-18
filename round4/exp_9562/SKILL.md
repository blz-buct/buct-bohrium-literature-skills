---
name: weekly-skill
description: 面向科研表格与只读SQLite的可复核可视化；声明字段角色、单位和统计口径，导出真实SVG/PDF/300dpi以上PNG、逐图源数据与独立逐元素核验，适合正式案例的实际出图与复现。
---

# 可核验科研图件

## 目标与优先级

读取真实案例，把输入表变成可投稿图件和计算依据，而不是给绘图建议或套用预制答案。
**官方 `/input/task.md`、`/input/case.json` 及其 `output_contract` 优先于本文和示例。**
示例只说明接口，不是正式案例结果。禁止下载数据、联网补数、虚构单位或把未知值当零。

## 运行流程（仅四条正常命令）

先在 `/app/work` 检查实际文件、数据字典、约束和输出契约。然后执行：

```bash
python /skills/weekly-skill/resources/harbor_case.py inspect --case /input/case.json --task /input/task.md --out /app/work/harbor_context.json
```

根据真实任务和字典编写 `/app/work/viz_spec.json`（结构见 `README.md`，最小例见 `synthetic/viz_spec.json`），再执行：

```bash
python /skills/weekly-skill/resources/visualize.py --spec /app/work/viz_spec.json --output-dir /app/output
```

核验器独立重算，不导入绘图器；必须阅读其报告、警告和错误：

```bash
python /skills/weekly-skill/resources/verify_visualization.py --output-dir /app/output --report /app/output/verification.json
```

Agent 将 `result.json` 补成官方 `output_contract` 的**全部原字段**，绑定真实产物，保留 `status/sources/uncertainty/changes`；最后执行：

```bash
python /skills/weekly-skill/resources/harbor_case.py finalize --case /input/case.json --task /input/task.md --output-dir /app/output
```

`finalize` 返回 1 表示仍有未解析契约字段，不是可忽略的成功。不得伪造字段填值。核验失败必须修复或保留诚实的 partial/failed，不得自行宣告通过。

## 读数与写规范

- 只读本地 CSV/TSV/SQLite。SQLite 仅 `SELECT`/`WITH SELECT`、声明表的读取或 schema；连接同时启用 `mode=ro`、`query_only` 和 authorizer，写语句必拒。
- `sources` 声明路径、格式和必要查询。SQLite 列别名须与 `fields` 一致。CSV 默认 UTF-8-SIG；其他编码须显式声明。
- `fields` 对每个用到的列声明 `role=continuous/category/datetime/sequence/identifier`、单位（无单位用 `""`）、标签；日期另写 `datetime_format`。单位必须来自任务/字典，未知单位不得猜。
- 全局 `data_policy` 必须显式包含 `missing` 和 `duplicates`。缺失只能 `fail` 或 `exclude`；重复可 `keep`、`fail`、`exclude_exact`。保留原始行号，绝不默认补零或静默去重。
- 需要筛选时在图级 `filters` 声明字段、操作和值。支持 eq/ne/gt/ge/lt/le/in/between/is_null/not_null；不得用未声明的过滤改变结论。
- `palette` 声明色盲友好色板；Okabe-Ito 与 marker/线型并用。`font` 指定实际字体链及字号，`export` 指定 mm 与至少 300 dpi。
- 每图写 `id/type/source` 和字段映射。支持 scatter、line、histogram、box、violin、grouped_bar、correlation_heatmap；`group/facet/category_orders/panel_labels` 控制分组、分面和顺序。

## 统计口径与诚实边界

- 散点：一行一个 marker。线图：x 只能真实 datetime/sequence/continuous；`line_order=input` 要求单调，`sort_x` 才允许稳定排序。
- 直方图：`bins.edges` 或 `bins.count`（可含 range）；图为计数，区间左闭右开、最后一个右闭。范围外值给警告。
- grouped bar：均值时 `statistic=mean` 且 `error.kind` 明确为 none/sd/sem/ci95；SD/SEM 为样本口径 ddof=1，CI 为双侧 95% Student-t 均值区间。`statistic=raw` 表示原值、不得杜撰误差线。基线为零，负值也保留；类别比较不画饼图。
- 显著性只在 grouped bar 上实现：Welch t 或 Mann–Whitney，声明 alternative；可选 Holm 校正，显示数值 p 和每组 n。检验是探索性证据，不写因果。
- box/violin：默认线性四分位、1.5×IQR，可叠加原值；n<2 或零范围 violin 不画密度并转 partial，绝不伪造。
- 相关热图：Pearson/Spearman、成对完整 n、单元色和固定色标范围逐格核验；相关不等于因果。
- log 轴必须明确声明且全部严格正值；非正值直接拒绝，不静默过滤。类别超过上限直接拒绝，须显式筛选或分面；窄面板、色板复用、小样本、字体/中文缺字、画布溢出会警告或 partial。
- 双轴目前不渲染，即使给理由也须另作审查实现；优先分面。scale bar 仅任务提供物理含义、x/y 同单位且有 justification 时允许。

## 产物与验收

逐图得到真 SVG（保留文本）、PDF（嵌字体）、PNG（>=300 dpi）、保留原始行号的 CSV；另有 `figure_map.json`（元素值、误差、n、SVG 几何、色标、hash）、`caption.md`、`viz_spec.json`、`run.json`、`reproduce.py`、`visualize.py` 和 `result.json`。输入按字节冻结在 output/input。

核验报告必须 `status=passed`；同时检查 partial 警告是否影响投稿。打开 PNG 目视检查文字、图例、面板和颜色，矢量文件不得只是改扩展名。`reproduce.py` 默认写到新目录，不覆盖已核验结果。

维护回归仅使用 synthetic 数据，见 `tests/test_visualization.py`。限制、完整规范字段和异常含义见 `README.md`。本交付不包含正式 UCI 快照、基准答案、白板或杜撰的对比分数。
