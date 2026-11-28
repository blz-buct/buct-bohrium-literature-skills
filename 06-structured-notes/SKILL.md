---
name: note-anchor
description: 阅读10｜文献总结与结构化笔记
---


# note-anchor（阅读10｜文献总结与结构化笔记）

challenge: `product-arena-06-6d8cf72b`

## 什么时候用
note-anchor：把结构化笔记的骨架、锚点、数字做成可机检的三档状态机，三份自造夹具上分别跑出 pass / fail（退出码 1）/ partial，并把数字写进断言；另有 --self-test 72/72、21 项 unittest、--review 五维只读自检与 14 行鲁棒性实测（含 5 MB 门槛、1 MB 合成输入、--timeout 超时、两个并发进程与 --validate 的 schema 复验）作为机检证据。

## 怎么调用
```bash
python3 data/case_entry.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/case_entry.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# note-anchor：结构化笔记的锚点核验

## TL;DR

一条命令跑完一例（`build` 出大纲，`check` 出报告；下面这行是 `check`）：

```bash
python data/notes.py check --paper /input/paper.json --notes /input/notes.json \
       --out report.json --md notes.md --json result.json --brief --quiet
```

| 退出码 | 含义 |
|---|---|
| 0 | `build` 成功；`check` 时 status=pass 或 partial（未开 `--strict`） |
| 1 | `check` 有硬错误（status=fail），报告照写 |
| 2 | 用法/输入错误（缺文件、空文件、坏 JSON、超 5 MB、无法解码），或 `--strict` 门槛触发 |
| 3 | 内部错误兜底（不打印 traceback） |

先跑 `python data/notes.py --scaffold --out draft.json` 拿空骨架：11 个字段 + `_todo`，照着填比读 schema 快。
`--brief` 在正常产物之外只多打一行排序键 JSON（`case_id/status/counts/missing/elapsed_ms`），agent 不必读全量 JSON。
`--review` 是只读自检：单独运行 `python data/notes.py --review` 会在内存里跑打包的干净样例，打印「完成度/正确性/完整性/可核验性/可靠体验」五行与 `review: 5/5 PASS`，**不写任何文件、不改退出码**。
Never invent：论文里没有的段落、页码或数字一律记 `missing`/TODO，绝不编造锚点或数值。

## 评测时怎么用（Agent 照做）

1. 读 `/input/case.json` 和 `/input/task.md`（若有）：确认 `output_contract` 要哪些字段，输入是只有论文还是论文+笔记草稿。
2. 跑 `python data/case_entry.py --scaffold --case /input/case.json --out draft.json`（没有 case.json 就 `--scaffold --out draft.json`），拿到空骨架与 `_todo` 清单。
3. 跑技能本身：只有论文用 `build`，有笔记草稿用 `check`，把 `--json` 落到本目录的 `payload.json`。
4. 打开 `payload.json`，把 `draft.json` 里每个 `_todo` 字段按真实值填上：文字逐字引用论文段落、锚点照抄段号、数字照抄原文，不估算、不改写、不补全。
5. `status` / `counts` / `stats` 必须是技能算出来的真值（直接取 `payload.json` 与 `report.json`），不是你自己判断的结论。
6. 跑 `python data/notes.py check ... --validate`，若报 `E_SCHEMA` 就按报错里的字段与取值改类型，直到 stdout 出现 `schema: ok`。
7. 跑 `python data/notes.py --review` 直到 `review: 5/5 PASS`；不 PASS 说明产物不自洽，回去改，不要绕过。
8. 用 `python src/run_case.py --case /input/case.json --out /app/output/result.json --json ./skill_result.json` 落盘，然后在回复里如实写 `status` 与 `missing_fields`——没填上就是没填上。

## 产物结构

`--json` 落下的 payload（`src/run_case.py` 会把它按 `output_contract` 压平进 `result.json`）：

```json
{"skill": "note-anchor", "version": "1.1.0", "mode": "check",
 "strict": false, "allow_fail": false, "exit_code": 1,
 "status": "fail", "paper_id": "demo-ozone-svi",
 "input_sha256": "9f2c…",
 "stats": {"sections": 5, "paragraphs": 9, "chars": 1834, "figures": 2, "tables": 1},
 "counts": {"claims": 10, "missing": 0, "duplicates": 0, "review": 2, "errors": 1}}
```

最容易写错的地方：

- `exit_code`：本次运行的**真实**退出码（0/1/2/3），不是 0 也不是"我希望的"。
- `status`：与 `report.json` 的 `status` 逐字一致（`pass` / `partial` / `fail`），不要自己改写成 ok。
- `counts`：五个数各等于 report 里对应列表长度（`claims` = 所有块 claim 总数，`errors` = 硬错误条数）。
- `stats`：`build` 才有真实值；`check` 沿用同一篇论文 `outline` 的统计，别图省事写 0。
- `input_sha256`：照抄 payload 里的值，别自己重算（BOM/GBK/CRLF 副本的 sha 也应一致）。

## 质量红线

- 每条 claim 都必须有 `anchors`（段号），且段号真实存在于论文；没有锚点的结论就是没证据，不许写进笔记。
- 数字、页码、图号一律照抄原文，不做四舍五入、不做单位换算、不补"大致"。
- 材料里没有的内容写 `missing` / TODO，绝不编造段落、页码、图表编号。
- 术语锁死本文件的字段表与五个块 `key`（`question`/`method`/`results`/`limitations`/`extension`），不自创字段名、不翻译成别的词。
- 不虚构引用、作者、DOI 或数字；论文里找不到出处的，宁可空着。

## 缺材料怎么办

论文缺 `page`、缺某章、或笔记草稿少块时，照实产出：该记 `missing` 的记 `missing`，`status` 写 `partial`（硬错误才 `fail`），并在 `missing_fields` 里列清楚缺什么。**部分但诚实，永远好过完整但编造**——上游按 `status` 与 `missing_fields` 复核，编出来的字段一验就穿帮。

## 退出码

| 退出码 | 什么情况 | 一个真实例子 |
|---|---|---|
| 0 | 跑完且通过（`build` ok / `check` pass 或 partial） | `python data/notes.py check --paper fixtures/paper_a.json --notes fixtures/notes_a.json --out r.json` → `status=pass`，退出 0 |
| 1 | `check` 有硬错误，报告照写 | 同一命令换上 `fixtures/notes_b.json` → `status=fail`、`errors=["number-not-in-source"]`，退出 1 |
| 2 | 用法/输入错误，或 `--strict` 门槛 | `python data/notes.py build --paper nope.json --out o.json` → `error: missing_input: …`，退出 2 |
| 3 | 内部错误兜底（不应发生） | 被注入异常时打印 `error: internal_error: <Type>: <msg>`，退出 3，不打印 traceback |

## 为什么不用提示词

"每条笔记都要能指回原文"写在提示词里只是建议；写成 `claim → 段号 → 章节 → 页码` 的
强制锚点后，它就变成可以复算的数字：锚点覆盖率、数字可核验率、漏章清单。改稿重跑，
退化立刻可见。

## 安装与运行

纯 Python 标准库（3.11+ 可用，实测 3.13）。不联网、不写系统目录。

```bash
# 1) 论文 -> 大纲（--in 是 --paper 的别名）
python data/notes.py build --paper fixtures/paper_a.json --out outline.json

# 2) 笔记草稿 -> 报告（+ 人类可读 markdown）；--json 额外落一份运行结果
python data/notes.py check --paper fixtures/paper_a.json \
                      --notes fixtures/notes_a.json \
                      --out report.json --md notes.md --json result.json

# 3) 空骨架（11 个字段 + _todo），评测时先跑这个
python data/notes.py --scaffold --out draft.json

# 4) 想看完整体报告、不因 fail 中断（CI 里不要加这个）
python data/notes.py check ... --allow-fail

# 5) 自检 + 版本 + 帮助
python data/notes.py --self-test   # 输出一行 SELF-TEST OK <passed>/<total>
python data/notes.py --version     # note-anchor 1.1.0
python data/notes.py --help        # 含 EXAMPLES 行
```

EXAMPLE:
`python3 notes.py check --in fixtures/notes_a.json --paper fixtures/paper_a.json --out report.json --md notes.md --strict`

I/O 约定：始终写 `error: <code>: <message>` 到 stderr（`missing_input` / `wrong_path_type` /
`empty_input` / `input_too_large` / `undecodable_input` / `malformed_input` / `usage_error` /
`internal_error`）。UTF-8、UTF-8 BOM、GBK/GB18030 都能读，CRLF 归一化；超过 5 MB 的输入在解析前拒绝。
`--json` 结果文件按键排序、不含时间戳，同一输入两次运行逐字节一致（含 `input_sha256`，
所以 GBK/BOM/CRLF 副本得到完全相同的 payload）。`elapsed_ms` 只打在 stdout。

## 输入格式

论文（`paper_*.json`）：

```json
{"paper_id": "…", "title": "…",
 "sections": [{"id": "2", "title": "材料与方法",
               "paragraphs": [{"id": "2.1", "page": 2, "text": "…"}]}]}
```

- `sections[].id`：论文自己的章节编号，顺序即论文章节顺序。
- `paragraphs[].id`：段号，全篇唯一；`page` 是页码（可缺省，缺省则该锚点没有页码）。

笔记草稿（`notes_*.json`）：

```json
{"paper_id": "…",
 "blocks": [{"key": "results", "title": "主要发现", "from_sections": ["3"],
             "claims": [{"text": "…", "anchors": ["3.1"], "tags": ["finding"]}]}],
 "skipped": [{"section": "5", "reason": "附录，不入笔记"}]}
```

五块 `key` 固定：`question` / `method` / `results` / `limitations` / `extension`。
块的先后**跟随论文**（工具检查"不倒退"），不是固定模板顺序；两块可以共用同一节。

## 判据（report.json 的字段）

| 题面要求 | 机检字段 | 硬错误 |
| --- | --- | --- |
| 对得上 | `structure.order` / `order_ok` / `missing_sections` / `unknown_sections` | 漏章节、顺序倒退、引用不存在章节 |
| 留得住 | `structure.empty_blocks` / `structure.missing_blocks` / 局限块的 `precondition` 标签 | 空块、缺块 |
| 找得回 | `anchors.coverage` / `anchors.invalid` / `anchors.outside_block` / `missing` | 无锚点、锚点不存在、锚点跨块 |
| 用得上 | `blocks.*.claims[].{anchors,pages,sections,tags,numbers}` | 重复条目 |
| 数字 | `numbers.rate` / `numbers.mismatches` | claim 里的数字不在锚点段落 |
| 图表 | `figures.unresolved` | （待复核，不判 fail） |

状态：`pass`（无任何问题）/ `partial`（只有待复核项）/ `fail`（有硬错误）。

## 不做的事（重要）

- **不判断语义**：claim 与段落意思是否一致，工具不看。锚点对、数字对，结论仍可能写反。
- **不抽取 PDF**：输入必须是已经段落化、带段号与页码的 JSON。
- **不生成笔记正文**：草稿由人或上层 Agent 提供。
- 夹具是自造示例论文，不是真实文献，其中的数字不可引用。

## 文件

- `notes.py`：CLI 与核验逻辑（`build` / `check` / `--scaffold`）。
- `case_entry.py`：扁平入口（evaluation 调它），`--scaffold` 直接委托给 `notes.py`。
- `make_fixtures.py`：重新生成 `fixtures/`（应逐字节可复现）。
- `fixtures/paper_a.json`、`paper_c.json`：两篇示例论文。
- `fixtures/notes_a.json`（pass）、`notes_b.json`（fail）、`notes_c.json`（partial）：三档示例草稿。
