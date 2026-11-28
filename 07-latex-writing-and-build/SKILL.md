---
name: latex-preflight
description: 写作13｜LaTeX 写作与编译
---


# latex-preflight（写作13｜LaTeX 写作与编译）

challenge: `product-arena-07-865de7e4`

## 什么时候用
latex-preflight：纯标准库的 LaTeX 静态体检与交叉引用修复 Skill，覆盖环境配对、花括号、label/ref 对账、cite/bib 对账、数学模式非法字符与 booktabs 规范；在合成夹具上实测 18 个 error、11 条自动修复、修复后 undefined_refs 8→0；--compile 在临时目录里真调用 pdflatex 或 LITREVIEW_LATEX_TOOL 模板，本机实测编出 180244 字节 PDF，无引擎时降级 skipped；评测入口按 /input/case.json 的 output_contract 回写 /app/output/result.json。

## 怎么调用
```bash
python3 data/latex_lint.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/latex_lint.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# latex-preflight

## TL;DR

```bash
python latex_lint.py --in paper.tex --bib refs.bib --json envelope.json --brief
```

| 退出码 | 含义 |
|---|---|
| 0 | `status=ok`：没有 error 级缺陷，报告照常写出 |
| 1 | `status=findings`：有 error 级缺陷，报告照常写出 |
| 2 | 用法/输入错误（`E_USAGE` `E_MISSING` `E_EMPTY` `E_PATH_TYPE` `E_TOO_LARGE` `E_DECODE` `E_WRITE` `E_SCHEMA` `E_TIMEOUT`）；`--strict` 下 warning 也走这里 |
| 3 | 内部错误（`E_INTERNAL`，stderr 一行，无 traceback） |

`--brief` 只在正常输出之后追加**恰好一行**紧凑 JSON，不改人类可读行与退出码。
Never invent：缺输入、缺 `.bib`、缺 TeX 引擎就如实报 `E_*` 或 `status: skipped`，未提供的模板放进 TODO，不编造"通过"。

## 评测时怎么用（Agent 照做）

1. 先读 `/input/case.json` 与 `/input/task.md`：把 `output_contract` 要求的字段名、`input` 指向的材料名抄进笔记，再看材料本身（`.tex` 全文，可选 `.bib`）。
2. 生成骨架：`python data/latex_lint.py --scaffold --out draft.json --case /input/case.json`，读 `draft.json` 的 `_todo`——每个字段该填什么写在里面。
3. 对材料跑体检：先把材料拷到可写目录，执行 `python data/latex_lint.py --in <material>.tex --bib <refs>.bib --json myenv.json --fixed-out fixed.tex --fix-report myfixes.json --brief`，保留全部产物。
4. 照 `myenv.json` 填 `draft.json`：每个字段的值必须来自材料和 `myenv.json`/`myfixes.json` 的真实数字，逐字照抄，一个都不要自己算、不要补空、不要美化文件名。
5. 骨架填完先自校：`python data/latex_lint.py --json draft.json --validate`；若报 `E_SCHEMA: N 处不符：…`，按提示改到 `SCHEMA OK` 为止（`_todo`、`_case` 这类下划线键要在这一步之前删掉）。
6. 复核：`python data/latex_lint.py --review` 必须 5/5 PASS；任一维度 FAIL 就回到第 4 步，别改报告去"通过"。
7. 写最终产物：`python src/run_case.py --case /input/case.json --out /app/output/result.json`（它会调用本 CLI 并把 `output_contract` 字段映射进 `result.json`；它失败时先修 CLI 的退出码，不要手搓 result.json）。
8. 如实报 `status`：材料干净写 `ok`，有 error 级缺陷写 `findings`；机器没装 TeX 引擎时 `compile.status` 就是 `skipped`——不要因为"看起来没问题"写成 `ok`/`passed`。

## 产物结构

`--json`/`--scaffold` 同一个形状（骨架里是空值 + `_todo`；`draft.json` 只是草稿，真正的产物是信封 JSON）：

```json
{
  "skill": "latex-preflight",
  "version": "1.2.0",
  "status": "findings",
  "exit_code": 1,
  "strict": false,
  "input": {"name": "paper.tex", "bytes": 8123, "encoding": "utf-8"},
  "counts": {"equations": 5, "labels": 13, "unique_labels": 12, "duplicate_labels": 1,
             "refs": 10, "undefined_refs": 8, "citations": 4, "missing_bib_entries": 2,
             "unused_bib_entries": 1, "env_errors": 2, "brace_errors": 1,
             "math_issues": 4, "booktabs_issues": 4, "cjk_no_support": 0,
             "errors": 18, "warnings": 5, "infos": 2},
  "static_compile_ready": false,
  "defects": [{"code": "undefined_ref", "severity": "error", "line": 42,
               "message": "\\ref{sec:methd} 没有对应 \\label", "fixable": true}],
  "undefined_refs": [], "duplicate_labels": [], "labels": [], "bib_keys": [],
  "unused_bib_keys": [],
  "compile": {"engine": "pdflatex", "status": "ok", "rc": 0, "pdf_bytes": 180244,
              "log_tail": "Output written on fixed.pdf"},
  "fixes": {"applied": [{"code": "undefined_ref", "line": 42, "detail": "sec:methd -> sec:method"}],
            "manual": [], "note": "只改引用/重复标签/环境配对，语义内容没动"},
  "compile_note": "static_compile_ready 只覆盖静态项，不冒充真实编译"
}
```

- `status` 与 `exit_code` 必须成对：`ok`↔0、`findings`↔1、`strict-fail`↔2，写错就是自相矛盾。
- `defects[].line` 是输入文件的真实行号（1 起），不许按出现顺序编号。
- `compile.status` 只有真跑过引擎才可能是 `ok`/`error`/`timeout`；没引擎一律 `skipped`，`rc` 写 `null`、`pdf_bytes` 写 `0`。
- `static_compile_ready` 只表示"静态检查没有 error 级缺陷"，与是否编译通过是两件事。

## 质量红线

- 每条结论都要能定位：缺陷带 `code` + `line`，引用带 `ref`/`candidates`，没有 locator 的判断不写进报告。
- 数字逐字照抄：`counts` 全部来自真实运行结果，不四舍五入、不估算、不手算。
- 缺材料写 `TODO`/`missing`，绝不猜：没有 `.bib` 就让 `missing_bib_entries` 如实等于引用数，没有引擎就 `skipped`。
- 术语锁定：`status` 只用 `ok`/`findings`/`strict-fail`/`skipped`，缺陷 `severity` 只用 `error`/`warning`/`info`，不新造同义词。
- 不编造引用与文献：不发明 `.bib` 条目、不发明 DOI/年份/作者，缺就报缺。

## 缺材料怎么办

材料只有 `.tex` 就只做静态项：`--bib` 不传，`missing_bib_entries` 如实置为引用条数，`unused_bib_entries` 写 `0`。
材料读不到/为空/超 5 MiB 时不要造一份"能过"的报告：按 `E_MISSING`/`E_EMPTY`/`E_TOO_LARGE` 报错，让 `result.json` 的 `status` 停在 `partial` 并把缺的字段列进 `missing_fields`。
诚实的部分结果永远好过编出来的完整结果。

## 退出码

| 退出码 | 什么情况下真会出现 |
|---|---|
| 0 | `fixtures/minimal.tex`：0 error、0 warning，`status=ok`；`--compile` 有引擎时 `compile.status=ok` |
| 1 | `fixtures/broken_paper.tex`：18 个 error 级缺陷（8 个未定义引用、2 个环境不配对、1 个括号、2 个缺 bib 条目…），`status=findings` |
| 2 | `--in` 指向不存在的文件 → `error: E_MISSING: …`；或 `--json x.json --validate` 的 JSON 少键 → `error: E_SCHEMA: N 处不符：…`；或 `--timeout 0.05` 超时 → `error: E_TIMEOUT: exceeded 0.05s` |
| 3 | 极端意外的内部异常 → `error: E_INTERNAL: <Type>: <message>`，stderr 一行、无 traceback |

## 附：完整参数与检查项

```bash
python latex_lint.py --in paper.tex --bib refs.bib --json env.json \
  --out report.json --fixed-out fixed.tex --fix-report fixes.json [--strict] [--compile]
python latex_lint.py --json env.json --validate      # 只校验已有产物
python latex_lint.py --scaffold --out draft.json [--case /input/case.json]
python latex_lint.py --review                        # 只读复核：5 个维度 PASS/FAIL
python latex_lint.py --self-test                     # 一行 SELF-TEST OK 28/28
python latex_lint.py --version                       # latex-preflight 1.2.0
```

- `--in`/`--tex` 等价，必填；UTF-8（含 BOM）首选，其次 GBK/GB18030；单文件上限 5 MiB。
- `--bib` 可选；不给则所有 `\cite` 记为 `missing_bib_entry`。
- `--fixed-out` 只改交叉引用、重复标签、环境配对，其余原样保留，原文件不覆盖；`--fix-report` 区分"机器改了"与"必须人改"。
- `--compile` 的引擎查找顺序：`LITREVIEW_PDFLATEX`/`PDFLATEX` → `LITREVIEW_LATEX_ENGINE` 或 `PATH` 上的 pdflatex/xelatex/lualatex → 常见安装目录；容器里也可以只配 `LITREVIEW_LATEX_TOOL`（shell 模板，`{tex}`/`{dir}` 会被替换）。都没有时输出 `{"engine": null, "status": "skipped", ...}`，退出码不变。编译在临时目录里进行，只回传 `pdf_bytes` 与 `log_tail`。
- `--scaffold` 只写骨架，不读材料、不联网、不写别的文件，同一参数两次运行逐字节相同。
- `--self-test` / `--version` / `--help`（`--help` 末尾有 `EXAMPLE:` 段）。
- 检查项：环境配对、花括号平衡、`\label`/`\ref` 对账（difflib 候选，相似度 ≥0.75 且唯一才自动改）、`\cite` 与 `.bib` 对账、数学模式（裸 `&`、未转义 `#`、奇数 `$`）、三线表 booktabs 违规、注释屏蔽（`%` 之后不参与扫描）。
- 边界：不检查 overfull box、字体缺失、模板版本、biber 运行时错误；`\include`/`\input` 不递归展开；`static_compile_ready=true` 不等于"在某期刊模板下编译通过"。

Python 调用：

```python
import sys; sys.path.insert(0, "/skills/latex-preflight")
import latex_lint
report, fixed_text, fixes = latex_lint.run("paper.tex", "refs.bib",
                                           "report.json", "fixed.tex", "fixes.json")
```
