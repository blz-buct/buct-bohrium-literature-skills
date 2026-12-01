---
name: literature-evidence-graph
description: Build an evidence-bound knowledge graph from a small corpus (two or more papers) where every entity and every triple carries source_id, paragraph_id and a verbatim quote, aliases are merged only with a recorded basis, do-not-merge conflicts are preserved, and at least three queries are actually executed. Use for literature knowledge graphs, entity-relation extraction, cross-paper alignment, or an evidence base that must answer queries back to the source text.
---

# 文献知识图谱构建：每条三元组都要能回到原文

本 Skill 交付 `graph.json`（节点/边/证据）、`result.json`（契约字段）、`graph.cypher`（可导入 Neo4j）、`graph_report.md`（人读报告 + 查询结果）。核心不是"抽得多"，而是**抽出来的每一条都站得住**。

## 三条铁律

1. **骨架跟材料走**：论文身份（DOI/标题/作者）只从 manifest 与其对应材料取；**根 DOI/title/authors 属于第一篇，不得套到第二篇**。位置用组织方给的段落 id，**不是 PDF 页码**。
2. **每条三元组挂证据**：`source_id` + `paragraph_id` + `anchor_id` + **逐字引文**，四者缺一，这条边不许进图。节点同理（无证据的节点只能存在，不能支撑任何结论）。
3. **读不出、合不并、比不了 → 写 `uncertainties` / `unreported`**：共现不是关系，推断边必须标 `inferred_weak` 并被查询排除；0 条三元组就降级成 `findings`，**不许编**。

## 0. 先读契约

```sh
cat /input/case.json; cat /input/task.md; ls -la /input
mkdir -p /app/work /app/output
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`output_contract.required_fields` 是硬契约：字段名照抄，一个都不能少。字段语义见第 6 节。

## 1. 建索引：材料 → 可引用锚点

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
python3 scripts/pg_index.py show /app/work/index.json --limit 40
python3 scripts/pg_index.py show /app/work/index.json --grep "state of charge" --limit 20
python3 scripts/pg_index.py show /app/work/index.json --source primary-material --limit 60
```

**locator 就是材料的字段路径**（如 `paragraphs[3].text`、`papers[0].doi`）——字段名（`paragraph_id` / `id` / `anchor`）一律从路径里读出来，不要假设。`kind: field` 的锚点里，只有文本字段（`.text` / `.body` / `.content`）能当引文来源；`.page`、`.doi`、`.paragraph_id` 这类元数据字段不能支撑科学结论。

若材料是 PDF（部分案例自带），索引会给出 `paragraph` / `table-row` / `equation` / `footnote` 等锚点，位置用 locator 里的页码 + block id，并在报告里说明"该案例的 PDF 页码来自 pdfmini，不是组织方 JATS id"。

## 2. 清点材料（先写台账，再抽实体）

把 `corpus-manifest.json` 与两篇材料对一遍，写 `/app/work/inventory.json`：

```json
{"papers": [{"source_id": "s1", "file": "primary-material.json", "doi": "...", "title": "...",
             "authors": ["..."], "licence": "...", "paragraphs_total": 7,
             "paragraphs_visited": 7, "paragraphs_yielded_entities": 5,
             "suspects": ["s1-p003: 提到方法但未抽出实体"]}]}
```

- `paragraphs_visited` 必须等于 `paragraphs_total`（逐段过），或把未读的段落列为 `skipped` 并说明原因。
- `suspects` 是"名了方法/材料/指标却没有产出实体"的段落清单——这是**漏抽的机械信号**，评委会用它问你为什么漏。
- manifest 与材料对不上（hash/DOI/篇数）时，如实记 `manifest_mismatch`，**不要**用某篇顶上另一篇。

## 3. 抽实体与三元组（关系必须带类型与方向）

实体类型（固定 9 类）：`paper` / `author` / `material` / `method` / `task` / `metric` / `finding` / `dataset` / `institution`。

关系词表（17 项，完整方向/反例/中文对照见 `references/relation-vocabulary.md`）。核心 8 项：

| relation | 中文 | 方向 | 何时用 |
|---|---|---|---|
| `uses` | 使用 | paper/method → method/material/dataset | 原文明确"用 X 做 Y" |
| `applies_to` | 应用于 | method → material/task | 方法作用对象 |
| `targets` | 面向 | method → metric/task | 方法针对的量或任务 |
| `measures` | 测量 | method → metric | 测的是这个量 |
| `has_parameter` | 含参数 | model/method → parameter | 模型含该参数 |
| `evaluated_on` | 在…上评测 | method → material/dataset | 评测载体 |
| `outperforms` / `improves` | 优于/改进 | method → method | **必须带 `condition`**，否则不许建边 |
| `part_of` / `has_property` / `causes` / `supports` / `contradicts` / `reports` / `compares_with` / `authored_by` / `cites` | 见参考 | 均在参考文件里 |

**禁止**：`co_occurs` / `related_to` / `associated_with` 这类无方向、无语义的关系。两段话都提到 SOC 不等于它们之间有关系。

每条边的形状：

```json
{"id": "e07", "head": "n006", "relation": "has_parameter", "tail": "n008",
 "direction": "head->tail", "strength": "direct", "condition": "",
 "evidence": [{"source_id": "s2", "paragraph_id": "s2-p005",
               "anchor_id": "secondary-material-0017", "quote": "R0, Rct, W, and CPE denote in- ductance"}]}
```

`strength` 三档，说清"这句话是谁说的"：

| 值 | 含义 | 能否进查询答案 |
|---|---|---|
| `direct` | 该篇论文自己直接陈述 | 能 |
| `cited_other` | 论文转述他人结果 | 能，但报告里要点明是转述 |
| `inferred_weak` | 你的推断（原文没直说） | **不能**（查询排除，见第 7 节） |

## 4. 消歧与别名归并（合并要有依据，不合并也要有理由）

- 每条合并写进 `merge_log`：`{"into": "n005", "aliases": ["SOC","SoC","state of charge"], "basis": "…", "sources": ["s1","s2"]}`。
- 不合并写进 `do_not_merge`：`{"a": "n003", "b": "n006", "reason": "…"}`。
- **缩写相同 ≠ 同一对象**（例：`EM` = electrochemical model 与 `ECM` = equivalent circuit model 是两个东西）。
- **同篇多格式不算跨篇证据**：同一篇的 JSON/XML/MD 只是同一来源的不同载体，`source_id` 仍是那一个。
- 合并的边界：**概念可以合并，样品/数据集/实验条件不能合并**。两篇都写 "SOC"，不等于两篇用了同一批 SOC 数据。

## 5. 图导出（JSON + Cypher，说明理由）

- `graph.json`：唯一事实源（节点/边/证据/合并日志/不得合并/未报告）。
- `graph.cypher`：Neo4j 语法，节点带 `anchor_id`/`quote`，边带 `direction`/`strength`/`paragraph_id`。选 Cypher 的理由：纯文本可 diff、可被评审直接读、不依赖 GraphML 工具链；**不导 GraphML 也不吃亏**——报告里说明这个选择即可。

## 6. `result.json` 字段语义（以 `case.json` 的 required_fields 为准）

| 字段（契约名以 case 为准） | 内容 | 判定 |
|---|---|---|
| `case_id` | 照抄 | 逐字 |
| `status` | `complete` / `partial` / `blocked` | 有未决缺口不许 `complete` |
| `papers` | 每篇：`source_id` / `file` / `doi` / `title` / `authors` / `licence` / `paragraphs_total` / `paragraphs_cited` / `position_basis` | 根 DOI 只属第一篇 |
| `nodes` | 见第 3 节形状；每个节点带 `type` / `label` / `aliases` / `evidence[]` | 证据可回查 |
| `edges` | 见第 3 节形状 | `evidence[]` 非空、`relation` 在词表内 |
| `alignment` | `merge_log[]` / `do_not_merge[]` / `cross_paper_note` | 合并与冲突都有记录 |
| `queries` | ≥3 条：`id` / `question` / `kind` / `answered` / `rows[]` / `weak_edges_excluded[]` | **实际执行过**，不是手写答案 |
| `metrics` | 三元组数、有证据覆盖率、重复率、孤立实体数、逐来源边数、关系分布 | 可复算（kgcheck 输出） |
| `sources` | 每个 `source_id` 用到的 `anchor_id` 与边 | 与 `edges` 一致 |
| `uncertainties` | `{where, issue, handling}` | 推断边、未合并、缺数值都在这里 |
| `unreported` | 材料里确实没有的信息 | 不推断 |

## 7. 三条命令的核验（缺一不可）

把附录 A 的 `kgcheck.py` 原样写到 `/app/work/kgcheck.py`，然后：

```sh
# 7a. 图级门禁：词表/方向/证据完整性/重复/孤立/弱边 + 实际执行查询 + 派生 claims.json
python3 /app/work/kgcheck.py /app/work/graph.json /app/work/index.json \
    --queries /app/work/queries.json --claims /app/work/claims.json \
    --report /app/output/graph-check.json
# 7b. 证据门禁：把每条边派生成一条命题，逐条核引文是否逐字在锚点里
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# 7c. 契约门禁：字段齐、case_id 一致、status 与证据相符
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

`kgcheck.py` 的错误码（`G2`–`G12` 见附录注释与 `references/graph-schema.md`）：有 `FAIL` 就先改图，不要改核验结果。`--claims` 会把每条边派生成 `{"claim": "<head label> || <relation> || <tail label>", "anchors": [...]}`——因此**节点标签要写纯名称**：不要写 `s1:` 前缀、不要写 `-->` 箭头（核验器会把里面的数字和 `>` 当数值断言），论文身份交给 `source_id`。

## 8. `graph_report.md`（人读产物，硬要求）

```markdown
# 图谱报告：<主题>
> 状态｜论文数｜实体数｜三元组数｜有证据覆盖率｜重复率｜孤立实体数｜位置基准（JATS 段落 id，不是 PDF 页码）

## 1. 输入清单与已读范围（逐篇 source_id / 文件 / 段落数 / 被引用段落 / DOI 来源）
## 2. 实体与关系（各类型计数、词表用到的项、为什么没有共现边）
## 3. 跨篇对齐（MERGE 表 + DO-NOT-MERGE 表，每条带依据）
## 4. 图查询（≥3 条：问题 / 结果子图 / 证据 anchor + paragraph_id / 被排除的弱边）
## 5. 质量指标（kgcheck 输出的可复算数字）
## 6. 未报告与不确定
## 7. 为什么是 complete / partial
```

## 9. 预算与失败处理

预算：**64 次模型请求 / 900 秒 / 单次回复 16k tokens**。

- 先台账（第 2 节），再按段批量抽（`show --source ... --limit`），最后一次性写图 + 跑三个门禁。别边抽边聊。
- 两篇短材料通常 30–60 分钟内可完成；若段落很多，按 `--limit` 分批，**每批落盘**。
- 查询必须真跑（kgcheck 执行），不要在 JSON 里写"预期答案"。

| 情况 | 识别 | 处置 |
|---|---|---|
| 材料缺失/只有 case.json | `ls /input` 为空、manifest 列了文件但不存在 | `status: blocked`，写明缺哪份、人工接管点；**禁止**用自带样例顶上 |
| 段落 id 是 PDF 页码（`p.3`/`page 3`） | kgcheck `G11` | 改用组织方段落 id；没有就如实说明位置基准受限 |
| 两篇其实是同一篇的不同格式 | 标题/DOI/hash 相同 | 记 `manifest_mismatch`，按单篇建图，不假装跨篇 |
| 0 条三元组（材料只有元数据/无正文） | 抽完为空 | **降级为 `findings`**：列已读段落、能确认的实体清单、为什么建不成关系；`status: partial`，不编边 |
| 关系证据冲突（两篇给出矛盾结论） | 同一 head+relation 指向不同 tail | 两边都保留 + 建 `contradicts` 边（前提是有原文对照），并在 `uncertainties` 记冲突 |
| 材料是 PDF | `sources[].kind == "pdf"` | 位置基准改为页码 + block id，并在报告 §1 说明与 JATS id 的区别 |
| 查询无结果 | `answered: false` | 保留空结果 + 原因（"语料里没有该关系"），不要编一条边来"回答" |

## 10. 最小示例（示意，非正式答案）

合成语料两篇短 md，`s1` 写 "The cell was characterised by EIS at 25 C"，`s2` 写 "EIS was used to fit an ECM"：

```sh
python3 scripts/pg_index.py build input --out work/index.json
# indexed 3 sources -> 40 anchors (work/index.json)
python3 scripts/pg_contract.py scaffold input/case.json --out out/result.json
# scaffolded out/result.json: 10 required fields (8 created now)
python3 /app/work/kgcheck.py work/graph.json work/index.json --queries work/queries.json \
    --claims work/claims.json --report out/graph-check.json
# derived 4 claims -> work/claims.json
# graph: 6 nodes, 4 edges | evidence coverage 4/4 | duplicates 0 | orphans 0 | weak 0
# graph check: PASS
python3 scripts/pg_evidence.py check work/claims.json work/index.json
# evidence: 4/4 fully anchored (0 hard failures, 0 number gaps)
python3 scripts/pg_contract.py verify input/case.json out/result.json
# contract: PASS
```

可合并：两篇都出现 `EIS`（同一缩写、同一测量方法）→ `merge_log` 记依据。
不可合并：`s2` 的 ECM 与 `s1` 的 electrochemical model 是两个对象；两篇的电芯不是同一物理样品。

## 附录 A：kgcheck.py 全文（写到 `/app/work/kgcheck.py`）

```python
"""Graph gate for the literature-knowledge-graph Skill (stdlib only).

    python3 /app/work/kgcheck.py /app/work/graph.json /app/work/index.json \
        --queries /app/work/queries.json --claims /app/work/claims.json \
        --report /app/output/graph-check.json

Checks a graph against a fixed relation vocabulary and against the material index,
executes the stored queries, and derives claims.json from the graph so
`pg_evidence.py check` can independently verify every quote.

Exit 0 = no error, 1 = errors (graph still usable, listed by code).
"""
import argparse
import collections
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

VOCAB = {
    "uses": "method/paper -> method/material/dataset",
    "applies_to": "method -> material/task",
    "targets": "method -> metric/task",
    "measures": "method -> metric",
    "has_parameter": "model/method -> parameter",
    "reports": "paper -> finding/metric",
    "outperforms": "method -> method (condition required)",
    "compares_with": "method/paper -> method/paper",
    "improves": "method -> method",
    "evaluated_on": "method -> material/dataset",
    "part_of": "component -> whole",
    "has_property": "material -> property",
    "causes": "factor -> effect",
    "supports": "finding -> claim",
    "contradicts": "finding -> finding",
    "authored_by": "paper -> author",
    "cites": "paper -> paper",
}
STRENGTH = {"direct", "cited_other", "inferred_weak"}
NODE_TYPES = {"paper", "author", "material", "method", "task", "metric", "finding", "dataset", "institution"}
PAGEISH = re.compile(r"^(?:p|pp|page|pages)\.?\s*\d+$", re.I)


def norm(t):
    return " ".join((t or "").split())


def squash(t):
    return re.sub(r"[\s\u00a0]+", "", norm(t)).lower()


def load(p, default=None):
    if not p or not os.path.exists(p):
        return default
    with open(p, encoding="utf-8-sig") as fh:
        return json.load(fh)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate, measure and query a literature knowledge graph.")
    ap.add_argument("graph")
    ap.add_argument("index", nargs="?", default=None)
    ap.add_argument("--queries", default=None)
    ap.add_argument("--claims", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    g = load(args.graph)
    if not isinstance(g, dict):
        print("FAIL  graph.json must be an object")
        return 2
    nodes = g.get("nodes") or []
    edges = g.get("edges") or g.get("triples") or g.get("relations") or []
    errors, warns = [], []

    anchors = {}
    if args.index:
        for a in (load(args.index, {}) or {}).get("anchors", []):
            anchors[a["id"]] = a

    by_id = {}
    for n in nodes:
        nid = n.get("id")
        if not nid:
            errors.append("G8 node without id: %r" % (n.get("label") or n)[:60])
            continue
        if nid in by_id:
            errors.append("G8 duplicate node id: %s" % nid)
        by_id[nid] = n
        if (n.get("type") or "") not in NODE_TYPES:
            errors.append("G8 %s node type %r not in %s" % (nid, n.get("type"), sorted(NODE_TYPES)))
        if not norm(n.get("label")):
            errors.append("G8 %s has no label" % nid)
        ev = n.get("evidence") or []
        if not ev:
            warns.append("G7 %s (%s) has no evidence: it may not be used to support anything" % (nid, n.get("label")))
        for e in ev:
            if not e.get("source_id"):
                errors.append("G8 %s evidence without source_id" % nid)
            pid = str(e.get("paragraph_id") or "")
            if pid and PAGEISH.match(pid):
                errors.append("G11 %s paragraph_id %r is a page number, not an organiser paragraph id" % (nid, pid))

    seen = collections.Counter()
    incident = collections.Counter()
    per_source = collections.Counter()
    ev_ok = 0
    weak = []
    for e in edges:
        eid = e.get("id") or "(no id)"
        h, t, rel = e.get("head"), e.get("tail"), e.get("relation")
        if h not in by_id or t not in by_id:
            errors.append("G2 %s references unknown node (%r -> %r)" % (eid, h, t))
            continue
        if h == t:
            errors.append("G6 %s is a self-loop (%s)" % (eid, h))
        if rel not in VOCAB:
            errors.append("G9 %s relation %r not in the vocabulary (%d terms)" % (eid, rel, len(VOCAB)))
        if not e.get("direction"):
            errors.append("G2 %s has no direction" % eid)
        st = e.get("strength")
        if st not in STRENGTH:
            errors.append("G10 %s strength %r not in %s" % (eid, st, sorted(STRENGTH)))
        if st == "inferred_weak":
            weak.append(eid)
        if rel in ("outperforms", "improves") and not norm(e.get("condition")):
            errors.append("G10 %s is a %s edge with no condition" % (eid, rel))
        key = (h, rel, t)
        seen[key] += 1
        if seen[key] > 1:
            errors.append("G5 duplicate triple %s --%s--> %s" % (h, rel, t))
        ev = e.get("evidence") or []
        if not ev:
            errors.append("G3 %s (%s --%s--> %s) has no evidence: it must not enter the graph"
                          % (eid, h, rel, t))
            continue
        good = True
        for ev1 in ev:
            missing = [k for k in ("source_id", "paragraph_id", "anchor_id", "quote") if not norm(str(ev1.get(k) or ""))]
            if missing:
                errors.append("G3 %s evidence misses %s" % (eid, ",".join(missing)))
                good = False
                continue
            if anchors:
                a = anchors.get(ev1["anchor_id"])
                if a is None:
                    errors.append("G4 %s cites anchor %s which does not exist in the index" % (eid, ev1["anchor_id"]))
                    good = False
                elif squash(ev1["quote"]) not in squash(a["text"]):
                    errors.append("G4 %s quote not verbatim in %s: %r" % (eid, ev1["anchor_id"], ev1["quote"][:70]))
                    good = False
            per_source[ev1["source_id"]] += 1
        if good:
            ev_ok += 1
        incident[h] += 1
        incident[t] += 1

    orphans = [n["id"] for n in nodes if n.get("id") and incident.get(n["id"], 0) == 0]
    for o in orphans:
        warns.append("G7 orphan node %s (%s): no relation uses it" % (o, (by_id[o].get("label") or "")[:40]))

    merges = g.get("merge_log") or []
    for m in merges:
        if not norm(m.get("basis")):
            warns.append("G9 merge %s has no recorded basis: an unrecorded merge is an error a reviewer will find"
                         % (m.get("into") or m.get("node")))
    dnm = g.get("do_not_merge") or []
    for d in dnm:
        if not norm(d.get("reason")):
            warns.append("G9 do_not_merge entry without reason")

    queries = (load(args.queries, {}) or {}).get("queries") or []
    label = {n["id"]: n.get("label") for n in nodes if n.get("id")}
    out_q, weak_set = [], set(weak)
    for q in queries:
        qid = q.get("id") or "q%d" % (len(out_q) + 1)
        kind = q.get("kind")
        rows = []
        if kind == "entity":
            nid = q.get("entity")
            if nid not in by_id:
                errors.append("G12 %s references unknown node %r" % (qid, nid))
            for e in edges:
                if e.get("id") in weak_set:
                    continue
                if nid in (e.get("head"), e.get("tail")):
                    rows.append({"edge": e.get("id"), "head": label.get(e.get("head")),
                                 "relation": e.get("relation"), "tail": label.get(e.get("tail")),
                                 "evidence": [{"source_id": x.get("source_id"), "paragraph_id": x.get("paragraph_id"),
                                               "anchor_id": x.get("anchor_id")} for x in (e.get("evidence") or [])]})
        elif kind == "relation":
            for e in edges:
                if e.get("id") in weak_set:
                    continue
                if e.get("relation") == q.get("relation"):
                    rows.append({"edge": e.get("id"), "head": label.get(e.get("head")),
                                 "tail": label.get(e.get("tail")),
                                 "evidence": [{"source_id": x.get("source_id"), "paragraph_id": x.get("paragraph_id")}
                                              for x in (e.get("evidence") or [])]})
        elif kind == "cross_paper":
            nid = q.get("entity")
            srcs = collections.Counter()
            for e in edges:
                if e.get("id") in weak_set or nid not in (e.get("head"), e.get("tail")):
                    continue
                for x in e.get("evidence") or []:
                    srcs[x.get("source_id")] += 1
            rows = [{"source_id": s, "evidence_rows": c} for s, c in sorted(srcs.items())]
            if len(srcs) < 2:
                rows.append({"verdict": "cross-paper claim NOT supported: evidence from only %d source(s)" % len(srcs)})
        else:
            errors.append("G12 %s has unknown kind %r (entity/relation/cross_paper)" % (qid, kind))
        out_q.append({"id": qid, "question": q.get("question") or "", "kind": kind,
                      "answered": bool([r for r in rows if "verdict" not in r]), "rows": rows,
                      "weak_edges_excluded": sorted(weak_set)})

    metrics = {
        "nodes": len(nodes), "edges": len(edges),
        "edges_with_complete_evidence": ev_ok,
        "evidence_coverage": round(ev_ok / len(edges), 3) if edges else 0.0,
        "duplicate_triples": sum(v - 1 for v in seen.values() if v > 1),
        "duplicate_rate": round(sum(v - 1 for v in seen.values() if v > 1) / len(edges), 3) if edges else 0.0,
        "orphan_nodes": len(orphans),
        "edges_inferred_weak": len(weak),
        "edges_per_source": dict(per_source),
        "relations_used": dict(collections.Counter(e.get("relation") for e in edges)),
        "nodes_per_type": dict(collections.Counter(n.get("type") for n in nodes)),
        "merges": len(merges), "do_not_merge": len(dnm),
        "queries": len(out_q), "queries_answered": sum(1 for q in out_q if q["answered"]),
    }

    if args.claims:
        claims = []
        for e in edges:
            if e.get("evidence"):
                claims.append({"id": e.get("id"),
                               "claim": "%s || %s || %s" % (label.get(e.get("head")), e.get("relation"),
                                                           label.get(e.get("tail"))),
                               "kind": "relation",
                               "anchors": [{"anchor_id": x.get("anchor_id"), "quote": x.get("quote")}
                                           for x in e["evidence"]]})
        with open(args.claims, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"claims": claims}, fh, ensure_ascii=False, indent=1)
        print("derived %d claims -> %s (now run pg_evidence.py check on it)" % (len(claims), args.claims))

    print("graph: %d nodes, %d edges | evidence coverage %d/%d | duplicates %d | orphans %d | weak %d"
          % (metrics["nodes"], metrics["edges"], metrics["edges_with_complete_evidence"], metrics["edges"],
             metrics["duplicate_triples"], metrics["orphan_nodes"], metrics["edges_inferred_weak"]))
    for q in out_q:
        print("query %-3s %-42s answered=%s rows=%d"
              % (q["id"], (q["question"] or q["kind"])[:42], q["answered"], len(q["rows"])))
    for w in warns:
        print("WARN  %s" % w)
    for x in errors:
        print("FAIL  %s" % x)
    print("graph check: %s" % ("PASS" if not errors else "%d error(s)" % len(errors)))
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)) or ".", exist_ok=True)
        with open(args.report, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"ok": not errors, "errors": errors, "warnings": warns, "metrics": metrics,
                       "queries": out_q}, fh, ensure_ascii=False, indent=1)
        print("report -> %s" % args.report)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
```
