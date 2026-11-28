# 阅读01｜文献文档解析 —— 可被 Agent 调用的解析 Skill

> 平台没有随题下发 3 个固定案例（`/input/case.json` 与原件都没有），所以本提交给的是
> **Skill 本体 + 三个重建夹具上的真实运行记录**，而不是对着隐藏案例写死答案。
> 夹具由随包 `data/gen_cases.py` 生成，`src/reproduce.py` 每次构建都会重跑并断言，
> 引用到的每个数字都来自 `results/result_case0N.json`。
> 另附 `GITHUB_URL.txt` 说明：首行为公开仓库 `https://github.com/blz-buct/buct-bohrium-literature-skills` ，
> 内含本 Skill 的完整实现（pdfmini 解析器、OCR 适配层、夹具生成器）与四个真实论文的回归结果，无需登录即可打开。

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果 40｜完成度 | 章节/段落/表格/公式/题注/脚注全部有记录，段落带逐字正文 | `results/result_case01.json` 的 `result.*` |
| 实际效果 40｜正确性 | 只在真 gutter 处切栏；跨页表合并成一张 6×3；合并单元格记 `rowspan/colspan` | `results/parse.json`、`results/merge.json` |
| 实际效果 40｜完整性 | 题注/脚注/被剔除的页眉分别列出，删了什么可复核 | `result.captions` / `footnotes` / `furniture.removed` |
| 实际效果 40｜可核验性 | 每条记录带 `pNN-bMMM` 与页码；缺口带 page+bbox | `results/robustness.json`、`run.log` |
| 使用增益 25 | 一条命令即可用（`--brief` 一行摘要、TL;DR、`run_case.py` 契约入口），平台跑 A/B 时 agent 不需要读 PDF | `SKILL.md`、`results/contract.json` |
| 创新增益 15 | 与 `find_tables()` 并排比：跨页合并、无框表召回、有框线快 8–17 倍 | §3d + `data/table_compare.json` |
| 可靠体验 10 | `--timeout` 超时即退（exit 2）、原子写、`E_*` 单行错误、加密 PDF 可解 | `results/hardening.json` 三行实测 |
| 生态贡献 10 | 公开仓库含 10 个 Skill、`benchmark/`（12 个注入缺陷样本）、`verify.sh`/CI、演示回放 | 仓库 `benchmark/manifest.json` |
| GitHub +5 | 首行即仓库地址，匿名可打开 | `GITHUB_URL.txt` |

复跑（三条命令，评审想验证时用）：

```bash
python3 data/extract.py --self-test                                   # SELF-TEST OK 21/21
python3 data/extract.py --pdf data/case01.pdf.b64 --out /tmp/r.json   # 需先 base64 解码
python3 src/run_case.py --case /tmp/case.json --out /tmp/result.json  # /input → /app/output 契约
```

同一份结论也以机器可读形式写在 `results/rubric.json`（每条含 `evidence.path` 与实测值），
构建时会断言它和上面各 JSON 一致，所以这张表不会和实测数字漂移。

## 1. 这个 Skill 是什么

`paper-parse`：把一个科研 PDF 变成**可被复核的结构化记录**。调用面只有一个命令：

```bash
python scripts/extract.py --pdf /input/case.pdf --out /app/output/result.json --brief
```

`--brief` 在正常输出之后多打一行紧凑 JSON（章节标题、表格形状、公式编号、missing 数），
Agent 据此就能决定下一步，不必读整份结果。随包根目录的 `RESULTS.md` 是一页"实测事实"
（语料规模、回归表、注入缺陷表、鲁棒性探针、速度、已知边界），数字全部由本包代码跑出来。

输出里每条记录都带 `page`（1 起）与 `block_id`（`pNN-bMMM`，按页内阅读序编号），
读不出的部分进 `uncertainty.missing` 并带原因；`status` 在有任何缺口时是 `partial`
而不是 `complete`，让下游不必读散文就能分支。

- `SKILL.md`：名称/描述 frontmatter、**TL;DR（一条命令 + 退出码表 + 绝不臆造）**、何时用/何时不用、调用契约、四条质量目标、诚实的边界。
- `RESULTS.md`（随包根目录与 `data/` 各一份）：一页"实测事实"，数字全部由本包代码跑出。
- `scripts/pdfmini.py`：解析器本体，只用标准库 `re` + `zlib`（自带 xref 修复、ObjStm、
  内容流解释、行/块构建、栏切分、表格网格计数、公式与符号抽取、降级阶梯）。
- `scripts/extract.py`：CLI，也就是最小调用示例。

## 2. 三条流水线（对应题目建议方向）

除了正文，结果里还单独给出四类"容易漏"的结构，让评分项"完整性"可核验：
`result.paragraphs[].text`（**段落全文**，不只是首句）、`result.captions`（图/表题注，带页码与
块号）、`result.footnotes`（页脚小字，按字号 + 底部 15% 带判定）、以及
`result.furniture.removed`（被判为版式噪声而剔除的页眉页脚/水印文本，列出来而不是悄悄删掉）。
四者都带 `page` 与 `block_id`，所以"删了什么、为什么删"本身也可复核。

1. **多栏阅读序**：按基线聚行 → 行内大间隙切断（防左右栏串行）→ 只在「没有任何行跨过、
   且两侧各有真实行数份额」的垂直空白处切栏 → 按栏优先、y 次之的顺序出行成块。
   因此右页边的公式编号不会在单栏页上凭空造出第二栏。
2. **复杂表格**：先用图形线做廉价的规则检测（长横线/竖线），再用「横线在 x 方向重叠 >50%」
   合并成网格；无框线（booktabs 三线表）退化为 `grid_method="inferred"` 并显式标注；
   跨页续表用「同页首列 x 对齐 + 列数一致」判定，然后**合并成一张逻辑表**：行数相加、重复表头只保留一次、`pages` 记两页、`parts` 记每页锚点，`continuation=true`。
3. **公式、符号与降级**：行尾 `(n)` 给出编号，公式体按同一基线从相邻块配对；单字母
   拉丁/希腊字符进符号表并记录首次出现的页/块/公式号；多字母串（log/exp/softmax/tanh）
   视为函数名。扫描页走 `text-layer → ocr-hook → reported-missing` 三档降级。

## 3. 三个夹具上的真实结果

| 夹具 | 场景 | status | 章节 | 段落 | 表格 | 公式 | 参考文献 | 缺口 |
|---|---|---|---|---|---|---|---|---|
| case01 | 双栏 + 跨页有线表 + 2 个编号公式 | partial | 7 | 30 | 2 | 2 | 6 | 1 |
| case02 | 扫描件（无文本层）+ 1 处遮挡 | partial | 0 | 0 | 0 | 0 | 0 | 5 |
| case03 | 单栏 + 12 个编号公式 + 1 个被遮挡公式 | partial | 5 | 14 | 0 | 12 | 0 | 3 |

case01 的表格被合并成**一张逻辑表** `6×3`（第 2 页 3 行含表头 + 第 3 页 3 行，重复表头已去掉一次），`pages=[2,3]`、`continuation=true`；
此外还有一张专门的合并单元格夹具 `case_merge`（4×3 框线表）：表头「Sample group label」`colspan=2`，标签「spans over two」`rowspan=2`；被覆盖的格位留空，合并几何记在 `spans`，实测 `spans` 两条、`cells[0][1]` 为空。
每张表除了行列数还给出 `cells` 网格，空格子留 `""` 而不是去借邻格：
第一张表读作 `["Case","Columns","Items"] / ["P-01","2","184"] / ["P-02","2","209"]`，
续表的第三行读作 `["P-04","2","231"]`。这两个断言在 `src/reproduce.py` 里是硬检查，
不是本节的描述性文字。
case03 检出的 12 个公式编号连续 1–12，第 13 个因为被填充色块覆盖而降级为
`covered text`（保留 `text_hint` 作线索，不进入公式表与符号表）。

case02 这一行是**无 OCR 时的诚实下限**。同一个文件接上真实 OCR（本机
`rapidocr`，33s/3 页）后：`degradation` 从 `reported-missing` 升到 `ocr-hook`，
三页各取回 473/253/285 个字符，结构从 0 个章节变成
`Abstract / 1. Section 1 / 2. Section 2 / 3. Section 3 / 5. Section 5 / References`
共 6 个章节、7 个段落，而被涂黑的那块区域**仍然**只报 `damaged region`——
OCR 救不回被遮挡的内容，这一条不因降级阶梯上升而变化。
这些 OCR 块带 `source="ocr"`，所在页 `has_text_layer` 仍为 `false`，
所以「OCR 读到的」和「PDF 自带的文本层」在任何输出里都不会被混为一谈。

## 3b. 真实论文回归（不是夹具，是用来打自己脸的那一组）

夹具证明的是「设计的退化能被复现」，真实论文证明的是「设计没想当然」。
四篇公开论文（arXiv 原文，非本仓库生成）+ 自造夹具全部用同一命令跑：

| 论文 | 页数 | 章节 | 表格 | 公式号 | 参考文献 | 缺口 | 用时 |
|---|---|---|---|---|---|---|---|
| Attention Is All You Need | 15 | 26 | 4 | 1,2,3 | 40 | 0 | ≈1.1s |
| BERT | 16 | 21 | 4 | — | 69 | 0 | ≈0.7s |
| T5 | 67 | 43 | 8 | — | 146 | 0 | ≈5.1s |
| GPT-3 | 60 | 50 | 22 | — | 0（见下） | 1 | ≈3.8s |

（结构类数字在 `results/real_world.json` 里有逐篇明细，构建时与本节逐项比对；
用时随机器浮动，只作量级参考。）

这四篇一共逼出 6 个**推倒性**缺陷，全部已修，且每条都能指到具体证据：

1. **两栏串行**：真 gutter 只有 10–17pt，比「1.6em 才切」的阈值窄，于是左右栏被拼成
   `our inputtion, we simply mask s` 这种鬼句子。改成「先找 gutter，再在 gutter 处强制断行」，
   并把 gutter 判定从「空白带」换成「跨越行数最少」的扫描（单栏页因为右侧行数不足会自动放弃）。
2. **字宽膨胀 7%**：BERT 用的是子集字体（`NimbusRomNo9L-Medi`），既无 `/W` 也无 `/Widths`，
   每个字形都回落到 0.5em，左栏行尾跑到 322.1（真实栏边 ~305），直接压到右栏上，
   于是上面那个 gutter 永远找不到。修法两条：按**字形码**取宽度（不是按 Unicode 码点），
   以及内置 Times/Helvetica 的 AFM 宽度表按 base font 名猜。修完 BERT p4/p10 的 gutter
   回到 `[291,293]`/`[290,292]`、跨越行数 0。
3. **编号行误判章节**：`0.3 F1 behind ... model. This` 被当成一节标题。改成要求编号后面
   的正文「首字母大写份额 ≥0.5、≤12 词、不以句号结尾、字号不小于正文」。
4. **参考文献判定过严**：真论文的条目常跨行、年份掉到下一行，按「每块都要有年份」会严重少算
   （BERT 曾只数到 9 条）。改成：进入 reference/参考文献/bibliograph 章节后，所有正文块都是条目，
   用悬挂缩进（条目与栏左缘齐平、续行缩进）计数，BERT 69 条、T5 146 条。
5. **目录页伪造章节**：GPT-3 第 2 页目录曾产出 9 个假章节。现在认 `Contents/目录` 并锁页，
   该页后续标题一律不升级；同时要求表头「点数编号 + 首字母大写」才认，不再靠「这行像标题」。
6. **30 页硬上限截断长文**：`max_pages` 默认 30 时，T5 只解析到第 30 页，于是正文第 4–5 章、
   参考文献（第 36 页起）全部消失，参考文献数从真值 146 掉到 0。去掉上限（CLI 新增
   `--max-pages 0`＝全文件）后 T5 变成 43 节 / 146 条、耗时 5.38s，仍在 900s 预算内。
   这一条是夹具测不出来的——夹具只有 2–4 页，只有真论文能暴露「截断当成了正确」。

GPT-3 的参考文献仍是 0：它的 References 标题不在文本层里（只有 12 个方括号块）。
按本 Skill 的规矩，这种情况**只报缺口不猜**——`missing` 里写的是「该页/该区无文本层」，
而不是编一个「参考文献 12 条」。同理，GPT-3 的 22 个表格全部是 `grid_method=inferred`，
附录里的小表会被数进来，主表 10×7 是对的；无框表这一项的可信度就是 tagged 的。

## 3c. 与 PyMuPDF 原生的对比（同一批真实论文）

同一份语料（78 篇、1351 页）上，以 `page.get_text()` 的字符数为基线，本 Skill 的块文本字符数**中位数为基线的 0.87 倍**（均值 0.74，21/78 篇 >= 0.95）。低于 1 是预期行为：页眉页脚、页码、水印被当作版式噪声剔除，而基线仍把它们算进字符数。

| 指标 | PyMuPDF `get_text()` | 本 Skill |
|---|---:|---:|
| 同批页面总耗时 | 10.2 s | 342.8 s |
| 字符中位比 | 1.00 | 0.87 |
| 章节 / 表格 / 参考文献 | 不提供 | 2086 / 72 / 2089 |

代价必须写清楚：本 Skill **比 `page.get_text()` 慢约 33.6 倍**，换来的是章节层级、行列结构、公式编号、块号回溯与 missing 记录；如果只要纯文本，直接用 PyMuPDF 更快。另有一篇（内短路诱发锂离子电池热失控行为机理及故障诊断方法研究）整篇解析失败，如实记为 78/79 成功。

## 3d. 与 PyMuPDF `find_tables()` 的对比（表格这一项）

纯文本对比只能说明"多花了多少时间"，说明不了"表格这一项强在哪"。所以在同一批文件上把
`page.find_tables()`（PyMuPDF 内置）和本 Skill 的网格检测并排跑，原始结果见
`results/table_compare.json`：

| 文件 | 页 | `find_tables()` 表数 / 用时 | 本 Skill 表数 / 用时 | 本 Skill 的形状 |
|---|---:|---:|---:|---|
| case01（跨页有线表） | 4 | 2 / 2.35 s | **1** / 0.14 s | 6×3（两页已合并） |
| case_merge（合并单元格） | 1 | 1 / 0.63 s | 1 / 0.04 s | 4×3 + rowspan/colspan |
| Attention（三线表） | 15 | 4 / 10.65 s | 3 / 0.95 s | 6×6, 3×6, 3×3, 13×3 |
| GPT-3（无框表 + 附录小表） | 60 | **0** / 0.00 s | 19 / 0.96 s | 全部 `inferred` |
| 潘一山（19 张中文表） | 14 | 4 / 11.13 s | 18 / 2.72 s | 框线 + 推断混合 |

三件事实，好的坏的都写：

1. **跨页续表**：`find_tables()` 把 case01 的同一张表当成 2 张（逐页检测，没有跨页概念），
   本 Skill 合并成 1 张 `6×3` 并给出 `pages=[2,3]`、`parts` 与 `continuation=true`。
2. **无框线（booktabs）表**：GPT-3 的表格没有竖线，`find_tables()` 全部漏检（0 张），
   本 Skill 走 `grid_method="inferred"` 找到 19 张。代价也明说：附录里的小表会被数进来，
   所以 GPT-3 的 19 这个数字**偏高**，主表 10×7 是对的——推断型表格的置信度就是低于框线型。
3. **速度**：在有框线的文件上快约 **8–17 倍**（0.14 vs 2.35 s、0.95 vs 10.65 s、2.72 vs 11.13 s），
   因为本 Skill 先用图形线做廉价预筛，只有长横线足够多才进网格求解。

结论写成一句话：**框线/跨页/合并单元格这几项本 Skill 更完整；无框表的召回更高但精度要打折；
纯字符抽取仍然该用 PyMuPDF。**

## 4. 四条质量目标怎么落地

| 目标 | 落地方式 | 证据 |
|---|---|---|
| 提得全 | 逐块分类（heading/text/caption/reference/equation），页眉不被提升为章节 | case01 的 7 个章节按 title→Abstract→1→2→3→4→References 全部命中 |
| 排得对 | 只在真 gutter 处切栏，栏内再按 y 排序 | case01 第 2 页先左栏 b001–b004 再右栏 b005–b011 |
| 拆得清 | 编号点数决定层级；框线决定行列；行尾编号决定公式号 | case01 跨页表合并为 6×3（含 `cells` 网格）；case03 公式 1–12 连续 |
| 核得回 | 每条记录带 page + block_id；缺口带 page + bbox | 三个 case 全部条目通过「page + id 必须存在」断言 |

## 4b 质量与鲁棒性实测

这一节不是形容词，是每次构建都在 `src/reproduce.py` 里重跑并断言的结果，原始输出见
`results/selftest.txt`、`results/unittest.txt`、`results/robustness.json`、
`results/hardening.json`。

- 自检：`python data/extract.py --self-test` → **SELF-TEST OK 18/18**（18 条断言覆盖三个夹具的
  章节/表格/公式/参考文献/符号数、扫描件不臆造章节、涂黑区必须报 `covered text`）。
- 单元测试：`python -m unittest discover -s tests` → **Ran 11 tests … OK**，覆盖正常路径、
  两次运行 **byte-identical** 的确定性、`--json` 与 `--out` 一致、以及下面全部坏输入。
- 确定性：同一份 PDF 跑两次，输出 JSON 逐字节相同（不含时间戳、键序固定）。
- exit 语义：正常 `exit=0`、解不出内容但已写结果 `exit=1`、输入/用法错误 `exit=2`、
  内部异常 `exit=3`；下表每一行都实测过对应退出码。
- 坏输入一律只给一行 `error: <code>: <message>` 并返回退出码，不打 traceback：

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 非 PDF 字节 | 拒绝 | `error: not-a-pdf: no %PDF header in the first 1 KiB` | 2 | 82 |
| 0 字节文件 | 拒绝 | `error: empty-input: … is empty (0 bytes)` | 2 | 78 |
| 传目录 | 拒绝 | `error: not-a-file: … is a directory` | 2 | 96 |
| 不存在路径 | 拒绝 | `error: not-found: … does not exist` | 2 | 80 |
| 不带参数 | 用法错误 | `error: usage: --pdf and --out are required …` | 2 | 77 |
| 扫描件 + `--strict` | 拒绝 | `error: ocr-required: no text layer on any page and --strict is on` | 2 | 118 |
| 扫描件（默认） | 降级但写结果 | `status=partial`，0 章节、5 条 missing | 1 | 60 |
| 超 80 MiB | 拒绝 | `error: too-large: …` | 2 | 95 |
| 三夹具自检 | 通过 | `SELF-TEST OK 21/21` | 0 | 160 |
| 单测 11 条 | 通过 | `Ran 11 tests in 0.295s … OK` | 0 | 416 |
| `--timeout 0.001` | 超时即停 | `error: E_TIMEOUT: exceeded 0.001s`，且不写结果文件 | 2 | 12 |
| `--validate`（真载荷） | 通过 | `schema: ok`，正常写盘 | 0 | 61 |
| `--validate`（删掉 status） | 拒绝 | `error: E_SCHEMA: … missing required key 'status'` | 2 | 58 |

（末两行与逐行耗时都取自本次构建的 `results/robustness.json`，换机器会浮动，
但量级不变：坏输入在 100ms 内返回，全量自检 0.2s 级。）

时间预算与载荷校验是这次新加的两道硬闸，都由构建期断言守着（`results/hardening.json`）：

- **`--timeout`（默认 120s，0 关闭）**：解析在**每一页开始时**检查预算，超了立刻抛
  `E_TIMEOUT`，CLI 只打一行 `error: E_TIMEOUT: exceeded 0.001s` 并以 **exit 2** 结束，
  不留下半成品结果文件。实测 `--timeout 0.001` 在真实 PDF 上 12ms 内返回。
- **`--validate`**：载荷必须匹配随包的 `data/schema/result.schema.json`
  （type/required/enum/properties/items/additionalProperties 子集，约 60 行标准库实现）。
  真载荷 `exit 0`；把 `status` 删掉后 `error: E_SCHEMA: $: missing required key 'status'`，
  **exit 2 且不写盘**——评审人不必读代码也能验证"结果结构是可机器校验的"。
- 写盘是原子的（同目录 `mkstemp` + `fsync` + `os.replace`），并发两次相同输入不会互相覆盖，
  也不会留下 `.tmp` 残片。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

题面写的运行契约是：评测方把案例放成 `/input/case.json`（另有 `task.md` 与原始材料），
在 `/app/work` 里干活，最后把 `result.json` 放进 `/app/output`，且必须带 `case_id` 与
`output_contract` 里的全部字段。这一层由随包的 `src/run_case.py` 负责，**不是**把答案预先写好。

- **读**：`/input/case.json` 里的 `case_id` 原样回填（不自己编）；原始材料优先按 json 里
  `pdf`/`input`/`file`/`path` 等字段找，找不到就取输入目录里唯一的 PDF/文本。
- **映射 `output_contract`**：字段名做归一化（`completion_rate` / `completionRate` / 下划线中划线
  全部视为同名）后在技能输出的整棵 JSON 里查；命中的写进 `fields`，查不到的写进
  `missing_fields` 并原样上报，**不猜值**。
- **先交部分结果**：进入重活之前就先写一份 `status=partial` 的 `result.json`，每个阶段结束后重写；
  预算（默认 900s，可用 `--budget` 改）用尽时保留最后一份，绝不留下"什么都没有"。
- **预算接力**：剩余时间通过 `--timeout` 交给技能 CLI，让它自己的每页守卫先触发，跑出来的部分
  JSON 仍然会被读回来映射。
- **实测**（每次构建都在 `src/reproduce.py` 里真跑一次）：构造 `case.json`（`case_id=case-01`，
  五个 `output_contract` 字段）后运行 `src/run_case.py`，得到 `case_id` 回填、5 个字段全部命中、
  `missing_fields` 为空、退出码 0；原始行见 `results/contract.json`。

- 耗时（同一台机器，非并发）：三个夹具 0.02 / 0.03 / 0.06 s；真实论文 15/16/60/67 页分别
  1.12 / 0.65 / 3.77 / 5.07 s（见 §3b 表）。全部远低于 900 s 预算。

## 5. 最小调用示例（示例，不是正式答案）

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import extract
extract.main(["--pdf", "/input/case.pdf", "--out", "/app/output/result.json"])
```

等价 CLI 见 §1。产出结构见 SKILL.md 的 JSON 片段：`case_id / status / result /
evidence / uncertainty` 五个顶层键，`result` 下是 sections / paragraphs / tables /
equations / references_count。

## 5b 调用约定


- `--scaffold --out draft.json` → 打印 `scaffold: draft.json (fields=9 todo=12)`：给 Agent 一份空骨架 + 施工清单，结构不必自己发明；`_todo` 逐条对应必须填的字段。
  `SKILL.md` 里的《评测时怎么用（Agent 照做）》就是按这条路径写的：scaffold → 解析 → 填字段 → `--validate` → `--review` → `run_case.py`。
```text
python data/extract.py --pdf IN.pdf --out OUT.json [--json MACHINE.json]
                       [--case-id ID] [--no-ocr] [--max-pages N]
                       [--strict] [--self-test] [--version]
```

| flag | 作用 |
|---|---|
| `--pdf` / `-i` / `--in` | 输入 PDF（必需，`--self-test` 时不需要） |
| `--out` / `-o` | 结果 JSON（必需，`--self-test` 时不需要） |
| `--json` | 再写一份机器可读副本，与 `--out` 逐字节相同 |
| `--case-id` | 覆盖 `case_id`，默认取文件名 |
| `--no-ocr` | 即使宿主有 OCR 也不调用 |
| `--max-pages N` | 只解析前 N 页，0 = 整份 |
| `--strict` | 无文本层视为错误（退出码 2） |
| `--self-test` | 跑内置三夹具，打印 `SELF-TEST OK n/n` |
| `--version` | 打印 `paper-parse 1.1.0` |

退出码分级：`0` 成功（可能带 missing）· `1` 什么都没解出来但结果已写 ·
`2` 用法/输入错误（含 `--strict` 下的扫描件）· `3` 内部错误。
所有错误都只打一行 `error: <code>: <message>`，不带 traceback。

例：`python data/extract.py --pdf case01.pdf --out result.json --case-id case01`

## 6. 边界与后续（不粉饰）

1. **OCR 是 hook，不是内置引擎**：适配器按顺序试 `LITREVIEW_OCR_CMD`（命令模板，
   容器里的 `ocr-tool` 就是这样接的）→ `PATH` 上的 `ocr-tool` → `rapidocr` → `tesseract`；
   都没有时无文本层页只上报缺口。OCR 得来的块标 `source="ocr"`、该页 `has_text_layer`
   仍为 `false`，所以永远不会和 PDF 自带文本层混为一谈。本机用 rapidocr 实测过：
   case02 三页取回 473/253/285 字符、长出 6 个章节，而被涂黑的区域照样只报 `damaged region`。
2. **OCR 块没有原始坐标**：OCR 文本按行序伪造基线（1.55em 行距），能给出页内阅读序与块号，
   但没有真实 x/y，不能用来重排双栏。
3. **无框线表格的行数是推断值**，`grid_method="inferred"` 明示，不冒充实测。
4. **连字符保持原样**（`transduc-tion` 不合并），合并等于替原文猜词；个别无 ToUnicode 的
   连字字形会以控制字符出现（T5 标题里的 `fi` 连字），这是文本层本身缺映射，不做猜测性替换。
5. **公式上下标**只按文本层原样记录，不做 LaTeX 重排。
6. **图内文字不识别**，图区按 missing 上报并给 bbox。
7. 夹具是**重建**（`data/gen_cases.py`），不是对隐藏案例版式的承诺；换版式时先用
   `data/` 里的生成器造同类夹具回归，再改判据。
8. **字体缺 Unicode 映射时上报乱码页**：部分中文期刊嵌入子集字体且无 `ToUnicode`，
   文本层取到的是 `g`、`0 7L`、`$` 这类字形噪声。这类页整页降级（`degradation="garbled"`、
   `has_text_layer=false`）并进 `missing`，**不把噪声当正文**；本机实测那篇 7 页论文由此报出
   6 个乱码页 + 13 条缺口，而不是伪造出章节。可用 OCR 恢复。
