# 术语库规范（termbank rules）

本文件是 `termbank-builder` 的判定依据，不是可选项。构建脚本与检查脚本都按这里的
字段语义执行；如果规则与某个案例的 `brief.json` 冲突，以 `brief.json` 的
`scope_note` / `exclusions` / `disambiguation` 为先，但“逐字证据、不编造、不静默删除”
三条不可放宽。

## 1. 三个层次：概念、词形、证据

### 1.1 概念（concept）

一个概念由“领域 + 中文名 + 英文名 + 定义 + 使用边界”共同界定。判断两个词是不是同一
概念，不能只看中文是否相近，也不能只看英文是否同形。

必须同时满足：

1. 中英在同一句、同一表格行或同一术语条目中共同出现；
2. 该句/行给出了可引用的含义或使用范围；
3. 英文词在该领域中的常规含义与中文词一致；
4. 没有材料内的反例（例如另一句明确把该英文用于另一个中文概念）。

只满足第 1 条时，只能算**候选**，不能写 `verified`。

### 1.2 词形（term form）

- 中文以材料中的写法为准；不自行补“的”“法”“作用”等词。
- 英文保留材料中的大小写与连字符；缩写（如 PV）放 `aliases`，不单独占一条术语。
- 单复数、连字符差异归入同一英文规范形；`aliases` 记录材料中出现过的其他写法。
- 同一中文对应多个英文时，先查 `disambiguation`；仍不能确定就进 pending
  （`concept_conflict`），不要挑“看起来最顺”的一个。

### 1.3 证据（evidence）

一条 evidence 至少包含：

```json
{
  "id": "EV-001",
  "term_id": "T-PM-001",
  "source_id": "S-001",
  "file": "source-cards/S-001.md",
  "quote": "原文中逐字出现的一句话或一行表格",
  "location": "术语表 / 第1段 / L9",
  "line_start": 9,
  "line_end": 9,
  "read_scope": "全文",
  "kind": "table"
}
```

规则：

- `quote` 必须能在 `file` 指向的原文中 `find` 到，包括标点、空格、全半角。
- 优先选**一句完整的话**或**一行完整表格**；不要用省略号把两处拼成一条。
- `quote` 要足够支撑 `definition` 与 `usage_boundary`，不能只截术语本身。
- `location` 用“章节/段落/行号”中至少一种可复核定位；脚本会按 `quote` 重算锚点，
  对不上会 warning，硬错误是 quote 本身找不到。
- 同一术语可以有多条 evidence（例如表格 + 正文），但每条都要独立逐字命中。
- 旧证据只有在当前来源中仍能逐字找到时才可复用；否则进 pending 或 rejected 记录。

## 2. 候选抽取：什么算“出现”

### 2.1 结构化来源

支持：

- Markdown 表格：`| 中文 | English | 定义 | 边界 |`；
- 列表：`- 孔容（pore volume）：……`；
- 正文句：`多孔材料的孔容（pore volume）是……`；
- 英文在前：`pore volume（孔容）……`（脚本按中文/英文配对识别）。

表格行必须至少包含中文和英文两个非空单元格；只有中文或只有英文的行不产生 term，
只产生 pending occurrence（若 brief 点名了该概念）。

### 2.2 正文句

以中文句号、问号、感叹号、分号或换行切句；在句内找“中文（英文）”或“英文（中文）”。
括号内必须是疑似英文术语（拉丁字母、空格、连字符），不能把整句英文解释当成 term。

### 2.3 不算证据的情况

- 只有关键词出现，没有定义/边界；
- 英文只出现在参考文献标题、作者名、URL、DOI 中；
- 中文和英文分别在两句里，无法确认对应；
- 材料明确说“未给出定义”“待查”“未取得全文”；
- 只有旧表自述，没有来源卡原文。

以上情况一律进 `pending.json`，写清 `reason_code` 与原文 quote（若有）。

## 3. 定义与使用边界

### 3.1 定义（definition）

- 必须是某条 evidence `quote` 的逐字子串；
- 优先取来源中“是/指/即/定义为/表示”后的核心名词短语；
- 不把例子、实验条件、数值范围写进定义；
- 不用同义词循环定义（“孔容就是孔的体积”不算好定义，除非原文如此）；
- 原文没有定义时，条目不进 terms，进 pending `definition_missing`。

### 3.2 使用边界（usage_boundary）

使用边界回答“什么时候不能用/容易和什么混”：

- 必须是某条 evidence `quote` 的逐字子串；或使用固定说明
  `未在来源中给出边界说明；仅按上述原文语境使用。`
- 常见边界：总孔容 vs 微孔孔容、孔径 vs 孔径分布、吸附支 vs 脱附支、
  平衡态 vs 动力学、BET 等效值 vs 几何表面积。
- 不把“仅适用于介孔材料”写成“适用于所有多孔材料”；不扩大原文限定。

### 3.3 例：孔容、孔体积、孔径

这是本题最容易混的三组关系，处理原则如下（示例值来自 demo 材料，不是通用事实）：

| 中文 | 英文 | 判定 |
|---|---|---|
| 孔容 | pore volume | 保留；定义“单位质量材料内部孔隙的总体积”；边界“指总孔容，需与微孔孔容区分” |
| 孔体积 | pore volume | 与“孔容”同英文、同概念时作为 alias 合并；合并要有显式变更记录 |
| 孔容 | pore size | **错配**：pore size 对应“孔径”，不是孔容；进 pending `concept_mismatch`，不得写成 verified |
| 孔径 | pore size | 保留；边界“需与孔径分布区分，不能与孔容混用” |
| 孔径分布 | pore size distribution | 独立条目；不能与“平均孔径”混为一条 |

判断顺序：先看英文是否同形 → 再看中文是否同概念 → 再看材料是否给出边界 → 最后才决定
合并/新增/待补证。不能反过来“先合并再找理由”。

## 4. 旧表维护（`mode: maintain`）

### 4.1 稳定 ID

- 旧表已有条目：沿用原 ID（如 `T-OLD-001`），不因重建而换号；
- 新条目：按 `id_prefix` 生成 `T-<prefix>-001`，冲突则递增；
- 被合并的旧 ID 写入保留条目的 `old_ids`，不删除历史；
- 旧 ID 不得复用给另一个概念。

### 4.2 对齐顺序

1. 中文规范化后相同 → 按中文对齐；
2. 中文不同但英文相同 → 查是否有 merge 请求；有则合并，无则 `duplicate_candidate`；
3. 中文相同但英文不同 → `concept_mismatch`，保留旧条目为 pending，不覆盖；
4. 旧表有、材料完全没覆盖 → `out_of_scope` 或 `change_unverified` pending。

### 4.3 字段差异

旧表的 `definition` / `usage_boundary` 与新证据不一致时：

- 新值能在证据中逐字找到 → 可自动修订，写 `changes.json`，记录 before/after/reason；
- 新值找不到 → 不覆盖，写 pending 或 rejected；
- 旧值本身找不到 → 不可继续用旧值冒充；采用证据支持的值，并在 changes 记录差异。

### 4.4 变更请求

支持的动作：

| action | 语义 | 必要条件 |
|---|---|---|
| `merge` | 把重复词形并入目标条目 | `from`、`into` 均存在；原因可复核 |
| `update` | 修改字段 | 新值必须是该 term 证据的逐字子串（`aliases` 除外） |
| `flag_mismatch` | 标记概念错配 | 旧英文与材料证据不一致 |
| `retire` | 停用条目 | 保留 before，不物理删除 |
| `note` | 仅记录说明 | 不改变术语表 |

被拒绝的请求也要写入 `changes.json`（`status: rejected`）和 `run-log.json`，不能静默丢弃。

## 5. 状态机

### 5.1 term

```text
候选（candidate）
  ├─ 有中英配对 + 有定义 + 有边界/固定说明 → verified
  ├─ 有中英配对 + 缺定义 → pending: definition_missing
  ├─ 有中英配对 + 多英文无法判定 → pending: concept_conflict
  └─ 中文/英文错配 → pending: concept_mismatch
```

`verified` 只表示“在给定材料中完成了中英配对与定义核对”，不表示学术上绝对正确。

### 5.2 pending

| reason_code | 含义 | 是否可以后续补证 |
|---|---|---|
| `definition_missing` | 有配对，原文没有定义 | 可，补来源后重跑 |
| `concept_conflict` | 一个中文对应多个英文 | 可，需 disambiguation 或新证据 |
| `concept_mismatch` | 旧表中英对应错误 | 可，需修订旧表 |
| `duplicate_candidate` | 疑似重复但无合并依据 | 可，需显式 merge |
| `out_of_scope` | 不在本次申报范围 | 可，换范围后重跑 |
| `change_unverified` | 变更请求无法用证据支持 | 可，补证据或拒绝 |
| `no_english_pair` / `no_chinese_pair` | 只看到中文/英文单侧 | 可，补对应材料 |
| `source_missing` | 申报范围内的概念在材料中没有出现 | 可，补来源 |
| `quote_not_found` | 候选存在但无逐字证据 | 可，补来源 |
| `unread` / `access_failed` | 材料未读/访问失败 | 可，补材料或重读 |

`status` 用 `unverified` 或 `concept_mismatch`；不要用 `verified` 掩盖未确认。

## 6. 来源与计数

- 一个来源文件在 `sources.json` 只出现一次；`counted_once: true`。
- `source-cards/S-001.md` 与 `sources.json` 的 S-001 是同一来源的阅读版/索引版，
  不能算两张来源卡。
- 来源状态：`ok` / `missing` / `unread` / `access_failed`。
- `read_scope` 写实际读到的范围；只读摘要就不能写“全文”。
- `sha256` 用于发现材料被替换；构建与检查都按同一 UTF-8 文本计算。

## 7. 质量检查清单

提交前逐项确认：

- [ ] 七件套齐全，JSON 可解析，ID 唯一；
- [ ] 每条 term 至少一条 evidence，quote 逐字命中；
- [ ] definition / usage_boundary 是证据子串，或边界使用固定说明；
- [ ] 每个 pending 都有 `reason_code` 和具体原因；
- [ ] 旧表每条都有去向（保留/合并/pending/rejected），没有静默删除；
- [ ] merge/update 有 before/after、原因、来源、请求 ID；
- [ ] `sources.json` 无重复文件，`read_scope` 与真实阅读一致；
- [ ] `summary.md` 的计数与文件一致，未达 target 时写“未达目标”；
- [ ] `result.json` 的计数与七件套一致，status 不掩盖 pending；
- [ ] 没有凭证、没有网络请求、没有编造引文/DOI/页码。

## 8. 退出码与修复

| 退出码 | 含义 | 修复 |
|---:|---|---|
| 0 | 成功 | 可交付 |
| 1 | 校验失败（quote、关联、计数、凭证样式等） | 按 stderr 的 `ERR:` 修；不要绕过检查 |
| 2 | 输入/路径错误 | 修 `--case` / `--out` / 材料路径；不要把空结果当成功 |

`check_terms.py` 是独立复核，不是“再跑一次构建”。如果构建通过而检查失败，以检查为准；
不要改检查器来放行，除非规则本身有公开、可复现的修订记录。
