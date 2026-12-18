# 提交说明

## 好任务

把一篇研究论文（PDF）装进给定 PowerPoint 模板，做成可编辑的学术汇报幻灯片：每页每个论断都能追溯到论文的图/表/章节/页码，演讲者备注不重复页面文字，并交付真实渲染的 PDF/PNG 预览与诚实的 result.json。

## 好作品

- `SKILL.md`：给执行 Agent 的完整流程（证据切分 E012.3、逐页校验、模板内构建、真实渲染、产出 result.json）。
- `references/`：`workflow.md`、`status-and-contract.md`、`quality-gates.md`、`failures.md` 四份规则文档。
- `scripts/`：`parse_pdf.py`、`plan.py`、`render.py`、`template.py`、`pslide.py`、`paper_chart.py`、`nlib.py`、`fixfit.py` 等脚本，负责证据切分、校验、模板渲染与图表。
- `templates/` 与 `examples/`：Storyline 模板、示例 deck_spec、最小调用说明。
- 不调用模型、不联网、无预置答案；论文读不出来时如实返回 `cannot_determine`。

## 好效果

- 每页论断逐字引用论文原文或注明页码/图/表锚点，数字与单位可在原文核验。
- 演讲者备注不复制页面文字；页面溢出、版式继承、页脚占位符都在导出后实测检查。
- 交付真实渲染的 PDF + 每页 PNG 预览，`result.json` 由实际交付内容生成。
