# latex-manuscript-repair

给 Harbor Skill 评测「LaTeX 写作与编译」用的参赛 Skill：**静态审计 → 逐条修复（回指原文行）→ 真引擎多遍编译 → 契约与证据双核验**。
平台会把本目录安装成 `/skills/weekly-skill`，在隐藏案例上由 Agent 调用。

一句话定位：**把"编译得通、改得对、交得可用、复现得了"四件事变成可机械复核的产物**，并且在容器没有 TeX 引擎时如实降级，而不是造一份 PDF。

## 依赖

- 运行时：Python 3.8+，**只用标准库**（无 pip 安装、无网络、无 `shell=True`）。
- 引擎（可选但强烈建议）：`pdflatex` / `xelatex` / `lualatex` / `tectonic` 任一个；参考文献需要 `bibtex` 或 `biber`。
- 没有引擎也能跑：`probe` / `audit` / `pg_*` 全部可用，`build` 会返回 `engine_unavailable` 且**不产生任何 PDF**。
- 不依赖：PyMuPDF、pdftotext、Java、ImageMagick。PDF 解析用自带的 `pdfmini.py`（纯标准库）。

## 目录结构（共 9 个文本文件）

```text
SKILL.md                          # 操作规程，Agent 读这个
README.md                         # 本文件：安装、接口、限制
scripts/latex_probe.py            # probe / audit / build 三合一（本 Skill 的主工具）
scripts/pg_contract.py            # 契约 scaffold / verify
scripts/pg_index.py               # 材料 → 带行号的锚点索引
scripts/pg_evidence.py            # 命题 → 原文引文 核验
scripts/pdfmini.py                # 纯标准库 PDF 文本/版式抽取后端
references/latex-diagnostics.md   # 30+ 条：日志原文 → 根因 → 最小修复 → 哪个 code 抓到
examples/minimal_example.md       # 最小调用示例（示意，非正式答案）
```

无 `__init__.py`、无二进制、无符号链接；单文件最大约 100 KB（`pdfmini.py`），总计约 0.2 MB，远低于「50 文件 / 500 KB / 2 MB」限制。

## 快速开始

```sh
# 0) 契约骨架（必填字段一个不漏）
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json

# 1) 材料 → 锚点（.bib 复制成 .txt 才能被索引）
python3 /skills/weekly-skill/scripts/pg_index.py build /app/work/index_src --out /app/work/index.json

# 2) 引擎探测 + 静态审计
python3 /skills/weekly-skill/scripts/latex_probe.py probe --input-dir /input --output-dir /app/work/probe
python3 /skills/weekly-skill/scripts/latex_probe.py audit --input-dir /app/work/src --output-dir /app/work/audit

# 3) （按 audit 修完 src 之后）真编译，产物直接落 /app/output
python3 /skills/weekly-skill/scripts/latex_probe.py build \
    --input-dir /app/work/src --output-dir /app/output --work-dir /app/work/build \
    --engine auto --max-passes 4 --timeout 180

# 4) 双核验
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

## 接口：`latex_probe.py`

三个子命令，参数统一为 `--input-dir / --work-dir / --output-dir`，并接受别名 `--case`（目录，或 `case.json`）与 `--out`（目录，或 `*.json`/`*.md` 报告路径），也可用位置参数给目录。**未知参数不会导致退出**（记进 `ignored_args`），避免评测机多传一个开关就整条命令失败。

| 子命令 | 作用 | 关键参数 | 退出码 |
|---|---|---|---|
| `probe` | 引擎/bib 工具/宏包/中文字体 → JSON | `--timeout`（单次工具调用上限） | 0 |
| `audit` | `.tex/.bib` 静态体检 → JSON + `audit-report.md` | `--fail-on {never,error,warning}`、`--check-installed`、`--max-findings` | 0（默认，写完报告即成功）；加了 `--fail-on` 才按严重度返回 1 |
| `build` | 真引擎多遍编译 → PDF + `build.json` + `build-report.md` + `compile-log.txt` | `--main`、`--engine {auto,pdflatex,xelatex,lualatex,tectonic}`、`--max-passes`、`--timeout`、`--exit-zero` | 0 干净成功 / 3 无引擎 / 4 编译失败 / 5 内部错误 |

`build` 的诚实性保证：

- 引擎不可用 → `status: "engine_unavailable"`、`pdf_created: false`、`pdf_page_count: null`，**磁盘上不会出现任何 `.pdf`**；
- 引擎可用但没产出可解析 PDF → `status: "compile_failed"`，同样不写 PDF；
- 页数从 PDF 字节里数（`object-scan` → `page-tree-count` → `pdfmini` → `pdfinfo`），并与日志 `Output written on ... (N pages)` 交叉核对；
- 编译在 `<output-dir>/_work/src` 的副本上做，`/input` 不被写脏；`manuscript.tex` 是**产出该 PDF 的那份源码**。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`）、`/input/task.md`、实际材料：`.tex` / `.bib` / `.cls` / `.sty` / `.md` / `.txt` / `.pdf` / 目录 |
| 输出 | `/app/output/result.json`（契约字段全覆盖）、`manuscript.tex`、`manuscript.pdf`（仅真编译）、`build-report.md`、`build.json`、`compile-log.txt`、`evidence-check.json`、`contract-check.json` |
| 中间件 | `/app/work/index.json`、`claims.json`、`probe/probe.json`、`audit/audit.json`、`build/_work/src` |

## `status` 三态

| status | 什么时候用 |
|---|---|
| `complete` | 真编译成功 + 实测页数 + audit error 清零 + 引用闭合 |
| `partial` | `.tex` 与修复报告完整，但没有真编译（无引擎/崩溃/超时），或只覆盖部分要求；必须在 `build_instructions` 给安装编译命令 |
| `blocked` | 输入不可用（无 `.tex`、加密/损坏/空文件、与题目无关） |

## 适用范围与已知限制（诚实清单）

- **适合**：单篇或小型多文件 LaTeX 工程；编译错误定位与修复；交叉引用/参考文献闭合；宏包与字体依赖确认；模板迁移后的必填项核对；可复现构建交接。
- **不适合**：需要版面像素级还原的任务；需要 OCR 的扫描件（`pdfmini` 只读文字层，无文字层的页会被标注并要求进 `uncertainty`）；需要编译但容器完全没有引擎的环境（此时只能 `partial`）。
- `pg_index.py` 只索引文本类与 PDF/DOCX/CSV/JSON，`.bib` 需复制成 `.txt` 才能建锚点（`SKILL.md` 第 3 步已内置该做法）。
- MiKTeX 在缺少宏包时 `kpsewhich` 可能长时间不返回：`latex_probe.py` 用带超时的 `Kpse` 包装，3 次超时后停止查询并把结果标 `unverified`（**不等于缺失**）。
- 静态审计是启发式：`package.required` 基于 40+ 条命令→宏包映射，可能漏掉冷门宏包；`label.unused` / `bib.uncited` 只是 info。
- 页数计数优先 `/Type /Page` 对象扫描；对使用对象流（object stream）压缩页树的 PDF 会退到 `/Count`，再退到 `pdfmini`/`pdfinfo`。

## 自测结果（本机真实运行，MiKTeX 25.12 / pdfTeX 4.23 / Windows）

| 用例 | 结果 |
|---|---|
| `probe` | `pdflatex/xelatex/lualatex` found，`recommended_engine=pdflatex`，`cjk_ready=true`（fc-list 有中文字体），`status=ok` |
| `audit`（合成故障稿，埋 6 类真错误） | **9 error**：`ref.undefined` / `cite.undefined` / `label.duplicate` / `text.unescaped_underscore` / `env.unclosed` / `package.required`×3 / `bib.field_missing` |
| `audit`（修复后） | **0 error / 0 warning**（只剩 2 条 `label.unused` info） |
| `build`（修复后） | `status=compiled`，`rc=[0,0,0]`，3 遍收敛，`pdf_page_count=1`（`object-scan`），`bibtex rc=0` |
| `build`（故意致命：`\documentclass{nosuchclassxyz}`） | `status=compile_failed`，`rc=[1,1]`，`pdf_created=false`，磁盘无 PDF |
| `build`（PATH 去掉 TeX，模拟无引擎） | `status=engine_unavailable`，`rc=3`，`pdf_created=false`，`pdf_page_count=null`，**磁盘无 PDF** |
| `pg_contract verify` | `contract: PASS`（8/8 必填字段） |
| `pg_evidence check` | 5/5 claims 全部逐字锚定，0 硬失败 |

## 维护

- 版本 1.0。改 `audit` 的 code 名要同步 `references/latex-diagnostics.md` 的「工具检测」列。
- 改 `build` 的产物名要同步 `SKILL.md` 第 6–7 节与本文档。
- 新增诊断条目请附**引擎真实日志原文**，不要写"可能报错"的臆测文案。
