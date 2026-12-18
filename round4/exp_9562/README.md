# Declared Scientific Visualization / 可核验科研数据可视化

这是 `challenge-9562cc8d` 的本地 Harbor Skill 工作副本。目标不是图数量，而是从真实表到可投稿图、统计值、源行、图注和复现代码的闭环。运行契约与官方 `output_contract` 优先；`SKILL.md` 是 Agent 入口。

不下载或附带 UCI Concrete、Iris、Wine 正式快照，不含组织者答案或白板。仓库示例和全部测试都是手工构造的 synthetic 数据。正式运行时只读取平台授权的 `/input` 材料。

## 依赖与环境

- Python 3.10+（当前实现实际由本地 CPython 运行）
- numpy、pandas、scipy、matplotlib、Pillow、pymupdf
- 无网络依赖，不写入输入；CSV/TSV 只读，SQLite 使用 `mode=ro`、`PRAGMA query_only=ON` 和 authorizer 三重限制。
- SVG 以文本方式保留标签，PDF 使用 TrueType 字体嵌入。没有中文字体时会明确 partial；需要中文时，应在 `font.family` 列实际安装且逐字覆盖全部标签的字体链。

本地 synthetic 接口示例（不是正式案例输出）：

```bash
python resources/visualize.py --spec synthetic/viz_spec.json --output-dir ./synthetic-output
python resources/verify_visualization.py --output-dir ./synthetic-output
python -m unittest discover -s tests -p 'test_*.py' -v
```

某些状态返回码有意非零：绘图器有警告时返回 1、规范/数据错误返回 2；核验器发现问题返回 1；Harbor finalize 有未填契约字段返回 1。应读取 JSON 错误和报告，而不是只看进程状态。

## `viz_spec.json` 规范

顶层必需字段如下。

| 字段 | 含义 |
|---|---|
| `spec_version` | 固定 `"1.0"` |
| `case_id` | 与当前 case 一致；Harbor finalizer 还会核对 |
| `task` | 当前任务原文或忠实摘要，不从文件名猜科学含义 |
| `sources` | `{name: {path, format, ...}}`；CSV、TSV 或 SQLite |
| `fields` | 实际使用字段的角色、标签、单位、日期格式声明 |
| `data_policy` | 必填 `missing`、`duplicates`；可设类别/分面上限 |
| `palette` | 名称及明确的 `#RRGGBB` 色列表 |
| `font` | 字体族列表与 pt 字号；至少 6 pt，建议 7–9 pt |
| `export` | `width_mm/height_mm/dpi`，DPI 至少 300；图级可覆盖 |
| `figures` | 一个或多个真实要求的图，不生成无关撑数量的图 |

### 数据源

CSV/TSV：

```json
"main": {"path": "relative/authorized.csv", "format": "csv", "encoding": "utf-8-sig"}
```

SQLite 声明表或单条只读查询：

```json
"main": {"path": "authorized.sqlite", "format": "sqlite", "table": "measurements"}
```

也可把 `table` 换为 `"query": "SELECT sample_id, strength_mpa FROM measurements WHERE ..."`。SQL 筛选属于声明口径。只接受 SELECT/WITH SELECT；schema 读取可用简单表名加 `operation: "schema"`。多语句、写操作、SQL 注释、远程 URL、扩展加载均被拒绝。

### 字段和数据变更

角色：`continuous` 连续量、`category` 无序类别、`datetime` 真日期时间、`sequence` 有序序列、`identifier` 标识。每字段必须有 `unit`，无单位用空串。例：

```json
"strength_mpa": {"role": "continuous", "label": "Compressive strength", "unit": "MPa"}
```

数据策略：

```json
"data_policy": {
  "missing": "exclude",
  "duplicates": "keep",
  "max_categories": 12,
  "max_facets": 6
}
```

- 缺失：`fail` 或 `exclude`，仅对图实际所需字段判断；不提供插补，缺失不等于零。
- 精确重复：`keep`、`fail`、`exclude_exact`。保留“重复测量可能有效”与“确实重复导入”两者的选择权；重复记录从不默认删除。
- 原始零基行号保存为 `__source_row__`。缺失和筛选在图级记录，精确重复策略在源级记录。
- 声明过滤：`{"field":"species","op":"in","values":["setosa","versicolor"]}`。支持 eq/ne/gt/ge/lt/le/in/between/is_null/not_null；between 可加 inclusive。
- 除显式过滤、缺失排除、精确重复策略、稳定 line sort 和 log 显示变换外，不修改科学值。禁止未声明 winsorize、异常值删除、单位换算、聚合或类别截断。

## 图型配置

### scatter / line

```json
{"id":"trend", "type":"scatter", "source":"main", "x":"time_s", "y":"mass_g",
 "group":"material", "facet":"batch", "x_scale":"linear", "y_scale":"linear"}
```

`group` 和 `facet` 可省。`category_orders` 可按字段明确完整顺序，不能借顺序参数遗漏类别。`panel_labels` 可覆盖默认 a、b、…。

线图用 `line: ...` 和 `line_order: "input"` 或 `"sort_x"`。input 必须组内单调；sort_x 才执行稳定排序。字符类别不能连接成“伪时间序列”。日期支持显式格式，轴使用日期格式。

log 只能写 `x_scale` 或 `y_scale: "log"`，所有实际绘制值必须严格大于零。不能把条形图设 log；比例比较应改用散点。

### histogram

```json
{"id":"distribution", "type":"histogram", "x":"strength_mpa",
 "bins":{"edges":[0,10,20,30,40,50,60]}}
```

可换为 `bins: {"count": 12, "range":[0,60]}`。柱高为计数；区间左闭右开，最后一个右闭。range/edges 之外的原值不丢源行但无法入 bin，运行报告明确警告。

### box / violin

```json
{"id":"groups", "type":"box", "x":"species", "y":"sepal_mm", "group":"batch",
 "show_points":true, "quartile_method":"linear", "whis":1.5}
```

`type` 换为 `violin` 即为小提琴图。原值点使用无随机性的对称微位移，只改变显示 x，不改科学 x/y。小样本和非有限密度被诚实标注。

### grouped_bar

```json
{"id":"means", "type":"grouped_bar", "x":"species", "y":"strength_mpa",
 "group":"batch", "statistic":"mean", "error":{"kind":"ci95", "ddof":1}}
```

`error.kind`：none、sd、sem、ci95。SD 是 `n-1` 样本标准差；SEM 为 `SD/sqrt(n)`；CI 是双侧 95% Student-t 均值区间，n<2 时不可估计，因此不画，不会写成零。柱从 0 起，自动范围保留负值和误差范围。`statistic:"raw"` 仅无 group 时使用，n=1 的原值分别薄柱显示。

显著性例：

```json
"significance":[{"x_category":"setosa", "groups":["batch1","batch2"],
 "test":"welch_ttest", "alternative":"two-sided"}],
"p_adjust":"holm"
```

检验仅支持 mean grouped_bar。无 group 时 groups 指两个 x 类别，有 group 时还必须给 x_category。Mann–Whitney 用 `mannwhitney`。显示数值 p 与 n，不生成无依据星号或因果结论。

### correlation_heatmap

```json
{"id":"correlation", "type":"correlation_heatmap", "fields":["cement","slag","strength"],
 "method":"pearson", "color_limits":[-1,1], "colormap":"viridis", "min_periods":2}
```

字段必须声明 continuous；计算值、成对 n、实际 cell fill、色标范围独立复算。缺失政策先按声明执行，再对保留表计算成对完整相关。

### scale bar 与双轴

只有任务明确提供物理意义时才可声明：`scale_bar: {length, unit, physical_meaning, justification}`。仅支持线性、x/y 同物理单位的 scatter/line，图注记录物理意义。装饰性比例尺会拒绝。双轴未在该最小成果实现；统一用分面，不能把双轴请求静默忽略。

## 输出契约

```text
output/
  input/                    原始输入逐字节快照（SQLite 文件可因此为二进制运行产物）
  figures/*.svg             真矢量、可编辑文本、mm 尺寸
  figures/*.pdf             真 PDF、页尺寸与 mm 一致、嵌字体
  figures/*.png             >=300 dpi，pixels 与 mm/DPI 一致
  data/*.csv                每图实际保留源行及 __source_row__
  viz_spec.json             冻结规范，输入路径改指本地快照
  figure_map.json           每元素值/n/SD/SEM/CI/p/颜色/SVG 坐标/hash
  caption.md                可独立阅读的图注与统计/清洗口径
  run.json                  软件版本、运行状态、警告、规范和 map 哈希
  reproduce.py              可编辑复跑入口，默认写 reproduced/
  visualize.py              本次使用的可编辑源码快照
  result.json               通用结果，Agent 必须补齐官方契约字段
  verification.json         独立核验报告
```

`python reproduce.py [new-output-directory]` 可在有相同依赖的环境中复跑。不要用输出目录中的预生成图替代真实案例执行。

## 独立核验范围与边界

核验器不 import 绘图器，重读冻结输入并复算：点值与 SVG marker、真实折线顶点、原值/均值柱、直方图 bin、box 四分位、样本量、SD/SEM/CI、显著性、相关和 cell RGB、源 CSV 字段值；检查单位、图例、面板、图注、输入/规范/源码/map/图片哈希链，以及 SVG/PDF/PNG 签名、PDF 嵌字体、PNG DPI 和像素/mm 关系。

这可检测常见的单文件篡改、陈旧映射和伪造扩展名，但不是对攻击者同时重写所有文件及 hash 的密码学签名；未提供外部可信时间戳。颜色可辨依赖声明色板、marker/线型和最终目检，不能保证每本期刊的专色规范。文本审计覆盖缺字和画布溢出，不保证所有审美偏好。显著性不做实验设计审查，CI 也不替代模型假设检查。

维护命令仅使用 synthetic：`python -m unittest discover -s tests -p 'test_*.py' -v`。本地 GitHub 链接按“仅本地、不建仓库不上传”要求不提供，不声称附加分或对照增益。
