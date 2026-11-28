---
name: academic-lint
description: 写作02｜学术语言润色
---


# academic-lint（写作02｜学术语言润色）

challenge: `product-arena-02-7051d92d`

## 什么时候用
规则驱动的学术英语 linter：18 条规则、逐条段/句/行/列定位，仅 auto 规则机械替换并 re-lint 自证，夹具 18/18 命中、0 误报、9 个受保护 token 守恒。

## 怎么调用
```bash
python3 data/lint.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/lint.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# academic-lint

把一个英文学术草稿变成**可评审的润色清单**：每条问题都定位到段/句/行/列，只有 `auto` 规则会被机械替换，替换后再 lint 一次证明改动范围。标准库、不联网、可复跑。

## TL;DR

```bash
python3 data/lint.py --in /input/manuscript.md \
  --out-json /app/output/report.json --out-md /app/output/report.md --brief
```

评测入口是 `python3 src/run_case.py --case /input/case.json --out /app/output/result.json`：
它按 `case.json` 里的 `output_contract` 把 skill 结果映射进 `result.json`，映射不到的进 `missing_fields`。

| 退出码 | 含义 |
|---|---|
| `0` | 正常跑完（`status` 为 `clean` 或 `findings`） |
| `1` | 命中 `--fail-on` 指定的严重度（CI 门槛） |
| `2` | 输入/用法错误（空文件、文件缺失、传目录、超 5 MB、规则/词表坏、`--strict` 下有发现） |
| `3` | 内部异常（不吐 traceback） |

## 评测时怎么用（Agent 照做）

1. 先读 `/input/case.json` 与 `/input/task.md`：抄下 `case_id`、稿件路径（本包用 `pdf` 键，值指向一份 Markdown）和 `output_contract.fields`，后面的每一步都对着这份清单交付。
2. 跑 `python3 data/lint.py --scaffold --case /input/case.json --out /app/work/draft.json`，`stdout` 只回一行 `scaffold: <path> (fields=N todo=M)`；`draft.json` 是字段齐全、值为空、带 `_todo` 的骨架。
3. 跑真检查拿原始材料：`python3 data/lint.py --in <稿件路径> --out-json /app/work/report.json --out-md /app/work/report.md --brief`，`report.json` 与 stdout 的 brief 行就是本次唯一的事实来源。
4. 按 `_todo` 逐条填骨架：`status` / `issue_count` / `by_rule` / `by_severity` / `protected_token_count` / `input_sha256` 从 `report.json` **原样抄**；`issues` 的 `quote`、`evidence` 逐字复制原文，`para/sentence/line/col_start/col_end` 一个数都不许改；材料里没有的字段留 `TODO`，不要补。
5. 用 `python3 src/run_case.py --case /input/case.json --out /app/output/result.json --passthrough --validate` 让 schema 复核落地，报 `error: E_SCHEMA: <json-pointer>: <detail>` 就按指针改字段名或类型，改完重跑到 `exit 0`。
6. 跑 `python3 data/lint.py --in <稿件路径> --out-json /app/work/report.json --review`，把五维表核到末行 `review: 5/5 PASS`；哪一维 FAIL，就回去补那一维的实测数，而不是改表。
7. 写最终产物：`python3 src/run_case.py --case /input/case.json --out /app/output/result.json`，确认 stdout 的 `missing=0`，且 `result.json` 的 `fields` 里每个 `output_contract` 字段都有值。
8. 如实报 `status`：`clean` 只能来自 `report.json` 的 `status`；材料不足或字段凑不齐就写 `partial` 并把名字列进 `missing_fields`，不要为了好看编一个。

## 产物结构

`/app/output/result.json`（`skill_result` 是 `lint.py` 的完整报告，下面只展开最容易被填错的字段）：

```json
{
  "case_id": "hidden-42",                     // 从 /input/case.json 原样抄，不要自己起名
  "skill": "academic-lint",
  "status": "findings",                        // 只能是 clean / findings / partial，来自 report.json
  "fields": {                                  // 键名 = output_contract.fields
    "status": "findings",
    "issue_count": 18,                         // 数字原样抄，不要四舍五入
    "by_severity": {"high": 7, "medium": 9}    // 抄 report.json，不要自己重新数
  },
  "missing_fields": [],                        // 映射不到的字段名列这里，绝不猜值
  "skill_result": {"tool": "academic-lint", "issue_count": 18, "issues": []},
  "evidence": {"input": "/input/manuscript.md", "skill_note": "skill finished", "elapsed_s": 1.2}
}
```

`_comment` 提示只针对上表三处：`status` 不许自创枚举、`issue_count`/`by_severity` 不许重算、`missing_fields` 不许写成空数组来掩盖缺字段。

## 质量红线

- 每条发现都必须带定位：`para` + `sentence` + `line` + `col_start/col_end`，缺一个就不算可复核的条目。
- 数字逐字照抄 `report.json`（`issue_count`、`by_rule`、`by_severity`、`paragraphs`、`sentences`、`protected_token_count`），不换算、不估算、不"大概 18 条"。
- 材料里没有的东西写 `TODO` 或进 `missing_fields`；宁可少一条，也不许凭空补一条发现。
- 术语与缩写一律以随包 `glossary.json` 为准（`TERM-01` / `ABBR-01` 的判定口径），不按自己的领域习惯改词。
- 不编造引用、作者、DOI、期刊名或"官方 style guide 这么说"；规则表是本次手写的，`rationale` 里写清为什么，不冒充外部标准。

## 缺材料怎么办

`case.json` 缺字段、稿件读不到、或某个发现只有"这里有毛病"而没有可复制的原文片段时：把该字段写进 `missing_fields`，`status` 写 `partial`，`evidence.note` 说明缺什么、卡在哪一步；不要用一段流畅的猜测把空位填满。**部分但诚实，永远好过完整但编造**——评审宁愿看到 15 条有定位的发现 + 3 条 TODO，也不愿看到 18 条里混着 3 条无法定位的条目。

## 退出码

| 退出码 | 含义 | 具体例子 |
|---|---|---|
| `0` | 正常跑完（`clean` 或 `findings`） | `python3 data/lint.py --in data/fixture/manuscript.md --out-json out/report.json` → 打印 `findings 18 issues`，exit 0 |
| `1` | 命中 `--fail-on` 级别 | 同上加 `--fail-on high`：稿里有 high 级发现，exit 1（报告仍然写完整） |
| `2` | 输入/用法错误 | `--in missing.md` → stderr `error: E_INPUT: missing.md: no such file`，exit 2；`--strict` 下有发现同样 exit 2 |
| `3` | 内部异常 | 代码里未捕获的 bug（例如规则表结构被改坏且未被 `E_RULES` 拦住）→ stderr `error: E_INTERNAL: ...`，exit 3，不打印 traceback |

## 输入约定

`--input` 指向一个 Markdown 文件：

- `[[P1]]`、`[[P2]]` … 单独成行时表示段落编号（缺省时按出现顺序编号）；
- 段落内的**每一行是一句**（这样报错可以稳定定位，不受句子切分歧义影响）；
- `#` 开头的行视为标题，不参与检查。

`fixture/manuscript.md` 就是这种格式的最小样例，`fixture/gold.json` 是对应的答案键。

## 常用命令

```bash
# 骨架：给 Agent 的起手式，字段齐全、值为空、带 _todo（不写任何其它文件）
python3 data/lint.py --scaffold --out /app/work/draft.json
python3 data/lint.py --scaffold --case /input/case.json --out /app/work/draft.json

# 只报告 / 报告 + 机械替换
python3 data/lint.py --input fixture/manuscript.md --out-json out/report.json --out-md out/report.md
python3 data/lint.py --input fixture/manuscript.md --out-json out/report.json \
                     --out-md out/report.md --fixed-out out/autofixed.md

# 五维复核表（只读：不改报告、不改退出码）
python3 data/lint.py --input fixture/manuscript.md --out-json out/report.json --review

# 自检 / 对照答案键复算 / 确认夹具没漂移
python3 data/lint.py --self-test
python3 evaluate.py --report out/report.json --clean-report out/clean.json \
                    --manuscript fixture/manuscript.md --fixed out/autofixed.md \
                    --out-json out/evaluation.json --out-md out/evaluation.md
python3 make_fixture.py --check
```

## 规则集（rules.json，18 条）

| 类别 | 规则 | 级别 | 自动 | 判断方式 |
|---|---|---|---|---|
| chinglish | CHI-01 空转铺垫、CHI-02 泛化 role 表述 | high | 否 | 短语模式 |
| redundancy | RED-01/02/03/04 | medium/low | 是 | 短语→更短等价式 |
| register | REG-01 口语量词 | medium | 是 | 短语替换 |
| overclaim | ABS-01 绝对化断言 | high | 否 | prove/obviously 等 |
| passive | PAS-01 单句被动 > 1 | medium | 否 | be + 过去分词计数 |
| length | LEN-01 单句 > 38 词 | medium | 否 | 词数 |
| tense | TNS-01 段落时态漂移 | high | 否 | 段落内过去时 ≥3 且仅 1 句现在时 |
| agreement | SVA-01 主谓一致疑点 | high | 否 | 中心词与谓语数 |
| article | ART-01 冠词缺失疑点 | medium | 否 | 介词 + 裸单数名词 |
| punctuation | PUN-01 全角标点、PUN-02 连续空格、PUN-03 标点前空格 | medium/low | 是 | 字符级 |
| terminology | TERM-01 术语变体、ABBR-01 缩写先用后定义 | high | 否 | glossary.json |

规则表是**本次手写**的，不冒充任何期刊 style guide 的官方清单；每条规则的 `rationale` 说明它为什么存在，便于逐条驳回。

## 边界

- 不做语义改写，不判断论证是否成立：ABS-01 只标出"prove 超出了观察性实验能支持的强度"，弱化成什么、证据挂在哪，必须作者定。
- 术语与缩写以随包 `glossary.json` 为准；换领域要改术语表，不要指望它猜领域习惯。
- 冠词与主谓一致是**疑点**规则，会有假阳性；`evaluate.py` 报告的误报清单就是让人复核用的。
- 词数上限 38、被动上限 1、段落过去时阈值 3 都是可改的默认值（见 rules.json），不是"标准"。
