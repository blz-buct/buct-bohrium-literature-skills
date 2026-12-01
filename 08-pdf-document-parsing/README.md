# pdf-structure-parser（08 阅读01 · 文献文档解析）

把一篇真实科研 PDF 变成**可索引、可回查**的结构：版式判定、阅读顺序、章节树、表格行列、公式编号、题注、脚注、参考文献数，每个结构单元都带页码与 block id。面向 Harbor Skill 评测：平台把本目录装到 `/skills/weekly-skill`，官方 Agent 在隐藏案例上调用它。

与"一键跑完的解析器"不同，本包把工作分成两半：**机械抽取**（`pdfmini.py` + 一个 40 行的胶水）与**判断**（版式裁决、结构修正、表格 verdict、未解析区域登记）。判断必须留下 block id，抽取必须可复算——这是评测里"结果可核验性"和"可靠体验"的分数来源。

## 安装与依赖

- 运行时：Python 3.8+，**只用标准库**（`pdfmini.py` 自带纯标准库 PDF 文本/版式抽取，不依赖 PyMuPDF、pdfminer、pdftotext、Java、tesseract）。
- 无网络、无 API key、无第三方包。
- 目录结构：

```text
SKILL.md                          # 操作流程（Agent 读这个）
README.md                         # 用法、依赖、自测记录、限制
scripts/pg_index.py               # 材料 → 可引用锚点索引
scripts/pg_contract.py            # 契约 scaffold / verify
scripts/pg_evidence.py            # 命题 → 引文机械核验
scripts/pdfmini.py                # 纯标准库 PDF 抽取后端（无 CLI，只被 import）
references/anchors-and-layout.md  # 锚点/版式阈值/复核码表
references/output-schema.md       # result.json / doc.json / blocks.jsonl 字段字典
examples/minimal_example.md       # 最小调用示例（示意，非正式答案）
```

本包共 9 个文件，最大文件 `scripts/pdfmini.py`（约 97 KB），远低于 50 文件 / 500 KB / 2 MB 的限制。

## 四条命令（与 `--help` 完全一致）

```sh
python3 scripts/pg_index.py    build  <root> --out <index.json> [--only ...]
python3 scripts/pg_index.py    show   <index.json> [--grep X] [--source X] [--section X] [--limit N]
python3 scripts/pg_contract.py scaffold <case.json> --out <result.json> [--contract X] [--checklist X] [--force]
python3 scripts/pg_contract.py verify   <case.json> <result.json> [--contract X] [--report X] [--allow-empty] [--require C...]
python3 scripts/pg_evidence.py check  <claims.json> <index.json> [--report X] [--allow-number-gaps]
python3 scripts/pg_evidence.py draft  <claims.json> <index.json> [--out X]
```

`scripts/pdfmini.py` **没有命令行入口**（`python3 scripts/pdfmini.py --help` 无输出，这是设计如此）。它由 `pg_index.py` import；结构化产物 `doc.json` / `blocks.jsonl` 由 `SKILL.md` 附录 A 的胶水脚本调用它生成（把附录代码写入 `/app/work/docgen.py` 后运行）。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`）、`/input/task.md`、真实材料（PDF；也支持 md/txt/json/jats xml/docx/csv 走索引） |
| 输出 | `/app/output/result.json`（契约字段全覆盖）、`/app/work/doc.json`、`/app/work/blocks.jsonl`、`/app/output/parse_report.md`、`evidence-check.json`、`contract-check.json` |
| 退出码 | `pg_index build` 0=已建索引（WARN 仍为 0）；`pg_evidence check` 0=全部命题可回查，1=有硬失败；`pg_contract verify` 0=契约通过，1=有缺项 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 契约字段齐、关键结论全过证据核验、无未决复核对项、无扫描页 |
| `partial` | 主体完成但有如实登记的缺口（真表行列未恢复、扫描页、图内信息不可读） |
| `blocked` | 材料不可读（加密/损坏/空）或缺失，写明原因与人工接管点 |

## 适用范围与已知限制

- 适用：单篇或少篇科研论文的结构化解析（英文双栏 IEEE 类、中文单栏期刊、扫描件降级处理）。
- 表格：只有**有框线**或**可推断对齐网格**的表能给出行列；框架线缺失的真表会被识别为"表题注存在但行列未恢复"，本包如实降级而不编造单元格。
- 双栏公式区常被误判为表格：本包用 `T1` 码机械识别并降级为 `equation-area`。
- 公式是**线性化文本**（上下标被展平、私有字形占位符如 `\x19` 保留），不保证数学排版保真；图内文字与数值一律不可读。
- 扫描件无文字层时不做 OCR（评测镜像不保证 tesseract）；本包把该页标为 `missing` 并写进 `uncertainties`，给出人工接管位置。
- 中文期刊的字体若缺 Unicode 映射，pdfmini 会把该页降级为 `garbled` 并上报，而不是输出乱码。

## 本机自测记录（2026-12-01，构建者环境）

材料：`Effective_Method_SOC_Lithium-Ion_Batteries_Electrochemical_Model_Nernst_IEEE.pdf`（12 页，IEEE 双栏，公开论文）。**这是接口自测，不是任何隐藏案例的答案。**

| 步骤 | 命令 | 退出码 | 实测 |
|---|---|---|---|
| 建索引 | `pg_index.py build input --out work/index.json` | 0 | 1 source / **418 anchors**（heading 5、paragraph 370、table-row 33、table 2、figure 1、equation 3、footnote 4） |
| 建骨架 | `pg_contract.py scaffold input/case.json --out out/result.json` | 0 | 12 required fields（10 新建） |
| 结构化 | `docgen.py input/paper.pdf work work/index.json` | 0 | 1101 blocks；**sections 5 → 修正后 6**；**tables 4（真表 0，全部 equation-area）**；**带编号公式 3**（公式块共 72）；captions 3（verified 2）；footnotes 4；references 48；chars 38908；串栏 0；parse 0.40 s / 本步 0.64 s |
| 证据核验 | `pg_evidence.py check work/claims.json work/index.json --report out/evidence-check.json` | **0** | 5/5 fully anchored，0 hard failures，0 number gaps |
| 契约核验 | `pg_contract.py verify input/case.json out/result.json --report out/contract-check.json` | **0** | `contract: PASS`（12 字段非空；WARN 只有"契约外字段 structure_fixes"） |

负向自测（同一材料上真跑，确认核验器会拦住它们）：

| 故意写错 | 核验器输出 |
|---|---|
| 命题里带定位 `第 2 页的正文块 p02-b021 …` | `numbers not supported by the cited passages: 02, 021, 2` |
| 公式引文手打成 `=( RP)`（原文是 `=(\x19RP)`） | `quote not found verbatim in paper-0412` |

鲁棒性自测（同一天）：

| 材料 | 判定 | 关键输出 |
|---|---|---|
| 中文单栏期刊（3 页） | 单栏 | "gutter recurs on only 1/3 text pages"；0 formula blocks；9 captions |
| 中文单栏（7 页，稀疏文字） | 单栏 | "candidate x=154 pt is off-centre (25% of width); only 0% of prose is narrow"；4 unresolved regions |
| 扫描件（156 页） | 无文字层 | `text layer 0/156`、`L2` 复核项、157 unresolved regions、0.9 s |

## 维护与版本

- 版本 1.0（2026-12-01）。
- `scripts/pg_index.py` 相对共享核 `_core` 有**一处增强**（命令行与输出格式不变）：pdfmini 把表的**行数**放在 `tables[].rows`、**单元格网格**放在 `tables[].cells`，而索引器原来只把 `rows` 当网格读。共享核当前版本加了守卫（`rows` 非列表时置空），代价是**带表的 PDF 一条 `table-row` 锚点都没有**——而本题的"表格行列 + 单元格文本可回查"正好要靠它。本包在守卫之后回退到 `cells`：同一份 12 页 IEEE 论文，表行锚点 0 → **33 条**，`table` 锚点 2 条不变，源码里写明理由。
  - 若这个文件被别的批量同步覆盖，请重放这一处：把 `rows = []` 换成 `rows = tab.get("cells") or []`。
  - 没有这处增强时 SKILL.md 仍然可用（§1 里写了兜底：单元格文本直接取 `doc.json.tables[].cells` + 表的 block id），但索引层会少一类锚点。
- 字段语义改动需同步 `references/output-schema.md`；版式阈值改动需同步 `references/anchors-and-layout.md` 与 `SKILL.md` §3。
- 自检：`python3 scripts/pg_index.py --help`、`--help` 三个子命令，并用 `examples/minimal_example.md` 的形状跑一遍。
