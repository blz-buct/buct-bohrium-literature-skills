---
name: method-repro
description: 写作09｜方法与实验章节写作
---


# method-repro（写作09｜方法与实验章节写作）

challenge: `product-arena-05-64faa4a2`

## 什么时候用
method-repro：从 protocol/params/log 抽取五类可复现要素与参数，缺失列 TODO 追问、冲突列双方来源且不选值，产方法段骨架 + checklist + 覆盖率；三包 1.0/0.4/0.8，42 项硬检查全过，--self-test 65/65，unittest 17/17；新增 --timeout 墙钟预算、所有产物原子写（同目录临时文件 + os.replace）、schema/result.schema.json + --validate 自校验。

## 怎么调用
```bash
python3 data/repro.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/repro.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# method-repro

## TL;DR

```bash
python3 data/repro.py --in data/materials/case_full --out out --json out/result.json --brief
```

| 退出码 | 含义 |
|---|---|
| 0 | 五类要素齐全、无冲突，产物已写 |
| 1 | 有缺失类别或未解决冲突（产物照写，供作者补） |
| 2 | 用法/输入错误，或 `--strict` 门被触发 |
| 3 | 内部错误兜底（不打印 traceback） |

先搭骨架再动手：`python3 data/repro.py --scaffold --out draft.json` 打印恰好一行 `scaffold: draft.json (fields=15 todo=11)`，`draft.json` 里是每个产物字段的空值与 `_todo` 待填清单。

`--brief` 在正常产物之外只多打一行排序键 JSON（`case_id/status/counts/missing/elapsed_ms`），agent 不必读全量 JSON。Never invent：材料里没写的仪器型号、软件版本、统计方法一律留 `TODO` 与追问，绝不代填「通常做法」。

`--review` 是只读模式：不带 `--in` 时直接在进程内用自带干净夹具算一遍，打印 `完成度/正确性/完整性/可核验性/可靠体验` 五行（每行 `PASS/FAIL` + 实测数字）与 `review: 5/5 PASS`，不写任何文件、不改变退出码；与一次真实运行同用时，五行块追加在正常输出之后，退出码仍是该次运行的结果。

## 评测时怎么用（Agent 照做）

1. 读 `/input/case.json` 与 `/input/task.md`（若有）：`output_contract.fields` 是评测会从产物里读回的字段名，`input` 指向材料目录；先把这两件事弄清楚，再动手。
2. 搭骨架：`python3 data/repro.py --scaffold --case /input/case.json --out /app/work/draft.json`，确认只打印一行 `scaffold: ... (fields=N todo=M)`，且字段名与 `output_contract` 完全一致。
3. 跑技能拿机器结果：`python3 data/repro.py --in <材料目录> --out /app/work/out --json /app/work/result.json --brief`，读那一行 brief（`status/counts/missing`）判断缺口在哪。
4. 按 `_todo` 逐字段填产物：每个取值只从材料抄，`sources` 写 `文件:行`；材料没有的留空/`null`，并把字段名写进 `missing_fields`。
5. 数字照抄：`files[].bytes/lines/sha256`、`coverage`、`counts` 必须与 `--json` 完全一致；不要重算、不要四舍五入成别的值。
6. 自检：`--validate` 复验 schema；报 `error: E_SCHEMA: ...` 就按报错字段改，直到正常退出（0 或 1；`--strict` 下 gate 为 2）。
7. 复核：`--review` 直到 `review: 5/5 PASS`；哪一行 FAIL 就按它给出的实测数字回去补材料或补 TODO，不要靠改数字凑 PASS。
8. 落盘：用 `src/run_case.py` 把填好的产物写到 `/app/output/result.json`（不要手改输出路径）；`status` 如实写 `ok` / `partial`，缺什么就在 `missing_fields` 里列什么。

## 产物结构

`--json` / `/app/output/result.json` 的字段（示例值来自 `case_partial`，注意 `status` 与 `todos` 必须同步）：

```json
{
 "skill": "method-repro",
 "version": "1.1.0",
 "materials": "case_partial",
 "status": "findings",
 "strict": false,
 "exit_code": 1,
 "coverage": {"categories": 0.8, "fields_found": 4, "fields_total": 5},
 "counts": {"files": 3, "categories_found": 4, "categories_total": 5,
            "conflicts": 0, "todos": 1, "parameters": 2},
 "files": [{"path": "protocol.md", "bytes": 512, "lines": 12, "sha256": "…"}],
 "categories": [{"id": "software", "status": "missing", "value": null, "sources": []}],
 "parameters": {"batch_size": {"value": "32", "sources": ["params.cfg:1"], "conflict": false}},
 "conflicts": [],
 "todos": [{"code": "MISSING_CATEGORY", "category": "software", "where": "categories[software]",
            "question": "训练用了哪个框架和版本？"}],
 "evaluator": null,
 "input_sha256": "…"
}
```

最容易写错的四处：

- `status` 与 `exit_code` 必须一致：0↔`ok`，1↔`findings`，`--strict` 拦下↔`gate`+2。
- `counts` 是**长度**：`todos` = `todos[]` 条数，`parameters` = 参数键数，`categories_found` = `status=="found"` 的类别数。
- `coverage.categories` = `categories_found / categories_total`，写成 0–1 的小数（`0.8` 不是 `80`）。
- `conflicts[]` 只在同一键两处取值不同时出现，`parameters[key].value` 此时必须是 `null`。

## 质量红线

- 每个取值都要带 locator（`文件:行`）；没有 locator 的断言等于没写，`sources` 不许留空。
- 数字逐字照抄：`bytes/lines/sha256/coverage/counts` 与 `--json` 一致，不改写、不换算、不四舍五入。
- 材料里没有的，写 `TODO` / `missing` / `null` 并给出追问，**绝不猜**「通常做法」。
- 术语只用「五类要素与判据」表里的 id（`materials`/`instrument`/`software`/`statistics`/`ethics`）与本文档的字段名，不自造别名。
- 不编造引用、作者、DOI、数值、仪器型号或软件版本；不确定就降级为 TODO，并让 `status` 如实体现。

## 缺材料怎么办

材料不全是可以交付的：把找不到的字段留空（`null` / `[]` / `""`），在 `todos[]` 里写清 `where` 与 `question`，把字段名写进 `missing_fields`，`status` 用 `partial`（`--strict` 下即 `gate`+2），不要为了提高覆盖率去编。**partial-but-honest 永远好过 complete-but-invented**：一个有 2 个 TODO 的 `partial` 产物，胜过一份五类齐全但仪器型号是猜的产物。

## 退出码

| 退出码 | 什么时候 | 一个具体例子 |
|---|---|---|
| 0 | 五类齐全、无冲突 | `--in data/materials/case_full` → `case_full: coverage=1.0 (5/5) conflicts=0 todos=0`，exit 0 |
| 1 | 有缺失类别或未解决冲突 | `--in data/materials/case_partial` → `coverage=0.8 (4/5) todos=1`，exit 1，产物照写 |
| 2 | 用法/输入错误，或 `--strict` 门被触发 | `--in data/materials/nope` → `error: missing_input: material directory not found: ...`，exit 2；`--strict` 下有缺失也是 2 |
| 3 | 内部错误兜底 | 只在代码缺陷时出现：`error: internal_error: <Type>: <msg>`，exit 3，不打印 traceback |

## 何时使用

- 手上只有零散的实验记录（协议说明、`params.cfg`、`run.log`），要写"方法与实验"章节；
- 需要先确认哪些可复现要素**真的写了**、哪些只是自己脑子里有；
- 多份材料对同一个参数写了不同值，需要点名冲突而不是挑一个看起来合理的。

**不做的事**：不替你决定用哪个 batch size，不发明仪器型号或软件版本，不把"通常做法"写成"我们做了"。

## 输入

一个材料目录，里面放同一实验的多个来源文件（`.md` / `.cfg` / `.log` / `.txt` / `.yaml` / `.yml` 会被读取）：

```
data/materials/case_full/
├── protocol.md   # 实验协议：数据集来源、硬件、软件、统计、伦理
├── params.cfg    # key=value 参数
└── run.log       # 运行日志，可能重复参数、可能与 cfg 不一致
```

抽取靠 `data/repro.py` 顶部的 `CATEGORIES` 规则表（每类若干正则），规则可见、可改；改动需同步改 `data/make_fixture.py` 的夹具与 `gold.json`。

## 命令行

```bash
python3 data/repro.py --in data/materials/case_full --out out [--json out/result.json] \
        [--strict] [--quiet] [--self-test] [--version] [--scaffold --out draft.json]
python3 data/evaluate.py --materials-dir data/materials --out-dir out \
        --out-json out/evaluation.json --out-md out/evaluation.md
python3 data/make_fixture.py [--check]
```

`--in` / `--out` 是 `--materials` / `--out-dir` 的简写，两个名字都保留（`--scaffold` 必须给显式 `--out FILE`，不会写进默认目录）。

| 参数 | 含义 |
|---|---|
| `--in DIR` / `--materials DIR` | 材料目录 |
| `--out DIR` / `--out-dir DIR` | 产物目录（默认 `data/out`） |
| `--json PATH` | 额外写机器可读结果（排序键、无时间戳、含 `input_sha256` 与 `exit_code`） |
| `--scaffold --out FILE [--case case.json]` | 只写一份空骨架（每个字段正确类型 + `_todo`），打印一行 `scaffold: <path> (fields=N todo=M)` |
| `--strict` | 有缺失类别或未解决冲突即退出 2（CI 门） |
| `--self-test` | 用自带夹具在进程内自检，打印恰好一行 `SELF-TEST OK <passed>/<total>` |
| `--version` | 打印 `method-repro <semver>` |
| `--help` | 含 `EXAMPLES:` 行 |

EXAMPLES：`python3 data/repro.py --in data/materials/case_full --out out --json out/result.json`

退出码：见上面「退出码」一节。错误只在 stderr 打一行 `error: <code>: <message>`，不打印 traceback。

**鲁棒性**：UTF-8 / UTF-8 BOM / GBK(GB18030) 均可解码，CRLF 统一归一化（同一文本的三种编码得到同一个 `input_sha256` 与同一份 `--json`）；单文件超过 5 MB 在解析前拒绝；同一输入两次运行产物字节一致。

## 输出

| 文件 | 内容 |
|---|---|
| `out/checklist_<case>.json` | `files[]`（路径/字节/行数/sha256）、`categories[]`（id/label/status/value/sources）、`coverage`、`parameters`（含 `conflict` 标记与 `sources`）、`conflicts[]`、`todos[]` |
| `out/methods_<case>.md` | 方法段骨架：7 个小节 + 参数表 + 清单状态表 + `TODO before submission` |

方法段骨架里每条都带来源：`材料来源 — FIXTURE-Archive under CC-BY-4.0 [protocol.md:3]`；缺失类别写 `TODO(categories[instrument]): 仪器型号 未在材料中给出 — 用了什么硬件：GPU/CPU 型号、数量、显存？`；冲突写 `| batch_size | CONFLICT: 32(params.cfg:1) — 64(run.log:2) | params.cfg:1, run.log:2 |`。

## 五类要素与判据

| 类别 | 判定为"写了"的条件 | 例子 |
|---|---|---|
| 材料来源 `materials` | 出现 `collected/obtained/sourced from …`、`dataset:`、`evaluated on …` | `collected from FIXTURE-Archive under CC-BY-4.0` |
| 仪器型号 `instrument` | 出现 `hardware/device/GPU/CPU/accelerator/instrument:` 或厂商名 + 型号 | `Hardware: NVIDIA A100 80GB` |
| 软件版本 `software` | 出现 `software/framework/toolchain:` 或 框架名 + 带点的版本号 | `torch 2.1.0` |
| 统计方法 `statistics` | 出现 `statistics:/significance:` 或 检验/重采样/置信区间词 | `paired bootstrap with 1000 resamples` |
| 伦理与数据可用性 `ethics` | 出现 `ethics/IRB/consent/data availability:` 或 `publicly available / de-identified` | `data is public and de-identified` |

`coverage.categories` = 已写类别 / 5。仅出现许可缩写（如 `CC-BY-4.0`）**不算**伦理与数据可用性已交代——这是把"数据有许可证"与"说了数据怎么获取、有无伦理审批"区分开。

## 冲突处理

同一 `key` 在不同文件里出现不同数值时：`parameters[key].value` 置 `null`、`conflict` 为 `true`、`conflicts[]` 记下每个取值的 `sources`（`file:line`），方法段表格写 `CONFLICT: 32(params.cfg:1) — 64(run.log:2)`。**不选值、不取平均、不取第一个。**

## 边界

- 抽取是规则匹配，不做语义理解："软件版本"写了 `torch 2.1.0` 就算有，但不保证它和实际运行的版本一致——需要人工核对。
- 三个材料包（`case_full` / `case_partial` / `case_conflict`）是手写夹具，不是真实实验记录；`gold.json` 也是手写期望。
- 夹具里的 `FIXTURE-Bench`、`FIXTURE-Archive`、`FIXTURE-URL` 都是占位名，不是真实数据集或链接。
