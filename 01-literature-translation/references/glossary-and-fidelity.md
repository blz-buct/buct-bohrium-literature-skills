# 术语表与保真规则

这份文件回答两件事：**术语表怎么建、怎么执行**；**哪些东西在翻译里绝对不能变**。

## 1. 术语表的建法（先锁后译）

### 1.1 抽词

1. 先用 `pg_index.py show --grep <候选词>` 确认词在原文真实出现（大小写、连字符变体都要查一遍：`state-of-charge` / `state of charge` / `SOC`）。
2. 三类词优先入表：**领域术语**（electrochemical model）、**缩写**（SOC / SOH / BPNN，必须带全称）、**指标与量**（mean absolute percentage error、capacity retention）。
3. 一个词只在某一段出现一次且明显是普通用词（如 `paper`、`method`），不入表——术语表塞满通用词会稀释一致性检查的价值。

### 1.2 定译名

- 单一译名原则：同一 `source_term` 全篇只有一个 `target_term`。确有语境分裂（同一英文词在不同章节是不同概念）时，拆成两个条目并在 `notes` 写判据，而不是让一个词有两个译名。
- 首次出现写全称，后续可用缩写：`荷电状态（state-of-charge, SOC）`，之后统一 `SOC`。
- 缩写、化学式（`LiNi1−x−yCoxMnyO2`）、单位符号一律保留原文形式，不音译、不意译、不换行拆断。
- 与 `case.json` 自带的 `glossary` 冲突时：**案例给的术语优先**，冲突裁定写进 `change_log`，不要静默替换。

### 1.3 执行

术语表不是写在提示里就算执行。每译完一段必须回填：

```json
"terms_used": [{"source_term": "state-of-charge", "target_term": "荷电状态"},
               {"source_term": "SOC", "target_term": "SOC"}]
```

该段原文命中的每个锁定术语都要出现在 `terms_used` 里；译文里出现 `forbidden_variants` 中的写法，就是漂移，必须改掉。`coverage.terms_locked / terms_total` 记录锁定率。

## 2. 保真规则（哪些绝对不能变）

| 类别 | 规则 | 反例（会被判错） |
|---|---|---|
| 数值 | 数值字面量与有效数字不动，不四舍五入、不换算 | `0.42` → `0.4`；`5 mg` → `0.005 g` |
| 单位 | 保留原单位与写法（`°C`、`mM`、`h`），不擅自换 SI | `25 °C` → `298.15 K` |
| 范围与阈值 | 比较符跟着数值走，方向不能反 | `p < 0.05` → `p > 0.05`；`up to 3 h` → `至少 3 h` |
| 引用标记 | `[7]`、`[7, 8]`、`(Smith et al., 2023)` 原样、原位 | 合并成 `[7-8]` 或挪到段末 |
| 公式/图表编号 | `Eq. (3)`、`Fig. 5`、`Table 2`、`式 (3)` 保留编号 | 重编为 `公式 1`、`图 5` 与原文编号错位 |
| 否定 | 否定词与否定辖域都不能丢 | `did not improve` → `改善`；`no significant difference` → `有差异` |
| 限定/条件 | `only under`、`in the presence of`、`at 25 °C` 的条件必须留在同一句 | 条件被挪到上一句或省掉 |
| 模态/不确定度 | `may` / `suggest` / `is likely to` 不得升格为 `证明`/`必然` | `may suggest` → `证明` |
| 因果与让步 | `because` / `therefore` / `whereas` / `although` 的逻辑关系不能互换 | `although A, B` → `因为 A，所以 B` |
| 指代 | `this` / `it` / `the former` 译成明确名词时，指代对象必须与原文一致 | `the former` 指错对象 |
| 主次 | `A rather than B`、`A instead of B` 的主次不能反 | 译成"B 而不是 A" |
| 主语/施动 | 谁做谁、样本量、分组归属不能换 | `Group A 12.4%` 与 `Group B 8.1%` 互换 |

## 3. 段落结构规则（不漏段、不重段、不错位）

- 段单位 = 索引锚点，不重新切分；标题、图注、表头、公式、脚注各算独立条目。
- 段号连续性与索引顺序一致；`missing_ids` 记录跳过的段，`uncertainties` 说明原因。
- **跨页/跨栏续段**：上段以逗号/连词结尾且下段以小写开头 → 同一句被版面切开。处理：各自保留原锚点与段号，在 `notes` 写 `跨页续段 p.X→p.Y`，译文按原句逻辑连贯，但不合并成一条。
- 页眉页脚、running title 在索引里会被去重；若正文出现重复段落，先用 `locator` 确认是重复还是真的重述，再决定是否只译一次并注明。

### 3.1 先判粒度：锚点是段落还是行碎片

三条信号任一成立，就按行碎片处理：

1. 锚点文本以连字符结尾，如 `... improving the performance and lifespan of battery packs in elec-`；
2. 锚点以逗号或没有终止标点结束，句子读不通；
3. 下一条锚点以**小写字母或半个单词**开头，如 `of-charge (SOC) and state-of-health (SOH) ...`、`tric vehicles. From the perspective of ...`。

行碎片直接逐条翻译再拼接，必然出现漏句、重复、指代断裂——这正是评委盯的"段落全 / 关系准"两项。

### 3.2 双栏 PDF：两栏会交替排出

索引按块的 `y` 排序，同一高度上左右栏各一行时就成了 `左, 右, 左, 右` 交替。判定：连续锚点的开头在"完整句 / 半句"之间来回跳，且两栏各自能连续成文。

### 3.3 复原阅读顺序（可选诊断片段，不是脚本子命令）

`pdfmini.py` 的 `blocks[]` 带 `block_id` / `page` / `bbox=[x0, y0, x1, y1]`（PDF 坐标，`y` 向下递减即从上到下）。按"左栏 `x0` 小于页面横向中点、栏内按 `y` 降序"取一遍：

```sh
python3 - <<'PY'
import sys
sys.path.insert(0, "/skills/weekly-skill/scripts")
import pdfmini
doc = pdfmini.parse("/input/paper.pdf")
rows = [b for b in doc["blocks"] if b["page"] == 1]
mid = (min(b["bbox"][0] for b in rows) + max(b["bbox"][2] for b in rows)) / 2
for b in sorted([b for b in rows if b["bbox"][0] < mid], key=lambda b: -b["bbox"][1]):
    print(b["block_id"], b["text"])
PY
```

改 `page` 与 `mid`（右栏用 `>=`）即可得到另一栏；两块合起来就是该页阅读顺序。复原后：

- 行尾连字符 + 下一行首合并成一个词（`iden-` + `tication` → `identification`），`terms_used` 里用合并后的词条；
- 一行结束在句号即为段落边界，缩进/空行也是边界；
- 每个复原后的段落记 `notes: "reading order from p01-b008,p01-b010,p01-b012"`，保证段落可回溯到具体块。

### 3.4 抽取器的固有损耗（不要当成原文错误）

| 现象 | 例子 | 处理 |
|---|---|---|
| 连字（ligature）丢失 | `simplified` → `simplied`、`identification` → `identi cation`、`artificial` → `artiÞcial` | 按正确词义翻译；记 `ligature loss @ p.N` |
| 破折号/引号变控制字符 | `Abstract—` → `Abstract\x97`、`[7]–[13]` → `[7]Ð[13]` | 译文用正常标点；引文仍按锚点原样引，不手改引文 |
| 列切分残留 | 段中出现孤立大写字母（章节首字母下沉 `E`+`NERGY`） | 复原时并回 `ENERGY`，并在 `notes` 注明 |


## 4. 不可译 / 歧义项怎么处置

结论先行：**降级并写明，不许含混带过**。

| 现象 | 写法 | 对 status 的影响 |
|---|---|---|
| 扫描页无文字层 | `target_text: "[UNTRANSLATABLE: no text layer @ p.4]"` + `uncertainties` | `partial` |
| 图内数值 / 公式图片 | 题注照译，图内内容标 `[UNTRANSLATABLE: raster-only @ Fig. 5]` | `partial` |
| 一词多义且无上下文可判 | 取最保守译法，`notes` 写两候选与选择依据，`uncertainties` 记 `ambiguous term` | 视数量 |
| 原文本身残缺/乱码（`(cid:12)`、断字） | 照录残缺形态并标 `[GARBLED @ p.N]`，不猜补全 | `partial` |
| 源语言即目标语言 | 照录原文，`notes` 写"源即目标语言" | `partial` |
| 材料缺失 / 加密不可读 | 不产出译文，`status: blocked` + 原因 + 人工接管点 | `blocked` |

`[UNTRANSLATABLE: ...]` 这类标记要能在 `coverage` / `uncertainties` 里对上号，并按 locale 无关的固定格式（半角方括号 + 全大写标记名 + `@` + 定位）书写，方便别人 grep。

## 5. 交付前 10 条自检清单

1. `case_id` 与 `case.json` 逐字一致。
2. `required_fields` 每个字段都在，且没有空串/空容器。
3. 每条术语有 `target_term` + `anchor_id` + 逐字 `quote`。
4. 同一 `source_term` 只有一个 `target_term`。
5. `paragraphs` 段号连续，无重复、无跳段；`missing_ids` 与 `uncertainties` 对得上。
6. 每个 `target_text` 非空；未译处用 `[UNTRANSLATABLE: ...]` 而不是空格。
7. 每段 `protected` 列的数值/单位/引用标记/编号在译文里都能找到。
8. `claims.json` 覆盖全部段落，`pg_evidence.py check` 输出 `0 hard failures, 0 number gaps`。
9. `pg_contract.py verify` 输出 `contract: PASS`（退出码 0）。
10. `translation.md` 与 `result.json` 同源，`status` 与 `coverage` / `uncertainties` 自洽。
