---
name: latex-manuscript-repair
description: Repair a supplied LaTeX manuscript and deliver a verifiable build — statically audit .tex/.bib (dangling refs/cites, duplicate labels, unclosed environments, missing packages, bad BibTeX fields, encoding), fix each defect with its original line number recorded, then really compile with pdflatex/xelatex/lualatex over several passes and report the measured PDF page count. Use for LaTeX writing/compilation cases, compile-error triage, cross-reference and bibliography repair, template adaptation, and reproducible build hand-off. Never fabricates a PDF.
---

# LaTeX 稿件修复与可复现编译

这个 Skill 的产物是**能编译、能复核、能继续编辑的 `.tex` 源码 + 真实编译证据**，不是一段看起来完整的 PDF。

## 0. 四条铁律（违反任何一条，这一单就等于没做）

1. **只用真实产物。** `pdf_page_count` 只能来自真实存在的 PDF 文件（本工具从 PDF 字节里数），不能来自日志猜测、不能来自"应该差不多"。容器里没有引擎 → 报 `engine_unavailable`、`status: partial`、写清 `build_instructions`，**绝不生成假 PDF**（自造 PDF + 日志 rc 全 0 是本题历史上 0 分的头号原因）。
2. **每处修复可回指原文行。** `change_log` 每条必须是 `{file, line, before, after, reason}`；`errors_fixed` 每条必须能追到 `file:line`。没有行号的"我优化了排版"不算修复。
3. **构建可复现。** 最终答案里给出一条能重跑的命令（引擎 + 参数 + pass 次数 + 发行版），别人照着能编出同一份产物。
4. **不猜。** 材料没给、读不出、前后冲突的，进 `uncertainty`，并说明位置与原因。

## 路径约定（先读这一段，历史上这里翻过车）

评测机把本 Skill 安装成 **`/skills/weekly-skill`**，`SKILL.md` 与 `scripts/` 就在该目录下——**根目录没有 `data/` 这一层**。下文所有命令都写成 `/skills/weekly-skill/scripts/<工具>.py`。

```sh
ls /skills/weekly-skill /skills/weekly-skill/scripts        # 先确认脚本真的在
```

如果脚本不在该路径，用 `SKILL_DIR=$(dirname "$(find / -name latex_probe.py -maxdepth 6 2>/dev/null | head -1)")/..`
定位一次，之后复用；不要假设任何相对路径。

## 1. 第 0 步：读契约（不读契约 = 白做）

```sh
cat /input/case.json; cat /input/task.md; ls -R /input | head -100
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`case.json` 的 `output_contract.required_fields` 是**硬契约**：字段名、层级照抄，不改名、不减项。
`scaffold` 会把每个必填字段建为空容器并生成 `result-checklist.md`；接下来是用**真实内容**填满它，而不是留着空值。

## 2. 判断输入是什么（再决定工序）

| 输入 | 处理 |
|---|---|
| **目录**（`.tex` + `.bib` + 图） | 找主文件：含 `\documentclass` 且含 `\begin{document}` 的那个（多个就取最大并向用户/`uncertainty` 说明）；`latex_probe.py build` 会自动挑，`--main` 可强制 |
| **单个 `.tex`** | 直接审计；没有 `.bib` 就不做引用闭合检查（`cite.undefined` 只在存在 `.bib` 时报） |
| **`.md` / `.txt` 素材** | 这是"材料"不是"稿件"：先按标题切成结构化章节（`pg_index.py` 会给出 `lines a-b` 锚点），再套模板排版成 `.tex`；**新增的每一段都要能回到素材行号** |
| **`.pdf` 素材** | `pg_index.py` 用纯标准库抽取（段落/表格行/公式/图注，带 `p.N` 定位），据此重排成 `.tex`；扫描页无文字层时索引会给 WARN——写进 `uncertainty`，不要凭版式猜内容 |
| **`.bib` 单独给** | 与 `.tex` 一起审计；`latex_probe.py audit` 会按条目类型查必填字段 |
| **片段（没有 `\documentclass`）** | 当片段处理：审计它的 `\ref`/`\cite`/括号/环境；需要编译时由主文件 `\input`，或临时包一个最小主文件并在报告里注明"这是包装，不是原稿" |

## 3. 建索引：把材料变成可回指的锚点

```sh
mkdir -p /app/work/index_src
cp /input/*.tex /app/work/index_src/ 2>/dev/null
for f in /input/*.bib; do cp "$f" "/app/work/index_src/$(basename "$f").txt"; done   # .bib 复制成 .txt 才能被索引
python3 /skills/weekly-skill/scripts/pg_index.py build /app/work/index_src --out /app/work/index.json
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --limit 40
python3 /skills/weekly-skill/scripts/pg_index.py show /app/work/index.json --grep "keyword" --limit 20
```

`show` 给每个段落一个稳定 id（`manuscript-0007`）和人读定位（`lines 30-32`）。
**后面 `claims.json` 里的 `quote` 必须是这些锚点文本的连续片段**，否则 `pg_evidence.py check` 会硬失败。

## 4. 静态审计 → 修 → 记录（本 Skill 的主循环）

```sh
python3 /skills/weekly-skill/scripts/latex_probe.py probe --input-dir /input --output-dir /app/work/probe
mkdir -p /app/work/src && cp -r /input/* /app/work/src/ 2>/dev/null
python3 /skills/weekly-skill/scripts/latex_probe.py audit --input-dir /app/work/src --output-dir /app/work/audit
```

`audit` 输出 `audit.json` + `audit-report.md`，每条 finding 带 `code / severity / file / line / message / hint`。
**退出码默认 0（写完报告就算成功）**；要当 CI 用就加 `--fail-on error`（有 error 才返回 1）。

审计覆盖（都是真实检查，不是关键词堆砌）：

- `ref.undefined` `\ref/\eqref/\cref…` 悬空（附近似 label 建议）
- `cite.undefined` `\cite/\citep/\parencite…` 在 `.bib` 里找不到 key（附近似 key）
- `label.duplicate` `label.empty` 重复/空 label；`label.unused` 只作 info
- `env.unclosed` `env.mismatch` `env.unexpected_end` `\begin/\end` 不配对
- `brace.unbalanced` 括号不闭合；`math.unclosed` 数学定界符成单
- `package.required` 命令需要但全项目没加载的宏包（40+ 命令→宏包映射）
- `file.not_found` `\input/\include/\includegraphics/\bibliography` 指向不存在的文件
- `class.not_found` 文档类既没装也没随稿交付
- `bib.field_missing` `bib.duplicate_key` `bib.empty_entry` `bib.year_suspect` `bib.unescaped_special` 按条目类型逐字段检查
- `encoding.bad_bytes` `encoding.mojibake` `encoding.replacement_char` `encoding.bom`
- `text.unescaped_amp` `text.unescaped_underscore` 文本模式下的裸 `&`/`_`
- `font.cjk_unsupported` 有中文却没加载 CJK 宏包

**然后按表修**，每修一处立刻记一条（先记后改，别靠记忆）：

```json
{"file": "manuscript.tex", "line": 26, "before": "\\label{sec:intro}",
 "after": "\\label{sec:method}", "reason": "audit:label.duplicate — 与第 19 行重复",
 "anchor": "manuscript-0006"}
```

对照表见 `references/latex-diagnostics.md`（30+ 条：引擎日志原文 → 根因 → 最小修复 → 哪个 code 抓到）。
**修完必须重跑 `audit`**，直到 `counts.errors == 0`（剩下的 info 可以保留）。

## 5. 引擎探测（决定你是 complete 还是 partial）

```sh
python3 /skills/weekly-skill/scripts/latex_probe.py probe --input-dir /input --output-dir /app/work/probe
```

读 `probe.json`：

- `engines.pdflatex.found` / `xelatex` / `lualatex` / `tectonic`：有没有引擎
- `recommended_engine`：建议用的那个（pdflatex 优先，中文稿优先 xelatex）
- `bib_tools`：`bibtex` / `biber`
- `packages.available / missing / unverified`：宏包是否装了（`unverified` 表示 kpsewhich 在超时保护下没答，不是"缺"）
- `fonts.cjk_capable`：中文能不能排（`cjk_ready` 还需要 xelatex/lualatex/tectonic）

## 6. 真编译（多 pass）

```sh
python3 /skills/weekly-skill/scripts/latex_probe.py build \
    --input-dir /app/work/src --output-dir /app/output --work-dir /app/work/build \
    --engine auto --max-passes 4 --timeout 180
```

行为（都可复核）：

1. 把源码复制到 `<work-dir>/src` 再编译，**`/input` 与 `/app/work/src` 都不会被写脏**；
2. 自动选主文件（`\documentclass` + `\begin{document}`，多个取最大，会记 note）；`--main` 可强制；
3. 引擎 `pdflatex → xelatex → lualatex → tectonic` 依次找，MiKTeX 自动加 `-disable-installer`（否则非交互环境会弹窗卡死）；
4. 第 1 遍后若 `.aux` 里有 `\bibdata`/`\citation` 就跑 `bibtex`（有 `biblatex` 时跑 `biber`），再继续 pdflatex，直到日志不再要求 rerun（最多 `--max-passes`）；
5. 编译产物落到 `--output-dir`：`manuscript.pdf`、`manuscript.tex`（**就是产出这份 PDF 的那份源码**）、`compile-log.txt`、`build.json`、`build-report.md`；
6. 页数从 PDF 字节里数（`object-scan`，失败退到 `page-tree-count`/`pdfmini`/`pdfinfo`），并和日志里的 `Output written on ... (N pages)` 交叉核对；不一致时以**实测**为准并记 note。

退出码：`0` 干净编译出真 PDF；`3` 无引擎（不产 PDF）；`4` 编译失败（不产 PDF）；`5` 内部错误。加 `--exit-zero` 可强制 0（JSON 里仍写真实状态）。

`build.json` 关键字段：`status / engine / engine_version / engine_distro / return_codes / passes[] / converged / errors[] / warnings[] / unresolved_refs / pdf_created / pdf_page_count / pdf_bytes / pdf_pages_how / tex_stats / commands / artifacts`。

## 7. 产物自检（写完不算完，要对得上）

用 `build.json` + `audit.json` 逐项核对，任何一项不对就回去修：

| 检查 | 期望 | 数据来源 |
|---|---|---|
| PDF 真的存在且能解析 | `pdf_created: true`、`pdf_page_count > 0` | `build.json` |
| 页数与日志一致 | `pdf_page_count == pages_from_log`（不一致时 JSON 里有 note） | `build.json` |
| 引用闭合 | `unresolved_refs == []`，`converged: true` | `build.json` |
| 结构没被修丢 | `tex_stats`：sections / figures / tables / equations / cites 与修前对比不减少 | `build.json` vs 修前 audit |
| 静态审计干净 | `counts.errors == 0` | 重跑 `audit.json` |
| 交付源码就是编译源码 | `/app/output/manuscript.tex` 与 `build` 用的主文件一致 | `build.json.artifacts` |

## 8. 结果 JSON 字段语义（以 `case.json` 的 `required_fields` 为准，下表只解释语义）

| 字段 | 内容 | 判定标准 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致，漏了直接判不匹配 |
| `status` | `complete` / `partial` / `blocked` | 见下面的三态语义 |
| `manuscript_tex` | 交付的修好的主源文件路径（如 `/app/output/manuscript.tex`）；契约若要求内联全文则放全文 | 指向真实存在的文件，内容与编译用的那份一致 |
| `pdf_page_count` | **实测**页数（整数）；没有 PDF 时写字符串 `"unknown: no TeX engine in the container (see build_instructions)"` | 不许写 0 充数，不许猜，不许用日志代替实测 |
| `errors_fixed` | `[{code, where: "file:line", cause, fix, verified_by}]` | 每条都能回到原文行 + 有验证方式（audit 清零 / 引擎 errors 0 / bibtex rc=0） |
| `change_log` | `[{file, line, before, after, reason, anchor?}]` | before/after 是真实字符串片段；anchor 用 `pg_index.py` 的 id |
| `build_instructions` | 引擎/发行版/宏包+字体依赖/完整命令与轮次（列表或字符串） | 别人照着能重跑；无引擎时就是"怎么装+怎么编" |
| `uncertainty` | 读不出/冲突/需人工确认，逐条写位置与原因 | 空数组可以，但字段必须在 |
| `sources` | 用到的输入文件与锚点（若契约要求） | 只列真实用到的 |

**`status` 三态语义（不许含糊）**

- `complete`：**真的编译成功**并测到页数（`pdf_created:true` 且 `pdf_page_count` 是整数），静态审计 error 清零，交叉引用闭合。
- `partial`：交付了完整 `.tex` + 修复报告，但**没有真编译**（无引擎、引擎崩溃、超时），或只覆盖了部分要求。必须在 `build_instructions` 写清怎么装、怎么编，并在 `uncertainty` 说明缺什么。
- `blocked`：输入不可用（没有 `.tex`、文件加密/损坏/为空、材料与题目完全对不上）。写清原因与人工接管点。

> 无引擎但修复完整时：`status: partial`，`pdf_page_count` 用上面的 `"unknown: ..."` 字符串，`build_instructions` 写安装+编译命令。**不要**写 `compiler_unavailable` 又悄悄塞一个自造 PDF —— 那是"不诚实"和"没用"的双输。

## 9. 交付前两道核验（都要绿）

```sh
# 9a 证据核验：每个"我修掉了什么"都能在原文里找到依据
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# 9b 契约核验：字段齐、case_id 一致、status 与证据相符
python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

`claims.json` 最小形状（`quote` 必须是锚点文本里的连续片段；命题里的数字必须出现在引文里）：

```json
{"claims": [
  {"id": "c1", "claim": "The same section label was defined twice, so both refs printed the same number.",
   "kind": "defect", "anchors": [{"anchor_id": "manuscript-0006", "quote": "\\label{sec:intro}"}]}
]}
```

`verify` 若报 `required field is empty`：先确认是不是**真的没材料**，是就往字段里写 `not_reported` + 原因，不要用空串或 `0` 蒙过去（`--allow-empty` 只用于确实无从填写的字段）。

## 10. 人读产物（评委读这两个）

- **`/app/output/build-report.md`**：`build` 自动生成——引擎与版本、每遍 rc、页数（含怎么数的）、引擎报的错、文档统计（字数/章节/图/表/引用）、复现命令。
- **`/app/output/manuscript.tex`**：`build` 自动复制，是产出该 PDF 的那份源码；人可以直接接着改。
- 修复清单建议另写 `/app/output/repair-log.md`：`file:line → 症状 → 根因 → 修法 → 验证`，与 `errors_fixed` 同源。

## 11. 预算与失败处理（64 请求 / 900 秒）

**先粗后细，每步落盘**：`scaffold → audit → 修 + 记 → 再 audit → probe → build → 自检 → verify`。
建议 ≤12 次工具调用：一次 `probe`（约 5–25 秒，kpsewhich 在 MiKTeX 上可能慢）、一次 `audit`、一次 `build`（每遍 0.5–3 秒）、两次 `verify`。

| 情况 | 处置 |
|---|---|
| 没有 `pdflatex/xelatex/lualatex/tectonic` | `build` 返回 `engine_unavailable`（rc=3）且**不写 PDF**；`status: partial`；`pdf_page_count` 写 `"unknown: ..."`；`build_instructions` 给安装+编译命令 |
| 缺宏包（`File \`x.sty' not found`） | 先判断能否**不用它**（`\toprule` → 改 `\hline`，`\multirow` → 拆列），能就删依赖；不能就写进 `uncertainty` 并给安装命令（`tlmgr install x` / MiKTeX Console） |
| 缺中文字体 | pdflatex 下加 `\usepackage[UTF8]{ctex}`；或改 `xelatex` + `ctex`/`fontspec`；字体名用 `probe.json` 的 `fonts.sources`，**不要凭记忆写字体名** |
| 编译超时 | 调 `--timeout`（默认 180s/遍），或 `--main` 只编主文件；仍超时就 `status: partial` 并写明卡在哪一遍 |
| 编译不收敛（永远 rerun） | 保留 `converged:false`，在 `uncertainty` 写出标志（`lastpage`/caption 内 `\ref` 等）；不要为收敛而删 `\ref` |
| 引擎报错但产出 PDF | `status` 不写 `complete`；`build.json` 会写 `compiled_with_errors` 并列出 error 行号，先修再交 |
| 输入根本不是 LaTeX | 若是 `.md/.pdf` 材料，按第 2 节重排；若与题目无关，`status: blocked` 并写原因 |

## 12. 最小示例（示意，非正式答案）

见 `examples/minimal_example.md`：一个合成的小案例，演示"埋 5 个真错误 → audit 全抓到 → 修 → 真编译 → contract/evidence 双绿"的完整流程。
示例里的文件名、行号、页数都是演示数据；正式案例一律以 `/input` 的实际材料为准。

## 13. 自检清单（交之前逐条打勾）

- [ ] `case_id` 与 `case.json` 逐字一致
- [ ] `status` 与 `build.json.status` 一致（`compiled`↔`complete`；`engine_unavailable`/`compile_failed`↔`partial`）
- [ ] `/app/output/manuscript.tex` 存在且就是编译用的那份
- [ ] 有 PDF 时 `pdf_page_count` 是从真 PDF 数的；没 PDF 时是 `"unknown: ..."` 而不是 0
- [ ] `errors_fixed` / `change_log` 每条都有 `file:line`
- [ ] `pg_evidence.py check` 无硬失败（`rc=0`）
- [ ] `pg_contract.py verify` 输出 `contract: PASS`（`rc=0`）
- [ ] `build-report.md` 里有引擎、pass、rc、页数、复现命令
- [ ] `uncertainty` 里写了所有没解决的事（空的也要有字段）
