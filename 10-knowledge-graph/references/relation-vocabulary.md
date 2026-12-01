# 实体类型、关系词表与证据强度

> 配套 `SKILL.md` §3–§4。词表是**封闭**的：不在表内的关系不许进图（`kgcheck.py` 报 `G9`）。
> 每条关系都必须有 **方向**（`head -> tail`）与 **类型**（由两端的实体类型约束），并且**至少要一段逐字引文**支撑。

## 1. 实体类型（9 类）

| type | 中文 | 判定 | 常见错误 |
|---|---|---|---|
| `paper` | 论文 | manifest 里的 source_id 对应的一篇 | 把同一篇的 JSON/XML/MD 当成两篇 |
| `author` | 研究者 | 正文/manifest 点名的人 | 从引用格式里猜作者身份 |
| `material` | 材料/样品/电芯 | 具体物质、样品、器件 | 把"battery"这种泛称当具体样品 |
| `method` | 方法/模型/算法 | 可被"使用/比较/评测"的东西 | 把论文标题当方法 |
| `task` | 任务 | 预测/估计/分类这类目标 | 与 metric 混（SOC 是量，不是任务） |
| `metric` | 指标/量/参数 | 可被测量或报告的数值量 | 把数值本身做成节点（数值进 edge 的 condition/证据） |
| `finding` | 结论 | 作者陈述的发现 | 把综述转述当自己的发现（改用 `cited_other`） |
| `dataset` | 数据集 | 明确命名的数据集/语料 | 把"实验数据"泛称当数据集 |
| `institution` | 机构 | 单位、实验室 | 把期刊当机构 |

## 2. 关系词表（17 项）

| relation | 中文 | 方向（类型约束） | 什么时候建 | 反例（不许建） |
|---|---|---|---|---|
| `uses` | 使用 | paper/method → method/material/dataset | 原文说"用 X 做/建模" | 两段都提到 X（共现） |
| `applies_to` | 应用于 | method → material/task | 方法作用在某材料/任务上 | 材料反过来"使用"方法 |
| `targets` | 面向 | method → metric/task | 方法的估计/优化对象 | 方法"测量"了该量（那是 `measures`） |
| `measures` | 测量 | method → metric | 明确测量某量 | 从数值反推测量关系 |
| `has_parameter` | 含参数 | model/method → metric(参数) | 模型定义里列出该参数 | 参数出现在同一段就建边 |
| `evaluated_on` | 在…上评测 | method → material/dataset | 评测载体明确 | 用 A 的数据评 B |
| `outperforms` | 优于 | method → method | 原文给出比较结论 | **`condition` 为空时不许建** |
| `improves` | 改进 | method → method | 明确"改进自/改进了 X" | 两法都出现在引言里 |
| `compares_with` | 与…比较 | method/paper → method/paper | 明确做了对照 | 只是并列介绍 |
| `part_of` | 属于 | component → whole | 原文说"是…的一部分" | 推断出的结构（→ `inferred_weak`） |
| `has_property` | 具有性质 | material → metric/property | 材料属性被陈述 | 把测量值当性质 |
| `causes` | 导致 | factor → effect | 明确因果 | 相关即因果 |
| `supports` | 支持 | finding → finding/claim | 证据支持结论 | 同一篇的两个结论互推 |
| `contradicts` | 与…矛盾 | finding → finding | 两处结论冲突且都有原文 | 条件不同就判矛盾（先看 `condition`） |
| `reports` | 报告 | paper/method → finding/metric | 该篇报告了该结果 | 综述里转述别人的数字（→ `cited_other`） |
| `authored_by` | 作者 | paper → author | 论文正文点名作者 | 只用 manifest 拼写当证据 |
| `cites` | 引用 | paper → paper | 语料内两篇互相引用 | 参考文献列表里出现即建边（需正文陈述） |

**永远不许出现的关系**：`co_occurs`、`related_to`、`associated_with`、`is_related`。共现不是知识；把它们建出来是本题最常见的扣分点。

## 3. 证据强度（`strength`）

| 值 | 判定 | 查询是否使用 | 报告要求 |
|---|---|---|---|
| `direct` | 该篇论文自己直接陈述 | 用 | 无需额外说明 |
| `cited_other` | 转述他人/他篇的结果 | 用 | 报告里注明"转述"，不得说成本篇发现 |
| `inferred_weak` | 你的推断，原文没有直说 | **不用**（`kgcheck` 把该边列入 `weak_edges_excluded`） | 必须在 `uncertainties` 里逐条说明推断理由 |

## 4. 证据绑定四件套

每条边、每个节点的 `evidence[]` 都要有：

| 键 | 内容 | 判定 |
|---|---|---|
| `source_id` | 该材料在 manifest 里的 id | 必须能在 `papers[]` 找到 |
| `paragraph_id` | 组织方段落 id（如 `s1-p004`） | **不是** `p.3`/`page 3`（`kgcheck` 报 `G11`） |
| `anchor_id` | `pg_index.py` 索引里的锚点 id | 必须存在（`G4`） |
| `quote` | 引文 | **逐字子串**，含原文的连字符断行（`accu- rate`）与控制字符；打错了就是 `quote not found verbatim` |

跨段支撑要写多个 evidence 元素，**不能**把两段拼成一条引文。

## 5. 合并与不合并

```json
{"into": "n005", "aliases": ["SOC","SoC","state of charge"], "basis": "缩写展开一致，同一物理量", "sources": ["s1","s2"]}
{"a": "n003", "b": "n006", "reason": "EM=electrochemical model 与 ECM=equivalent circuit model 是不同对象"}
```

- 合并依据要能被第三人复核：同段并列定义 / 缩写展开 / 同一实验描述。
- **概念合并 ≠ 数据合并**：两篇都写 SOC，不代表同一批样品、同一条件、同一数值。
- 拿不准就不合并（保持两个节点 + 记 `do_not_merge`），比错并更安全。
