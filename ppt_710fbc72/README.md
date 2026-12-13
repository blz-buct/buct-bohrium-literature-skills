# academic-ppt-evidence-deck

把 Playground 的学术 PPT 案例构建为**可编辑、可复核、可重跑**的交付包：真实模板
继承、逐条证据映射、逐页几何预览、C01–C14 独立检查、诚实状态汇总。

- 挑战：`ppt-710fbc72`（学术 PPT 模板与格式适配）
- 提交入口：`/app/submission/SKILL.md`；挂载后位于 `/skills/<name>/`
- 纯本地构建；**未提交、未 push**

## 目录

```text
SKILL.md                 平台入口：契约、预算、规则、验收清单
SUBMISSION.md            好任务 / 好作品 / 好效果
GITHUB_URL.txt           仓库地址 + SKILL.md
README.md                本文件：用法、证据、限制
scripts/
  extract_spec.py        读 case.json/材料/大纲 → spec.json（证据解析、issue 汇总）
  build_deck.py          规划 + 渲染 deck（模板角色映射、fit 估算、两条后端）
  render_preview.py      用 deck-plan.json 重建逐页矢量 PDF（标准库）
  check_deck.py          C01–C14 审计，报告带 deck sha256，失败非零退出
  assemble_result.py     校验报告后组装 result.json（契约字段/证据映射/状态）
  make_template.py       从 JSON 规格生成合法学术模板 .pptx
  package_audit.py       文件数/字节/编码/凭证/--help 自检
  pptx_io.py             python-pptx 与手写 OOXML 双后端、模板解析、PNG writer
  ooxml_pkg.py           最小 OOXML 部件生成（CT、rels、theme、master、layout、slide）
  _common.py             CLI/JSON/哈希/日志等共享工具
examples/                8 页可端到端案例（自造占位内容）
tests/run_negatives.py   4 个负测试：版式错配/页数不符/缺图/编造数字
```

## 快速开始

平台路径（默认值）：

```bash
S=/skills/academic-ppt-evidence-deck/scripts
python $S/extract_spec.py --input /input --work /app/work --out spec.json
python $S/build_deck.py --spec /app/work/spec.json --out /app/output/deck.pptx --work /app/work
python $S/render_preview.py --plan /app/work/deck-plan.json \
    --out /app/output/deck-preview.pdf --summary /app/work/preview-summary.json --force
python $S/check_deck.py --spec /app/work/spec.json --deck /app/output/deck.pptx \
    --plan /app/work/deck-plan.json --report /app/work/check-report.json --strict
python $S/assemble_result.py --spec /app/work/spec.json --deck /app/output/deck.pptx \
    --work /app/work --preview /app/output/deck-preview.pdf --out /app/output/result.json
```

本地复现见 `examples/README.md`。模板可显式生成：

```bash
python scripts/make_template.py --spec examples/template-spec.json --out work/template.pptx --force --summary
```

## 每个脚本做什么

**extract_spec.py**：解析 `case.json`，索引 `materials/`（类型、字节数、sha256），
接受 `outline` 内嵌或独立 `outline.json`（数组/`{"slides":[...]}`），把每条要点/
栏目/整页证据解析成 `材料#L起-L止` 并截取原文；图/表/图表做结构校验；所有问题写
`issues`，有 issue 时仍写 spec 但退出非零。

**build_deck.py**：读模板包（或从 `template.spec` 自动生成），按角色把大纲页映射到
真实版式，挑选并排布占位符与文本框（标题/正文/双栏/图/表/柱图/页脚/页码），
估算溢出并适度缩字号，生成 `deck-plan.json` 与 `build-report.json`；默认
`--backend auto`，python-pptx 不可用时降级手写 OOXML。

**render_preview.py**：不依赖 Office/Chromium，按计划坐标把文本、图片、表格、柱图
和连线重建为逐页 PDF（zlib 压缩、Type0 CID 字体引用），并校验页数、xref、`%%EOF`、
每个内容流可解压；输出 `preview-summary.json`。

**check_deck.py**：独立于生成器审计成品，C01 包结构、C02 XML 良构、C03 页数、
C04 版式一致、C05 占位符、C06 越界、C07 溢出、C08 字号、C09 图片、C10 证据/数字
可追溯、C11 备注、C12 主题、C13 python-pptx 重开、C14 页码。任何 error（或
`--strict` 下 warning）→ 退出 1，并写出带 deck sha256 的 `check-report.json`。

**assemble_result.py**：校验 check 报告存在且 `deck_sha256` 与当前 deck 一致，
按 `output_contract.required_fields`（缺省 `case_id/status/outputs/evidence_map/notes`）
组装 `result.json`，附 `coverage`、`limitations`、`uncertainty`、`change_log`、
`contract`；`PASS/PARTIAL` 退出 0，`FAILED` 仍写文件但退出 3。

**make_template.py**：从 `template-spec.json` 生成 13.333×7.5 in、6 版式的模板，
包含 theme/master/layouts/rels/CT，支持 `--summary` 打印占位符清单。

**package_audit.py**：统计文件数/字节、UTF-8 文本校验、二进制/缓存/符号链接/
凭证/本机绝对路径扫描，并对每个 CLI 脚本跑 `--help` 冒烟测试。

## 验收证据

环境：Windows，Python 3.13，python-pptx 1.0.2（同时验证了无库降级路径）。

### 1) 编译

```text
$ python -m py_compile scripts/_common.py scripts/pptx_io.py scripts/ooxml_pkg.py \
    scripts/extract_spec.py scripts/make_template.py scripts/build_deck.py \
    scripts/render_preview.py scripts/check_deck.py scripts/assemble_result.py \
    scripts/package_audit.py examples/setup_example.py tests/run_negatives.py
(exit 0; 12 files)
```

### 2) 端到端（干净临时目录，显式模板，`--strict`）

```text
extract:  spec written: ...\output\spec.json
          case: ppt-710fbc72-demo-8p  pages: 8  materials: 3  issues: 0
template: template written: ...\template.pptx  (13237 bytes, 23 parts)
          python-pptx opened it: 6 layouts, 0 slides
build:    plan written: ... pages: 8  backend: python-pptx
          deck written: ...\deck.pptx  (33888 bytes, 8 slides, backend python-pptx)
preview:  preview written: ...\deck-preview.pdf (5966 bytes, 8 pages)
check:    check report: ...\check-report.json  errors=0 warnings=0
          deck checks passed
assemble: output main-deck    deck.pptx (33.1 KB)
          output preview      deck-preview.pdf (5.8 KB)
          output check-report check-report.json (1.1 KB)
          output build-report build-report.json (1.0 KB)
          output deck-plan    deck-plan.json (34.3 KB)
          result written: ...\result.json
          status: PASS  slides=8  refs=10/10
```

独立复核：

```text
zip test: None
parts: 56 slides: 8
xml bad: []
result status: PASS contract: True
coverage: {'slides': 8, 'spec_pages': 8, 'bullets': 7, 'bullets_with_refs': 7,
           'references': 10, 'references_resolved': 10,
           'figures': 1, 'tables': 1, 'charts': 1, 'notes_required': True}
```

### 3) 无 python-pptx 降级（用 stub 强制 import 失败）

```text
WARNING: python-pptx not importable (python-pptx disabled for fallback test); using stdlib OOXML backend
plan written: ... backend: ooxml-stdlib
deck written: ...\deck-nolib.pptx  (35729 bytes, 8 slides, backend ooxml-stdlib)
check report: ...  errors=0 warnings=0
deck checks passed
```

### 4) 负测试（证据写入本节）

`python tests/run_negatives.py --work %TEMP%\ppt710-negtest` 先跑通正向链路，再注入
四种损坏，要求全部被检出：

```text
[baseline] extract: exit 0
[baseline] build: exit 0
[baseline] preview: exit 0
[baseline] check: exit 0

[DETECTED] layout-mismatch: exit 1, expected check C04 - template and content disagree about the layout
    ERROR C04: slide uses layout '章节过渡' but the plan says '不存在的版式' (template/content mismatch)
[DETECTED] page-count: exit 1, expected check C03 - deck and outline disagree about the number of pages
    ERROR C03: deck has 8 slides but the outline/spec has 7
    WARNING: C03: outline has 7 pages while requirements.target_slides is 8
    ERROR C13: python-pptx sees 8 slides, expected 7
[DETECTED] missing-figure: exit 1, expected check C09 - a planned figure is missing on disk
    ERROR C09: figure referenced by the outline is missing on disk: materials/figures/pipeline.png
[DETECTED] fabricated-number: exit 1, expected check C10 - a number has no evidence in the source material
    ERROR C10: number '999' on this page is not traceable to its evidence excerpts (no fabrication allowed)

report: ...\negatives-report.json
all 4 negative scenarios were detected
(exit 0)
```

### 5) 包体自检

```bash
python scripts/package_audit.py
```

统计文件数与逐文件字节数，检查：必需根文件、UTF-8 文本、无二进制/缓存/符号链接、
≤50 文件、≤500 KB/文件、≤2 MB 总量、无凭证模式、每个 CLI 脚本 `--help` 可用。
最后一次运行的完整文件树与字节数见交付回复；审计结果为 `PASS`。

## 设计取舍

- **提交包保持纯文本**：示例图片在 `setup_example.py` 运行时用内置 PNG writer 生成，
  因此仓库里没有二进制，同时端到端仍能测到真实的图片嵌入路径。
- **双后端**：平台镜像可能没有 python-pptx；手写 OOXML 后端保证最小契约（master/
  layout/placeholder/notes/media）仍成立，而不是「缺库即失败」。
- **预览不是截图**：几何 PDF 让评审逐页核对版式与溢出；它明确标注不是 Office 渲染，
  避免把近似结果说成像素级一致。
- **检查器与生成器解耦**：C 系列只读产物与 spec/plan，不信任生成器自报；报告带
  deck sha256，防止「检查的是旧文件」。
- **状态诚实**：warning → `PARTIAL`，error → `FAILED` 且非零退出；缺图/缺版式
  在 build 阶段直接失败，不产出半成品 deck。

## 已知限制

- python-pptx 缺失时表格为单元格形状拼装，非原生 `a:tbl`；编辑体验略弱。
- 预览 PDF 不嵌入字体（阅读器替换），不还原艺术字、动画、SmartArt。
- 溢出/字号是估算启发式；数字追溯是字符串包含匹配，同义改写可能被误报。
- 模板角色识别依赖版式命名（封面/章节/内容/双栏/结果图表/结论）；命名特殊的模板
  需在 `template.spec` 中给出语义版式或调整 `pptx_io.role_map`。
- 本包不调用模型、不联网；示例数据全部为自造占位内容。

## 状态

本地构建完成；**未提交、未 push**，未访问网络，未修改本包目录以外的文件。
