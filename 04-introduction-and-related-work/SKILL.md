---
name: intro-ledger
description: 写作08｜引言与相关工作写作
---


# intro-ledger（写作08｜引言与相关工作写作）

challenge: `product-arena-04-4b82ad21`

## 什么时候用
intro-ledger：四段式引言骨架 + 占位引用台账 C1..Cn + 引用一致性检查（无支撑论断、未登记引用、孤儿文献、缺口具体性、贡献证据、元数据 TODO）；三个夹具 0/2/2 个 error，40 项硬检查全过，--self-test 42/42，unittest 16/16；新增 --timeout 墙钟预算、所有产物原子写（同目录临时文件 + os.replace）、schema/result.schema.json + --validate 自校验。

## 怎么调用
```bash
python3 data/ledger.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/ledger.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# intro-ledger

给一段 introduction 素材（主题 + 文献条目 + 论断草稿），一次 CLI 调用得到：可粘贴的四段式骨架（句子是素材原文逐字）、`C1..Cn` 占位引用台账、可执行的缺口清单（每条带 locator 与追问）。它**不写**成品引言，**不补**缺失的年份/会议/文献。

## TL;DR

```bash
python3 data/ledger.py --in data/fixture/case_a.json --out out --json out/result.json --brief
```

| 退出码 | 含义 |
|---|---|
| 0 | 跑完，没有 error 级发现 |
| 1 | 有 error 级发现（四份产物仍然全部写出） |
| 2 | 用法/输入错误，或 `--strict` 门下出现 error/warning |
| 3 | 内部错误（防御性兜底，正常输入不会出现） |

先搭骨架再看素材：`python3 data/ledger.py --scaffold --out draft.json` 打印一行 `scaffold: draft.json (fields=13 todo=11)`。
`--brief` 只多打印一行 JSON（`case_id`/`status`/`counts`/`missing`/`elapsed_ms`）；`--review` 只读打印五维复核与 `review: N/5 PASS`。
Never invent：缺年份/会议/支撑文献时只写 TODO 和追问，绝不代填或臆造。

## 评测时怎么用（Agent 照做）

1. 读 `/input/case.json`（拿 `case_id`、`input` 指向的材料文件、`output_contract.fields`）与同目录 `task.md`；把材料里的文献条目、论断原文、`supports` 引用逐个记下来，后面所有取值只能来自这里。
2. 先搭骨架：`python3 data/ledger.py --scaffold --out draft.json --case /input/case.json`，它只打印一行 `scaffold: draft.json (fields=N todo=M)`，`_todo` 的每一条就是你要用材料回答的一个字段。
3. 跑技能本体：`python3 data/ledger.py --in <材料文件> --out out --json out/result.json --validate --brief`，退出码就是结果里的 `exit_code`。
4. 填 `draft.json`：逐条读 `_todo`，把实测值**照抄**进去（`case_id`/`counts`/覆盖率/`input_sha256` 都来自第 3 步的 `--json`），不要自己重算、不要留空、不要改 `skill`/`version`。
5. 自检：`--validate` 必须打印 `schema: ok`；出现 `error: E_SCHEMA: ...` 就按提示补字段或改类型（`counts` 是七个整数、覆盖率是 number、`findings` 是对象数组），不许删字段绕过去。
6. 复核：`python3 data/ledger.py --review` 必须是 `review: 5/5 PASS`；不到 5/5 就回去修台账、补支撑或修 `where` 定位，别改判据。
7. 交付：用 `python3 src/run_case.py` 把技能跑完并写 `/app/output/result.json`（它读 `/input/case.json`，按 `output_contract.fields` 抽取字段）；这是评测唯一认的产物路径。
8. 报告：如实写 `status` 与 `exit_code`（0↔`ok`、1↔`findings`、2↔`gate`）；材料不够就把字段留在 `missing_fields` 里并写 `status: partial`，不要为了好看改成 `ok`。

## 产物结构

`--json` 写出的就是交付结果的字段来源（14 行）：

```json
{
 "skill": "intro-ledger",
 "version": "1.1.0",
 "case_id": "case_a",
 "status": "ok",
 "strict": false,
 "exit_code": 0,
 "input_sha256": "<64 hex，照抄 --json>",
 "counts": {"literature": 4, "claims": 4, "claims_needing_support": 0,
            "claims_supported": 4, "errors": 0, "warnings": 0, "todos": 0},
 "citation_coverage": 1.0,
 "support_coverage": 1.0,
 "codes": [],
 "findings": [{"code": "VAGUE_GAP", "severity": "error",
               "where": "claims[2] (G1)", "detail": "gap statement is not specific: ..."}],
 "labels": ["C1", "C2", "C3", "C4"]
}
```

最容易写错的四处：

- `status` 与 `exit_code` 必须自洽：`0`↔`ok`、`1`↔`findings`、`2`↔`gate`（只有加 `--strict` 才是 `gate`）。`exit_code` 是整数，不是字符串。
- `labels` 的个数必须等于 `counts.literature`；`codes` 是 findings 里出现过的 code 去重，**不要**把 severity 或 detail 塞进去。
- `citation_coverage`/`support_coverage` 是 number（不加引号），保留 4 位小数；分母为 0 时写 `0`。
- `findings[].where` 必须写成材料里的定位 `claims[i] (id)` 或 `literature[i] (id)`，空字符串等于没定位；`MISSING_METADATA` 还要带 `field` 与 `question`。

### findings 的 code（术语表，只有这七个）

| code | 级别 | 含义 | 定位写法 |
|---|---|---|---|
| `UNSUPPORTED_CLAIM` | error | background/related/gap 论断没有任何已登记引用支撑 | `claims[i] (B2)` |
| `UNREGISTERED_CITATION` | error | 论断引用了台账里不存在的标号 | `claims[i] (B1)` |
| `VAGUE_GAP` | error | 缺口陈述不具体（少于 25 词、含"many studies/still a gap"这类空泛量词、或没点出任何具体维度） | `claims[i] (G1)` |
| `CONTRIBUTION_WITHOUT_EVIDENCE` | error | 贡献句没有可指认证据（表号/图号/统计量） | `claims[i] (D1)` |
| `ORPHAN_LITERATURE` | warning | 登记了但没有任何论断引用的文献 | `literature[i] (L3)` |
| `MISSING_METADATA` | todo | 标题/作者/年份/会议任一缺失；写成 TODO + 追问，不代填 | `literature[i] (L2)` |
| `UNKNOWN_ROLE` | error | role 不在 `background/related/gap/contribution` 四类里 | `claims[i] (Bx)` |

## 质量红线

- 每一条 claim 都必须带 locator：材料里的 `claims[i] (id)` / `literature[i] (id)`，没有 locator 的发现等于没写。
- 数字一律逐字照抄实测值（`counts`、两个覆盖率、`exit_code`、`input_sha256`），不四舍五入、不估算、不"大概齐"。
- 材料里没有的东西写 `TODO` / `missing` 并给追问；**绝不**用常识或训练记忆补年份、会议、作者。
- 术语锁死在本 skill 的术语表：七个 code、四个 role、两个覆盖率，不许自创 `MISSING_REF` 之类的名字。
- 不许编造引用、作者、DOI、页码或"被测文献结论"；`supports` 只能引用材料里真实出现的 id 或 `C1..Cn` 标号。

## 缺材料怎么办

材料只给了一部分时，先跑技能再判断缺什么：把缺的写进产物而不是脑补——`MISSING_METADATA` 写成 `todo` + `field` + `question`，论断没支撑就留 `UNSUPPORTED_CLAIM`，然后在交付结果里如实写 `status: partial` 与 `missing_fields`。少写几个字段但仍可核验，永远好过写满却全是编的：`partial` 是诚实的完成度，臆造是零分。

## 退出码

| 退出码 | 含义 |
|---|---|
| 0 | 干净：没有 error 级发现，产物齐全 |
| 1 | 有 error 级发现，产物照写，需要回去修 |
| 2 | 用法/输入错误（缺失、空文件、目录、超 5MB、非法 JSON、非 UTF-8/GBK、超时、`E_SCHEMA`），不写产物 |
| 3 | 内部错误（防御性兜底，正常输入不会出现） |

每个码一个真实例子：

- `0`：`python3 data/ledger.py --in data/fixture/case_a.json --out out --json out/result.json` → stdout 首行 `case_a: 4 literature, 4 claims, 0 errors, 0 warnings, 0 todos`，退出 0。
- `1`：同一条命令换成 `data/fixture/case_b.json` → 逐个打印 `[error] UNSUPPORTED_CLAIM claims[2] (G1) ...` 之类的行，退出 1，四份产物仍然写出。
- `2`：`python3 data/ledger.py --in nope.json --out out` → stderr 一行 `error: missing_input: case JSON not found: ...`，退出 2；`--timeout 0.001` 超出预算则是 `error: E_TIMEOUT: exceeded 0.001s`，同样退出 2。
- `3`：仅防御性兜底，例如目标目录不可写导致 `OSError` 时 stderr 一行 `error: internal_error: OSError: ...`，退出 3（正常输入不会走到这里）。

## 输入

一个 case JSON 文件（schema 见 `data/fixture/case_*.json`）：

```json
{
  "case_id": "case_a",
  "topic": "...",
  "venue": "FIXTURE-VENUE-A",
  "language": "en",
  "literature": [{"id": "L1", "title": "...", "authors": "...", "year": 2021,
                  "venue": "...", "kind": "method|baseline|dataset|survey"}],
  "claims": [{"id": "B1", "role": "background|related|gap|contribution",
              "text": "作者自己的论断原文", "supports": ["L1", "C2"],
              "evidence": "只有 contribution 需要：表号/图号/统计量"}]
}
```

- `supports` 里可以写文献 id（`L1`）或占位标号（`C1`）。写 `C9` 而台账只有 `C1..C4` 时，报 `UNREGISTERED_CITATION`。
- `role` 决定句子进入哪一段：`background`→1，`related`→2，`gap`→3，`contribution`→4。
- 台账标号按 `literature` 顺序生成 `C1..Cn`，与真实文献顺序无关，仅是占位。

## 输出

| 文件 | 内容 |
|---|---|
| `out/intro_<case>.md` | 四段式骨架（句子是 claim 原文逐字），`[Cn]` 占位标号，缺口具体性判定，台账表，TODO 清单 |
| `out/ledger_<case>.json` | `entries[]`（label / lit_id / title / authors / year / venue / cited_by / missing_fields）与 `labels` 顺序 |
| `out/gap_<case>.json` | `counts`、`citation_coverage`、`support_coverage`、`codes`、`findings[]`（含 `where` 定位） |
| `out/gap_<case>.md` | 人读版差距报告（信号表 + 发现表） |

覆盖率：`citation_coverage` = 被至少引用一次的文献 / 全部文献；`support_coverage` = 有支撑的 needing 论断 / 需要支撑的论断（contribution 不计入 needing，它要证据而不是引用）。

## 边界

- 缺口"具体性"是规则判定（≥25 词、无空泛量词、点出具体维度），不是语义理解；规则可见于 `data/ledger.py` 的 `VAGUE_RE`/`CONCRETE_RE`，可改但需同步改夹具。
- 骨架里的句子全部来自输入；本工具不写过渡句，也不做文献综述的归纳。
- 夹具中的文献条目以 `FIXTURE-` 开头：它们是虚构条目，不是真实论文；三个 case 也不是真实投稿。
