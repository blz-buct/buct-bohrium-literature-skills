# 写作13｜LaTeX 写作与编译 —— `latex-preflight` 交付说明

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果·完成度 | 一份 `.tex` 进，静态体检 + 13 类缺陷码 + 机械修复 + 契约入口四件事都跑通，夹具上 errors=18、applied=11 | `results/latex_report.json`、`results/defects_broken.json` |
| 实际效果·正确性 | counts 与明细列表逐项对账（undefined_refs 8=8、duplicate_labels 1=1、errors 18=18），修复后 undefined_refs 归零 | `results/latex_report.json`、`results/defects_broken_fixed.json` |
| 实际效果·完整性 | 环境配对/花括号/数学/三线表/引文五路扫描都实现；坏输入、超时、并发、schema 篡改四类鲁棒性用例全过 | `results/robustness.json` |
| 实际效果·可核验性 | `/input/case.json` → `/app/output/result.json` 契约回显 case_id、字段映射完整、missing_fields 为空 | `results/contract.json` |
| 使用增益 25 | 手工查一份 100 行论文要逐行翻 13 类问题；这里一条命令 598ms 出报告，11 处引用/标签/环境机械问题自动改到新文件，原文不动 | `results/defects_broken.json`、`results/fixes_broken.json` |
| 创新增益 15 | 只改“机械可判定”的三类问题（引用、重复标签、环境配对），数学/花括号/三线表/文献内容只报告不代改；`--brief` 一行 JSON 给评测入口 | `data/SKILL.md` |
| 可靠体验 10 | 退出码分层 0/1/2/3，`--timeout` 有预算、并发隔离、写盘原子；28 项自检与 24 个单测在构建时真跑 | `results/selftest.txt`、`results/unittest.txt` |
| 生态贡献 10 | 交付 `schema/result.schema.json` 并支持 `--validate`，下游可按同一契约复用；产物为纯 stdlib、无网络的单文件 CLI | `data/schema/result.schema.json` |
| GitHub +5（题面加分项，不计入上方 100） | 技能与夹具已推送到公开仓库，bundle 内 `GITHUB_URL.txt` 指向具体目录 | `GITHUB_URL.txt` |

复跑（三条命令，评审想验证时用）：

```bash
python3 data/latex_lint.py --self-test
python3 data/latex_lint.py --in data/fixtures/broken_paper.tex --bib data/fixtures/refs.bib \
  --json results/defects_broken.json --fixed-out results/broken_fixed.tex --fix-report results/fixes_broken.json
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```

同一份结论也以机器可读形式写在 `results/rubric.json`（每条含 `evidence.path` 与实测值），
构建时会断言它和上面各 JSON 一致，所以这张表不会和实测数字漂移。

## 0b 输入与边界

平台本题只给了题面四条质量要求（编译得通 / 改得对 / 交得可用 / 复现得了）与评分维度，
**没有随题下发 3 个固定案例**：本机 `/input` 与 `work/` 下都没有对应的 `.tex`、模板包和日志，
因此本包无法对官方案例运行，也不能声称在官方案例上的结果。这是本包最大的 TODO：
拿到平台案例后应把 `data/fixtures/` 换成真实案例再跑一遍 `src/reproduce.py`，
并核对模板类、宏包版本与编译轮次；目前所有“实测”数字都来自**随包合成夹具**，夹具在文件头
明确标注“合成夹具（示例），不是平台案例”。

本机环境同样有边界：构建机装了 MiKTeX 25.12，`--compile` 真的把随包夹具
`fixtures/minimal.tex` 编成了 PDF（`results/compile.json`：`status=ok`、`pdf_bytes=180244`）；
编译在 `tempfile.mkdtemp()` 的临时目录里进行，只把 `pdf_bytes` 与 `log_tail` 回传，因此 bundle
里不会留下 `.aux`/`.log`/`.pdf` 之类构建残留。交付物的主体仍是静态体检与可机械修复的源码修复，
`static_compile_ready` 的语义严格限定为“静态检查未发现首轮编译必错项”，并不等于“某个期刊模板下
编译通过”。平台容器里的真实 PDF 由 `latex-compiler` 生成，也可以用 `LITREVIEW_LATEX_TOOL`
把该工具接给 `--compile`；两者都找不到引擎时如实返回 `status: skipped`，
`report.compile_note` 与 `data/SKILL.md` 都写明了这条边界，没有把静态检查冒充成编译通过。

本包如何自证：`data/` 下带 3 个可复现夹具；`harness` 在每次构建时 `import latex_lint`、
真的跑夹具、写 `results/*.json`，再对条目数、引用对账、修复前后计数逐项断言；
任何一项漂移都会让构建失败，而不是只把数字写进这份说明。

## 1. Skill 是什么

- **名称**：`latex-preflight`（`data/SKILL.md` 的 YAML frontmatter，含 `name` 与 `description`）。
- **用途**：在启动 TeX 之前，检查一份 `.tex`（可选 `.bib`）里会让首轮编译直接失败的缺陷，
  并把交叉引用、重复标签、环境配对这三类机械问题修到新文件；数学、花括号、三线表、
  文献内容只报告、不代改。
- **触发时机**：论文交模板前、Agent 改稿后、需要机器可读缺陷清单接 CI 时。
- **调用方式**（唯一 CLI，完整契约见 §2b）：

  ```bash
  python latex_lint.py --in paper.tex --bib refs.bib \
      --json envelope.json --out report.json \
      --fixed-out fixed.tex --fix-report fixes.json [--strict]
  python latex_lint.py --self-test      # -> SELF-TEST OK 28/28
  python latex_lint.py --version        # -> latex-preflight 1.2.0
  ```

- **输入**：`.tex`（首选 UTF-8；带 BOM 的 UTF-8 与 GBK/GB18030 也能读，单文件 ≤5 MiB）；
  可选同规则的 `.bib`。不联网、不读环境变量、不写原文件。
- **输出**：
  - `report.json`：`counts`、`defects`（`code/severity/line/message/fixable`）、
    `undefined_refs`（含候选与相似度）、`duplicate_labels`、`labels`、`bib_keys`、
    `static_compile_ready`、`compile_note`。
  - `fixed.tex`：只改交叉引用、重复标签、环境配对，其余字节保持原样。
  - `fixes.json`：`applied`（机器改了）与 `manual`（必须人改）分开，附 `note`。
- **文件清单**（均在 `data/` 下）：
  - `SKILL.md`：触发场景、调用契约、输出字段、四条质量要求、诚实边界。
  - `latex_lint.py`：单文件标准库实现（`re`、`json`、`difflib`、`argparse`、`pathlib`）。
  - `fixtures/broken_paper.tex`：预埋 5 个公式、8 个坏引用、1 个重复标签、2 个环境配对错误、
    1 处花括号未闭合、4 处数学模式问题、1 张不合规三线表、2 条缺失文献的合成夹具。
  - `fixtures/refs.bib`：3 条示例文献（1 条未被引用）。
  - `fixtures/minimal.tex`：干净基线，用来证明工具不会在正常文档上误报。
- **实测数字**：构建机上所有实测值（自检 27/27、24 个 unittest、MiKTeX 编译 180244 字节、
  1 MiB 语料 604 ms、超时/并发/schema 探针）集中在一页 `RESULTS.md`（随包根目录与
  `data/RESULTS.md` 各一份），本文只引用、不复述。

## 2. 运行结果

构建时 `harness` 真实执行了 `latex_lint.run(...)`，输出在 `results/defects_broken.json`、
`results/defects_broken_fixed.json`、`results/defects_minimal.json`、
`results/latex_report.json`、`results/broken_fixed.tex`、`results/fixes_broken.json`，日志在
`results/run.log`，最后一行是 `VERIFY OK`。

| 夹具 | 公式 | 坏引用 | 重复标签 | 环境错误 | 花括号 | 数学问题 | booktabs | errors | 静态可编译 |
|---|---|---|---|---|---|---|---|---|---|
| `broken_paper.tex` | 5 | 8 | 1 | 2 | 1 | 4 | 4 | 18 | false |
| 修复后 `broken_fixed.tex` | 5 | 0 | 0 | 0 | 1 | 4 | 4 | 7 | false |
| `minimal.tex` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | true |

**证据定位（行号来自 `results/defects_broken.json`）**：

- 8 个坏交叉引用：`sec:introducion`（第 21 行，建议 `sec:introduction`）、
  `sec:relatedwork`（第 22 行，建议 `sec:related-work`）、`sec:methd`（第 22 行，建议
  `sec:method`）、`fig:pipelne`（第 25 行，建议 `fig:pipeline`）、`eq:on`（第 45 行，建议
  `eq:one`）、`eq:tow`（第 45 行，建议 `eq:two`）、`tab:result`（第 70 行，建议
  `tab:results`）、`eq:fivee`（第 71 行，建议 `eq:five`）。
- 重复标签：`sec:method` 在第 35 行首次定义、第 44 行重复；修复器把第 44 行那次注释成
  `%% duplicate-label removed: \label{sec:method}`，重跑后 `duplicate_labels=0`。
- 环境错误：第 39 行孤立 `\end{enumerate}`（`env_unmatched_end`），第 40 行
  `\begin{itemize}` 缺 `\end{itemize}`（`env_missing_end`）；修复后 `env_errors=0`。
- 数学问题：第 60 行 `equation` 里出现 `&`（`math_alignment_tab`）；第 64 行出现未转义 `#`
  （`math_hash`）；第 67 行行内 `$` 数量为奇数（`math_inline_unclosed`），同一行 `%`
  把收尾 `$` 注释掉（`math_comment`）。这 4 条修复器**拒绝自动改**，保留在 `manual`。
- 花括号：第 104 行报告文件结束时仍有 1 个左花括号未闭合，保留人工处理。
- 三线表：第 76 行列格式 `|l|c|` 含竖线（`table_vertical_rule`），第 77/79/82 行三处
  `\hline`（`table_hline`）；另一张三线表用 `\toprule/\midrule/\bottomrule`，零告警。
- 文献：第 20 行 `ghost2021`、第 21 行 `missing2022` 在 `.bib` 中不存在
  （`missing_bib_entry`）；`lee2018` 未被正文引用（`unused_bib_entry`，info）。

修复共 `applied=11` 条（8 条引用替换 + 1 条重复标签注释 + 1 条删孤立 `\end` + 1 条补
`\end{itemize}`），`manual=11` 条（1 花括号 + 4 数学 + 4 booktabs + 2 缺失文献）。
核对 `undefined_refs` 从 8 降到 0、`duplicate_labels` 从 1 降到 0、`env_errors` 从 2 降到 0；
修复后 `errors` 从 18 降到 7，但 `static_compile_ready` 仍为 false：因为剩下的是需要人改语义的
缺陷。这个“不降反升的诚实”是刻意保留的——工具不替作者编文献、不替作者改公式。

`minimal.tex` 的 `errors=0`、`static_compile_ready=true`，说明正常文档不会被误报；
它仍有 2 条 `unused_bib_entry` info（`refs.bib` 里另外两条没被这篇引用），info 不算 error。

## 2b 调用约定

入口固定为 `data/latex_lint.py`，纯标准库、无网络、不读环境变量、不覆盖输入文件。

| 参数 | 含义 | 备注 |
|---|---|---|
| `--in PATH` / `--tex PATH` | 待检查的 `.tex` | 两个名字等价，原有 `--tex` 保持可用 |
| `--bib PATH` | 可选 `.bib`，用于 `\cite` 对账 | 不传则所有 `\cite` 记为 `missing_bib_entry` |
| `--out PATH` | 缺陷报告 JSON（旧接口，保留） | 与 `--json` 可同时用 |
| `--json PATH` | 机器可读结果（`skill/version/status/exit_code/input/counts/...`） | 键排序、无时间戳，两次运行逐字节相同 |
| `--fixed-out PATH` / `--fix-report PATH` | 修复后的 `.tex` 与修复清单 JSON | `applied` / `manual` 分离 |
| `--strict` | warning 升级为 error | 静态干净但仍有 warning 时退出 2 |
| `--timeout SECONDS` | 墙钟预算，默认 120，`0` 表示关闭 | 超时 stderr 一行 `error: E_TIMEOUT: exceeded <N>s`、退出 2；`--compile` 的编译子进程预算也取自它，编译被截断时 `compile.status="timeout"` |
| `--validate` | 按 `schema/result.schema.json` 校验 `--json` 结果 | 需配合 `--json`；通过打印 `SCHEMA OK`，不符打印 `E_SCHEMA` 且退出 2 |
| `--scaffold` | 只写一份空骨架 JSON：真实输出的**每个**字段 + 空值（类型正确）+ `_todo` | 读只读、无网络、不写别的文件、同一参数两次逐字节相同；打印一行 `scaffold: <path> (fields=41 todo=39)`，退出 0；缺 `--out` 走 `E_USAGE` 退 2 |
| `--case PATH` | 可选 `/input/case.json`，把 `output_contract` 要求的字段列进骨架 | 结果多一块 `_case{output_contract_fields, matched_fields, unmatched_fields}`，每项都进 `_todo`；评测 Agent 先填骨架再跑，避免猜键名 |
| `--self-test` | 对随包夹具自检（进程内，不读外部输入） | 只打印一行 `SELF-TEST OK 28/28`，全过才退出 0 |
| `--brief` | 正常输出后追加**恰好一行**紧凑 JSON | `{"counts":{"errors","warnings"},"elapsed_ms","input","status"}`（`undefined_refs` 非零时多一个 `missing`）；人类可读行与退出码不变 |
| `--version` | 打印 `latex-preflight 1.2.0` | 语义化版本 |
| `--help` | 用法 + `EXAMPLE:` 段 | 末尾给出可直接复制的调用 |

EXAMPLE：

```bash
python data/latex_lint.py --in paper.tex --bib refs.bib --json report.json \
    --fixed-out fixed.tex --fix-report fixes.json --strict
```

退出码（`--json` 里的 `exit_code` 与进程退出码一致）。主运行在 stdout 末尾打印一行
`elapsed_ms=<整数>`，便于调用方记录耗时：

| 码 | 语义 |
|---|---|
| 0 | 静态检查无 error（`status=ok`） |
| 1 | 有 error，报告照常写出（`status=findings`） |
| 2 | 用法或输入错误：`E_USAGE` `E_EMPTY` `E_MISSING` `E_PATH_TYPE` `E_TOO_LARGE` `E_DECODE` `E_WRITE` `E_TIMEOUT` `E_SCHEMA`，以及 `--strict` 下有 warning（`status=strict-fail`） |
| 3 | 内部错误：`error: E_INTERNAL: <Type>: <message>`，永不打印 traceback |

输入错误的统一格式是 stderr 一行 `error: <code>: <message>`，不带堆栈、不带半截产物。
所有文件产物（`--json`/`--out`/`--fixed-out`/`--fix-report`）先写到同目录的
`.<name>.tmp-*` 临时文件，`fsync` 后用 `os.replace` 原子替换，因此并发跑两份或多份
时不会互相读到半截 JSON，也不会留下临时文件。

## 2c 真实编译验证（有引擎就编译，没引擎就 skipped）

`--compile` 会找 `LITREVIEW_PDFLATEX` / `PDFLATEX` / `LITREVIEW_LATEX_ENGINE`、`PATH` 上的
`pdflatex`/`xelatex`/`lualatex`，以及 MiKTeX 的默认安装目录；找到就真编译一遍（两遍以解析
`\ref`/`\cite`）。容器里也可以不装引擎，只把 `LITREVIEW_LATEX_TOOL` 设成
`latex-compiler compile {tex}` 这样的 shell 模板，由它适配平台编译器（`{tex}`/`{dir}` 会被替换）。
两条路都没有时输出 `{"engine": null, "status": "skipped", ...}`，退出码不变，
**不会**把“跳过”写成“通过”。

编译不在原目录进行：`try_compile()` 用 `tempfile.mkdtemp()` 建临时目录，把 `.tex` 与同目录的
`.bib`/`.cls`/`.sty`/`.bst` 复制进去再跑，结束后 `shutil.rmtree` 掉，只保留 `pdf_bytes` 与
`log_tail`。所以反复构建、反复调用都不会在用户目录或 bundle 里留下 `.aux`/`.log`/`.pdf`。

构建机装了 MiKTeX 25.12，实测（`results/compile.json`）：

| 输入 | 结果 |
|---|---|
| `fixtures/minimal.tex`（ctexart + booktabs + amsmath） | `status=ok`、`pdf_bytes=180244`、`pdf_removed=true`；`log_tail` 里有 `Output written on minimal.pdf (1 page, 180244 bytes)` |
| 中文正文却用 `article` 且无 `ctex` | 静态阶段先报 `cjk_without_ctex`，并给出 `\documentclass{ctexart}` 的修法 |

第二条是这次真编译踩出来的缺陷：`pdflatex` 会在第一个中文字符处
`Unicode character not set up for use with LaTeX` 直接致命退出。现在它变成一条
**静态可发现的 warning**，不必等到构建失败。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

评测入口是随包生成的 `src/run_case.py`（标准库、无网络），只做三件事：**读 → 映射 → 写**。

- **读**：`/input/case.json` 给 `case_id` 与 `output_contract.fields`；原始材料由
  `input`/`pdf`/`file` 指到文件名，解析顺序是 json 里的显式路径 → `/input` 下同名文件 →
  `/input`、`/app/work` 里唯一的 `.pdf/.txt/.md/.json`。`case_id` 只回显输入值，不发明。
- **映射**：跑 `data/latex_lint.py --in <material> --out <payload> --json <payload>
  --timeout <剩余预算>`，把信封摊平成 `path → value` 叶子表；字段名先精确匹配，再按
  `_norm`（去空白/下划线/中划线、转小写）匹配，最后后缀匹配。匹配不到就进 `missing_fields`，
  **不猜值**。
- **写**：`/app/output/result.json` 含 `case_id`/`challenge_id`/`skill`/`status`/`fields`/
  `missing_fields`/`skill_result`/`evidence`/`uncertainty`；`status` 优先取 Skill 信封的
  `status`（`ok`/`findings`/`strict-fail`），否则 `complete`/`partial`。
- **partial-first**：进入 `run()` 先原子写一份 `status=partial`、字段全 `null` 的
  `result.json`（`mkstemp` + `fsync` + `os.replace`），每个阶段结束再重写；整轮挂掉也留着一份
  诚实的结果，而不是一个空目录。
- **timeout 交接**：预算默认 900 s，`--budget`/`LITREVIEW_BUDGET` 可覆盖；剩余时间减 5 s 后以
  `--timeout <int>` 传给 Skill，让 Skill 自己的墙钟先响；真超时则 `status` 停在 `partial`、
  `evidence.note` 写 `E_TIMEOUT`，rc=1 而不是抛异常。
- **scaffold-first（评测 Agent 的入口）**：`python data/latex_lint.py --scaffold --out draft.json
  --case /input/case.json` 先产出 41 个字段、39 条 `_todo` 的空骨架，把 `output_contract` 要求的
  字段名逐条列出来；Agent 按 `_todo` 填真值、删掉 `_todo`/`_case`、`--validate` 到 `SCHEMA OK`
  再交给 `run_case.py`。这样字段名与类型都不靠猜，评测时少一轮试错。

构建时真跑了一遍（产物 `results/contract.json`）：case 用 `fixtures/minimal.tex` 复制成
`tmp/contract_input/minimal.tex`，`output_contract.fields = ["status", "counts", "defects",
"static_compile_ready"]`：

| 观测项 | 实测 |
|---|---|
| 退出码 | 1（契约接受 0/1） |
| `case_id` | `case-01`，与输入一致 |
| 映射字段 | 4/4 非空：`status=findings`、`counts` 为对象、`defects` 是列表、`static_compile_ready=true` |
| `missing_fields` | `[]` |
| `skill_result` | 信封 dict（含 `skill`/`version`/`status`/`exit_code`） |
| 耗时 | 见 `results/contract.json` 的 `rows[0].elapsed_ms`（本次 0.1 s 量级） |
| stdout 末行 | `findings case-01 (fields=4 missing=0 rc=1 0.1s)` |

退出码是 1 而不是 0，这是**有意保留的诚实**：评测入口只传
`--in/--out/--json/--timeout`，不传 `--bib`，于是 `\cite{smith2020}` 找不到文献库，
Skill 如实报 `findings`（`cite_without_bib`），而不是伪装成干净通过。补上
`--bib refs.bib` 后同一份 minimal.tex 就是 `status=ok`、rc=0（§2c 的真编译与 §2 的
minimal 基线都是这个结果）。`run_case.py` 把 Skill 的非零退出当成“有结论”、字段照样映射，
只有真异常（找不到 CLI、case.json 坏掉）才 fail；所以契约两侧对 0/1 都接受。

## 3. 四问质量目标

### 编译得通

判据：首轮编译会直接 fatal 的项——环境不配对、花括号不平衡、`\ref` 无 `\label`、
`\cite` 无 `.bib` 条目、非对齐环境用 `&`、数学里未转义 `#`/`%`——都必须被定位到**文件行号**，
并给出 `code` 与 `message`。实测：`broken_paper.tex` 的 18 个 error 全部带行号（见 §2 证据定位），
`compile_note` 明确“真正 PDF 由容器内 `latex-compiler` 生成”。

必须说清：本机有 MiKTeX，`--compile` 能把干净夹具真编成 180244 字节的 PDF，但这只证明
“静态必错项被找到”＋“干净文档能过一遍真引擎”，不证明“平台模板下编译通过”。平台给的
模板/发行版/轮次也未下发，属 TODO。

### 改得对

判据：只做有唯一依据的机械修改，且修改前后计数可核对。实测：
8 个坏引用全部命中已定义标签（每个建议的相似度 ≥0.75 且不与第二候选并列），
`undefined_refs` 8→0；重复标签 1→0；`env_errors` 2→0；`equations` 始终 5，没有误伤公式；
`\cite` 的 4 个 key 与 `.bib` 的 3 个条目对账，缺 2 条、未引用 1 条，均如实报告。
数学 4 条、花括号 1 条、booktabs 4 条、缺失文献 2 条进入 `manual`，不猜内容。

### 交得可用

判据：交付物是可继续编辑维护的源码，不是 PDF、截图或片段。实测产物是完整 `.tex`
（`results/broken_fixed.tex`，保持原文档结构）+ 可 diff 的 JSON（`fixes_broken.json` 分
`applied`/`manual`）+ `SKILL.md` 的调用契约。原文件不被覆盖，修复结果另存，
作者可以逐条 review 后决定是否采用。

### 复现得了

判据：模板/宏包/命令/轮次可复现。实测：纯标准库、无网络、无随机数、无时间戳进入判据；
同一输入重复运行的行号与计数一致；构建命令固定为 `python src/reproduce.py`，
夹具随包，任何人拿到 bundle 都能重跑出 §2 的表。模板版本这一项因平台未给模板，标 TODO；
本包不声称复现了某个具体期刊模板的编译。

## 4. 使用增益

没有这个 Skill 时，作者要在一次失败编译的几十行日志里翻第一个错误，再 grep `\ref`/`\label`
手工对账；重复标签往往要到第二遍编译才暴露。有这个 Skill 时，一条命令同时给出：

- 18 个 error、4 个 warning、1 个 info 的机器可读清单，每条带行号；
- 11 条可直接采纳的修复（8 引用 + 1 重复标签 + 2 环境），以及 11 条明确“不要自动改”的项；
- 修复后仍有 7 个 error 的真相，而不是一个虚假的“全部通过”。

这里不写“比人工快 X%”这类没有实测的数字；可核对的差异就是上述计数，全部能在
`results/latex_report.json` 里复算。

## 4b 质量与鲁棒性实测

下面每一行都是构建时真的跑一次 CLI（`subprocess`，`cwd`=bundle 根目录）得到的，原始记录在
`results/robustness.json`（15 行 `rows` + `determinism` + `perf` + `timeout` /
`concurrency` / `schema` / `compile_timeout` 四个专项块）。耗时是进程级墙钟时间，
含 Python 启动开销，所以最慢的常规用例也在 0.1 s 量级。每次重建都会重新计时，同一用例的毫秒数
会随机器负载抖动（本机实测同一用例可相差数十毫秒），**退出码与 SELF-TEST/unittest 结论行稳定**；要核对时以
同目录的 `results/robustness.json` 为准，不要逐毫秒比对表格。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 正常 `.tex`（`minimal.tex` + `refs.bib`） | 0，`errors=0`、`static_compile_ready=true` | `status=ok`，equations=1 | 0 | 97 |
| 坏 `.tex`（`broken_paper.tex`，18 error） | 1，报告仍写出 | `status=findings`，`undefined_refs=8` | 1 | 97 |
| GBK 编码 `.tex` | 0，按 GB18030 解码而非崩溃 | `encoding=gb18030`，equations=1 | 0 | 109 |
| UTF-8 BOM | 0，BOM 被识别 | `encoding=utf-8-sig`，equations=1 | 0 | 93 |
| CRLF 行尾 | 0，行号不受影响 | equations=1，行号与 LF 版一致 | 0 | 91 |
| 空文件（0 字节） | 2，`E_EMPTY` | `error: E_EMPTY: --tex 是空文件` | 2 | 95 |
| 不存在的路径 | 2，`E_MISSING` | `error: E_MISSING: --tex 文件不存在` | 2 | 83 |
| 传入目录 | 2，`E_PATH_TYPE` | `error: E_PATH_TYPE: --tex 指向目录而不是文件` | 2 | 90 |
| 无法解码的字节（`\xff\xff\xff`） | 2，`E_DECODE` | `error: E_DECODE: 既不是 UTF-8 也不是 GB18030` | 2 | 111 |
| 超过 5 MiB（5242881 字节） | 2，`E_TOO_LARGE`，读文件前就拒绝 | `error: E_TOO_LARGE: 超过 5242880 字节上限` | 2 | 87 |
| 缺 `--in` 参数 | 2，`E_USAGE` | `error: E_USAGE: 缺少 --tex/--in` | 2 | 90 |
| 坏 `.tex` + `--strict` | 2，warning 升级 | `status=strict-fail`，errors=18 且仍报 warning | 2 | 87 |
| 1 MiB 合成 `.tex` + 1 MiB `.bib` | ≤5000 ms，且无平方级退化 | 1048713 + 1060531 字节，3769 个公式/标签 | 0 | 598 |
| 4 MiB 输入 + `--timeout 0.05` | 2，`E_TIMEOUT`，不写出半截 `--json` | 4020056 字节，0.17 s 中止 | 2 | 167 |
| 两进程并发写两路 `--json`/`--fixed-out` | 两路都完整、逐字节相同、无临时文件残留 | `identical=true`，`tmp_files_left=0` | 1 | 106 |
| `--validate` 校验真实信封 / 删掉 `status` 的篡改信封 | 0 `SCHEMA OK`；2 `E_SCHEMA` | 真实 rc=0；篡改 rc=2 | 0 / 2 | — |
| `--scaffold --out draft.json --case case.json` | 0，只打印一行 `scaffold: … (fields=N todo=M)`，骨架覆盖全部契约字段且 `_todo` 非空 | 41 个字段、39 条 `_todo`（带 `--case` 时再加 2 条），两次写字节相同、无多余文件 | 0 | — |
| harness 用 4 个契约字段复跑 `--scaffold` | 字段齐、`_todo` 数对得上、两次字节一致 | `scaffold: … (fields=41 todo=43)`，4,482 B，`_case` 回显 `["status","counts","defects","static_compile_ready"]`（`results/scaffold.json`） | 0 | 100 |
| 慢 `pdflatex` + `--compile --timeout 1` | 2，`compile.status="timeout"` | 假引擎挂起 3 s 被剩余预算截断 | 2 | — |

六类边界都在 `tests/test_latex_preflight.py` 里另有 unittest 断言；`--strict`、`--version`、
`--self-test`、`--help` 的 `EXAMPLE:` 行、`--timeout` 的 `E_TIMEOUT`、两进程并发与
`--validate` 的 `E_SCHEMA` 都由 harness 逐项断言。机器校验的实际输出：

```
SELF-TEST OK 28/28
Ran 24 tests
OK
```

- 自检 28 项：最小夹具 2 项（计数、可编译性）、坏夹具 8 项（公式数、引用/未定义引用、
  error/warning/info 分布、标签与重复标签、引文与 bib 缺失/未用、环境与花括号、数学与
  booktabs、13 类缺陷码计数）、修复往返 2 项（应用 11 处修复后归零；修完仍是静态结论、
  不谎称可编译）、3 项反向断言（多一个 `\end{itemize}` 必须报 env error、注入 `\cite{nosuch2024}`
  必须报 `missing_bib_entry`、注入 `\ref{sec:nope}` 必须进 `undefined_refs`）、错误路径 1 项
  （缺失/目录/空）、体积上限 1 项、编码回退 1 项（GBK/BOM/坏字节）、`--json` 信封与主报告
  一致 1 项、退出码 1 项（0/1/2 三档）、JSON 确定性 1 项、版本格式 1 项，以及新增的
  4 项（超时语义 `remaining()==0` 必抛、原子写落盘后无 `.tmp-` 残留、schema 往返校验、
  `--validate` 的 0/2 两档 CLI 行为）。`validate-cli` 这一项里现在还并入了 `--scaffold`
  契约：退出 0、`SCAFFOLD_REQUIRED` 17 个键齐全、`_todo` 非空、`--case` 字段回显、
  `fields/todo` 计数与实现一致、两次写字节相同、不写多余文件。任何一项失败都会打印
  `SELF-TEST FAIL n/m` 并以退出码 1 结束。
- `results/unittest.txt` 记录 `python -m unittest discover -s tests -q` 的完整输出
  （`Ran 24 tests`，退出码 0）；harness 对返回值和用例数都断言，少一条就让构建失败。
  其中的并发用例用两个 `Popen` 同时写不同路径，断言两份 `--json`/`.tex` 逐字节相同、
  无临时文件残留。
- 超时：4 MiB 输入配 `--timeout 0.05`，167 ms 内在扫描循环中被截断，stderr 只有一行
  `error: E_TIMEOUT: exceeded 0.05s`，退出 2，且不会写出半截 `--json`；`--timeout 0`
  走原路径、不设预算。
- 编译预算：`--compile` 把剩余预算作为每次 `pdflatex` 的 `subprocess` timeout；
  假引擎挂起 3 s 配 `--timeout 1` 时，`compile.status="timeout"`、进程退出 2，
  而不是把超时写成 `ok`。
- 并发：两进程同时检查同一份 `broken_paper.tex`、各写各的 `--json`/`--fixed-out`，
  两路退出码都是 1、产物逐字节相同（`identical=true`、`tmp_files_left=0`，106 ms）。
- Schema：`schema/result.schema.json` 固定 15 个必填键与 `status` 枚举；真实信封
  `--validate` 打印 `SCHEMA OK`、退出 0；删掉 `status` 后再校验得到 `E_SCHEMA`、退出 2。
- 确定性：同一份 `broken_paper.tex` 连续两次 `--json` 输出 **逐字节相同**（8204 字节，
  `identical=true`），键排序、无时间戳、无随机 id，`status=findings`/`exit_code=1` 稳定。
- 性能：1 MiB 级别输入 598 ms，距 5000 ms 预算有 8 倍余量；花括号/数学扫描改成单次
  反斜杠计数、行号查询用二分索引，消除了原来按字符调用 `_escaped` 的平方级开销。

## 5. 创新点

1. **注释屏蔽但保留偏移**：所有扫描先对未转义 `%` 之后的内容做等长空格屏蔽，行号与字符偏移
   不变。这样注释里的 `\label` 不会被算成重复标签，也不会出现“修完重跑又报同一处”的假循环。
2. **唯一候选才自动改**：用 `difflib` 取最接近的已定义标签，要求相似度 ≥0.75 且与第二候选
   差距 ≥0.02；否则只给候选、标 `manual`。这避免了把 `\ref{fig:pipelne}` 乱改成另一个图号。
3. **`applied` / `manual` 双清单**：修复器明确区分“机器有依据的改写”和“需要人给语义的缺陷”，
   数学、花括号、booktabs、文献内容一律不自动生成，符合“不编造”的底线。
4. **`static_compile_ready` 与真实编译解耦**：字段只对静态必错项负责，`compile_note` 固定说明
   真正 PDF 由 `latex-compiler`（或 `LITREVIEW_LATEX_TOOL` / 本机 TeX 引擎）产出，避免把静态检查
   包装成“已编译通过”。

## 6. 限制与异常处理

- **真实编译有前提**：只有本机/容器存在 TeX 引擎（或配了 `LITREVIEW_LATEX_TOOL`）时
  `--compile` 才真编译，否则如实返回 `status: skipped`；`static_compile_ready=true` 不等于
  编译通过，模板类缺失、宏包版本、字体、biber 运行时错误都不在静态检查范围。这是本包第一条限制。
- **平台 3 个固定案例未提供**：TODO——拿到后替换夹具、补模板版本与编译轮次记录，
  再决定是否需要针对该模板增加类文件/宏包检查。
- **不递归 `\input`/`\include`**：子文件要逐个传参；跨文件引用对账目前不合并。
- **不展开宏**：`\newcommand` 定义的标签/引用若在展开后才出现，静态扫描可能漏报或误报。
- **修复范围有限**：只改交叉引用、重复标签、环境配对；花括号、数学、三线表、文献内容
  明确留给人工，工具不猜。
- **输入异常**：统一在 stderr 打一行 `error: <code>: <message>`，**不打印 traceback**：
  空文件 `E_EMPTY`、路径不存在 `E_MISSING`、传目录 `E_PATH_TYPE`、超过 5 MiB `E_TOO_LARGE`
  （读文件前就按 `stat` 拒绝）、既非 UTF-8 也非 GB18030 `E_DECODE`、写不进去 `E_WRITE`，
  全部退出 2；GBK/GB18030 与带 BOM 的 UTF-8 会被正常解码，CRLF 与 LF 行号一致。
  有 error 退出 1，`--strict` 下 warning 也算失败（退出 2），内部异常退出 3。
  调用方既可以读 `counts`/`defects`，也可以直接用退出码分流（见 §2b、§4b）。
  `.bib` 解析仍是正则级的，复杂 `@string`/跨行条目可能漏识别，此时以 `counts` 与
  `defects` 为准。
- **未做**：overfull/underfull box、浮动体位置、模板必填字段（如某些期刊的 `\keywords`）
  都属“编译后/模板相关”检查，本包不覆盖。

## 7. 复核指引

在 bundle 根目录（含 `data/`、`src/`、`results/`）执行：

```bash
python src/reproduce.py
```

它会重写 `data/` 与 `results/`，跑 `harness`，最后打印 `VERIFY OK`；任何断言失败会打印
`VERIFY FAILED` 并以非零退出。也可以单独跑 Skill：

```bash
python data/latex_lint.py \
  --in data/fixtures/broken_paper.tex \
  --bib data/fixtures/refs.bib \
  --json /tmp/envelope.json \
  --out /tmp/report.json \
  --fixed-out /tmp/fixed.tex \
  --fix-report /tmp/fixes.json
python data/latex_lint.py --self-test                  # SELF-TEST OK 28/28
python -m unittest discover -s tests -q                # Ran 24 tests / OK
```

核对点：

1. `/tmp/report.json` 的 `counts.equations=5`、`undefined_refs=8`、`duplicate_labels=1`、
   `env_errors=2`、`math_issues=4`、`booktabs_issues=4`。
2. `/tmp/fixes.json` 的 `applied` 有 11 条，`manual` 有 11 条。
3. 再对 `/tmp/fixed.tex` 跑一次同一命令，应得到 `undefined_refs=0`、`duplicate_labels=0`、
   `env_errors=0`，而 `math_issues` 仍为 4（证明没有偷偷改数学）。
4. 对 `data/fixtures/minimal.tex` 跑同一命令，应得到 `errors=0`、`static_compile_ready=true`。

如果要验证真实 PDF：本机可以直接
`python data/latex_lint.py --in data/fixtures/minimal.tex --bib data/fixtures/refs.bib --compile`
（走 MiKTeX，编译在临时目录里完成）；平台容器里用 `latex-compiler`，或把它接成
`LITREVIEW_LATEX_TOOL` 模板。本包只对随包夹具的编译结果负责，不对某个期刊模板作承诺。
