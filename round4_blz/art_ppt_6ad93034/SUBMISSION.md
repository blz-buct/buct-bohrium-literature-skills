# SUBMISSION

## 好任务（why this task is worth solving）

学术汇报是"材料 → 可被追问的页面"的压缩过程，但现有自动演示工具普遍丢掉两样东西：
**结构**（方法、实验、局限被压成一页）和**证据**（读者无法判断哪句话来自原文）。
这道题把两者都写进了交付契约：既要 `.pptx`，也要 evidence map 与 `result.json`。
它同时覆盖三条真实工作流——从论文生成、按模板填充、按意见改稿——而且可以完全离线、
用确定性脚本完成，因此适合验证"可复核"而不是"好看"。

题面给出的输出契约还逼着选手诚实：`status`、`limitations`、`unfilled_contract_fields`
让"没做到的部分"必须显式出现，不能用一句"已完成"糊过去。

## 好作品（what was built）

- **一条命令的确定性流水线**：`build_deck.py` 从 `case.json` + 论文出发，依次产出
  `outline.json → deck_plan.json → evidence_map.json → deck.pptx → preview/ →
  check_report.json → result.json → summary.md`，全程离线、无模型调用。
- **双后端**：优先 `python-pptx`（封面、编号目录卡、要点页、结论条、页脚、配图）；
  不可用时自动切换到纯标准库 OOXML 写入器（`zipfile` + `xml`，手写
  presentation/slides/rels/content-types、母版与版式、真实标题占位符），
  两个后端产出同构的 8 页版式。
- **证据优先的内容组织**：每条要点保留原句（只在从句边界截断），生成
  claim → quote → section → line 的映射；结果页把 Markdown 表格转成
  `指标 — 基线 v；本文 v` 的对比要点，数值原样保留；结论页只复述结论句。
- **可当 lint 用的自检**：`check_deck.py` 做 20 项检查（OPC 结构、presentation 与
  slide 部件一致、页数、空页、缺标题、占位符残留、备注、溢出估计、要点可追溯、
  数值在源文中、`result.json` 结构），失败 `exit 1`；负测试可复现。
- **契约适配**：`output_contract` 的已知字段直接落位，未知字段回填 `null` 并进入
  `unfilled_contract_fields`；`status` 由自检结果决定（PASS / PARTIAL / FAILED）。
- **编辑与模板模式**：`starting_deck` + `edits` 只替换命中的 run（每条指令记录
  applied/why），不重生成；`template` 模式填充模板的标题/正文占位符并保留主题。
- **健壮性**：接受 UTF-8-BOM 的 `case.json`；`case*.json`、模板与起始 deck 不会被
  误当成论文材料；缺 `case.json` 时退化为"目录下所有可读材料"。
- **文档即接口**：`SKILL.md`（工作流/预算/失败处理）、`README.md`、三份
  `resources/` 模板（plan schema、evidence map、验收清单）、`examples/` 可跑示例。

## 好效果（what was actually verified locally）

全部为本次实际运行结果，未做任何分数推断。

### 端到端（示例：6 节中文论文 → 8 页）

| 跑法 | 结果 |
| --- | --- |
| `--backend pptx` | `PASS`，8 页，20/20 检查通过，55,226 B，1.17 s |
| `--backend ooxml` | `PASS`，8 页，20/20 检查通过，32,167 B，0.65 s |
| `PPTX_FORCE_STDLIB=1`（auto 退化） | `PASS`，8 页，31,168 B，并在 limitations 说明纯标准库限制 |

- `result.json`：`unfilled_contract_fields: []`，示例契约的 8 个字段全部填充；
  `outputs` 列出 9 个文件 + 8 张预览图。
- 真实打开验证：PowerPoint COM 打开 python-pptx 与标准库两种产物均成功（8 页），
  并导出 1600×900 PNG 逐页目检；标准库版曾因 `spcPct` 单位写成千分比导致行距塌陷，
  修正为十万分比后目检通过（标题、目录卡、要点、结论条排版正常）。

### 负测试（必须失败）

| 破坏方式 | check_deck 输出 |
| --- | --- |
| 清空某页全部 `<a:t>` | `FAIL`，`empty slides: [3]`、`missing title on slides: [3]`，exit 1 |
| 把 `slide2.xml` 改成非法 XML | `FAIL`，`XML parse error: unbound prefix`，exit 1 |
| 删除 `slide5.xml` | `FAIL`，`missing part ppt/slides/slide5.xml`，exit 1 |
| 截断 zip 到 50% | `FAIL`，`cannot open as zip`，exit 1 |

### 其他模式

- **编辑模式**：给定 8 页起始 deck + 2 条改稿指令（第 3 页换词、第 5 页 92%→94%），
  输出 `PASS`，`edit_log` 两条均 `applied: true`（`method: run`），页数不变。
- **模板模式**：给定空模板 `.pptx`，填充占位符后 11 页 `PASS`，
  `limitations` 明确"只填占位符、不重设计母版"。
- **契约压力**：只给 `status/outputs/slide_titles/design_rationale/speaker_notes`
  的自定义契约，`result.json` 正确列出
  `unfilled_contract_fields: ["design_rationale", "speaker_notes"]`，退出码仍为 0
  （deck 已交付，缺项被诚实记录）。
- **DOCX**：由 python-docx 生成 3 节 docx，`extract_outline.py` 正确还原标题层级，
  并端到端生成 5 页 `PASS`。

### 已知边界（写进 limitations，不掩饰）

- 纯标准库后端没有原生图表、SmartArt、动画与嵌入图片；复杂版式仍需 python-pptx。
- PDF 只支持有文本层的文件（zlib 解压抽取），扫描版 PDF 无文本；本次未用真实 PDF
  样本验证，仅有代码路径。
- 模板模式要求模板本身为空；已有页面的模板会保留旧页。
- 本机无 LibreOffice，预览为 Pillow 示意图（manifest 标注 `method: schematic`），
  不是 PowerPoint 渲染。

## 本地复跑证据

本地复跑证据（examples/output/）：build_deck.py 一次跑通 generate 模式，8 页 55,226 B，PASS；check_report.json 0 错，evidence_map.json/result.json/change_log.json 齐全。
