---
name: cite-loom
description: 写作04｜参考文献与引用管理
---


# cite-loom（写作04｜参考文献与引用管理）

challenge: `product-arena-03-429cc14d`

## 什么时候用
cite-loom：把参考文献的解析、GB/T 7714—2015 归一化、去重（带合并依据与保留规则）、正文引用对账与首现重排做成一条离线 CLI，三份自造夹具分别跑出 pass / fail（退出码 1）/ partial，并把每个数字写进断言。

## 怎么调用
```bash
python3 data/refs.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/refs.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# cite-loom — 参考文献与引用对账

## TL;DR

```bash
python3 data/refs.py check --in /input/entries_a.json --out /app/output/report.json --json /app/output/report.json --brief
```

`check` 是默认子命令（省略子命令即 check）。`--in` 给 `entries_<case>.json` 时，
同目录的 `body_<case>.json` 会自动配对；否则显式加 `--body`。`--brief` 只多打一行紧凑 JSON。

| 退出码 | 含义 |
|---|---|
| `0` | 跑完且 `status` 为 `pass` 或 `partial`（`fail` 加 `--allow-fail` 也返回 0） |
| `1` | `status=fail`（编号/对账不通过）且未给 `--allow-fail` |
| `2` | 输入/用法错误（空文件、缺 `--in`/`--out`、`--body` 缺失且无法配对、超 5 MB、`--strict` 有告警），stderr 打 `error: <code>: <message>` |
| `3` | 内部异常（不吐 traceback） |

## 评测时怎么用（Agent 照做）

1. 读 `/input/case.json` 与 `task.md`：确认 `output_contract.fields`（要哪几个字段）、材料路径（`pdf` / `input` / `path` / `source`）、以及 `status` 的期望口径。
2. 先起骨架：`python3 data/refs.py --scaffold --case /input/case.json --out /app/output/draft.json`，屏幕只回一行 `scaffold: <path> (fields=N todo=M)`；打开 draft.json 看 `_todo`，那是你要填的字段清单。
3. 再跑核查拿事实：`python3 data/refs.py check --in /input/entries_<case>.json --out /app/output/report.json --json /app/output/report.json`（正文在 `/input/body_<case>.json` 时同目录自动配对，否则加 `--body`）。**所有结论只从这份报告里来。**
4. 按 `_todo` 填骨架：每个字段从第 3 步报告里原样搬；条目字段照抄 `gbt` 字符串，编号、计数、布尔照抄，不要自己重算或改写。材料里没有的东西留空并写进 `errors` / `needs_review`，**不许猜**。
5. 校验结构：`python3 data/refs.py check --in /app/output/draft.json --validate --out /app/output/draft.json`，有 `E_SCHEMA` 就照提示补字段（缺哪个补哪个，类型不能变）。
6. 复核到满分：`python3 data/refs.py check --in /input/entries_<case>.json --out /app/output/report.json --review`，把五维表跑到 `review: 5/5 PASS` 再往下走；有 FAIL 行就按它给的数字查报告。
7. 写正式产物：`python3 src/run_case.py --case /input/case.json --out /app/output/result.json`（需要透传旗标时加 `--passthrough --validate`）。它把 skill 的真实输出映射进 `fields`，落盘一行 `<status> <case_id> (fields=N missing=M rc=K)`。
8. 报 `status` 要诚实：`pass` 只在真没有硬错误时写；有缺材料或缺字段就写 `partial` 并把名字放进 `missing_fields`；硬错误写 `fail`。**partial 且诚实 > 完整但编造。**

## 产物结构

`/app/output/result.json`（由 `src/run_case.py` 写出；`fields` 的 key 来自 `output_contract`）：

```json
{
  "case_id": "case-001",
  "skill": "cite-loom",
  "status": "pass",
  "fields": {
    "status": "pass",
    "_comment": "照抄 check 报告；契约只要两三个字段时，只放这几个",
    "numbering": {"markers": 8, "unique": 8, "order_ok": true, "gaps": []},
    "duplicates": {"count": 0, "groups": [], "merged_ids": []},
    "verification": {
      "offline": true,
      "_comment": "unverifiable 固定三项，不声称联网核验过",
      "unverifiable": ["existence", "metadata-accuracy", "claim-support"]
    }
  },
  "missing_fields": ["doi"],
  "evidence": {"input": "/input/entries_a.json", "skill_note": "check exit=0", "elapsed_s": 0.4, "budget_s": 900},
  "uncertainty": ["E6 无 DOI，已进 needs_review，未编造 DOI"]
}
```

## 质量红线

- 每条结论都要有定位：`marks[]` 给 `block` + `pos`，`placement` 给块号 + 编号，`entries` 给 `id`；写不出定位的结论就不要写。
- 数字一律照抄报告：`markers` / `unique` / `gaps` / `duplicates.count` / `similarity` / `pos` 不许四舍五入、改写或"大致估算"。
- 材料缺就写缺：缺字段用 `TODO` 或把字段名放进 `missing_fields` / `errors` / `needs_review`，**绝不用看起来合理的值填坑**。
- 术语按本工具的表锁死：`same-doi` / `same-title` / `near-title` / `preprint-vs-published`、`marker-in-caption` / `marker-after-sentence-end` / `same-marker-twice` / `mixed-marker-style`，不改名、不造新类别。
- 不编造引用：不虚构条目、作者、DOI、卷期页，也不把离线核不了的三项写成"已核验"。

## 缺材料怎么办

材料不全时**先照实报**：能解析的条目照常解析，缺的字段名写进 `entries.missing_fields` 与对应 `issues`（如 `missing-field:year`），读不到正文就只出条目侧结论并把正文相关项留空；顶层 `status` 写 `partial`（用 `src/run_case.py` 时它还会写 `missing_fields` 与 `uncertainty`）。**partial 但诚实，永远好过完整但编造。**

## 退出码

| 退出码 | 含义 | 一个具体例子 |
|---|---|---|
| `0` | 成功（`pass` / `partial`，或 `fail` + `--allow-fail`） | `python3 data/refs.py check --in fixtures/entries_a.json --out r.json` → `status=pass` → 0 |
| `1` | `status=fail` 且没给 `--allow-fail` | 条目 B 编号有断档 `gaps=[6]`：`check --in fixtures/entries_b.json --out rb.json` → 1（加 `--allow-fail` 则 0，报告照写） |
| `2` | 输入/用法错误，stderr `error: <code>: <message>` | `check --in nope.json --out r.json` → `error: missing_input: ...` → 2；`--out` 缺失 → `error: missing_argument: ...` → 2 |
| `3` | 内部异常，不吐 traceback | 报告对象被外部改坏后 `--validate` 抛非 `InputError` 异常 → 3 |

## 输入约定

两个 UTF-8 JSON：

```json
{"entries": [
  {"id": "E1", "number": "1", "source_format": "bibtex", "raw": "@article{...}"},
  {"id": "E3", "number": "3", "source_format": "cnki",   "raw": "[3] 王某. 题名[J]. 刊名, 2019, 39(4): 1-9."}
]}
```

```json
{"blocks": [
  {"id": "1.1", "kind": "body",    "text": "……是二沉池设计的关键参数[1]。"},
  {"id": "Fig. 1", "kind": "caption", "text": "图 1 ……（数据来源[5]）。"}
]}
```

`source_format` 只用于挑解析器（bibtex / ris / cnki / apa）；`kind: caption` 块里出现标记会被判 `marker-in-caption`。
文件名用 `entries_<case>.json` + `body_<case>.json` 放同一目录，`check` 就会自己配对。

## 常用命令

```bash
# 起手式：空骨架 + 待填清单（只读，两次运行逐字节相同）
python3 data/refs.py --scaffold --case /input/case.json --out /app/output/draft.json

# 只解析 + 归一化，先看字段抽得对不对
python3 data/refs.py parse --entries entries.json --out parsed.json

# 全量核查（JSON 报告 + 可选 markdown）
python3 data/refs.py check --entries entries.json --body body.json --out report.json --md report.md

# 复核表 / 结构校验 / 自检
python3 data/refs.py check --in entries_a.json --out r.json --review     # review: 5/5 PASS
python3 data/refs.py check --in r.json --validate --out r.json           # E_SCHEMA 会指出缺什么
python3 data/refs.py --self-test                                         # SELF-TEST OK 41/41

# 按首现顺序重排并重写标记（幂等）
python3 data/refs.py renumber --entries entries.json --body body.json --out renumbered.json
```

## 报告字段一览（`check` 的 report.json）

| 字段 | 内容 |
| --- | --- |
| `status` | `pass` / `partial` / `fail`（有硬错误即 fail） |
| `entries` | `total` `with_doi` `by_type` `parsed[]`（`id` `number` `type` `authors` `title` `journal` `year` `volume` `issue` `pages` `doi` `url` `gbt` `issues`）`missing_fields` |
| `duplicates` | `count` `merged_ids` `groups[]`：`ids` `reason` `similarity` `keep` `keep_rule` `merged_gbt` `filled_fields` |
| `numbering` | `markers` `unique` `first_appearance` `order_ok` `ascending` `gaps` `missing_entry` `out_of_range` `number_mismatch` `styles` `style_mixed` `unused_entries` `cited_numbers` `entry_numbers` `cited_but_unlisted` `listed_but_uncited` |
| `placement` | `caption` / `sentence_end` / `adjacent` 三张清单，逐条给块号与编号 |
| `marks[]` | `block` `kind` `number` `style` `pos` `raw` `tail` |
| `needs_review[]` | 不拦截但需人看：`no-doi` `no-volume-pages` `not-cited` |
| `verification` | `offline` `checked` `unverifiable`（离线做不了的三项）`note` |
| `errors[]` | 硬错误原文（`code: message`） |

## 关键规则（可复核，不含"感觉"）

- 作者：≤3 位全列（英文姓全大写 + 名首字母，`Zhang, San` → `ZHANG S`），>3 位列前三位加 `, et al`（中文 `, 等`）。
- 类型标记：`[J]` `[M]` `[C]//` `[D]` `[R]` `[EB/OL]`；缺字段写进 `issues`（如 `missing-field:year`），**不编造**。
- 去重：DOI 全等 → `same-doi`；题名归一化后全等 → `same-title`；相似度 ≥0.88 → `near-title`；预印本与同年正式版相似度 ≥0.72 → `preprint-vs-published`。保留字段最全者，其次原编号较小者。
- 编号：`first_appearance` 必须升序；`gaps` 是 1..max 里未被引用的编号；`missing_entry` 是引用但条目数不足的编号。
- 位置：标记落在 `caption` 块 → `marker-in-caption`；标记紧跟句末标点且其后无内容 → `marker-after-sentence-end`；同块相邻两个相同编号 → `same-marker-twice`。样式 `[n]` 与 `^{n}` 混用 → `mixed-marker-style`。

## 重排（`renumber`）

按正文首现顺序重编号并改写 `[n]` / `^{n}`。**没有对应条目的悬挂标记不删**，原样保留并记入 `unmapped_markers`，以免把"引用缺失"悄悄改成"没有引用"。对同一输入连续跑两次结果相同。

## 边界

- 不联网核验 DOI 是否存在、不查数据库著录、不读被引文献判断"论点是否被支持"；这三项固定写进 `verification.unverifiable`，要人在联网环境或原文阅读中补核。
- 不替作者写正文，也不判断"这句该不该引文献"；它判断的是**引用位置形态**（图注里、句号后、同一标记连写）。
- 解析器按常见写法用正则实现：非常规写法（多行摘要、`@string` 宏、EndNote `.enw`）会退化成 `issues` 或空字段，需先转成四类之一。
- 中文文献的卷期页、英文文献的 article number 按原样保留，不换算；相似度阈值 0.88 / 0.72 是经验值，误并/漏并都暴露在 `duplicates.groups` 里供人工复核。
