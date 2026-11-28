---
name: nanopub-builder
description: 阅读14｜Nanopublication
---


# nanopub-builder（阅读14｜Nanopublication）

challenge: `product-arena-09-0e8befd4`

## 什么时候用
nanopub-builder：纯标准库的 Nanopublication 打包与校验 Skill，把结论拆成原子断言并绑定逐字证据、字符偏移、方法与置信度；在合成夹具上实测正向 4 断言/4 证据/0 错误，负向 5 断言捕获 12 个错误、8 类错误码；同时写出 TriG（np:/prov:/pav: 前缀，:Head + :assertion + :provenance + :pubinfo 四张命名图，4 条 np:Assertion），并实现 /input/case.json → /app/output/result.json 的评测契约；真实论文与 GitHub 链接未提供。

## 怎么调用
```bash
python3 data/nanopub.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/nanopub.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# nanopub-builder：Nanopublication 打包与校验

## TL;DR

```bash
python data/nanopub.py --in paper.json --claims claims.json \
    --out nanopub.json --md-out nanopub.md --json result.json --brief
```

一行调用拿到 `nanopub.json`（`nanopub` + `validation`）、`nanopub.md`、同目录同名
`nanopub.trig`，以及 `--json` 结果信封。`--brief` 在正常输出之后多打**恰好一行**
紧凑 JSON（`input`/`status`/`counts.assertions`/`counts.evidence`/`elapsed_ms`）。

| 退出码 | 含义 |
|---|---|
| 0 | 无 error（`status: ok`） |
| 1 | 有 error、报告照常写出（`status: findings`） |
| 2 | `--strict` 下有缺陷（`strict-fail`），或用法/输入错误（`E_USAGE` `E_EMPTY` `E_MISSING` `E_DECODE` `E_JSON` `E_PAPER_STRUCTURE` `E_CLAIMS_STRUCTURE` `E_SCHEMA` `E_TIMEOUT`） |
| 3 | 内部错误（`E_INTERNAL`，不打印 traceback） |

Never invent：材料里没有的段落号、引文、DOI 一律进 `missing`/TODO，绝不补造证据。

## 评测时怎么用（Agent 照做）

1. 先读 `/input/case.json` 与 `task.md`：`case.json` 里 `output_contract.fields` 就是
   `result.json` 必须能答上的字段名；材料文件（paper/claims JSON）按 `case.json` 的
   `input`/`paper`/`claims`/`path` 指向去找，别猜文件名。
2. 生成骨架：`python data/nanopub.py --scaffold --out /app/work/draft.json --case /input/case.json`
   ——打印恰好一行 `scaffold: <path> (fields=24 todo=22)`；骨架里每个键都是真实
   envelope 的键，`_todo` 逐条写清这个字段该填什么。
3. 在材料上真跑一遍工具：
   `python data/nanopub.py --in <paper> --claims <claims> --out /app/work/nanopub.json --md-out /app/work/nanopub.md --json /app/work/result.json`，
   先看它报出的 `E_*`/defects，别急着改数字。
4. 按 `_todo` 逐项把骨架填成真值：`assertion` 一条断言一行、`evidence` 的 quote 与
   `char_start`/`char_end` 必须能对该段落逐字切片回原文、`provenance.chain` 从 paper
   连到 assertion、`pubinfo` 用材料写明的许可与创建者。
5. 每个值都照抄材料，不发明：段号、引文、DOI、作者、年份、版本只能来自输入；
   拿不到的字段留空并记进 `missing`，不要用「大概」的数值凑完整。
6. `python data/nanopub.py --json /app/work/draft.json --validate` 自检 schema：
   报 `E_SCHEMA` 就按提示逐条修（骨架自带的 `_todo`/`_trig` 必须删掉再 validate，
   它们不是契约字段），直到退出码 0。
7. `python data/nanopub.py --review` 看五维自评，不到 `review: 5/5 PASS` 就修，
   改完再跑一次 `--validate` 与 `--review`。
8. 最后写出口：`python src/run_case.py --case /input/case.json --out /app/output/result.json`
   ——它会把工具的 envelope 按 `output_contract.fields` 映射成 `result.json`；
   然后如实报 `status`：`ok`/`complete`、`partial`（缺材料）、`findings` 照实说，
   不要为了好看写成 `ok`。

## 产物结构

```json
{
  "skill": "nanopub-builder",
  "version": "1.2.0",
  "status": "ok",
  "exit_code": 0,
  "strict": false,
  "inputs": {"paper": "paper.json", "claims": "claims.json"},
  "trig_path": "nanopub.trig",
  "counts": {"assertions": 4, "evidence": 4, "errors": 0, "warnings": 0},
  "nanopub": {
    "assertion": [{"id": "a1", "text": "…", "evidence_id": "ev1",
                   "confidence": 0.9, "confidence_reason": "…", "method": "…"}],
    "evidence": {"ev1": {"evidence_id": "ev1", "source_id": "…",
                          "paragraph_id": "p3", "quote": "…",
                          "char_start": 0, "char_end": 42, "kind": "quote"}},
    "provenance": {"paper": {"source_id": "…", "doi": "…", "title": "…",
                              "authors": ["…"], "year": 2024, "version": "v1"},
                    "paragraphs": ["p3"], "chain": ["paper:…", "paragraph:p3", "evidence:ev1", "assertion:a1"]},
    "pubinfo": {"license": "CC-BY-4.0", "creator": "…", "created_at": "…", "conclusion": "…"}
  },
  "validation": {"valid": true, "error_count": 0, "defects": [],
                 "coverage": {"paragraphs_total": 6, "paragraphs_with_evidence": 3,
                              "uncovered_paragraphs": ["p1", "p2", "p6"]}}
}
```

容易错的四处：

- `evidence.quote` 必须**逐字**出现在 `paragraph_id` 所指段落里；`char_start`/`char_end`
  从 0 起、左闭右开，长度要等于 quote 长度，否则切片对不上。
- `assertion[].text` 一句一个谓词：出现「并且/同时/以及/；」或超过 160 字会被判不原子。
- `provenance.chain` 是全集：paper → 每个被引段落 → 每条 evidence → 每条 assertion，缺一环就断链。
- `trig_path` 是相对 `--json` 文件目录的路径；TriG 落在与 `--out` 同目录同名的
  `<out>.trig`，四张命名图必须齐。

## 质量红线

- **每个 claim 都要 locator**：断言必须挂到 `paragraph_id` + 逐字 `quote` + 偏移量，没有定位的断言不许进 `assertion`。
- **数字与引文逐字照抄**：`char_start`/`char_end`/`confidence`/年份/段号都来自材料原文，不许四舍五入、不许改写成「约」。
- **缺就写缺**：材料没给的段落、引文、DOI、许可，写成 `TODO` 或进 `missing`，绝不用编造的值补齐。
- **术语锁死**：`status` 只用 `ok`/`findings`/`strict-fail`；缺陷 `severity` 只用 `error`/`warning`/`info`；四张命名图只叫 `:Head`/`np:assertion`/`np:provenance`/`np:pubinfo`。
- **不许造引用与 DOI**：`doi` 只能来自材料，没有就留 `TODO`；不许编造作者、年份、期刊或参考文献条目。

## 缺材料怎么办

材料缺段落、缺 claims、缺 DOI 时，别硬凑：把拿不到的字段留空/写 `TODO`，在
`validation.defects` 或 `missing_fields` 里逐条说明缺什么，`status` 写 `partial`。
诚实的部分结果永远好过编造的完整结果——评测按「答上多少算多少」计分，编造会连
已答对的部分一起判错。

## 退出码

| 码 | 例子 |
|---|---|
| 0 | `fixtures/paper_excerpt.json` + `claims_valid.json` → `assertions=4 evidence=4 errors=0 valid=True`，`status: ok` |
| 1 | claims 里 quote 拼错一个字 → `E_EVIDENCE_NOT_FOUND`，报告照写，`status: findings` |
| 2 | `--strict` 下仍有 warning；或 `--in` 指向不存在的文件（`E_MISSING`）、空文件（`E_EMPTY`）、JSON 语法错（`E_JSON`）、`--validate` 不过（`E_SCHEMA`）、超时（`E_TIMEOUT`） |
| 3 | 未预期异常 → 一行 `error: E_INTERNAL: …` 到 stderr，不出 traceback |

## 附：输入、参数与校验项

输入两个 JSON：

1. `paper.json`：`paper` 元数据（`source_id`、`doi`、`title`、`authors`、`year`、
   `version`、`license`）与 `paragraphs`（`paragraph_id`、`text`）。
2. `claims.json`：`conclusion`、可选 `method`，以及 `assertions` 列表；每条含
   `assertion_id`、`text`、`evidence_id`、`paragraph_id`、`evidence_quote`、
   `confidence`、`confidence_reason`、可选 `method`。

`--in` 与 `--paper` 同义；只传 `--in` 且该文件顶层含非空 `assertions` 时同时当作
paper 与 claims（单文件模式）。`--out`（默认 `nanopub.json`）、`--md-out`（默认
`nanopub.md`）、`--json`（结果信封）、`--strict`、`--scaffold`、`--case`、`--validate`、
`--review`、`--self-test`、`--version`。单文件上限 5 MiB，UTF-8（含 BOM）与
GBK/GB18030 都能读；只依赖标准库，不联网、不调用模型。

七类校验：

1. 论文元数据完整（source_id/doi/title/authors/year/version/license）；
2. 断言原子性：无并列连词、无分句标点、长度不超过 160 字；
3. 断言 id 唯一；
4. 每条断言恰好一条证据，证据 id 不被共用；
5. 证据片段逐字出现在所引段落，并回填 char_start/char_end；
6. `confidence` 是 [0,1] 内的数字且给出理由；
7. 溯源链包含 paper、全部段落、全部 evidence 与 assertion。

TriG 序列化（`<out>.trig`）用 `np: <http://www.nanopub.org/nschema#>`、`prov:`、
`pav:` 前缀，`:Head` 用 `np:hasAssertion`/`np:hasProvenance`/`np:hasPublicationInfo`
指向 `np:assertion`、`np:provenance`、`np:pubinfo` 三张命名图；每条断言一条
`np:Assertion`，文本作 `rdfs:label`、置信度作 `pav:confidence`、证据用
`np:hasEvidence` 连回 `np:Evidence`。

边界：断言拆分正确性最终由人负责，机械检查只能拦形式上的「不原子」；置信度是作者
给出的主观量，工具只校验范围与理由是否存在，不校验数值是否合理；仓库夹具是合成的，
真实论文与平台评分案例本包未提供（见 TODO）。GitHub 公开仓库：
<https://github.com/blz-buct/buct-bohrium-literature-skills>（`09-nanopublication/`），
地址同时写在提交目录根的 `GITHUB_URL.txt` 首行。
