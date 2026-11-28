# Reviewer checklist — 参赛指南 4.1 逐条对照 / line by line

《北化分站赛 第一期参赛指南》4.1 列出的交付要求，逐条对应到本仓库的文件。
The submission requirements in the organiser's handbook (§4.1), each mapped to
a path in this repository. Nothing here needs an LLM: every claim is produced
by running the code.

| 指南要求 (handbook §4.1) | 本仓库对应物 (where it lives) | 复核方式 (how to verify) |
|---|---|---|
| Skill 本体：`SKILL.md` 含有效 `name`/`description` YAML 元信息 | `<skill>/SKILL.md`（根，YAML frontmatter + 调用行）与 `<skill>/data/SKILL.md`（完整手册） | `head -3 <skill>/SKILL.md` |
| 必要资源：实际使用的脚本、配置、模板或词表 | `<skill>/data/*.py`、`data/*.json`、`data/schema/result.schema.json` | `bash verify.sh` 会逐个跑 |
| 路径、依赖版本、安装方式明确 | `requirements.txt`（`# stdlib only`）、`environment/resources.yaml`（逐文件相对路径） | `cat <skill>/environment/resources.yaml` |
| 使用说明：调用方法、适用范围、限制、失败处理 | `SKILL.md` 六节（TL;DR / 评测时怎么用 / 产物结构 / 质量红线 / 缺材料怎么办 / 退出码）+ `REPORT.md` | 打开 `SUMMARY.md` 两分钟版 |
| 最小示例：输入、调用、示意输出，且标明是示例 | 各 `REPORT.md` 的“最小示例”一节，输出标注为示意 | grep -n "示例" `<skill>/REPORT.md` |
| 不附预制正式答案 | 夹具为自造并在报告首节声明；隐藏案例不猜测，统一记 `missing` | `grep -n "自造" <skill>/REPORT.md` |
| 保留真实 Agent 会话日志 | 提交包内 `trace/trace.jsonl`（7 步，worker 校验通过）；仓库不重复存放 | 见提交记录 Attempt ID |
| 资源 ≤50 个文本文件 / 单文件 ≤500 KB / 总量 ≤2 MB / 无软链 | `data/` 实测最大 15 文件、557 KB 总量、单文件 193 KB | `du -sh <skill>/data` |

## 十个 Skill 一览 / the ten skills

| # | 题目 | CLI (相对本仓库) | Skill 名 | 自检行 |
|---|---|---|---|---|
| 01 | 阅读03 文献翻译 | `01-literature-translation/data/xlate.py` | xlate-term-lock | SELF-TEST OK 40/40 |
| 02 | 写作02 学术语言润色 | `02-academic-language-polishing/data/lint.py` | academic-lint | SELF-TEST OK 33/33 |
| 03 | 写作04 参考文献与引用管理 | `03-reference-and-citation/data/refs.py` | cite-loom | SELF-TEST OK 41/41 |
| 04 | 写作08 引言与相关工作 | `04-introduction-and-related-work/data/ledger.py` | intro-ledger | SELF-TEST OK 43/43 |
| 05 | 写作09 方法与实验章节 | `05-methods-and-experiments/data/repro.py` | method-repro | SELF-TEST OK 65/65 |
| 06 | 阅读10 文献总结与结构化笔记 | `06-structured-notes/data/notes.py` | note-anchor | SELF-TEST OK 72/72 |
| 07 | 写作13 LaTeX 写作与编译 | `07-latex-writing-and-build/data/latex_lint.py` | latex-preflight | SELF-TEST OK 28/28 |
| 08 | 阅读01 文献文档解析 | `08-pdf-document-parsing/data/extract.py` | paper-parse | SELF-TEST OK 21/21 |
| 09 | 阅读14 Nanopublication | `09-nanopublication/data/nanopub.py` | nanopub-builder | SELF-TEST OK 24/24 |
| 10 | 阅读15 文献知识图谱构建 | `10-knowledge-graph/data/kg.py` | lit-kg-builder | SELF-TEST OK 31/31 |

## 三个命令复核 / three commands

```bash
bash verify.sh                        # 十个自检 + 十套单测
python3 08-pdf-document-parsing/data/extract.py --pdf benchmark/case01.pdf --out /tmp/c1.json
python3 08-pdf-document-parsing/src/run_case.py --case /tmp/case.json --out /tmp/result.json --budget 60
```

每份提交另有 `results/rubric.json`（八行，权重合计 100）与 `results/contract.json`
（`/input/case.json` → `/app/output/result.json` 的对接证据），构建时断言，不能漂移。
