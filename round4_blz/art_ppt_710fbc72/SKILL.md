---
name: academic-ppt-evidence-deck
description: 把 Playground 的学术 PPT 案例（case.json + 大纲 + 材料）构建成可编辑 .pptx：套用真实模板的母版/版式/占位符，生成讲稿备注、证据映射、几何预览 PDF，并用 C01–C14 检查器自证没有编造数据、没有版式错配。适用于「学术 PPT 模板与格式适配」「组织页面并保留证据映射」类任务。
---

# 学术 PPT 模板与格式适配（证据映射版）

本 Skill 把一个 Playground PPT 任务构建为**可编辑、可复核、可重跑**的交付包：
读取真实输入文件 → 抽取页面规格与证据 → 套用真实模板渲染 → 几何预览 →
独立检查 → 输出 `result.json`。它不生成「看起来像 PPT 的截图」，也不编造论文里
不存在的数据。

## 1. 挂载与路径约定

平台把本包挂在 `/skills/<name>/`（例如 `/skills/academic-ppt-evidence-deck/`）。
脚本内部一律使用「相对脚本目录」解析，不依赖本机绝对路径，因此以下两种布局都成立：

| 用途 | 平台运行路径 | 本地包内路径 |
| --- | --- | --- |
| 提交入口 | `/app/submission/SKILL.md` → `/skills/<name>/SKILL.md` | `./SKILL.md` |
| 任务输入 | `/input/case.json`、`/input/task.md` | `examples/`（`setup_example.py` 生成） |
| 工作目录 | `/app/work` | 任意临时目录 |
| 交付目录 | `/app/output/result.json` | 任意临时目录 |
| 脚本 | `/skills/<name>/scripts/*.py` | `scripts/*.py` |

`extract_spec.py` / `assemble_result.py` 的默认值就是平台路径
（`/input`、`/app/work`、`/app/output`）；本地运行时显式传 `--input`、`--work`、`--out`。
所有脚本都支持 `--help`，参数错误或输入不合法时以非零码退出并给出可操作信息。

## 2. 输入

`/input/case.json`（UTF-8 JSON 对象）至少包含：

```jsonc
{
  "case_id": "ppt-710fbc72",
  "title": "论文标题",
  "requirements": {
    "target_slides": 8,           // 可选，缺省取大纲页数
    "audience": "课题组组会",
    "duration_min": 12,
    "notes_required": true,
    "figure_required": true
  },
  "materials": [                   // 字符串或 {path,type,label}
    {"path": "materials/paper.md", "type": "paper"},
    {"path": "materials/tables/results.csv", "type": "table"}
  ],
  "outline": [                     // 也可放在 /input/outline.json（顶层数组或 {"slides":[...]}）
    {
      "id": "s3", "role": "content", "title": "方法",
      "bullets": [{"text": "结论句", "refs": ["materials/paper.md#L14-L18"]}],
      "notes": "讲稿：强调回退重写，而不是让模型猜。",
      "columns": [                 // role=two-col 时使用，二维数组
        [{"text": "左栏要点", "refs": ["materials/paper.md#L11"]}],
        [{"text": "右栏要点", "refs": ["materials/paper.md#L14-L16"]}]
      ],
      "figure": {"path": "materials/figures/pipeline.png", "caption": "图 1 ..."},
      "table": {"header": ["方法", "指标"], "rows": [["Ours", "74.9"]], "caption": "表 1 ..."},
      "chart": {"items": [{"label": "Ours", "value": 74.9}], "unit": "%"}
    }
  ],
  "template": {"spec": "template-spec.json", "name": "Academic Blue"},
  "output_contract": {"required_fields": ["case_id", "status", "outputs", "evidence_map"]}
}
```

支持 `role`：`cover` / `section` / `content` / `two-col` / `figure` / `table` /
`chart` / `closing`。证据引用统一写作 `材料相对路径#L起-L止`；材料路径必须位于
`/input` 之内，缺失或越界都会记为 issue 并让 `extract_spec.py` 非零退出（spec 仍会写出，便于排查）。

`/input/task.md` 是可选的题面，`extract_spec.py` 会记录其路径与开头摘要用于审计。

## 3. 输出

`/app/output/result.json` 的字段来自 `case.json.output_contract.required_fields`。
若题面没有给出契约，则使用通用字段：
`case_id / status / outputs / evidence_map / notes`（并额外附带
`deck / preview / slides / sources / template / uncertainty / change_log`）。

```jsonc
{
  "schema": "playground.ppt.result/1",
  "case_id": "ppt-710fbc72",
  "status": "PASS",                 // PASS | PARTIAL | FAILED
  "outputs": [                      // 相对 result.json 的路径 + 字节数 + sha256
    {"role": "main-deck", "kind": "pptx", "path": "deck.pptx", "bytes": 33888}
  ],
  "evidence_map": [                 // 每页 → 每条要点 → 证据摘录（与 deck 页序一一对应）
    {"slide": 3, "page_id": "s3", "title": "方法", "layout": "内容页",
     "refs": [{"bullet": "s3.b1", "ref": "materials/paper.md#L14-L18",
               "path": "materials/paper.md", "lines": "L14-L18",
               "excerpt": "原文摘录"}]}
  ],
  "coverage": {"slides": 8, "spec_pages": 8, "bullets": 7, "bullets_with_refs": 7,
               "references": 10, "references_resolved": 10,
               "figures": 1, "tables": 1, "charts": 1, "notes_required": true},
  "checks": {"errors": 0, "warnings": 0, "report": "check-report.json"},
  "limitations": ["..."],
  "notes": "...",
  "required_fields": ["..."],
  "deck": "deck.pptx", "preview": "deck-preview.pdf",
  "sources": [{"path": "...", "sha256": "..."}],
  "uncertainty": ["..."], "change_log": ["..."],
  "contract": {"complete": true, "missing_fields": []}
}
```

交付物至少包括：可编辑 `deck.pptx`、`deck-preview.pdf`（逐页几何预览）、
`check-report.json`、`build-report.json`、`deck-plan.json` 和 `result.json`。
二进制产物只出现在运行目录，**不进入提交包**。

## 4. 预算与执行纪律

平台预算（硬上限）：**64 次模型请求 / 900 秒 / 单次回复 16384 token（含推理）**。

- 本流水线是确定性的本地 Python，不调用任何模型；预算主要留给读题与修复。
- 先产出「诚实的最小交付」：哪怕只完成 spec + 一份可打开的 deck + 检查报告，
  也要尽早写出 `result.json`（`status=PARTIAL`），再迭代美化。
- 不重复整轮重建：`check_deck.py` 的报告是修改依据；只重跑受影响的阶段。
- 超时风险下优先保证：合法 pptx、证据映射、检查报告，其次才是版式细节。

## 5. 非协商规则

1. **不编造内容**：页面上的数字必须能在该页证据摘录中找到；找不到就改写或标
   `status=PARTIAL` 并在 `uncertainty` 中说明。`check_deck.py` 的 C10 会拦截。
2. **真实模板**：必须让幻灯片继承模板的母版/版式/占位符。C04/C05 校验版式名与
   占位符 idx；两条渲染后端（python-pptx / 手写 OOXML）都不许自绘「假版式」。
3. **证据映射**：每条要点保留来源（文件 + 行号）与原文摘录，写进 `evidence_map`；
   引用缺失、越界、摘录为空都算失败。
4. **可复核**：`result.json` 里的每个产物都有相对路径、字节数、sha256；
   `check-report.json` 与 deck 的 sha256 必须一致，否则 `assemble_result.py` 拒绝组装。
5. **诚实失败**：缺图、缺版式、页数不符、导出失败时不得声称成功；保留现场，
   写清 `status`、`uncertainty`、`notes`，并以非零码退出对应阶段。
6. **纯文本包**：提交包 ≤50 个文件、单文件 ≤500 KB、总计 ≤2 MB，无二进制、无缓存、无凭证。
7. **不提交、不 push**：本包只做本地构建。

## 6. 工作流

```bash
S=/skills/academic-ppt-evidence-deck/scripts
# 0) 可选：从 JSON 规格生成内置学术模板（无 python-pptx 也可用）
python $S/make_template.py --spec template-spec.json --out /app/work/template.pptx --force

# 1) 读输入，解析材料、大纲、证据；缺失即非零退出
python $S/extract_spec.py --input /input --work /app/work --out spec.json

# 2) 规划 + 渲染；--backend auto 优先 python-pptx，缺失时自动降级为手写 OOXML
python $S/build_deck.py --spec /app/work/spec.json --out /app/output/deck.pptx \
    --template /app/work/template.pptx --work /app/work

# 3) 逐页几何预览 PDF（标准库生成，不依赖 PowerPoint/LibreOffice）
python $S/render_preview.py --plan /app/work/deck-plan.json \
    --out /app/output/deck-preview.pdf --summary /app/work/preview-summary.json --force

# 4) 独立检查 C01–C14；有 error 即非零退出（--strict 把 warning 也当失败）
python $S/check_deck.py --spec /app/work/spec.json --deck /app/output/deck.pptx \
    --plan /app/work/deck-plan.json --report /app/work/check-report.json

# 5) 汇总 result.json（字段取自 output_contract；校验 check 与 deck 的 sha256）
python $S/assemble_result.py --spec /app/work/spec.json --deck /app/output/deck.pptx \
    --work /app/work --preview /app/output/deck-preview.pdf --out /app/output/result.json
```

`--backend python-pptx` 强制库渲染；`--backend ooxml` 强制标准库渲染，用于验证
无第三方依赖时的可移植性。两条路径共用同一份 `deck-plan.json`，几何一致。

### 后端探测

`pptx_io.probe_backend()` 做真实 `import pptx` 测试：成功则报告版本并走
python-pptx；失败则记录原因并降到手写 OOXML（`ooxml_pkg.py` 直接拼
`[Content_Types].xml`、`_rels`、`presentation.xml`、`slideMaster/Layout`、
`slideN.xml`，用 `zipfile` 打包）。任一后端生成的包都能被 `zipfile` 打开、
XML 全部良构，并被 python-pptx 重新打开（若已安装）。

### 预览 PDF 的性质

`render_preview.py` 是**几何重建**：按 `deck-plan.json` 的坐标/文本/图片/表格/
柱状图重绘为矢量 PDF（标准库 zlib + Type0 字体，不嵌入字体文件）。它用于逐页
核对版式与溢出，不等同于 PowerPoint 的最终排版渲染。字体会由阅读器替换；若需要
像素级一致，应在有 Office/LibreOffice 的环境另导出 PDF/PNG，并在 `notes` 中注明。

## 7. 失败诚实规则

- `extract_spec.py`：材料/引用缺失 → 写 spec 后以非零码退出（issues 列出全部问题）。
- `build_deck.py`：模板不可读、版式不存在、图片不存在、页数与大纲冲突 → 非零退出，不写半成品 deck。
- `render_preview.py`：PDF 结构校验（页数、xref、流可解压）失败 → 非零退出。
- `check_deck.py`：任何 error 或（`--strict` 下）warning → 非零退出，报告保留全部证据。
- `assemble_result.py`：check 报告缺失、sha256 不匹配、`status=FAILED` 时仍写
  `result.json`，但以非零码退出；`PARTIAL` 以 0 退出并在 `uncertainty` 说明原因。
- 绝不把「预计」「应该」「大概」写成既成事实；无法核实的数字直接删除或标注为待核。

## 8. 交付验收清单

- [ ] `result.json` 存在，`case_id` 与输入一致，`required_fields` 全部存在（`contract.complete=true`）。
- [ ] `deck.pptx` 可被 `zipfile` 打开、XML 良构、可被 python-pptx 重新打开；页数 = 大纲页数。
- [ ] 每页幻灯片都指向模板中的真实版式（C04），计划使用的占位符 idx 在版式中存在（C05）。
- [ ] 每条要点都有 `refs` 与摘录；页面数字均可追溯（C10）；覆盖率为 100% 或已列明缺口。
- [ ] 每页有讲稿备注（若 `requirements.notes_required`）。
- [ ] 图片/表格/图表与大纲一致；文件存在且被嵌入（C09）。
- [ ] `deck-preview.pdf` 页数与 deck 一致，`preview-summary.json` 记录 `valid=true`。
- [ ] `check-report.json.errors == 0`，且其 `deck_sha256` 与当前 deck 一致。
- [ ] `outputs` 中每个文件真实存在，字节数与 sha256 正确。
- [ ] `package_audit.py` 通过：≤50 文件、≤500 KB/文件、≤2 MB、纯文本、无凭证。

## 9. 已知限制

- python-pptx 是可选依赖；没有它时使用手写 OOXML 后端，表格以单元格形状绘制而非原生表格。
- 预览 PDF 为几何重建，不是 Office 渲染；复杂艺术字、动画、SmartArt 不会还原。
- 溢出检测是「按字号/字符宽度估算」的启发式（C07），极端字体或超长英文单词可能偏差。
- 数字追溯按字符串包含匹配（C10），对「同义改写」「范围写法」可能偏严；此时改写文案而不是放宽检查。
- 模板角色映射优先看版式名称（封面/章节/内容/双栏/结果图表/结论），非常规命名的模板可先在
  `template.spec` 或 `--template` 中提供语义明确的版式。
