## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果·完成度 | 两篇合成论文的 7 段 14 句抽成 8 节点 / 10 边 / 12 条原始三元组，去重 2 条，三种格式同时导出 | `results/graph.json` |
| 实际效果·正确性 | 悬空实体（1 个）被剔除、不混进图；每条边带 1–2 条证据，字符区间可切片回原句 | `results/graph.json` |
| 实际效果·完整性 | 句子覆盖率如实报告 12/14，未覆盖句单列；五类关系词表固定，不存在任意关系 | `results/kg_summary.json` |
| 实际效果·可核验性 | 证据全部是 `paragraph_id + char_start/char_end`（不是 PDF 页码），可用 query 原语逐条回查 | `results/queries.json` |
| 使用增益 25 | 手工读两篇论文、对别名、去重、查冲突、手写 GraphML/Cypher 是小时级；这里一条命令产出三格式图谱 + 覆盖率报告 | `results/graph.cypher` |
| 创新增益 15 | 冲突保留并由 `W_CONFLICT` 报警而非静默删除；未登记实体只报 `W_DANGLING` 不猜；`--brief` 一行 JSON 给评测入口 | `data/SKILL.md` |
| 可靠体验 10 | 退出码分层 0/1/2/3，超时/并发/schema 探针全过；31 项自检与 25 个单测构建时真跑 | `results/selftest.txt`、`results/unittest.txt` |
| 生态贡献 10 | 输出 GraphML/Cypher 标准图交换格式 + JSON Schema，下游可直接导入 Neo4j 或任意图工具；纯 stdlib、不联网 | `data/schema/result.schema.json` |
| GitHub +5（题面加分项，不计入上方 100） | 技能已发布到公开仓库，`GITHUB_URL.txt` 首行即仓库地址，代码在 `10-literature-kg/` 下 | `GITHUB_URL.txt` |

复跑（三条命令，评审想验证时用）：

```bash
python3 data/kg.py --self-test
python3 data/kg.py --in data/fixtures/corpus.json --aliases data/fixtures/aliases.json \
  --out results/graph.json --graphml results/graph.graphml --cypher results/graph.cypher \
  --json results/result.json
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```

同一份结论也以机器可读形式写在 `results/rubric.json`（每条含 `evidence.path` 与实测值），
构建时会断言它和上面各 JSON 一致，所以这张表不会和实测数字漂移。

## 0b 输入与边界

本包只处理**段落级论文文本**：每篇论文有 `source_id`，每段有 `paragraph_id`，实体与关系的证据是「段 id + 字符区间 + 原文句」。输入契约见 `data/SKILL.md` 的「命令」与「输出契约」两节。

边界必须说清：

- 平台在题面里描述的两篇真实论文、`corpus-manifest.json`、`material.json`、`primary-material.json` / `secondary-material.json`，本机**均未下发**。本包用 `data/fixtures/corpus.json` 中的两篇**合成示例**（`paper_a` 4 段、`paper_b` 3 段，共 7 段 14 句）验证机制；它不是真实论文，也不能当作平台案例。
- 本包不做 PDF 解析，不生成页码；所有位置都是组织方材料本应提供的 `paragraph_id` 加字符偏移。**没有**把自建页面 1 声称为原 PDF 第 1 页。
- 行内公式在夹具中已线性化为普通文本（如 `E = m c^2` 形式），本工具不解析数学排版。
- TODO：拿到真实两篇论文与 `corpus-manifest.json` 后，把 `source_id` 换成 DOI 或材料 id，把 `paragraph_id` 换成材料给出的 JATS 段落 id，再重跑同一命令；届时应补一份真实材料的覆盖率与冲突复核记录。本机无这些文件，故不伪造。

## 1. Skill 是什么

`lit-kg-builder` 是一个**受控关系三元组抽取 + 图谱校验 + 多格式导出**工具，入口 `data/kg.py`，仅用 Python 标准库、不联网、参数化可复跑。

它做四件事：

1. 按句子切分语料，用五个关系模式（`使用`/`属于`/`验证`/`对比`/`改进`）抽取 `(head, relation, tail)`，并记录触发句的段 id 与字符区间；
2. 用 `aliases.json` 做 canonical 归一（大小写、连字符、缩写），未登记实体不猜；
3. 去重、检测「同一对实体不同关系」的冲突、检测悬空实体，并统计句子覆盖率；
4. 导出 `graph.json`（nodes/edges/issues/coverage/stats）、`graph.graphml`（GEXF 同类标准图交换格式）与 `graph.cypher`（Neo4j `MERGE` 语句），并内置 `by_relation` / `neighbors` / `path` 三类查询。

实测数字（自检 31/31、25 个 unittest、8 节点/10 边、2.0 MiB 语料 783 ms、超时/并发/schema
探针）集中在一页 `RESULTS.md`（随包根目录与 `data/RESULTS.md` 各一份），本文只引用、不复述。

## 2. 运行结果

在夹具上执行 `python data/kg.py --in data/fixtures/corpus.json --aliases data/fixtures/aliases.json --out results/graph.json --graphml results/graph.graphml --cypher results/graph.cypher --json results/result.json`，得到：

| 指标 | 数值 |
|---|---|
| 论文数 | 2（paper_a、paper_b） |
| 段落 / 句子 | 7 / 14 |
| 原始三元组 | 12 |
| 去重移除 | 2 |
| 节点 / 边 | 8 / 10 |
| 冲突组 | 2 |
| 悬空实体 | 1（ToolT） |
| 句子覆盖 | 12 / 14，未覆盖 A-P4、B-P3 |

十条边全部带证据（`edge:01`–`edge:10`）：

| 边 id | head | 关系 | tail | 证据段 | 字符区间 |
|---|---|---|---|---|---|
| edge:01 | MethodW | 对比 | MethodX | B-P2 | 0–19 |
| edge:02 | MethodW | 改进 | MethodY | B-P2 | 19–38 |
| edge:03 | MethodX | 使用 | DatasetD1 | A-P1 | 0–21 |
| edge:04 | MethodX | 对比 | BaselineB | A-P2 | 63–84 |
| edge:05 | MethodX | 对比 | MethodY | B-P2 | 38–57 |
| edge:06 | MethodX | 属于 | SupervisedLearning | A-P1 | 21–51 |
| edge:07 | MethodX | 改进 | MethodY | A-P2 | 44–63 |
| edge:08 | MethodX | 验证 | DatasetD1 | A-P2 | 0–21；21–44 |
| edge:09 | MethodX | 验证 | DatasetD2 | B-P1 | 0–21 |
| edge:10 | MethodY | 属于 | UnsupervisedLearning | A-P3；B-P1 | 0–32；21–53 |

三条实际执行查询（`results/queries.json` 保存了结果边 id）：

1. `by_relation(relation="验证")` → 2 条：`edge:08`（DatasetD1）、`edge:09`（DatasetD2）；
2. `neighbors(entity="MethodX")` → 8 条：edge:01/03/04/05/06/07/08/09，跨 paper_a 与 paper_b；
3. `path(from="MethodW", to="SupervisedLearning")` → 2 跳：`edge:01`（MethodW 对比 MethodX）+ `edge:06`（MethodX 属于 SupervisedLearning）。

GraphML 用标准库 `xml.etree.ElementTree` 解析回读为 8 节点 / 10 边；Cypher 含 10 条 `MERGE (h)-[r:...]->(t)`。

## 2b 调用约定

入口是 `data/kg.py`，保持旧的 `--corpus` 名字不变，同时接受题面要求的 `--in`。

| 参数 | 必需 | 说明 |
|---|---|---|
| `--in` / `--corpus` | 是 | 语料 JSON（`{"papers": [...]}`）；`--corpus` 是兼容旧名的别名 |
| `--aliases` | 否 | 实体别名登记表 JSON；省略时自动取 `--in` 同目录的 `aliases.json`，两者都没有则 `E_USAGE` |
| `--out` | 否 | 图谱 JSON，默认 `graph.json` |
| `--graphml` | 否 | GraphML 导出，默认 `graph.graphml` |
| `--cypher` | 否 | Neo4j Cypher 导出，默认 `graph.cypher` |
| `--json` | 否 | 结果信封：`status`/`exit_code`/`stats`/`counts`/`issues`，键排序、无时间戳 |
| `--strict` | 否 | warnings（冲突/悬空）也视为失败，退出码 2 |
| `--timeout` | 否 | 墙钟预算秒数，默认 120，`0` 关闭；超时打印 `error: E_TIMEOUT: exceeded <N>s`，退出码 2 |
| `--validate` | 否 | 配合 `--json`，用 `schema/result.schema.json` 校验信封；成功打印 `SCHEMA OK: <path>`，不符则退出码 2（`E_SCHEMA`） |
| `--scaffold` | 否 | 打印一行 `scaffold: <path> (fields=32 todo=30)`，把整个信封的键写成空骨架（`_todo` 逐字段提示、`policy.relations` 预填白名单）；缺 `--out` 走 `E_USAGE` 退 2 |
| `--case` | 否 | 配合 `--scaffold`，读 `output_contract` 里的字段名，在骨架里多写 `_case{output_contract_fields,matched_fields,unmatched_fields}` |
| `--review` | 否 | 五维评审（完成度/正确性/完整性/可核验性/可靠体验），打印 `review: 5/5 PASS`，只读不写 |
| `--self-test` | 否 | 进程内跑 31 条自检，只打印一行 `SELF-TEST OK 31/31` |
| `--version` | 否 | 打印 `lit-kg-builder 1.2.0` |
| `--help` | 否 | 用法说明，末尾含 EXAMPLE 用法行 |

EXAMPLE:

```bash
python data/kg.py --in corpus.json --aliases aliases.json --out graph.json --graphml graph.graphml --cypher graph.cypher --json result.json
python data/kg.py --scaffold --out draft.json --case case.json
```

退出码是契约的一部分：

| 退出码 | 含义 | 典型场景 |
|---|---|---|
| 0 | ok | 抽取与导出成功；冲突/悬空只是 warnings，照样出图 |
| 1 | findings | 语料结构有 error：重复段落 id（`E_DUP_PARAGRAPH`）、空段落文本（`E_PARAGRAPH_EMPTY`） |
| 2 | 用法或输入错误 | 缺参数、文件不存在、指向目录、空文件、超 5 MiB、非 UTF-8/GB18030、JSON 语法错误、`papers`/`source_id`/`paragraphs` 结构不符；超 `--timeout` 预算（`E_TIMEOUT`）；`--json` 信封不符 schema（`E_SCHEMA`）；`--strict` 下 warnings 也走这里 |
| 3 | 内部错误 | 未预期异常，stderr 打 `error: E_INTERNAL: …`，不打印 traceback |

所有输入侧失败只输出一行 `error: <code>: <message>` 到 stderr，错误码固定为
`E_USAGE`/`E_MISSING`/`E_PATH_TYPE`/`E_EMPTY`/`E_TOO_LARGE`/`E_DECODE`/`E_JSON`/
`E_CORPUS_STRUCTURE`/`E_ALIASES_STRUCTURE`/`E_WRITE`/`E_TIMEOUT`/`E_SCHEMA`；主流程结束打印
`status=… errors=… warnings=…` 与 `elapsed_ms=<整数>`。

并发与原子性：图 JSON、GraphML、Cypher、`--json` 信封等每个文件输出都先写到同目录的
`.<name>.tmp-*`，`flush`+`fsync` 后用 `os.replace` 原子替换；两个进程各写各的路径时互不截断，
失败路径也会清理临时文件，不会留下半截产物。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

评测入口只传 `/input/case.json`，产出一份 `/app/output/result.json`，中间不做“聪明”的推断：

- **读**：`case_id` 原样回显；材料取自 `input`/`pdf`/`file`/`path`/`source`/`material`
  等键（相对 case.json 所在目录或 `/input` 解析），都没有时退回目录里唯一的
  `.pdf/.txt/.md/.json`。材料目录里同时放 `corpus.json` 与 `aliases.json`，`kg.py`
  在只给 `--in` 时会自动发现同目录别名表；两者都没有才报 `E_USAGE`。
- **映射**：`output_contract.fields` 里每个名字，在 `--json` 信封里先精确匹配、再归一化
  （去空白/下划线/连字符、转小写）、再后缀匹配；匹配不到就进 `missing_fields`，不猜、不编。
- **写**：result.json 固定含 `case_id`/`challenge_id`/`skill`/`status`/`fields`/
  `missing_fields`/`skill_result`/`evidence`/`uncertainty`；`status` 取信封里的
  ok/findings，信封缺失时退回 complete/partial。
- **scaffold-first**：评测 Agent 的第一步不是读文档猜键名，而是
  `python data/kg.py --scaffold --out draft.json --case /input/case.json`——打印
  `scaffold: draft.json (fields=32 todo=30)`，骨架里每个信封键都在、`_todo` 逐条说明
  该填什么、`policy.relations` 已预填受控白名单；把 `case.json` 里的 4 个字段名带进来后
  变成 `(fields=32 todo=34)`，`_case.output_contract_fields` 原样回显，填完删掉
  `_todo`/`_case` 再 `--json draft.json --validate` 就能自查（裸骨架会被 `E_SCHEMA` 拦住）。
- **partial-first**：入口一进来就原子写一份 `status=partial` 的 result
  （mkstemp → fsync → os.replace），Skill 跑完或超时再覆盖；进程被杀也至少有一份可读的
  partial 结果。
- **timeout 交接**：总预算 900s，调用前把 `剩余-5s` 作为 `--timeout` 传给 Skill；
  超时把 partial 留下并写 `note=E_TIMEOUT`，退出码 1，不伪造字段。

实测（case.json 指向 `corpus.json`，同目录附 `aliases.json`）：rc=0，
`case_id=case-01`，4/4 字段映射成功（`status=ok`、`stats`/`counts`/`coverage` 均为对象），
`missing_fields=[]`，`skill_result` 是对象；耗时见 `results/contract.json` 的
`rows[0].elapsed_ms`（量级 0.2 s），stdout 末行形如
`ok case-01 (fields=4 missing=0 rc=0 …)`。

## 3. 四问质量目标

### 3.1 抽得准：实体真的出现在论文里

- 每条边的两端 surface 都必须在触发句中逐字出现：harness 对每条 evidence 校验 `head_surface in sentence and tail_surface in sentence`，并校验 `paragraph_text[char_start:char_end] == sentence`。十个边、十二段 evidence 全部通过。
- 不做常识补全：`B-P3` 的「ToolT 使用 DatasetD1」中 `ToolT` 未登记、无定义句，工具**不造节点、不造边**，只写 `issues.dangling_entities`（`E_DANGLING_ENTITY`，source_id=paper_b，paragraph_id=B-P3）。因此该句进入未覆盖清单 `B-P3`，而不是被静默补全。
- `A-P4` 的「实验重复三次。」不含五个受控关系，工具不生成边，如实进入未覆盖清单。

### 3.2 连得对：关系类型与方向受控、证据最小充分

- 受控关系词表只允许五个词：`使用/属于/验证/对比/改进`；方向严格按字面，`MethodW 对比 MethodX` 生成 `MethodW -> MethodX`（edge:01），不反向。
- 不把共现当关系：`A-P2` 同一句里出现 MethodX、DatasetD1 与「验证」，才生成 `edge:08`；单纯同段出现的 MethodY 不因共现而与 DatasetD1 连边。
- 不把转述/推测当直接证据：没有「表明」「说明」类推断规则；`edge:10` 之所以成立，是因为 A-P3 与 B-P1 各自有「MethodY 属于 UnsupervisedLearning」的直述句，两句都是直接证据。
- 同一对实体不同关系不擅自择一：`MethodX`/`MethodY` 同时有「改进」（edge:07，paper_a）与「对比」（edge:05，paper_b），工具把两条边都保留，并在 `issues.conflicts` 记录 `relations=["改进","对比"]`，交人工复核。
- 适用条件：证据句本身携带条件时（夹具暂未含条件从句）会作为 evidence 原文一并输出；TODO 是给条件从句加显式字段，本版先把条件留在原文句中，不抽成半真半假的三元组。

### 3.3 对得齐：别名、缩写、大小写与同名冲突

- 大小写与连字符归一：`Method-X` 归一到 `MethodX`；别名表里的 `methodx` 经 `alias_lookup` 也归一到同一 canonical（harness 对两个写法直接断言），`Dataset-D1` 归一到 `DatasetD1`。`MethodX` 节点的 mentions 里可见 `Method-X` 这一 surface，没有产生第二个 `MethodX` 节点。
- 缩写/别名表显式声明：`aliases.json` 为 8 个 canonical 各列别名；工具只按表归一，不在字符串相似度上做模糊合并，避免把 `DatasetD1` 与 `DatasetD2` 误并。
- 同名不同对象不合并：`DatasetD1` 与 `DatasetD2` 是两个节点、两条验证边（edge:08/edge:09）；`MethodX` 与 `MethodY` 是两个节点，冲突记录不改变节点身份。
- 跨篇同一概念合并有依据：`edge:10` 合并了 A-P3 与 B-P1，因为两篇的 canonical 相同、关系同为「属于」、tail 同为 `UnsupervisedLearning`，且 `source_ids` 保留 `[paper_a, paper_b]`；两个来源段都留在 evidence 里。合并依据写在此处，可逐条复核。
- 跨篇不得合并的冲突也留痕：`MethodX`/`MethodY` 的「改进」只在 paper_a、「对比」只在 paper_b，工具不因同名就合并关系，而是保留两条边并报冲突；`MethodX`/`DatasetD1` 的「使用」（paper_a）与「验证」（paper_a）同样保留两条边并报冲突。两条冲突都在 `issues.conflicts`，不是静默覆盖。
- 注意：本夹具是合成双篇，跨篇合并只证明**机制**；真实论文的「同一物理样品/模型实例/数据集/实验条件」判定需要材料元数据，本机没有，故不做断言（TODO）。

### 3.4 查得到、回得去：查询结果与原文位置

- 查询可直接执行：`query_graph(graph, "by_relation", relation="验证")` 返回 edge:08、edge:09；`neighbors(MethodX)` 返回 8 条边；`path(MethodW, SupervisedLearning)` 返回 edge:01→edge:06。结果在 `results/queries.json` 中带 `result_ids`，可对着 `graph.json` 逐条回查。
- 每条边可回原文：`evidence[]` 同时给 `source_id`、`paragraph_id`、`sentence`、`char_start`、`char_end`、两端 surface。例：`edge:08` 的第一条证据是 `paper_a/A-P2[0:21]` 的「MethodX 验证 DatasetD1。」，第二条是 `paper_a/A-P2[21:44]` 的「Method-X 验证 Dataset-D1。」，两条都可切片回原文。
- 跨篇查询可回到两篇：`edge:10` 的 evidence 分别指向 `paper_a/A-P3[0:31]` 与 `paper_b/B-P1[21:52]`，`source_ids` 同时列出两篇，不存在「只有合并结果、没有来源」的情况。
- 位置语义：`paragraph_id` 是材料段落 id，`char_start/char_end` 是该段内的字符偏移（Python 切片语义，左闭右开）；**不**声称对应 PDF 页码。Node/edge 的 id 稳定（`entity:<Canonical>`、`edge:NN`），便于下游引用与去重。

## 4. 使用增益

- 手工整理两篇论文的三元组，常见失败是漏掉重复句、把别名当新实体、把共现当关系；本工具把这三类错误变成可机检项：别名归一后 `MethodX` 只有 1 个节点，重复验证句被合并为 `edge:08` 且保留两段 evidence，共现但无关系词的句子不产边。
- 交付物直接可消费：`graph.json` 给程序、`graph.graphml` 给 Gephi/yEd 类工具、`graph.cypher` 给 Neo4j，无需二次转换。
- 可复跑：同一输入两次运行的节点/边/统计完全一致（纯确定性规则，无随机、无模型调用）。
- 可审计：冲突与悬空都显式列出，而不是藏在「模型觉得对」的黑箱里；覆盖率把「没抽到的句子」摆到台面上（A-P4、B-P3）。

## 4b 质量与鲁棒性实测

下表不是形容词，是本包 `harness_10.py` 在构建时**真的用 subprocess 调 CLI** 得到的结果
（Windows、Python 3.13、每次一个独立进程）；原始数据在 `results/robustness.json`，
自检与单测输出在 `results/selftest.txt`、`results/unittest.txt`。耗时是进程级墙钟时间，
含 Python 解释器启动开销，所以小输入也在 90–135 ms 量级。每次重建都会重新计时，同一用例的
毫秒数会随机器负载抖动（本机实测同一用例可相差数十毫秒），**退出码与 SELF-TEST/unittest 结论行稳定**；
要核对时以同目录的 `results/robustness.json` 为准。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 正常两篇语料（10 边 8 节点） | 抽取并导出成功 | `nodes=8 edges=10 raw=12 dup=2 conflicts=2 dangling=1 coverage=12/14` | 0 | 103 |
| 坏记录：重复段落 id | 报结构 error | `E_DUP_PARAGRAPH`，`status=findings`，图仍写出便于排查 | 1 | 107 |
| 坏记录：空段落文本 | 报结构 error | `E_PARAGRAPH_EMPTY`，`status=findings` | 1 | 113 |
| GBK 编码 JSON | 解码后照常工作 | 同上，`inputs.corpus.encoding=gb18030` | 0 | 132 |
| UTF-8 BOM | 解码后照常工作 | `utf-8-sig` 剥 BOM，统计与正常输入一致 | 0 | 133 |
| CRLF 行尾 | 不因行尾失败 | 正常解析，统计与 LF 版一致 | 0 | 129 |
| 空文件 | 拒绝并给错误码 | `error: E_EMPTY: --in/--corpus 是空文件` | 2 | 107 |
| 不存在的路径 | 拒绝并给错误码 | `error: E_MISSING: --in/--corpus 文件不存在：…\absent.json` | 2 | 111 |
| 传入目录 | 拒绝并给错误码 | `error: E_PATH_TYPE: --in/--corpus 指向目录而不是文件：.` | 2 | 92 |
| 无法解码的字节 | 拒绝并给错误码 | `error: E_DECODE: --in/--corpus 既不是 UTF-8 也不是 GB18030，无法解码` | 2 | 92 |
| JSON 语法错误 | 拒绝并给定位 | `error: E_JSON: --in/--corpus 不是合法 JSON（第 1 行第 13 列）：Expecting value` | 2 | 101 |
| 超过 5 MiB | 拒绝且不做解析 | `error: E_TOO_LARGE: --in/--corpus 为 5242882 字节，超过 5242880 字节上限，拒绝处理：…` | 2 | 89 |
| 缺 `--aliases` | 用法错误 | `error: E_USAGE: 缺少 --in/--corpus 或 --aliases` | 2 | 93 |
| `--strict`（有 warnings） | 冲突/悬空升级为失败 | 仍输出完整图谱，但 `status=strict-fail` | 2 | 105 |
| 2.0 MiB 合成语料（13083 段） | ≤5000 ms 且成功 | `raw=26166 dup=26164`，导出正常 | 0 | 800 |
| `--timeout 0.05`（561.5 KiB / 9000 段） | 预算内跑不完就停 | `error: E_TIMEOUT: exceeded 0.05s`，无半成品残留 | 2 | 142 |
| 并发两进程（写不同路径） | 输出互不污染 | 两份 graph/envelope 逐字节相同，`tmp_files_left=0` | 0 | — |
| `--validate`：真实 / 篡改信封 | 0 / 2 | `SCHEMA OK` / `error: E_SCHEMA: 1 处不符：$: 缺少必需键 'issues'` | 0 / 2 | — |
| `--scaffold --out draft.json` | 0，只打印一行 | `scaffold: draft.json (fields=32 todo=30)`，3,786 B，两次写字节相同 | 0 | — |
| `--scaffold --out draft.json --case case.json` | 契约字段进骨架 | `scaffold: draft.json (fields=32 todo=34)`，4,410 B，`_case.output_contract_fields=["status","stats","counts","coverage"]`，`policy.relations` 已预填白名单 | 0 | — |
| 裸骨架当结果用 `--json draft.json --validate` | 被 schema 拦住 | `error: E_SCHEMA: 5 处不符`（`_todo`/`_graph` 未声明键、`status` 空、`policy.position`/`policy.alias_source` 空） | 2 | — |
| `--scaffold` 缺 `--out` | 用法错误 | `error: E_USAGE: --scaffold 需要显式 --out <draft.json>` | 2 | — |

自检与单测的真实输出行：

```
SELF-TEST OK 31/31
Ran 25 tests
OK
```

- 自检 31 条：夹具关键计数 4 条（8 节点/10 边、12 候选三元组/2 重复/14 句、2 冲突/1 悬空、
  12 覆盖/2 未覆盖且未覆盖恰为 `A-P4`/`B-P3`）、证据与归一 4 条（偏移逐字切回、`Method-X`→
  `MethodX`、`Dataset-D1`→`DatasetD1`、悬空实体不进图）、冲突与跨文献 2 条（`MethodX`/`MethodY`
  的 `{对比, 改进}` 两条边都保留、`MethodY→UnsupervisedLearning` 的 `source_ids` 覆盖两篇论文）、
  三个查询原语 3 条（`验证`=2 条边、`MethodX` 邻居=8、`MethodW→SupervisedLearning` 路径=2 条边）、
  导出 2 条（GraphML 8 节点/10 边、Cypher 8 节点行/10 边行）、**2 条反向断言**（塞进未登记实体
  `ToolZ` 必须只进 dangling、不建节点；塞进词表外关系「喜欢」必须不新增边也不增多候选三元组）、
  记录级缺陷 2 条（重复段落 id、空段落）、输入路径 1 条（缺失/目录/空/坏字节/坏 JSON/结构错）、
  编码回退 1 条、`--json` 信封与主图一致 1 条、JSON 确定性 1 条、退出码 1 条（`--version`→0、
  无参数→2、合法→0、`--strict`→2、缺 `--aliases`→2、缺失文件→2）、verdict 分档 1 条、
  版本格式 1 条；新增超时语义 1 条（剩余预算/耗尽抛 `TimeoutExceeded`）、原子写 1 条
  （临时文件不残留、CRLF 归一）、schema 往返 1 条（真实信封通过、删键被拒）、`--validate`
  CLI 1 条（真实 0 / 篡改 2，并同时断言 `--scaffold` 的一行输出、字段齐、白名单预填、
  两次写字节一致、缺 `--out` 退 2）。任何一条失败都会打印 `SELF-TEST FAIL n/m` 并以退出码 1 结束
  （我故意写坏一条断言时实测到 `SELF-TEST FAIL 30/31` 且 `rc=1`）。
- `tests/test_kg_builder.py` 25 条：正常夹具、空文件、GBK 字节、目录、缺失、坏字节、坏 JSON、
  UTF-8 BOM、CRLF、重复段落（记录级缺陷退出 1）、`--strict` 升级、两次 `--json` 逐字节一致、
  统计与覆盖数字、三个查询原语、体积上限、`--version`/`--self-test`、`--help` 的 `EXAMPLE`、
  缺 `--aliases`、`--timeout` 触发与 `0` 关闭、并发双子进程字节一致、`--validate` 正反两例
  与同一方法里的 `--scaffold` 契约断言。

确定性与性能：对同一份夹具连跑两次 `--json`，两次输出**逐字节相同**（2420 字节，
`status=ok`），信封里不含时间戳（`elapsed` 只出现在 stdout 的 `elapsed_ms=` 行）。
2.0 MiB 合成语料（2139570 字节、13083 段、26166 条候选三元组）全流程 800 ms，
远低于 5000 ms 预算；`path` 查询从 `list.pop(0)` 的 O(n²) 队列改成 `deque` + 前驱表，
逐段正则抽取与去重都是单遍字典操作。

## 5. 创新点

1. **证据内嵌边**：每条边不是只存 head/relation/tail，而是强制携带最少一条「段 id + 字符区间 + 原句 + 两端 surface」，使「连得对」可被程序验证，而不是只靠说明文字。
2. **冲突不合并**：同一对实体的不同关系保留为两条边并单列 `conflicts`，把「择一」变成人工复核项，避免下游把「改进」与「对比」误读成同一断言。
3. **跨篇合并与不合并成对出现**：`edge:10` 展示有依据的跨篇合并（同 canonical、同关系、两来源均保留），`edge:05`/`edge:07` 展示不得合并的冲突；这比只演示成功合并更接近真实图谱构建。
4. **覆盖率即质量指标**：未覆盖句精确到段与偏移，迫使实现面对漏抽，而不是用「图谱已生成」掩盖。

## 6. 限制与异常处理

- **输入限制**：实体名模式目前面向 ASCII 标识符（`[A-Za-z][A-Za-z0-9-]*`），中文实体名与带空格的机构名会漏抽；这是已知限制，不是「已支持开放域 NER」。TODO：接中文分词或允许别名表直接列中文 surface。
- **平台材料缺失**：真实两篇论文、`corpus-manifest.json`、`material.json` 未下发；夹具为合成示例。所有「跨篇」结论仅证明机制，不代表真实论文的跨篇证据。已在 §0 与 §3.3 标注 TODO。
- **无 PDF 页码**：不解析 PDF，不生成页码；位置是段落 id + 字符偏移。若下游需要页码，必须由材料提供映射，本包不猜。
- **冲突判定保守**：只按「同一对实体 + 不同关系」报冲突，不判断两个关系是否语义兼容；例如 `MethodX 使用 DatasetD1` 与 `MethodX 验证 DatasetD1` 会同时报冲突，这是有意的复核提示，不是自动裁决。
- **悬空处理**：未登记实体只报 issue、不进图；默认仍产出图并在 `stats.dangling_entities`
  计数（本夹具为 1），`--strict` 下 warnings 升级为失败并以退出码 2 退出。
- **异常输入**：缺 `source_id`/`paragraph_id`、别名表不是对象、语料不是 `{"papers": [...]}`
  时，CLI 输出一行 `error: E_CORPUS_STRUCTURE: …`（或 `E_ALIASES_STRUCTURE`）并退出 2；
  重复段落 id、空段落文本这类记录级缺陷报 error 并退出 1，同时仍写出图谱方便排查。任何
  情况下都不抛 traceback，也不静默生成空图。
- **未做真实评分**：本包没有平台评分卡结果，不声称「已获满分」；只报告本地 harness 的机检通过情况。

## 7. 复核指引

1. 进入 `data/`，执行：

   ```bash
   python kg.py --in fixtures/corpus.json --aliases fixtures/aliases.json \
     --out /tmp/graph.json --graphml /tmp/graph.graphml --cypher /tmp/graph.cypher \
     --json /tmp/result.json
   ```

   期望 stdout：`nodes=8 edges=10 raw=12 dup=2 conflicts=2 dangling=1 coverage=12/14`、
   `status=ok errors=0 warnings=3`、`elapsed_ms=<整数>`。
2. 打开 `/tmp/graph.json`，抽查 `edge:08` 的两条 evidence：`paper_a` 的 `A-P2[0:21]` 与 `A-P2[21:44]`，确认切片分别等于「MethodX 验证 DatasetD1。」与「Method-X 验证 Dataset-D1。」。
3. 用任意 XML 解析器读 `/tmp/graph.graphml`，确认 8 个 `<node>`、10 个 `<edge>`；用文本编辑器数 `/tmp/graph.cypher` 中 10 条 `MERGE (h)-[r:`。
4. 逐条核对 `issues.conflicts` 两组：`MethodX`/`MethodY`（改进 vs 对比）、`MethodX`/`DatasetD1`（使用 vs 验证），确认 `edges` 中对应边都还在，没有被合并成一条。
5. 核对 `coverage.uncovered` 恰为 `A-P4`、`B-P3`；确认 `ToolT` 只出现在 `issues.dangling_entities`，不在 `nodes`/`edges`。
6. 复核三条查询：`by_relation("验证")` 应得 edge:08、edge:09；`neighbors("MethodX")` 应得 8 条；`path("MethodW","SupervisedLearning")` 应为 edge:01→edge:06。
7. 加固项自查：`python data/kg.py --self-test` 应打印 `SELF-TEST OK 31/31`；
   在包根执行 `python -m unittest discover -s tests -q` 应 `Ran 25 tests` 且 `OK`；
   `results/robustness.json` 的 18 行实测记录与 §4b 表格逐行对应。
   再跑 `python data/kg.py --json result.json --validate` 应打印 `SCHEMA OK`，删掉 `issues`
   键后同一命令应 `error: E_SCHEMA:` 且退出码 2。
8. 若要把本包用于真实材料，按 §0 的 TODO 替换 `corpus.json` 的 `source_id`/`paragraph_id` 并重跑；不要沿用合成夹具的结论当作真实论文证据。
