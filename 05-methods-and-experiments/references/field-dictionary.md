# 字段字典（方法与实验章节写作）

> `case.json` 的 `output_contract.required_fields` 优先。本表定义默认字段的语义与判定；字段名不同时按"字段名 → 语义"映射（见第 6 节）。

## 1. 顶层字段

| 字段 | 类型 | 内容 | 判定 |
|---|---|---|---|
| `case_id` | str | 照抄 `case.json` | 逐字一致，改一个字符即 FAIL |
| `status` | str | `complete` / `partial` / `blocked` | `complete` 需：六类要素全部有据 + 每个含数值句有 claim + 双核验全绿 + 无未处理冲突 |
| `methods_chapter` | str | 方法正文全文 | 每个数值可追到 `parameters[]` → `anchors[]` → 原文 |
| `parameters` | array | 参数溯源表 | 每项必填 `id/name/value/unit/scope/anchor_id/quote` |
| `steps` | array | 步骤序列 | 每项 `id/step/input/action/output/criterion/anchor_id` |
| `materials` | array | 试剂/材料/耗材 | `name/spec/supplier/lot/amount/anchor_id` |
| `instruments` | array | 仪器与软件 | `name/model/version/anchor_id` |
| `samples` | array | 样本与分组 | `name/n/group/role/inclusion/exclusion/anchor_id` |
| `statistics` | object | 测量与统计 | `metrics/error_type/test/threshold/correction/software` |
| `replication` | object | 重复与盲法 | `independent_reps/technical_reps/randomization/blinding` |
| `repro_checklist` | array | 12 问三态 | 每项 `question/state/ref` |
| `gaps` | array | 待补清单 | 每项 `id/element/question/why/how_to_confirm/checked[]` |
| `conflicts` | array | 材料冲突 | 每项 `id/parameter/values[{value,anchor_id,quote}]/handling` |
| `anchors` | array | 实际引用的锚点 | `{id, locator, quote, used_by[]}`；只列用到的 |
| `coverage` | object | 覆盖统计 | `elements_found/elements_total/sources/tables_parsed/scanned_pages/unreadable` |
| `uncertainties` | array | 读不出/需人工确认 | `{where, issue, handling}` |

## 2. `parameters[]` 单项

```json
{"id": "P-07",
 "name": "活化温度",
 "value": "700",
 "unit": "°C",
 "scope": "KOH 活化段，炭/KOH=1:3",
 "value_source_level": "L4",
 "anchor_id": "protocol-0012",
 "quote": "activated at 700 C for 2 h",
 "normalized": {"value": "973.15", "unit": "K", "factor": "+273.15", "basis_anchor": "protocol-0012"},
 "conflict_id": null}
```

- `id`：`P-01` 递增，**必须与 `claims.json` 的 claim id 完全相同**，也与正文里的 `[P-xx]` 标注相同。三方同 id 是这张表能被机械验收的前提。
- `value` + `unit` 分开存，避免"700 °C"整串导致单位比对困难。
- `value_source_level` 取 L1–L6（见 `six-elements-and-provenance.md` 第 2 节）。
- `quote` 不允许为空；空引文等价于"无来源"。

## 3. `steps[]` 单项

```json
{"id": "S-03",
 "step": "活化",
 "input": "预复合前驱体（P-01 2.0 g + KOH，P-02 1:3）",
 "action": "在管式炉中以 N2 气氛升至 700 °C，保温 2 h",
 "output": "活化样品",
 "criterion": "达到设定终温并保温满 2 h（升温速率：待补 G-03）",
 "anchor_id": "protocol-0012"}
```

`criterion` 允许写 `待补 G-xx`——这比编一个"升至 700 °C 后自然冷却"更诚实，且能被缺口清单对上。

## 4. `gaps[]` 与 `conflicts[]`

```json
{"id": "G-03", "element": "E4",
 "question": "活化段从室温升到 700 °C 的升温速率是多少（°C/min）？",
 "why": "升温速率决定孔结构与比表面积，缺它无法复做",
 "how_to_confirm": "作者实验记录或管式炉程序段设置",
 "checked": ["protocol.md p.2", "params.cfg（无 rate 键）", "run.log（无该行）"]}
```

```json
{"id": "C-01", "parameter": "batch_size",
 "values": [{"value": "32", "anchor_id": "params-0003", "quote": "batch_size = 32"},
            {"value": "64", "anchor_id": "run-0005", "quote": "batch_size=64, steps=1200"}],
 "handling": "正文采用日志实测值 64（L1），并注明配置为 32；待作者确认"}
```

## 5. `coverage` 与 `repro_checklist`

```json
{"elements_found": {"E1": 3, "E2": 1, "E3": 6, "E4": 4, "E5": 2, "E6": 0},
 "elements_total": 6, "sources": 3,
 "tables_parsed": 0, "tables_total": 2,
 "scanned_pages": [7], "unreadable": ["p.7"]}
```

`elements_found` 记的是**有锚点支撑的条目数**，不是"我写了几段"。`E6: 0` 时 `status` 不能是 `complete`。

```json
[{"question": "随机种子与重复次数", "state": "missing", "ref": "G-01"},
 {"question": "仪器型号与关键附件", "state": "ok", "ref": "P-03"}]
```

## 6. 字段名 → 语义映射

| 字段名里出现 | 映射到 |
|---|---|
| `param` / `setting` / `config` | `parameters` |
| `step` / `procedure` / `protocol` | `steps` |
| `material` / `reagent` / `consumable` | `materials` |
| `instrument` / `equipment` / `software` / `env` / `version` | `instruments` |
| `sample` / `group` / `cohort` / `split` / `dataset` | `samples` |
| `statis` / `analysis` / `test` / `metric` | `statistics` |
| `repeat` / `replicat` / `blind` / `random` | `replication` |
| `gap` / `missing` / `confirm` / `todo` / `question` | `gaps` |
| `conflict` / `mismatch` / `disagree` | `conflicts` |
| `anchor` / `evidence` / `source` / `citation` / `trace` | `anchors` |
| `coverage` / `count` / `stat` / `summary` | `coverage` |
| `repro` / `checklist` / `quality` | `repro_checklist` |
| `limit` / `scope` / `boundary` | 限制条件（写进正文末节 + `uncertainties`） |
| `methods` / `chapter` / `text` / `draft` / `manuscript` | `methods_chapter` |

匹配不唯一时，按"名字里最长匹配片段"优先；仍不唯一则两个字段都填（`verify` 只报"额外字段 WARN"，不会因此 FAIL）。

## 7. methods 正文骨架（可复用模板）

```markdown
# 3. Materials and Methods
## 3.1 Materials and instruments      <!-- E1 -->
## 3.2 Sample preparation             <!-- E4 前半 -->
## 3.3 Experimental setup and parameters  <!-- E2 + E3 -->
## 3.4 Measurement and statistics     <!-- E5 -->
## 3.5 Replication, randomization and blinding <!-- E6 -->
## 3.6 Reproducibility and limitations <!-- 12 问结论 + 失效场景 -->
```

小节标题可以按任务要求改写，**六类要素的覆盖不能少**。若材料天然没有某一类（例如纯计算实验没有试剂），在该小节写一句"本研究不涉及 X"并给依据锚点，而不是删掉小节——删小节会让评审认为漏要素。

## 8. 措辞规范（事实层）

| 事实层 | 措辞 | 例子 |
|---|---|---|
| 已执行（有日志/记录） | 过去时陈述 | `样品在 700 °C 下活化 2 h。` |
| 仅协议/计划 | 计划式 | `按协议，样品将在 700 °C 下活化 2 h。` |
| 材料冲突 | 并列 + 待确认 | `配置记录为 32，运行日志为 64，二者不一致，待作者确认。` |
| 缺口 | 显式占位 | `<待补 G-03：升温速率>` |

禁止：用"通常/一般/标准做法"把缺口糊过去；用"约/左右"掩盖原文精确值；用"显著"而不给检验与阈值。
