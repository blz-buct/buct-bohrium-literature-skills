---
name: xlate-term-lock
description: 阅读03｜文献翻译
---


# xlate-term-lock（阅读03｜文献翻译）

challenge: `product-arena-01-5a9928c1`

## 什么时候用
xlate-term-lock：标准库实现的文献翻译核验 Skill，把术语锁定（按出现次数）、段号对齐（漏译/重复/乱序）、数字与单位（万/亿/million 归一）、引用与公式编号、关系词提示做成可机检数字，并输出双语对照与待人工确认清单；三个合成夹具上运行并断言。

## 怎么调用
```bash
python3 data/xlate.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/xlate.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# xlate-term-lock

## TL;DR

一条命令拿到机检报告（在 Skill 根目录执行；若当前目录就是 `data/`，把 `data/` 前缀去掉）：

```bash
python3 data/xlate.py --in /input/case.json --out /app/output/result.json --json /app/output/result.json --brief
```

省略子命令即 `check`；`--brief` 只额外打印一行可解析 JSON（`case_id/status/counts/missing/elapsed_ms`）。
不确定要交付什么结构时，先跑 `python3 data/xlate.py --scaffold --out /app/work/draft.json`。

| 退出码 | 含义 |
|---|---|
| `0` | `status=pass` 或 `partial`：机检通过（`partial` = 仍有 `manual_confirm` 待人工确认） |
| `1` | `status=fail`：漏译 / 重复 / 术语漂移 / 数字或引用丢失（`--allow-fail` 可压回 0） |
| `2` | 输入或用法错误：stderr 为 `error: <code>: <message>` |
| `3` | 内部异常（防御分支，正常不出现） |

## 评测时怎么用（Agent 照做）

1. 先读 `/input/case.json` 与 `/input/task.md`：确认 `case_id`、`source_segments`（原文段）、
   `draft_segments`（草稿译文段）、`glossary`（术语表），以及 `output_contract` 里要求的字段名。
2. 跑骨架：`python3 data/xlate.py --scaffold --case /input/case.json --out /app/work/draft.json`，
   屏幕上只会有一行 `scaffold: ... (fields=N todo=M)`；打开它，`_todo` 就是你必须逐条回答的清单。
3. 跑机检拿事实：`python3 data/xlate.py --in /input/case.json --out /app/work/report.json --json /app/work/report.json --review`。
   报告里的每个数字（术语 20/20、数字 22/22、漏段 `["S4"]`）都是这一步实测出来的，不要手算。
4. 用报告回填骨架的 `_todo` 字段：值一律从 `report.json` 或 `case.json` **逐字复制**（段号 `S4`、
   数字 `0.61`、引用 `[7]`、页码 `3`），没有出处的字段宁可留空并写进 `missing`。
5. 自检结构：`python3 data/xlate.py --in /app/work/draft.json --out /app/work/draft.json --validate`
   （把草稿当 case 跑会报错；正确做法是对最终报告跑 `--validate`，见下条一行），
   遇到 `error: E_SCHEMA: ...` 按提示补齐字段再验，直到退出码为 `0`。
6. 复核五维：`python3 data/xlate.py --in /input/case.json --out /app/work/report.json --review`，
   末行必须是 `review: 5/5 PASS`；有 `FAIL` 就先修数据（漏段、术语漂移、无 locator），不要改表。
7. 写交付物：`python3 src/run_case.py --case /input/case.json --out /app/output/result.json`
   ——它按 `output_contract` 逐字段回填、未映射字段写进 `missing_fields`，先写 `partial` 再覆盖。
8. 如实报 `status`：全绿才 `pass`；有未确认术语/待人工判断就 `partial`；有漏译或标记丢失就 `fail`。
   读不到的材料写进 `missing_fields`/`manual_confirm`，不猜、不编、不把 `TODO` 换成假值。

## 产物结构

`/app/output/result.json` 至少长这样（`_comment` 键是注释，交付前删掉）：

```json
{
  "case_id": "A-normal",
  "status": "partial",
  "status_reasons": ["term:kernel estimator 在术语表里未确认，未擅自译名"],
  "alignment": {
    "_comment": "填真实段号；全对时写 []，不要写「无」或 0",
    "missing": ["S4"], "duplicated": [], "extra": [], "out_of_order": false
  },
  "terms": {"required_checks": 20, "satisfied": 19, "consistency_rate": 0.95,
            "violations": [{"segment": "S2", "term": "attention mechanism",
                            "occurrences_source": 2, "occurrences_target": 1}],
            "forbidden_hits": []},
  "numbers": {"source_tokens": 22, "matched": 21, "missing": [{"segment": "S4", "token": "0.61"}], "extra": []},
  "citations": {"source_markers": [3, 7, 8, 11], "target_markers": [3, 7, 8, 11], "missing": []},
  "evidence": [{"segment": "S1", "section": "Title and Abstract", "page": 1, "chars": 132}],
  "uncertainty": {"manual_confirm": [{"item": "term:kernel estimator", "reason": "target 未确认"}]},
  "_comment": "数字逐字照抄原文；每个结论都要能指回 evidence 的某一行"
}
```

最常填错的三处：`alignment.*` 要放**段号字符串**而不是计数；`terms.consistency_rate`
是 `satisfied/required_checks` 的比值（不是百分数）；`evidence` 每段一行且 `page` 必填。

## 质量红线

- **每条结论都要带 locator**：段号（`S1`）+ 页码（`page: 3`）或条目 id；没有 locator 的结论不许出现。
- **数字逐字照抄**：`12.5%` 不写成 `12%`，`0.61` 不四舍五入，`200 万` 与 `2 million` 只做归一比较、原文不动。
- **缺材料就写 `TODO` / `missing`**：读不到、对不上、术语未确认，一律进 `uncertainty.manual_confirm` 或 `missing_fields`，绝不猜。
- **术语按术语表锁定**：`glossary` 里的 `target` 就是唯一合法译名；`status=todo` 的条目不许替它选译名，禁用变体（`forbidden`）出现即记违规。
- **不编造引用、作者、DOI**：`[n]`、公式编号、参考文献只能来自输入；输入里没有就写 `missing`，不能补一个看起来合理的。

## 缺材料怎么办

如果 `/input/case.json` 缺 `draft_segments`、缺 `glossary` 的某个 `target`，或 `/input/task.md`
要求的字段在材料里根本找不到，就在交付物里写 `status: "partial"`、把缺的项列进
`missing_fields` / `uncertainty.manual_confirm`，并在 `status_reasons` 里一句话说明缺什么。
**部分但诚实 > 完整但编造**：少写一个字段只会丢那一项的分数，编一个值会让整份结论不可信。

## 退出码

| 码 | 含义 | 具体例子 |
|---|---|---|
| `0` | 机检通过（`pass`/`partial`） | 干净夹具 a：`status=pass`，术语 20/20、数字 22/22 |
| `1` | 有发现（`fail` 且未给 `--allow-fail`） | 缺陷夹具 b：漏段 `S4`、重复 `S3`、丢 3 条引用 → 退出 1 |
| `2` | 输入/用法错误 | `--in nope.json` → `error: missing_input: case file not found`；`--strict` 遇到 `partial` → `error: strict: ...` |
| `3` | 内部异常 | 只有代码缺陷才会到这里；stderr 为 `error: internal: <类型>: <消息>` |

## 输入格式

```json
{"case_id": "A-normal", "direction": "en->zh",
 "source_segments": [{"id": "S1", "section": "Title and Abstract", "page": 1, "text": "..."}],
 "glossary":        [{"source": "attention mechanism", "target": "注意力机制",
                      "status": "confirmed", "forbidden": ["关注机制"]}],
 "draft_segments":  [{"id": "S1", "text": "..."}]}
```

`case.json` 必须同时有非空的 `source_segments` 与 `draft_segments`；`glossary` 可缺省。
`output_contract`（若评测给）只影响回填的字段名，不影响机检本身。

## 其他旗标

| 旗标 | 作用 |
|---|---|
| `--in` / `--case` | 输入 case 路径（两者等价）；`--scaffold` 时可选，用于读 `output_contract` 字段名 |
| `--out` / `--json` | 报告写到哪里；两个都给时写同一份内容（键排序、无时间戳、逐字节确定） |
| `--md` | 额外渲染双语对照 markdown（段号 \| 页 \| 章节 \| 原文 \| 译文 \| 核验标记） |
| `--scaffold` | 只写空骨架 + `_todo`，打印一行 `scaffold: <path> (fields=N todo=M)`，退出 0 |
| `--validate` | 写盘前用 `schema/result.schema.json` 自验，不合格 → `error: E_SCHEMA: <path>: <detail>`，退出 2 |
| `--review` | 打印五维表（完成度/正确性/完整性/可核验性/可靠体验）与 `review: k/5 PASS`，只读 |
| `--strict` | 把 `partial`/`manual_confirm` 当错误（退出 2），适合 CI 门禁 |
| `--allow-fail` | `fail` 也退出 0，适合"先出报告再人工看" |
| `--timeout` | 墙钟预算秒数，`0` 关闭；到点 → `error: E_TIMEOUT: exceeded <N>s`，退出 2，不留半截 JSON |
| `--self-test` | 离线跑内置夹具与错误路径，打印一行 `SELF-TEST OK n/n` |
| `--build-glossary` | 子命令 `build-glossary`：从原文抽候选术语并与人工术语表合并 |

## 四条质量目标怎么落地

| 目标 | 机制 | 可核验证据 |
|---|---|---|
| 术语稳 | 术语表是数据不是提示：`terms.py` 按词形归一建表，`xlate` 按出现次数逐段锁定，禁用变体单独扫描 | `terms.consistency_rate`、`terms.violations[]`（段号/期望译名/源译次数） |
| 段落全 | `align()` 用译段号集合与源段号集合求差，并检查去重后的顺序 | `alignment.missing / duplicated / extra / out_of_order` |
| 关系准 | 数字（含 万/亿 与 million 归一到同一数值）、单位、`[n]` 引用、`Eq. (n)`/`式 n` 四组做差；关系词按等价组检查 | `numbers.preservation_rate`、`citations.missing`、`formulas.missing`、`relations.missing` |
| 可核验 | 每段一条 `evidence`（段号/章节/页码/字符数），每个问题项带 `segment` | `evidence` 与 `bilingual.md` 的段号列一一对应 |

## 诚实的边界

- **不判断语义等价**：术语命中、关系词命中、数字一致合起来也不等于译对了。
- **关系词是提示不是判据**：中文说法比 `CUE_GROUPS` 多，未命中进 `manual_confirm` 而非判错。
- **数字归一有边界**：只认表内单位（`% mg kg mL L mm cm nm h min s K °C …`），表外单位按"无单位"比较。
- **术语抽取是候选**：`build-glossary` 抽高频 n-gram 与缩写，未确认条目 `status=todo`、不参与锁定。
- **不生成译文**：输入必须已含 `draft_segments`；没有草稿就只能给术语表与结构，不能替人译。

## 随包资源

- `xlate.py`：CLI 与全部检查逻辑（`--scaffold` / `--validate` / `--review` / `--brief` 都在这里）。
- `terms.py`：术语抽取与术语表合并（纯函数，可单独引用）。
- `make_fixtures.py`：重新生成三个夹具（合成示例，非真实论文），用于回归。
- `fixtures/xlate_case_a.json`（干净）、`_b.json`（埋了 6 类缺陷）、`_c.json`（中文直通 + 未确认术语）。
- `schema/result.schema.json`：`--validate` 用的报告 schema。
