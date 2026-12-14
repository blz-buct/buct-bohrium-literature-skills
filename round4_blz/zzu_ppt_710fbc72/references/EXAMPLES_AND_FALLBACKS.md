# 合成教学示例与分级回退手册（Skill 09 v4.0）

> 说明：以下路径与指标均为**【合成教学示例】**，严禁将其带入正式评测病例。

---

## 一、合成教学示例：从发现渲染重叠到闭环修清

假设 `/input/org_tpl.pptx` 为带底部蓝色学院徽标条（`keep_out_zones: [0, 505, 960, 540] pt`）的模板，`/input/draft_start.pptx` 为起始稿（包含 `"24.3% yield gain (p<0.01)"` 与 `"Fig. 2B"`）：

1. **Step 1 `deep-inspect`**：发现 `theme.colors.accent1 = "#1E3A8A"`、`keep_out_zones` 在底部 `505pt` 以上，且起始稿含 2 个关键数字与 1 个图引用；
2. **Step 2 首轮渲染与几何眼扫描**：`render-and-see --pptx /app/output/out.pptx --out-dir /app/work/previews --template /input/org_tpl.pptx --starting /input/draft_start.pptx` 返回：
   - `"pdf_boundary_overflows": [{"page": 3, "edges": ["bottom(+12.4pt)"], "text": "Source: Sec. 3.2..."}]`
   - `"pdf_keepout_collisions": [{"page": 3, "keepout": "FooterLogoBar"}]`
   - `"missing_source_tokens": []`
3. **Step 3 手术式修复后重渲染**：把第 3 页文本框底边上移至 `485pt` 并略缩正文 `1pt`，重跑 `render-and-see` 核实 `overlaps=0`、`overflows=0`、`keepout_collisions=0` 后落盘最终 `result.json`（含 `slide_evidence_mapping[]`、`fidelity_report` 与 `change_records[]`）。

---

## 二、异常场景分级回退策略（Path B / Path C）

| 异常情境 | 处置原则 | `status` 与 `uncertainty` 写法 |
|---|---|---|
| **模板缺少特定版式（如无 Two Content）** | 优先选用含真实标题框的 `Title Only` 或 `Title and Content` 并划分安全区，严禁整册退化成 `Blank` | 写入 `fidelity_report`，保持真实母版继承 |
| **容器缺少指定商业字体（`Calibri`/`微软雅黑`）** | `embedded_fonts` 发现字体被静默替换时，在允许回退列表中切换成实装字体并重新 `render-and-see` 验证零溢框 | 置 `status="partial"`，详写字体替换对照 |
| **起始稿文字极密且受页数死锁** | 缩至安全下限 `11.5–12pt` 并调紧段距后仍触发 `pdf_boundary_overflows` 时，绝不裁掉核心实验数字，诚实浓缩非关键修辞并披露限制 | 若存在难以压缩导致的微越界或取舍，写明 `uncertainty[]` |
| **无 `soffice` 无法做真 PDF 几何检查** | 完成全册原生结构检查（母版继承/等比插图/起始词留存/空框清零）并真实导出 `.pptx`，绝不假造 PDF/PNG | 置 `status="partial"`，记明缺 `soffice` |
