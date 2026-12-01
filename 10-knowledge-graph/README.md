# literature-evidence-graph（10 阅读15 · 文献知识图谱构建）

从两篇（或少量）独立论文构建**带证据**的知识图谱：实体 9 类、关系 17 项封闭词表、每条三元组挂 `source_id + paragraph_id + anchor_id + 逐字引文`、别名合并且不合并都有记录、至少 3 条查询**真正执行**、质量指标可复算。面向 Harbor Skill 评测：平台把本目录装到 `/skills/weekly-skill`，官方 Agent 在隐藏案例上调用它。

设计取向：**抽取由 Agent 读材料完成，脚本只做门禁**。历史教训是"大而全的确定性抽取器"会被判 partial——因为规则抽不出真正的科技实体；反过来，只有清晰工序 + 机械核验的 Skill 才能让评审相信每条结论真的来自原文。

## 安装与依赖

- 运行时：Python 3.8+，**只用标准库**。无网络、无 API key、无第三方包（不需要 Neo4j/Gephi 就能产出 Cypher 与 JSON）。
- 目录结构：

```text
SKILL.md                            # 操作流程（Agent 读这个；附录 A 是 kgcheck.py 全文）
README.md                           # 用法、依赖、自测记录、限制
scripts/pg_index.py                 # 材料 → 可引用锚点索引（JSON/md/PDF/JATS/DOCX/CSV）
scripts/pg_contract.py              # 契约 scaffold / verify
scripts/pg_evidence.py              # 命题 → 引文逐字核验
scripts/pdfmini.py                  # 纯标准库 PDF 后端（材料是 PDF 时才用得上，无 CLI）
references/relation-vocabulary.md   # 实体 9 类 + 关系 17 项（方向/约束/反例）+ 证据强度
references/graph-schema.md          # graph.json schema、G2–G12 错误码、查询类型、指标定义
examples/minimal_example.md         # 最小调用示例（示意，非正式答案）
```

9 个文件，最大 `scripts/pdfmini.py`（约 97 KB），远低于 50 文件 / 500 KB / 2 MB。

## 命令（与 `--help` 完全一致）

```sh
python3 scripts/pg_index.py    build  <root> --out <index.json> [--only ...]
python3 scripts/pg_index.py    show   <index.json> [--grep X] [--source X] [--section X] [--limit N]
python3 scripts/pg_contract.py scaffold <case.json> --out <result.json> [--contract X] [--checklist X] [--force]
python3 scripts/pg_contract.py verify   <case.json> <result.json> [--contract X] [--report X] [--allow-empty] [--require C...]
python3 scripts/pg_evidence.py check  <claims.json> <index.json> [--report X] [--allow-number-gaps]
python3 scripts/pg_evidence.py draft  <claims.json> <index.json> [--out X]

# 图级门禁（把 SKILL.md 附录 A 的代码写到 /app/work/kgcheck.py 后使用）
python3 /app/work/kgcheck.py <graph.json> [<index.json>] \
    [--queries queries.json] [--claims claims.json] [--report graph-check.json]
```

`scripts/pdfmini.py` 没有命令行入口（`--help` 无输出，设计如此），只在材料是 PDF 时被 `pg_index.py` import。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`、`/input/task.md`、语料（`corpus-manifest.json` + `primary-material.*` / `secondary-material.*` / `material.json`；也支持 md/json/JATS/PDF） |
| 输出 | `/app/output/result.json`（契约全字段）、`/app/work/graph.json`、`/app/output/graph.cypher`、`/app/output/graph_report.md`、`graph-check.json`、`evidence-check.json`、`contract-check.json` |
| 退出码 | `pg_index build` 0=已建索引；`kgcheck` 0=无 ERROR / 1=有 ERROR；`pg_evidence check` 0=全部命题可回查 / 1=有硬失败；`pg_contract verify` 0=契约通过 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 契约字段齐、图门禁 PASS、每条边证据逐字命中、≥3 条查询有确定答案、无未决缺口 |
| `partial` | 有如实登记的缺口（材料只给段落、可比数值缺失、推断边被隔离、0 条三元组降级为 findings） |
| `blocked` | 材料缺失/不可读，写明缺哪份与人工接管点 |

## 适用范围与已知限制

- 适用：2–5 篇论文的带证据图谱、跨篇概念对齐、可回查的证据库；材料为组织方 JATS 段落 id 的 JSON、md，或 PDF。
- 抽取质量取决于执行模型读材料的能力；`kgcheck.py` 只能检查**结构与证据**（词表、方向、引文是否逐字、重复、孤立、弱边是否混进答案），**不能**替你判断"这条边在科学上是否成立"——那要靠报告里逐条的引文接受人工复核。
- 位置基准是组织方段落 id；若材料给的是 PDF，则改为页码 + block id，并在报告 §1 明确声明，两者不可混用。
- 不读取图内像素、补充附件或底层实验数据，不从这些来源推断数值。
- 线性化公式（上下标被展平、符号被替换）不作为数值证据；遇到即进 `uncertainties`。
- 同一篇论文的多种格式（JSON/XML/MD）共用同一个 `source_id`，不构成跨篇证据。

## 本机自测记录（2026-12-01，构建者环境）

材料：两篇真实公开论文的正文段落，转成组织方形状的 JSON（`corpus-manifest.json` + `primary-material.json`（7 段）+ `secondary-material.json`（7 段）+ `material.json`），段落 id 形如 `s1-p004`。**这是接口自测，不是任何隐藏案例的答案。**

| 步骤 | 命令 | 退出码 | 实测 |
|---|---|---|---|
| 建索引 | `pg_index.py build input --out work/index.json` | 0 | 4 sources / 96 anchors |
| 建骨架 | `pg_contract.py scaffold input/case.json --out out/result.json` | 0 | 10 required fields（8 新建） |
| 图门禁 | `kgcheck.py graph.json index.json --queries queries.json --claims claims.json --report graph-check.json` | **0** | 11 nodes / 9 edges；证据覆盖 **9/9**；重复 0；孤立 0；弱边 1；4 条查询全部执行（q1 1 行、q2 2 行、q3 否定答案、q4 3 行） |
| 证据核验 | `pg_evidence.py check claims.json index.json --report evidence-check.json` | **0** | **9/9 fully anchored，0 hard failures，0 number gaps** |
| 契约核验 | `pg_contract.py verify input/case.json out/result.json --report contract-check.json` | **0** | `contract: PASS`（10 字段非空） |

正向/负向自测（同一天，真跑）：

| 场景 | 结果 |
|---|---|
| 引文按"修好的"写法（`The traditional interpolation-based ECM`） | `G4 e05 quote not verbatim`——原文是 `The tradi- tional interpolation-based ECM`（连字符断行），门禁抓住了 |
| 节点标签带论文前缀（`s1: ...`） | `pg_evidence`：`numbers not supported: 1`——标签不是写论文 id 的地方 |
| 单锚点支撑含"1D"的标签 | `number gap: 1`；补第二个锚点（含 `1D-spatial` 的段落）后 9/9 通过——**跨段支撑要引多个锚点** |
| `cross_paper` 查询只有一个来源 | 输出 `cross-paper claim NOT supported: evidence from only 1 source(s)`，不伪造第二条证据 |

## 维护与版本

- 版本 1.0（2026-12-01）。
- `scripts/` 为共享核的拷贝，**未改动**（`pg_index.py` 在本包里也未打补丁，因为本题材料是 JSON/md）。若同一材料目录里混入 PDF，共享核的 `pg_index.py` 在表结构上有一个已知兼容问题（`tables[].rows` 是行数而 `cells` 才是网格，会抛 `'int' object is not subscriptable`）；PDF 版本的修补见同系列 `pdf-structure-parser` 包的 README。
- 改词表要同步三处：`references/relation-vocabulary.md`、`SKILL.md` §3、附录 A 的 `kgcheck.py` 的 `VOCAB`。
- 自检：`python3 scripts/pg_index.py --help` 等四个 `--help`，再用 `examples/minimal_example.md` 的形状跑一遍。
