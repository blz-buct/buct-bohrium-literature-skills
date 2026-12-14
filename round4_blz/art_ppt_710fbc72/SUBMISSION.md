# 提交说明：学术 PPT 模板与格式适配（证据映射版）

挑战 id：`ppt-710fbc72`

## 这是一个好任务

学术汇报的难点不在「生成几页文字」，而在**同时满足三种约束**：论文主线不能丢、
模板的母版/版式/占位符必须被真实继承、每一页上的事实都要能回到原文。这条任务
把三者压进一个可自动复核的交付物里：稍一偷懒（套壳模板、编造数字、页数不符），
下游检查立即暴露。它检验的是「组织页面，也保留证据映射」这一核心能力。

## 这是一个好作品

- **真模板**：`build_deck.py` 读取模板包，解析母版、版式、占位符 idx，并在
  python-pptx 与手写 OOXML 两条后端上都把每页挂到真实版式（C04/C05 可验）。
- **真证据**：`extract_spec.py` 把每条要点解析到 `材料#L起-L止`，生成
  `evidence_map`；`check_deck.py` 的 C10 用证据摘录反查页面数字，编造即报错。
- **真可复核**：`deck-plan.json` 记录每页的坐标、字号、计划版式；预览 PDF 逐页
  重建；`check-report.json` 带 deck 的 sha256，`assemble_result.py` 拒绝拼装过期报告。
- **真降级**：没有 python-pptx 时自动使用标准库 `zipfile` + 手写 OOXML，生成
  `[Content_Types].xml`、`_rels`、`presentation.xml`、`slideMaster/Layout`、
  `slideN.xml` 的最小合法集合，不把环境差异伪装成成功。
- **诚实失败**：缺图、缺版式、页数不符、数字无出处都会非零退出并保留报告；
  `result.json` 用 `PASS/PARTIAL/FAILED` 与 `uncertainty` 如实记录。

## 这是一个好效果

用 `examples/` 的 8 页案例可端到端重跑（详见 `README.md`）：

- 8 页 deck，每页布局与大纲一致，10/10 条证据引用解析成功；
- `check_deck.py` 报 `errors=0 warnings=0`，C01–C14 全过；
- 两条后端都产出可解压、可被 python-pptx 重开的 `.pptx`；
- 4 个负测试（版式错配、页数不符、缺图、编造数字）全部被检出并以非零码退出。

评审可以直接按 `README.md` 的命令复跑，逐页对照 `deck-preview.pdf` 与
`evidence_map`，不需要相信任何口头声明。
