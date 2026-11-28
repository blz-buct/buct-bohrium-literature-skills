---
name: lit-kg-builder
description: 阅读15｜文献知识图谱构建
---


# lit-kg-builder（阅读15｜文献知识图谱构建）

challenge: `product-arena-10-760d1a0b`

## 什么时候用
lit-kg-builder：纯标准库的文献知识图谱 Skill，从两篇材料的 7 段 14 句抽 12 条候选三元组，去重得 10 条边/8 个节点，做别名归一、跨篇合并、2 组冲突与 1 个悬空实体检测，导出 graph.json/GraphML/Cypher 并执行 3 条查询；夹具为合成示例，真实论文与平台评分未提供。

## 怎么调用
```bash
python3 data/kg.py --in <pdf|txt> --out result.json --json result.json
```

评测入口（固定案例）：
```bash
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```
它读取 `/input/case.json`，按 `output_contract` 逐字段回填，未映射的字段列进 `missing_fields`，并在开始前先写一份 `status=partial` 的结果，超时也留下可交付物。

## 能力与边界
完整说明见 `data/SKILL.md`；资源清单见 `environment/resources.yaml`。

自检：`python3 data/kg.py --self-test`（应为 `SELF-TEST OK n/n`）。


---

# lit-kg-builder：文献知识图谱构建

## TL;DR

```bash
python data/kg.py --in corpus.json --aliases aliases.json \
    --out graph.json --graphml graph.graphml --cypher graph.cypher \
    --json result.json --brief
```

一条命令拿到 `graph.json`/`.graphml`/`.cypher` 与结果信封；`--brief` 在正常输出后多打
**恰好一行**紧凑 JSON（`input`/`status`/`counts.nodes`/`counts.edges`/`counts.triples`/
`elapsed_ms`）。

| 退出码 | 含义 |
|---|---|
| 0 | 无 error（`status: ok`）；冲突/悬空只记 warning，照常出图 |
| 1 | 语料记录级 error（`status: findings`），图照常写出 |
| 2 | `--strict` 下有 warning（`strict-fail`），或用法/输入错误（`E_USAGE` `E_EMPTY` `E_MISSING` `E_PATH_TYPE` `E_TOO_LARGE` `E_DECODE` `E_JSON` `E_CORPUS_STRUCTURE` `E_ALIASES_STRUCTURE` `E_SCHEMA` `E_TIMEOUT`） |
| 3 | 内部错误（`E_INTERNAL`，stderr 一行，无 traceback） |

Never invent：别名表里没有的实体不合并、原文没有的关系不补造，悬空/冲突进 `issues`
与 TODO，交给人工。

## 评测时怎么用（Agent 照做）

1. 先读 `/input/case.json` 与 `task.md`：`output_contract.fields` 就是 `result.json`
   必须能答上的字段名；语料/别名文件按 `case.json` 的 `input`/`corpus`/`path` 去找，
   同目录若有 `aliases.json` 就一并给它（只传 `--in` 时工具会自动发现它）。
2. 生成骨架：`python data/kg.py --scaffold --out /app/work/draft.json --case /input/case.json`
   ——打印恰好一行 `scaffold: <path> (fields=32 todo=30)`；骨架里每个键都是真实 envelope
   的键，`policy.relations` 已预填关系白名单，`_todo` 逐条写清该填什么。
3. 在材料上真跑一遍：
   `python data/kg.py --in <corpus> --aliases <aliases> --out /app/work/graph.json --graphml /app/work/graph.graphml --cypher /app/work/graph.cypher --json /app/work/result.json`，
   先读它报出的 `E_*`、conflicts、dangling_entities，别急着改数字。
4. 按 `_todo` 逐项填真值：节点只放登记过的实体，每条边 `relation` 必须取自白名单
   （使用/属于/验证/对比/改进），`evidence` 至少一条、带 `source_id`/`paragraph_id`/
   `char_start`/`char_end`/原句。
5. 每个值照抄材料：`stats` 全部由同一次运行的数字决定，不要手估；实体别名只能来自
   `aliases.json`，拿不到就报悬空，不要自己扩展同义词。
6. `python data/kg.py --json /app/work/draft.json --validate` 自检 schema：报 `E_SCHEMA`
   就按提示逐条修（`_todo`/`_graph`/`_case` 不是契约字段，必须删掉再 validate），
   直到退出码 0。
7. `python data/kg.py --review` 看五维自评，不到 `review: 5/5 PASS` 就修，改完再跑一次
   `--validate` 与 `--review`。
8. 写出口：`python src/run_case.py --case /input/case.json --out /app/output/result.json`，
   然后如实报 `status`（`ok`/`findings`/`partial`），缺材料就写 `missing_fields`。

## 产物结构

```json
{
  "skill": "lit-kg-builder",
  "version": "1.2.0",
  "status": "ok",
  "exit_code": 0,
  "strict": false,
  "inputs": {"corpus": "corpus.json", "aliases": "aliases.json"},
  "stats": {"papers": 2, "paragraphs": 4, "sentences": 14, "raw_triples": 10,
             "edges": 10, "nodes": 8, "duplicates_removed": 0, "conflicts": 1,
             "dangling_entities": 1, "covered_sentences": 12, "uncovered_sentences": 2},
  "counts": {"errors": 0, "warnings": 2},
  "issues": {"errors": [], "warnings": [{"code": "W_CONFLICT", "message": "…"}],
              "conflicts": [{"head": "method:m", "tail": "dataset:d",
                              "relations": ["使用", "验证"], "message": "…"}],
              "dangling_entities": [{"surface": "DatasetX", "source_id": "paper-a",
                                      "paragraph_id": "P2", "reason": "未登记"}]},
  "coverage": {"covered": 12, "uncovered": [["paper-a", "P3"]]},
  "policy": {"relations": ["使用", "属于", "验证", "对比", "改进"],
              "position": "paragraph_id + char offsets（材料自身段落，不是 PDF 页码）",
              "alias_source": "aliases.json 登记表；未登记实体报悬空"}
}
```

容易错的四处：

- `edges[].relation` 只能取白名单五值，方向按字面（`A 使用 B` 即 `A -> B`），词表外不猜。
- 每条边必须带 `evidence`，且至少一条 `{source_id,paragraph_id,sentence,char_start,char_end}`；
  句内切片要能切回原句。
- `coverage.covered` 是**整数**（覆盖句子数），`coverage.uncovered` 是 `[source_id, paragraph_id]`
  二元组数组——两者类型不同，别抄成一样。
- `conflicts` 两边都保留，不擅自择一；`dangling_entities` 不进 `nodes`。

## 质量红线

- **每条三元组都要 locator**：`source_id` + `paragraph_id` + 句内 `char_start`/`char_end` + 原句，缺证据的边不许进图。
- **数字逐字照抄**：`stats` 的 11 个数来自同一次运行，不许手估、不许取整；coverage 计数与 `uncovered` 长度必须自洽。
- **缺就写缺**：未登记实体进 `dangling_entities`，拿不到的段落/别名/论文信息写 `TODO` 或 `missing_fields`，绝不补造实体或关系。
- **术语锁死**：关系只用 `使用`/`属于`/`验证`/`对比`/`改进`；`status` 只用 `ok`/`findings`/`strict-fail`；节点 id 一律 `entity:<名称>`，边 id 一律 `edge:NN`。
- **不许造引用**：`source_id`/`paragraph_id` 只能来自材料，不许编造论文标题、作者、DOI 或参考文献条目。

## 缺材料怎么办

缺语料、缺 `aliases.json`、缺第二篇论文时，别硬凑：把能抽的抽完，拿不到的写
`missing_fields`/`TODO`，`issues` 里逐条说明，`status` 写 `partial`。诚实的部分图谱好过
编造的完整图谱——评测按答对多少计分，编造会连带已答对的部分一起判错。

## 退出码

| 码 | 例子 |
|---|---|
| 0 | `fixtures/corpus.json` + `aliases.json` → `nodes=8 edges=10 raw=10`，冲突/悬空只记 warning |
| 1 | 语料里两个段落用同一个 `paragraph_id` → `E_DUP_PARAGRAPH`，`status: findings`，图照写 |
| 2 | 缺 `--aliases` 且同目录没有 `aliases.json`（`E_USAGE`）；`--strict` 下有冲突 warning；`--validate` 不过（`E_SCHEMA`）；超时（`E_TIMEOUT`） |
| 3 | 未预期异常 → `error: E_INTERNAL: …`，不出 traceback |

## 附：输入、参数与规则

输入两个 JSON：

1. `corpus.json`：`{"papers":[{"source_id","title","paragraphs":[{"paragraph_id","text"}]}]}`；
2. `aliases.json`：`{"Canonical": ["alias1", "alias2"]}`。

参数：`--in`/`--corpus`（同义）、`--aliases`（省略时取 `--in` 同目录的 `aliases.json`）、
`--out`（默认 `graph.json`）、`--graphml`、`--cypher`、`--json`（结果信封）、`--strict`、
`--scaffold`、`--case`、`--validate`、`--review`、`--self-test`、`--version`。单文件
≤5 MiB；UTF-8（含 BOM）与 GB18030/GBK 都能读；只依赖标准库，不联网、不调用模型。

受控关系词表：`使用` / `属于` / `验证` / `对比` / `改进`，只识别这五类，方向按字面。

归一与冲突规则：

1. 别名表命中即归一到 canonical，大小写与连字符差异不产生新节点；
2. 同 canonical 对、同关系、同来源句 → 去重并合并 evidence；跨论文同关系 → 合并为一条边，`source_ids` 保留两篇；
3. 同一对实体不同关系 → 记入 `conflicts` 供人工复核，两条边都保留；
4. 不同数据集/方法即使共享词面片段也保持独立节点。

三条可复核查询（`query_graph`）：按关系找边（`by_relation`）、找邻居（`neighbors`）、
两实体间路径（`path`）；结果可写进 `_graph.queries` 的 `{id,kind,params,result_ids}`。

诚实边界：`fixtures/corpus.json` 是合成的双篇示例，用于验证机制，不是平台下发的真实论文；
位置一律是「source_id + paragraph_id + 字符区间」，不声称对应 PDF 页码。
