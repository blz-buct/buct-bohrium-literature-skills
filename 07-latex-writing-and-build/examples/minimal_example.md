# 最小调用示例（**示意，不是正式答案**）

> ⚠️ 本文件里的稿件是**为了演示流程而编的合成样本**（虚构论文、虚构数据、故意埋错），
> 其中的文件名/行号/页数都是演示数据。正式案例的输入永远来自 `/input`，请照 `SKILL.md` 的实际工序跑，
> **不要**把这里的任何内容当成某个固定案例的预期输出。

## 1. 合成输入（示意）

`/input/` 里的最小工程：`manuscript.tex` + `refs.bib`，其中埋了 6 类真实错误。
下面是出问题的那几行（编号是本示例的示意行号）：

```latex
% manuscript.tex —— 导言区只加载了 amsmath / natbib / geometry，没有 booktabs
18 \section{Introduction}
19 \label{sec:intro}
23 The pipeline is summarised in Figure~\ref{fig:pipeline} and in \citep{chandra2019}.
25 \section{Method}
26 \label{sec:intro}                      % ← 与第 19 行重复
27 Our harness keeps the script file_name stable ...   % ← 裸下划线
30 \begin{itemize}                        % ← 没有 \end{itemize}
34 \begin{table}... \begin{tabular}{lrr}
39 \toprule                               % ← 需要 booktabs，但没加载
```

```bibtex
% refs.bib：条目缺必填字段
1 @article{he2021, author = {...}, title = {...}, journal = {}, year = {2021}}   % ← journal 为空
```

## 2. 调用（照抄即可，路径按 `SKILL.md` 的约定）

```sh
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
python3 /skills/weekly-skill/scripts/latex_probe.py audit --input-dir /app/work/src --output-dir /app/work/audit
# —— 按 audit-report.md 逐条修，并在 change_log 里记 {file,line,before,after,reason} ——
python3 /skills/weekly-skill/scripts/latex_probe.py build \
    --input-dir /app/work/src --output-dir /app/output --engine auto --max-passes 4
python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json
```

## 3. 示意输出之一：`audit` 抓到的错误（示例数据）

```text
audit: 9 error / 0 warning / 2 info (1 tex, 1 bib)
  [error  ] ref.undefined             manuscript.tex:23 \ref{fig:pipeline} has no matching \label
  [error  ] cite.undefined            manuscript.tex:23 \citep{chandra2019}: no such entry in any .bib
  [error  ] label.duplicate           manuscript.tex:26 duplicate \label{sec:intro} (first at manuscript.tex:19)
  [error  ] text.unescaped_underscore manuscript.tex:27 unescaped '_' in text mode (Missing $ inserted)
  [error  ] env.unclosed              manuscript.tex:30 \begin{itemize} is closed by \end{document} on line 55
  [error  ] package.required          manuscript.tex:39 \toprule needs package booktabs, which no file in this project loads
  [error  ] bib.field_missing         refs.bib:1 @article{he2021} is missing: journal
```

**没编译就已经知道会怎么坏**——这是本 Skill 与"直接跑 pdflatex 看第一条报错"的区别：
一次拿到整个工程的错误清单（含文件与行号），而不是逐条试。

## 4. 示意输出之二：修好之后 `build`（示例数据）

```text
build: status=compiled engine=pdflatex passes=3 rc=0,0,0
pdf: 1 pages, 99195 bytes -> /app/output/manuscript.pdf
```

`build.json` 里可复核的部分：

```json
{
 "status": "compiled",
 "engine": "pdflatex", "engine_version": "MiKTeX-pdfTeX 4.23 (MiKTeX 25.12)",
 "return_codes": [0, 0, 0],
 "passes": [{"pass": 1, "rc": 0, "need_rerun": true},
            {"pass": 3, "rc": 0, "need_rerun": false}],
 "converged": true,
 "bib_engine": "bibtex", "bib_rc": 0,
 "pdf_created": true, "pdf_page_count": 1, "pdf_bytes": 99195,
 "pdf_pages_how": "object-scan", "pages_from_log": 1,
 "errors": [], "unresolved_refs": [],
 "tex_stats": {"lines": 67, "words_latin": 205, "sections": 3, "figures": 1, "tables": 1,
               "labels": 4, "refs": 2, "cites": 2},
 "commands": ["pdflatex.EXE -disable-installer -interaction=nonstopmode -file-line-error -no-shell-escape -output-directory=. manuscript.tex", "..."]
}
```

## 5. 示意输出之三：`change_log` 的一条

```json
{"file": "manuscript.tex", "line": 39,
 "before": "\\toprule", "after": "\\toprule   (+ \\usepackage{booktabs} at line 5)",
 "reason": "audit:package.required — \\toprule 属于 booktabs，全项目未加载",
 "anchor": "manuscript-0008"}
```

## 6. 示意输出之四：两个核验都绿（示例数据）

```text
$ pg_evidence.py check claims.json index.json
OK   c1  manuscript-0005  ok
OK   c2  manuscript-0007  ok
OK   c3  manuscript-0008  ok
OK   c4  manuscript-0006  ok
OK   c5  refs-bib-0001    ok
evidence: 5/5 fully anchored (0 hard failures, 0 number gaps)

$ pg_contract.py verify case.json result.json
case_id: 'selftest-07-latex-001' | status: 'complete' | contract fields: 8
  case_id / status / manuscript_tex / pdf_page_count / errors_fixed / change_log / build_instructions / uncertainty
contract: PASS
```

## 7. 如果容器里**没有** TeX 引擎（同一套流程，诚实降级）

```text
build: ENGINE UNAVAILABLE - no pdf written, status=engine_unavailable
[rc=3]
  文件系统：只有 build.json / build-report.md / _work/src/*.tex —— 没有任何 .pdf
```

此时 `result.json` 应该是：

```json
{"status": "partial",
 "pdf_page_count": "unknown: no TeX engine in the container (see build_instructions)",
 "build_instructions": ["apt-get install -y texlive-latex-base texlive-latex-extra texlive-fonts-recommended",
                        "pdflatex -interaction=nonstopmode -file-line-error manuscript.tex",
                        "bibtex manuscript", "pdflatex -interaction=nonstopmode manuscript.tex"]}
```

而不是造一份 PDF、把 `status` 写成 `compiler_unavailable` 却留着 `logs rc=0`。

## 8. 把示例换成真案例

1. 用 `/input` 的真实文件替换 `/app/work/src`，`case_id` 与 `required_fields` 从 `/input/case.json` 读；
2. `audit` → 修 → 再 `audit` 到 error 清零；
3. `build` 出真 PDF；
4. `pg_evidence.py check` + `pg_contract.py verify`；
5. `/app/output/` 里留 `result.json`、`manuscript.tex`、`manuscript.pdf`（若真编译）、`build-report.md`、两份 check 报告。
