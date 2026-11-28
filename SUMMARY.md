# Ten Skills, one page each

This repository is the public copy of ten Agent-callable Skills built for the
Bohrium AI Product Challenge (BUCT station, Period 1). Each Skill is a
standard-library Python program with a `SKILL.md`, a fixed CLI contract, its own
self-test and unit tests, and a report produced by actually running it.

Everything below is re-runnable on your machine:

```console
$ git clone https://github.com/blz-buct/buct-bohrium-literature-skills
$ cd buct-bohrium-literature-skills
$ pwsh -File verify.ps1     # Windows (or: bash verify.sh on Linux/macOS)
```

| # | Challenge | Skill | One command | Self-test | Checks in bundle |
|---|---|---|---|---|---|
| 01 | 阅读03 文献翻译 | `xlate-term-lock` | `python3 01-literature-translation/data/xlate.py --self-test` | SELF-TEST OK 40/40 | 31/31 |
| 02 | 写作02 学术语言润色 | `academic-lint` | `python3 02-academic-language-polishing/data/lint.py --self-test` | SELF-TEST OK 33/33 | 29/29 |
| 03 | 写作04 参考文献与引用管理 | `cite-loom` | `python3 03-reference-and-citation/data/refs.py --self-test` | SELF-TEST OK 41/41 | 31/31 |
| 04 | 写作08 引言与相关工作 | `intro-ledger` | `python3 04-introduction-and-related-work/data/ledger.py --self-test` | SELF-TEST OK 43/43 | 25/25 |
| 05 | 写作09 方法与实验章节 | `method-repro` | `python3 05-methods-and-experiments/data/repro.py --self-test` | SELF-TEST OK 65/65 | 24/24 |
| 06 | 阅读10 文献总结与结构化笔记 | `note-anchor` | `python3 06-structured-notes/data/notes.py --self-test` | SELF-TEST OK 72/72 | 26/26 |
| 07 | 写作13 LaTeX 写作与编译 | `latex-preflight` | `python3 07-latex-writing-and-build/data/latex_lint.py --self-test` | SELF-TEST OK 28/28 | 29/29 |
| 08 | 阅读01 文献文档解析 | `paper-parse` | `python3 08-pdf-document-parsing/data/extract.py --self-test` | SELF-TEST OK 21/21 | 22/22 |
| 09 | 阅读14 Nanopublication | `nanopub-builder` | `python3 09-nanopublication/data/nanopub.py --self-test` | SELF-TEST OK 24/24 | 30/30 |
| 10 | 阅读15 文献知识图谱构建 | `lit-kg-builder` | `python3 10-knowledge-graph/data/kg.py --self-test` | SELF-TEST OK 31/31 | 28/28 |

## What each one answers

### 01-literature-translation - 阅读03 文献翻译

- **Skill**: `xlate-term-lock`; entry `data/data/xlate.py`; self-test `SELF-TEST OK 40/40`; 21 unit tests; 31/31 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 01-literature-translation/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 02-academic-language-polishing - 写作02 学术语言润色

- **Skill**: `academic-lint`; entry `data/data/lint.py`; self-test `SELF-TEST OK 33/33`; 21 unit tests; 29/29 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 02-academic-language-polishing/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 03-reference-and-citation - 写作04 参考文献与引用管理

- **Skill**: `cite-loom`; entry `data/data/refs.py`; self-test `SELF-TEST OK 41/41`; 22 unit tests; 31/31 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 03-reference-and-citation/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 04-introduction-and-related-work - 写作08 引言与相关工作

- **Skill**: `intro-ledger`; entry `data/data/ledger.py`; self-test `SELF-TEST OK 43/43`; 16 unit tests; 25/25 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 04-introduction-and-related-work/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 05-methods-and-experiments - 写作09 方法与实验章节

- **Skill**: `method-repro`; entry `data/data/repro.py`; self-test `SELF-TEST OK 65/65`; 17 unit tests; 24/24 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 05-methods-and-experiments/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 06-structured-notes - 阅读10 文献总结与结构化笔记

- **Skill**: `note-anchor`; entry `data/data/notes.py`; self-test `SELF-TEST OK 72/72`; 21 unit tests; 26/26 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 06-structured-notes/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 07-latex-writing-and-build - 写作13 LaTeX 写作与编译

- **Skill**: `latex-preflight`; entry `data/data/latex_lint.py`; self-test `SELF-TEST OK 28/28`; 24 unit tests; 29/29 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 07-latex-writing-and-build/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 08-pdf-document-parsing - 阅读01 文献文档解析

- **Skill**: `paper-parse`; entry `data/data/extract.py`; self-test `SELF-TEST OK 21/21`; 11 unit tests; 22/22 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 08-pdf-document-parsing/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 09-nanopublication - 阅读14 Nanopublication

- **Skill**: `nanopub-builder`; entry `data/data/nanopub.py`; self-test `SELF-TEST OK 24/24`; 24 unit tests; 30/30 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 09-nanopublication/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

### 10-knowledge-graph - 阅读15 文献知识图谱构建

- **Skill**: `lit-kg-builder`; entry `data/data/kg.py`; self-test `SELF-TEST OK 31/31`; 25 unit tests; 28/28 machine checks.
- **Evidence a reviewer can open**: `REPORT.md` (the run's own output),
  `data/SKILL.md` (how to call it), `environment/resources.yaml` (what is bundled),
  `characterization.json` and `arm_manifest.json` (the submission record).
- **Re-run the evaluator contract**: `python3 10-knowledge-graph/src/run_case.py --case /tmp/case.json --out /tmp/result.json`

## What is measured, and what is not

- Measured: section/table/equation/reference counts on 122 real Chinese papers and
  6 English ones; 95 read directly, 26 are pure scans, 1 unreadable;
  the injected-defect ladder D1/D2/D3; `SELF-TEST OK` and unit-test lines; the
  `--timeout`/`--validate` exit codes; the PyMuPDF baseline (median character ratio
  0.87, 33.6x slower) and the `find_tables()` comparison.
- Not claimed: scores on the organiser's hidden cases. Those cases are not
  distributed, and every report says so in its first section.
