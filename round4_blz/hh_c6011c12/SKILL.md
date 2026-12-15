---
name: series-figure-style-unify
description: Unify the visual style across a series of scientific figures. Reads the case's asset-to-object mapping and style rules, builds a reusable style configuration (palette, fonts, icons, object rendering), then for each figure produces a style-unified editable SVG plus PNG preview while preserving the original scientific content, node count, layout orientation and object ids. Also emits the reusable asset-to-stage mapping and style config, and a result.json satisfying the case output_contract. Use when the task asks to keep a series of figures visually consistent and to reuse confirmed assets and style rules when adding or replacing figures.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架，含 case_id 与 output_contract 全部字段（暂无法产出的填 unknown/[]），status=partial。此后任何时刻 result.json 必须存在且可解析。
2. **科学内容守恒**：统一风格只改视觉（颜色/字体/图标/线型），**不得增删节点、不得改布局方向、不得改科学含义**。每张图统一前后节点数（id 数）必须一致，改动的对象 id 必须保留。
3. **样式配置先立后改**：先读 case.json 的素材映射与样式规则，落盘 style_config（配色表/字体/图标/对象画法），再按它逐图统一。新增/替换图稿沿用同一份配置。
4. **真实产物**：每张图产出可编辑 SVG + PNG 预览（调用 render_svg.py），渲染失败走回退链并如实登记。
5. **失败也交付**：任何中断仍写 result.json。所有脚本退出码恒 0，判据看 verdict。
6. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾，未完成图稿标 unchecked。

## 定位与约定
锁定子场景：给定一组科研图稿（SVG/可编辑源）+ 对象说明 + 素材映射 + 参考样式规则，完成**系列图风格统一**：把同类对象统一到同一画法/配色/字体，同时保留原始科学内容、节点数量、布局方向。新增或替换图稿时沿用已确认的样式配置。
- 输入：`/input/case.json`（图稿列表 + 素材映射 + 样式规则 + output_contract）、`task.md`、可能的 `artifacts/` 素材。
- 工作区：`/app/work`；产物：`/app/output/`（统一后 SVG + PNG + style_config + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name style_unify.py` 动态定位，不硬编码路径。

## 六步流程

### Step 0 — 读契约落骨架（1 次脚本，必做）
```bash
python3 <skills>/scripts/style_unify.py build --case /input/case.json --out /app/work/style_config.json
```
- 读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架（全字段，status=partial）。
- style_config.json 由脚本从 case.json 的样式规则自动提取（palette/fonts/icons/object_styles/assets）。

### Step 1 — 建立样式配置（1 次响应，必做）
基于 style_config.json 与 case.json 的素材映射，明确写入：
- `palette`：每种语义色（主色/强调/数据系列色）→ 具体色值，全套图统一。
- `fonts`：标题/标签/图注 → 字体族+字号，统一。
- `icons`：图标/标记/箭头 → 统一画法（形状、线宽、端点）。
- `object_styles`：每类对象（细胞/蛋白/设备/曲线…）→ 统一画法（填充、描边、透明度）。
- `assets`：对象 → 可用素材的对应关系（从 case.json 的 asset_mapping 抄录，不新增不遗漏）。
把完整配置写回 `result.style_config` 与 `/app/output/style_config.json`。

### Step 2 — 逐图风格统一（每图 1 次响应，广度优先）
对 case.json 列出的每张图：
- 读原始 SVG，**先记录节点 id 清单**（守恒基准）。
- 按 style_config 调整：统一配色、字体、图标、同类对象画法。
- **只改视觉，不改结构**：节点数不变、id 保留、布局方向不变、科学内容（标签文字、数值、关系）逐字保留。
- 统一后 SVG 写 `/app/output/{figure_id}.svg`。

### Step 3 — 渲染 PNG 预览（每图 1 次脚本）
```bash
python3 <skills>/scripts/render_svg.py /app/output/{figure_id}.svg --outdir /app/output --png --dpi 300
python3 <skills>/scripts/render_svg.py /app/output/{figure_id}.png --check
```
渲染失败走回退链（cairosvg→rsvg-convert→inkscape→chromium），全失败保留 SVG 标 partial 并登记 exceptions。

### Step 4 — 一致性校验（1 次脚本，必做）
```bash
python3 <skills>/scripts/style_unify.py check --config /app/work/style_config.json \
  --svg-dir /app/output --originals "<原始SVG路径逗号分隔>" --out /app/work/style_check.json
```
校验：节点数守恒、颜色/字体命中配置。FAIL 按 problems 修复→重跑。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、unified_figures（每图路径+改动记录+守恒校验）、style_config、asset_mapping、compliance_checks（含 Step 4 校验结果）、exceptions、uncertainties。status 如实：全部完成=answered；部分=partial；失败=input_error。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "style_config":{"palette":{},"fonts":{},"icons":{},"object_styles":{},"assets":{}},
    "unified_figures":[{"figure_id":"fig1","svg":"/app/output/fig1.svg","png":"/app/output/fig1.png",
      "node_count_before":8,"node_count_after":8,"conserved":true,
      "changes":["配色统一","字体统一"],"unchanged":["节点数","布局","科学标签"]}],
    "asset_mapping":{"对象→素材":"…"},
    "compliance_checks":{"node_conservation":"enforced","style_consistency":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（style_unify.py check）
1. svg-dir 无 SVG；2. 节点数守恒失败（原 N → 统一后 M，N≠M）；3. 颜色/字体未命中样式配置；4. 文件无法读取。

## 异常处置
| 场景 | 处置 |
|---|---|
| 素材映射缺失 | 只按 case.json 给出的映射做，缺失记 exceptions，不虚构素材 |
| 某图无法解析 | 该图标 unreadable + uncertainties，不跳过不编造 |
| 渲染器全不可用 | 保留 SVG，status=partial，exceptions 记渲染回退链 |
| 预算不足 | 已统一图稿保留，未处理图标 unchecked，status=partial |

## 已知限制
- 只做视觉统一，不创造科学内容、不"提升顶刊质感"。
- 统一后科学内容（标签文字/数值/关系方向）必须与原图逐字一致。
- examples/ 为合成示意（虚构），非正式答案。
