# 输入格式与解析规则（G02）

`inspect_g02.py` 按以下优先级找图数据。找到一种即视为成功，并在 `sources` 里记录来源。

## 1. case.json（首选）

```json
{
  "case_id": "G02-001",
  "nodes": [{"id": "s1", "label": "用户上传原始流程图"}],
  "edges": [{"source": "s1", "target": "s2", "kind": "arrow", "label": "可选"}],
  "output_contract": {"status": "PASS|PARTIAL", "notes": "说明"}
}
```

- `nodes[].label` 缺省用 `id`；`edges[].kind` 缺省 `arrow`。
- `kind` 取值：`arrow`（默认，箭头）、`t_end`（T 型连接，末尾垂直横杠）、`dashed`（虚线回退）、`bidirectional`（双向箭头）、`line`（无箭头直线）。
- `edges[].label` 可选，渲染在边中点上方。

## 2. graph.json（同名/兼容）

接受 `{nodes, links}` 或 `{nodes, edges}`，`links` 里的 `source/target` 可为对象 `{id}` 或字符串；也接受 `id`+`label` 合并的节点表。

## 3. nodes.csv / edges.csv（或 links.csv）

- 表头含 `节点/名称/name/label/id` 视为节点表，取前两列；
- 表头含 `源/目标/source/target` 或 `from/to` 视为边表，取源、目标、可选类型/标签列。

## 4. task.md 里的 Markdown 表格（兜底）

- 含 `节点/实体/模块/步骤/环节/对象` 表头的表 → 节点表；
- 含 `关系/连线/箭头/边/链路/依赖/方向` 表头，或首两列表头含 `源/起点/from/开始` 的表 → 关系表；
- 忽略表头分隔行；单元格去空白、去反引号。

## 5. 「箭头行」文字（最后兜底）

形如 `图例：箭头 A → B → C` 的行，按 `→`/`->` 拆成链式关系；每段文字即节点名。

## 一致性与失败

- 边引用了不存在的节点 → 该边丢弃，记入 `notes`（不编造节点）。
- 同一对节点的重复边只保留第一条（不同 `kind` 时以首条为准并在 notes 提示）。
- 完全解析不到 → `nodes=[]`、`edges=[]`，`result.json.status="PARTIAL"`，notes 写「输入未提供可解析的图数据」。
