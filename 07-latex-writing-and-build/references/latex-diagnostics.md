# LaTeX 编译诊断对照表（症状 → 根因 → 最小修复 → 本工具在哪一步抓到）

用法：先在 `audit-report.md` 里按 finding code 找到对应行，再回这张表看修复动作。
**表里的修复都是最小改动**——先让它编译通过、语义不变，再谈排版优化。

图例：`audit` = `latex_probe.py audit` 的 finding code；`build` = 引擎日志里的原文；
`E` = error（会挡住产物），`W` = warning（产物在但可疑）。

---

## 1. 结构类：环境、括号、数学模式

| # | 日志原文（引擎真实输出） | 根因 | 最小修复 | 工具检测 |
|---|---|---|---|---|
| E01 | `! LaTeX Error: \begin{itemize} on input line 30 ended by \end{document}.` | `\begin{itemize}` 没有对应 `\end`，TeX 一路撑到文档末尾 | 在列表最后一条 `\item` 之后补 `\end{itemize}` | `audit` → `env.unclosed`（报在 `\begin` 那一行） |
| E02 | `! LaTeX Error: \begin{center} on input line 12 ended by \end{document}.` | 同上，环境名不同 | 补 `\end{center}`；若被注释掉，恢复注释 | `audit` → `env.unclosed` |
| E03 | `! LaTeX Error: \begin{document} ended by \end{table}.` | `\end{table}` 多了一个，或对应的 `\begin{table}` 被删 | 删掉多余的 `\end`，或补回 `\begin{table}` | `audit` → `env.unexpected_end` |
| E04 | `Runaway argument?` 后紧跟 `! File ended while scanning use of ...` | 某个宏的 `{` 没闭合，TeX 把后面全文当参数吞掉 | 从报错位置往回找第一个没闭合的 `{`（常是 `\caption{`、`\newcommand{`） | `audit` → `brace.unbalanced` |
| E05 | `! Extra }, or forgotten $.` | 多了一个 `}`，或前面少了一个 `{` | 删/补一个括号；用 `\%` 转义的注释也要看 | `audit` → `brace.unbalanced` |
| E06 | `! Missing $ inserted.` | 文本模式里出现 `_`、`^`、`\alpha` 之类数学符号 | 改成 `\_`，或把符号包进 `$...$` | `audit` → `text.unescaped_underscore` |
| E07 | `! Misplaced alignment tab character &.` | `&` 出现在 `tabular/align` 之外（常见：`A & B`、URL 里的 `&`） | 写成 `\&`；URL 放进 `\url{}` | `audit` → `text.unescaped_amp` |
| E08 | `! LaTeX Error: Something's wrong--perhaps a missing \item.` | `\item` 写在列表环境外，或 `tabular` 里少了 `\\` | 补 `\\` 或把 `\item` 移进列表 | `audit` → `env.mismatch` / 人工看片段 |
| E09 | `! Missing number, treated as zero.` | 可选参数写成 `\\[2mm]` 之外的形式，如 `\rule{2}{}`、`\hspace{}` | 补全数值或删掉空的可选参数 | `build` 日志 + 该行原文 |
| E10 | `! Illegal unit of measure (pt inserted).` | `\vspace{2}`、`\includegraphics[width=10]{}` 少了单位 | 写 `2mm` / `10cm` / `0.8\linewidth` | `build` 日志 |
| E11 | `! Missing \endcsname inserted.` | fragile 命令（`\boldsymbol`、`\verb`）进了 `\section{}`/`\caption{}` 这类 moving argument | 用 `\protect`，或改用 `\texorpdfstring`/robust 版本 | `audit` 提示 + `build` 日志 |
| E12 | `! LaTeX Error: There's no line here to end.` | 段落开头/环境开头就 `\\` | 去掉这个 `\\`，或改成 `\par`/`\vspace` | `build` 日志 |
| E13 | `! TeX capacity exceeded, sorry [input stack size=5000].` | 宏递归、巨大的嵌套表、`\input` 自引用 | 拆文件/拆表；检查是否 `\input{本文件}` | `build` 日志 |

## 2. 宏包与文档类

| # | 日志原文 | 根因 | 最小修复 | 工具检测 |
|---|---|---|---|---|
| E14 | `! LaTeX Error: File `booktabs.sty' not found.` | 宏包没装，或根本没写 `\usepackage` | 装了就用；没写就补 `\usepackage{booktabs}`（`\toprule/\midrule/\bottomrule` 需要它） | `audit` → `package.required` / `package.not_installed`（`--check-installed`） |
| E15 | `! Undefined control sequence.` 后面 `l.39 \toprule` | 命令来自未加载的宏包；或拼错 | 按命令找所属宏包并 `\usepackage`；拼写错误直接改 | `audit` → `package.required`（内置 40+ 命令→宏包映射） |
| E16 | `! LaTeX Error: Environment align undefined.` | 用了 `amsmath` 的环境但没加载 | `\usepackage{amsmath}` | `audit` → `package.required` |
| E17 | `! LaTeX Error: Option clash for package xcolor.` | 同一宏包被加载两次，选项不同（模板里一次、导言区又一次） | 删掉自己那行，或把选项合并到模板那行；`\PassOptionsToPackage` 前置 | `audit` 会列出所有 `\usepackage` 行供比对 |
| E18 | `! LaTeX Error: Two \documentclass or \documentstyle commands.` | 主文件被 `\input` 进另一个主文件 | 只保留一个主文件；子文件用 `\input` 且不含 `\documentclass` | `audit` → `tex.no_body`（子文件没有 `\begin{document}` 是正常的） |
| E19 | `! LaTeX Error: Command \Bbbk already defined.` | 两个宏包定义同名命令（常见 `amssymb` + 某个符号包） | 后加载的包加 `[nobbbk]` 之类选项，或改用 `\let` 让步 | `build` 日志 |
| E20 | `! Package babel Error: You haven't specified a language option.` | 加载 `babel` 但没给语言 | `\usepackage[english]{babel}` | `audit` 列出宏包选项 |
| E21 | `! LaTeX Error: File `IEEEtran.cls' not found.` | 模板类文件没随稿交付，也没装 | 把 `.cls` 放进源码目录（同目录 TeX 会优先找），或安装 | `audit` → `class.not_found`（编译前就能报出来） |
| E22 | `! Package hyperref Warning: Token not allowed in a PDF string (Unicode):` | 标题/章节名里有数学或 `\textsuperscript` | `\texorpdfstring{$\alpha$}{alpha}` | `build` 日志（warning，不挡产物） |

## 3. 交叉引用与参考文献

| # | 日志原文 | 根因 | 最小修复 | 工具检测 |
|---|---|---|---|---|
| E23 | `LaTeX Warning: Reference `fig:pipeline' on page 1 undefined on input line 23.` | 没有对应 `\label`，或只跑了一遍 | 补 `\label{fig:pipeline}`；确认跑够两遍 | `audit` → `ref.undefined`（附近似 label 建议） |
| E24 | `LaTeX Warning: Label `sec:intro' multiply defined.` | 同一个 label 出现两次，所有 `\ref` 都指向后一个 | 改其中一个 key（如 `sec:method`） | `audit` → `label.duplicate`（报首次出现行号） |
| E25 | `LaTeX Warning: There were undefined references.` | 上一条的汇总；或第二轮没跑 | 修完后至少再跑一遍 pdflatex | `build` → `unresolved_refs` 字段 |
| E26 | `LaTeX Warning: Citation `chandra2019' undefined on input line 23.` | `.bib` 里没有这个 key，或 `\bibliography{}` 指错文件 | 补条目 / 改 key；确认 `.bib` 与 `.tex` 同目录或路径正确 | `audit` → `cite.undefined`（附近似 key） |
| E27 | `Warning--I didn't find a database entry for "chandra2019"`（bibtex 输出） | 同上，bibtex 视角 | 同上；跑 `bibtex <stem>` 看它到底读到了哪些 key | `build` → `bib_rc` + `notes` |
| E28 | `I couldn't open database file refs.bib`（bibtex 输出） | `.bib` 不在编译目录，或 `\bibliography{路径}` 写错 | 把 `.bib` 放到主文件同目录并用 `\bibliography{refs}` | `audit` → `file.not_found` |
| E29 | `I found no \citation commands---while reading file main.aux`（bibtex 输出） | 主文件里一个 `\cite` 都没有，或 `.aux` 是旧的 | 确认正文确有 `\cite`；删掉旧 `.aux` 重跑 pdflatex 再 bibtex | `audit` → `stats.cites` 计数为 0 |
| E30 | `! Package natbib Error: Bibliography not compatible with author-year citations.` | `natbib` + `plain.bst`（数字样式） | `\bibliographystyle{plainnat}`，或改用 `\citep`/`\citet` 配套样式 | `audit` 报出 style 与 `\citep` 并存 |
| E31 | `! Package biblatex Error: File 'main.bbl' not created by biblatex.` | 混用了 bibtex 生成的 `.bbl` | 删 `.bbl/.bcf` 后跑 `biber main` | `build` → `bib_engine` 记录用的是 bibtex 还是 biber |
| E32 | `@article{he2021}` 在参考文献里显示 `(empty)` 或整条消失 | 条目缺必填字段（`article` 缺 `journal`/`year`） | 从真实来源补字段；补不出来就降级成 `@misc` 并如实标注 | `audit` → `bib.field_missing`（按条目类型逐字段检查） |

## 4. 字体与编码（含中文）

| # | 日志原文 | 根因 | 最小修复 | 工具检测 |
|---|---|---|---|---|
| E33 | `! Package inputenc Error: Unicode character 中 (U+4E2D) not set up for use with LaTeX.` | pdflatex + 中文字符，没加载 CJK 支持 | 加 `\usepackage[UTF8]{ctex}`；或改用 `xelatex`/`lualatex` | `audit` → `font.cjk_unsupported`（统计 CJK 字符数） |
| E34 | `! Font \OT1/cmr/m/n/10=cmr10 at 10.0pt not loadable: Metric (TFM) file not found.` | 字体/字体映射缺失，或 `fontenc` 与引擎不匹配 | 装 `cm-super`/字体包；xelatex 下改 `fontspec` | `probe` → `fonts` 段 + `build` 日志 |
| E35 | `! Package fontspec Error: The font "SimSun" cannot be found.` | 引用了本机没有的字体名 | 换成已装字体名（`fc-list :lang=zh` 或 `probe` 的输出） | `probe` → `fonts.sources` 列出可用中文字体 |
| E36 | 编译日志里出现 `kpathsea: Running mktexpk ... mktexpk: don't know how to create bitmap font` | 老式 Type1/bitmap 字体路径 | 用 OpenType（xelatex）或装 `cm-super` | `build` 日志 + `probe.packages` |
| E37 | 源码里中文变成 `æ–‡æ¡£` / `锟斤拷` | 文件根本不是 UTF-8（GBK 被当 UTF-8 读） | 用原编码重新解码后转存 UTF-8；**不要**手工替换乱码字 | `audit` → `encoding.bad_bytes` / `encoding.mojibake` / `encoding.replacement_char` |
| E38 | `! Package inputenc Error: Keyboard character used is undefined` | `\usepackage[latin1]{inputenc}` 与实际 UTF-8 文件冲突 | 改成 `[utf8]` 或直接删掉 `inputenc`（新发行版默认 UTF-8） | `audit` → `encoding.bad_bytes` + 宏包选项 |

## 5. 版式与浮动体（多是 warning，但要处理）

| # | 日志原文 | 根因 | 最小修复 | 工具检测 |
|---|---|---|---|---|
| W01 | `Overfull \hbox (18.4pt too wide) in paragraph at lines 40--44` | 表格/公式比版心宽 | 用 `tabularx`（`X` 列）或 `\resizebox{\linewidth}{!}{...}`；**不要**靠缩字号掩盖 | `build` → `warnings`（含行号） |
| W02 | `! LaTeX Error: Too many unprocessed floats.` | 浮动体太密，`[htbp]` 排不下 | 加 `\clearpage`，或改 `[t]`，或减少浮动体 | `build` 日志 |
| W03 | `! LaTeX Error: Unknown float option `H'.` | 用了 `H` 但没加载 `float` | `\usepackage{float}` | `audit` → `package.required`（若已登记） |
| W04 | `! LaTeX Error: \caption outside float.` | `\caption` 写在 `table`/`figure` 外面 | 移进浮动环境，或用 `\captionof{table}{...}`（`caption` 包） | `audit` → `env.mismatch` 附近 |
| W05 | `pdfTeX warning: destination with the same identifier (name{section.1})` | 重复 label 或重复 `\section` 锚 | 修 label 重复；`hyperref` 的 `\phantomsection` 慎用 | `audit` → `label.duplicate` |
| W06 | `Underfull \hbox (badness 10000) in paragraph` | 断行困难（长公式/长 URL） | `\usepackage{microtype}`、`\url` 允许断行；通常可接受 | `build` → `warnings` |

## 6. 工具链 / 环境（不是 TeX 的错）

| # | 现象 | 根因 | 处置 | 工具检测 |
|---|---|---|---|---|
| T01 | 编译卡住不动、弹窗提示安装宏包（MiKTeX） | 非交互环境下 MiKTeX 想弹 GUI 安装器 | 传 `-disable-installer`，并置 `MIKTEX_ENABLEINSTALLER=0`/`MIKTEX_AUTOINSTALL=0`；`latex_probe.py build` 已内建 | `build` 自动加参数（日志里可见） |
| T02 | `kpathsea`/`kpsewhich` 查一个不存在的文件要几十秒 | MiKTeX 在查询包数据库/联网 | 每个查询加超时；`latex_probe.py` 用 `Kpse` 类，3 次超时后停止并把结果标 `unverified` | `probe` → `packages.unverified` + `kpsewhich_note` |
| T03 | 明明改了 `.tex`，PDF 没变 | 编的是另一份副本；或 `-output-directory` 写到别处；或 `.aux` 陈旧 | 用 `build` 的 `commands` 字段核对实际命令与 cwd；`--max-passes` 保证多遍 | `build` → `commands` / `main_tex` / `passes` |
| T04 | 交叉引用全是 `??`，但日志里没有 error | 只跑了一遍，`\ref` 还没解析 | 至少两遍；`build` 会自动多跑直到日志不再要求 rerun | `build` → `passes[].need_rerun` / `converged` |
| T05 | 容器里没有 `pdflatex` | 评测镜像没装 TeX 发行版 | **不要造 PDF**：如实报 `engine_unavailable`、`status: partial`，把安装+编译命令写进 `build_instructions` | `probe` → `engine_available:false`；`build` → `status:"engine_unavailable"`、`pdf_created:false` |
| T06 | 编译超时（大文档/图像多） | 单遍超过预算 | 调 `--timeout`，或只编主文件（`--main`）、先禁用最重的宏包再排查 | `build` → `passes[].timeout` + `notes` |
| T07 | 编译反复要求 rerun，永不收敛 | 交叉引用与 `\label` 互相依赖（常见于 `\ref` 在 caption 内、`lastpage`） | 设 `--max-passes`，记 `converged:false` 并在 `uncertainty` 写明；常见修法是给 caption 的 `\ref` 加稳定 label | `build` → `converged` |

---

## 7. 不要这样"修"（掩盖症状的六种做法）

1. **`\scrollmode` / `\nonstopmode` 塞进导言区**——错误照样在，只是没人看见；评委读日志会看到 error。
2. **删掉出错的那段内容**——编译通过但稿件缺内容；`change_log` 里写不出"改了什么"，等于造假。
3. **把 `\ref` 改成硬编码数字**——一旦增删小节就全错，且丢掉了交叉引用这一能力。
4. **没有引擎时生成"占位 PDF"**——这正是本题 0 分的头号原因：日志 rc 全是 0，却拿着自造 PDF 说编译成功。**永远不要**。
5. **只跑一遍就宣布成功**——`??` 和 `[?]` 还在产物里。
6. **用 `\resizebox` 把溢出表硬压**——字缩小到 6pt 也读不了；应改列宽/换 `tabularx`/拆表。
