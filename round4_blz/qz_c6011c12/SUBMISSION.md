# G01｜系列图的素材与风格统一 — 提交说明

## 好任务

在科研论文与组会汇报中，同一研究常包含多张关联插图（如实验流程图、装置示意图、多步骤分析管线图）。这些图稿往往由不同作者或在不同阶段绘制，导致同类对象的配色、描边线宽、圆角、字体字号、仪器图标和专业术语各自为政；后续新增或替换其中一张图时，还必须反复手工对齐全套视觉细节。

本 Skill 面向 **“科研系列矢量图（SVG）的素材复用、术语规范与风格统一”** 这一高频刚需任务：
- **适用对象与场景**：包含 2 张及以上关联科研流程图/示意图的 SVG 系列图（支持横向 `LR` 与纵向 `TB` 布局），以及后续新增或替换单张图稿时的增量风格复用。
- **典型输入**：系列图 SVG、参考样式配置（`style.json`，支持多种 schema 变体或缺失时自动从系列图推断）、可选设备/对象素材库及映射表（`assets_map.json` + 多个素材 `.svg`）、可选术语表（`terms.csv`），以及平台案例说明 `/input/case.json` 与 `task.md`。
- **期望产出**：100% 原生可编辑的统一 SVG 图稿（保留 `<text>` 与 `<tspan>` 上下标、零 `<image>` 假矢量）、对应的 PNG 预览图、可复用的 `style_config.json` 与 `assets_map_resolved.json`、以及严格满足 `output_contract` 的 `/app/output/result.json`。
- **明确不处理的情况**：不凭空捏造或改写原有科学结论与实验数据；不替代位图照片/显微镜影像的像素级重绘；不强行改变原图的逻辑节点数、拓扑连接关系或版式主轴方向。

## 好作品

本 Skill 采用 **“精炼指令入口 + 确定性 DOM 工具链 + 纯文本自检闭环”** 架构，零 `cv2` 依赖、无 `cairosvg` 硬依赖，专为纯文本终端代理（DeepSeek Harness）可直接读懂诊断并定点修复而设计：

- **入口与参考文档**：
  - `SKILL.md`：规定先读取 `/input/task.md`、`/input/case.json`、`environment/resources.yaml`，给出五阶段闭环命令、诊断判读规则、手工干预开关（`--role-override`、`--no-add-stroke`、`--set`）及增补图稿复用流程（`--prior-config`）。
  - `references/CONTRACT_AND_DIAGNOSTICS.md`：列出 `style.json`/`assets_map.json`/`terms.csv`/`output_contract` 的多 schema 兼容规则与常见告警修复对照表。
- **核心脚本分工（`scripts/`，共 13 个纯 Python 模块）**：
  1. `common.py` / `geom.py` / `roles.py` / `styleir.py`：提供 CSS 级联解析、CIE Lab 感知色空间与对比度计算、路径/变换矩阵/包围盒几何引擎、语义角色分类（`bg`/`panel`/`node`/`badge`/`connector`/`arrowhead`/`text`/`asset`/`placeholder`）以及多格式 `style.json` 到统一 Style IR 的规范化。
  2. `inspect_series.py`：输出面向纯文本终端的基线诊断表（`viewBox`、节点/边数、主轴、颜色数、字体、CSS/`<use>`/`<marker>`/`<mask>` 特征）。
  3. `apply_terms.py`：仅作用于文本节点（`<text>`/`<tspan>`/`<title>`/`<desc>`），采用最长优先单遍正则与 ASCII 字母数字边界，支持跨 `<tspan>` 匹配与集合级幂等守卫，避免 `nan -> N/A` 误伤 `nanoparticle` 或短词规则二次改写长词规范名。
  4. `apply_assets.py`：对外部素材 SVG 执行 ID、CSS 类与 `url(#...)` 前缀隔离后挂载至 `<defs><symbol>`，按占位符替换或节点内空位精确放置指定数量实例，防止多素材 `#grad1`/`.st0` 冲突。
  5. `unify_svg.py`：按级联顺序展平 `<style>` 到行内样式，按角色桶在 Lab 空间收敛配色（保护 `fill="none"` 与 `<mask>` 内部黑白），统一线宽、圆角与字体层级（保护化学上下标 `<tspan>`），并自动修复低对比度文本（contrast ratio < 3.0）。
  6. `verify_series.py`：执行逐图与跨图不变量校验（XML 合法、零 `<image>`、ID 唯一、节点/边数与质心坐标稳定、术语感知文本完整性、色板与字体收敛、素材数量精确、跨图一致性），失败项精确输出元素 ID。
  7. `render_png.py`：三级降级光栅化器（Tier 1 探测 `rsvg-convert`/`resvg`/`inkscape`/可选 `cairosvg`；Tier 2 纯 Python `matplotlib Agg` + `numpy` DOM 渲染；Tier 3 纯 `PIL` 2× 超采样兜底），使用 `PIL + numpy` 输出 `non_bg_ratio`、四边 2px 边缘占比与主色直方图。
  8. `export_config.py` / `check_contract.py` / `run_case.py`：导出可复用的 `style_config.json` 与 `assets_map_resolved.json`，解析多种 `output_contract` 写法并生成校验 `/app/output/result.json`（`allow_nan=False` 且核验所有引用文件非空），由 `run_case.py` 串联全流程并实现单步/单图异常优雅降级。
- **新案例与增补图稿复用方式**：将既有运行产出的 `style_config.json` 通过 `--prior-config` 传入 `run_case.py`，即可锁定已确认色板、学到的颜色映射表、角色覆盖、字体线宽和术语规则，无缝统一新增或替换的图稿。

## 好效果

以下为本地合成基准夹具（结构严格对齐公开清单 `01-01` ~ `01-04`）及单元测试的真实运行结果（环境：Windows Python 3.13.17，`.venv` 无 `cv2`、无 `cairosvg`、无系统 SVG CLI，全部 PNG 通过 `tier2_matplotlib` 及独立 `tier3_pil` 验证）：

- **自动化回归测试（`pytest -v tests/test_pipeline.py`）**：`24 passed, 0 failed, 0 warnings`，覆盖：
  - `01-01` ~ `01-04` 四个端到端合成案例（`FAIL=0`，`CONTRACT PASS`，零 `<image>`、ID 唯一、拓扑/主轴/文本完整、色板与字体收敛、素材数量精确、术语幂等且保护 `nanoparticle` 与 `μM`）。
  - **`organizer-local-v1` 顶层契约与自动路径物化**：覆盖顶层 `{field: {type: "path", required: true, value: "..."}}` 契约解析、自定义路径自动物化，以及陈旧目标副本内容刷新覆盖。
  - **角色色精确收敛与参考图优先推断**：覆盖显式 `categorical` 分类色板严格隔离（零 primary/accent 泄漏）、彩色文字/标题映射到声明 `text`/`title` 角色色并由 `verify_series.py` 校验 `text_colors_unified`；缺失字体/线宽/圆角时优先从参考图推断，不被多张脏图投票淹没。
  - **定向排版与多素材防碰撞**：仅对确认溢出的已替换术语标签做平衡 2 行 `<tspan>` 换行或最小精确缩放（未溢出标签保持原字号 100% 不动，`01-04` `text_fits_box` 零 WARN）；同一 stage 绑定多枚素材时预留已占用图标框，确保多素材放置 `IoU == 0.0`。
  - **增补图稿 `--prior-config` / `--prior-assets-map` 复用测试**：新增图稿 `fig_added.svg` 完整继承既定字体与术语规则并通过全部不变量检查；导出的 `assets_map_resolved.json` 包含真实 `placements` 且重解析仅读取 `bindings`。
  - **无 `cv2` / 无 `cairosvg` 回归与渲染降级测试**：屏蔽 `cv2` 与 `cairosvg` 后全流程通过；Tier 2 (`matplotlib Agg`) 与 Tier 3 (`PIL 2x`) 均独立通过，覆盖多 `<tspan>` 上下标/多行排版、`<linearGradient>` 平滑渐变裁切、`marker-end` 箭头、大小写敏感 `url(#nodeGrad)`、嵌套 `<svg viewBox>`、14 层 `<g>` 嵌套与真实 `stroke-dasharray`。
  - **边界与契约鲁棒性回归**：覆盖无法解析素材目标必须使校验与状态失败、契约 `required_files` 精确路径校验与嵌套 dotted-path schema（如 `outputs.svgs` 与 `asset_mapping`）、纯线框素材根 `<svg>` 样式继承、显式 role 色优先与相近源色锚定、45° 旋转占位符与 count 增减调和、CSS `var(--x)` 解析与 `<mask>` 渐变保护、百分比字号继承与紧凑弧 `A20 20 0 0150 10` 解析，以及缺失 `style.json`/空 `terms.csv`/损坏 SVG 降级。
- **已知限制**：
  1. 本本地验证基于对照公开 `input_manifest.json` 构造的合成测试集，尚未在平台私有真实测评集上运行。
  2. 当运行环境缺少 `rsvg-convert`/`resvg`/`inkscape`/`cairosvg` 时，PNG 预览降级到 `tier2_matplotlib` 或 `tier3_pil`，对复杂 SVG 滤镜（`<filter>`）、径向渐变细节或高级 `<textPath>` 排版仅做近似渲染（但输出的 `.svg` 矢量文件本身完全保留原始 DOM 特性）。
  3. 文本宽度溢出检查（`text_fits_box`）采用字号与字符数估算，遇到极端紧凑节点时可能给出 `WARN` 提示，需结合诊断报告判断是否微调字号。
