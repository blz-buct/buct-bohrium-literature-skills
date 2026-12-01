---
name: bilingual-literature-translation
description: 把 /input 下的真实科研文献译成可逐段回查的双语对照稿：锚点索引、术语锁定、逐段对齐、数字与引用标记守恒、双脚本机械核验；用于文献翻译与术语一致性任务。
---

# 文献翻译：术语锁定 · 段落对齐 · 保真核验

一句话定位：把真实文献译成「每段都指得回锚点、每个术语全篇一个译名、每个数字都能机械对数」的双语对照交付物，而不是读起来通顺的改写。

三条铁律：

1. **骨架跟材料走**：段落、章节、编号一律来自 `pg_index.py` 的锚点，不重排、不合并、不补写。
2. **每条结论挂 anchor + 原文引文**：引文必须是该锚点里的连续片段，逐字，不改写、不拼接。
3. **读不出就写 `uncertainties`**：扫描页、加密、图内文字、语言混杂，如实登记位置与原因。

## 0. 先读契约

```sh
cat /input/case.json; cat /input/task.md; ls -la /input
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`required_fields` 是硬契约：字段名照抄，不漏项。`scaffold` 的空容器只是占位，**类型按任务语义填**（`verify` 只判非空），并先以 `status: "partial"` 落盘。技能根不是 CWD 时用绝对路径 `python3 /skills/weekly-skill/scripts/pg_index.py ...`。

## 1. 建索引：把材料变成可引用锚点

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
python3 scripts/pg_index.py show /app/work/index.json --grep "state-of-charge" --limit 20
python3 scripts/pg_index.py show /app/work/index.json --source <source_id> --section Methods
```

- 锚点 id 形如 `<source_id>-0007`，带可读 `locator`（`p.3 p03-b012`、`lines 88-92`）；PDF 与 md / txt / json / xml / docx / csv 都支持。`source_id` 从 index.json 的 `sources[]` 读，不要猜。
- `show` 每行只预览 220 字符；读完整 `text` 要按 `id` 在 `/app/work/index.json` 里查。`WARN ... no text layer` 的页按 §8 降级；页眉重复段会去重成同一 id；`"truncated": true` 说明锚点被截断，引文只能取可见部分。
- `WARN pdf missing content ...` 会逐块列出受损区域（`page` + `bbox`），据此把该页写进 `coverage.unreadable` 与 `uncertainties`；`WARN ... failed` 说明该文件整份没读出来，照样记进 `uncertainties`，不要假装读过。

## 2. 术语表：先锁定，再译第一段

| 字段 | 内容 | 判定 |
|---|---|---|
| `source_term` | 原文写法（保留连字符与大小写） | 能在锚点文本里搜到 |
| `target_term` | 定稿译名 | 同一 `source_term` 全篇一个 |
| `anchor_id` + `quote` | 首次出现处锚点与原文片段 | 引文是锚点内连续片段 |
| `kind` | `term` / `abbr` / `formula` / `metric` | 缩写要记 `full_form` |
| `locked` | `true` / `false` | 未核对写 `false` 并进 `uncertainties` |

- 用 `show --grep` 扫候选词，连字符变体一并查（`state-of-charge` / `SOC`）。`forbidden_variants` 记不采用的译法防漂移；案例自带术语表优先，冲突写 `change_log`。
- **术语一致性靠逐段核对，脚本判不了同义词**：每段回填 `terms_used`，漂移就改译文，改不动的进 `uncertainties`。

## 3. 逐段双语对照

- 先判锚点粒度：文本以连字符或逗号结尾、下一条以小写或半词开头（`of-charge (SOC) …`）→ 行碎片，必须先在阅读顺序上复原成段再译。
- 双栏 PDF 会左右交替排出（索引按 `y` 排序）：按 `blocks[].bbox` 的 x0 分栏、栏内按 y 降序、行尾连字符与下行合并；做法见 `references/glossary-and-fidelity.md` §3。
- 每段一条（字段见 §5），号连续、不重复。跨页/跨栏在 `notes` 写 `跨页续段 p.X→p.Y` 与拼接锚点 id，**仍按各自锚点分条**。标题、图注、表头、公式同属交付范围（用 `kind` 区分），整段公式/代码原样保留。
- 连字丢失（`simplified`→`simplied`）：按正确词义译，记 `ligature loss @ p.N`，不照抄错拼。

## 4. 守恒项（评委最常抓）

数值与单位字面量不动，不换算（`5 mg` 不写 `0.005 g`）；数字一律半角（核验正则只认半角）；`[7]`、`(Smith et al., 2023)`、`Eq. (3)`、`Fig. 5` 原样原位；否定与限定不得丢（`did not improve` ≠ 改善，`may` ≠ 证明，`only under 25 C` 的条件不能省）；`A rather than B` 主次不得反。

## 5. 结果 JSON 字段语义（以 `required_fields` 为准）

| 字段 | 内容 | 判定 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 全覆盖且两核验都过才 `complete` |
| `glossary` | §2 的术语表 | 每条五字段齐、可回查 |
| `paragraphs` | §3 的逐段对照 | 段号连续、每段有 `anchor_id` |
| `translation` | 按章节的译文全文 | 与 `paragraphs` 逐段一致，不另写一版 |
| `anchors` | 实际引用的锚点 | `{id, locator, quote}`，只列用到的 |
| `coverage` | 段数/已译/`missing_ids`、术语数、数字核对数、引用标记数、扫描页 | 实测计数 |
| `uncertainties` | `{where, issue, handling}` | 可空数组，字段要在 |
| `change_log` | 与草稿或前一版的差异 | 可空，字段要在 |

另有 `title`（原文+译文）；字段名以 `required_fields` 为准。

## 6. 交付前双核验（都绿才交付）

**6a 保真核验：译文当"命题"、原文当"引文"。**

```sh
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
```

```json
{"claims": [{"id": "P2", "kind": "translation",
  "claim": "<该段中文译文，含其中的数字>",
  "anchors": [{"anchor_id": "<source_id>-0042", "quote": "<被译的那句原文，逐字>"}]}]}
```

- 硬失败（`anchor ... does not exist`、`quote not found verbatim`、`no anchor cited`）→ 退出码 1，改译文或换引文后重跑。
- `numbers not supported` 行首标 `WARN`（不是 `FAIL`），另计 number gaps → 译文出现原文没有的数字（换算、自造序号、抄错位）。回原文核对；确需换算的补引依据锚点，或保留原单位写进 `uncertainties`。
- 收尾判据：末行 `evidence: N/N fully anchored (0 hard failures, 0 number gaps)` 两个 0 才算绿。**退出码只在硬失败时为 1**，number gaps 不改变退出码，必须自己读这一行。`--allow-number-gaps` 会整体关掉数字检查，只在已人工裁定并写进 `change_log` 时用。
- 长文分批：每 5–8 段一个 claims 文件。

**6b 契约核验：**

```sh
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

退出码 0=PASS，1=有缺项或空字段，2=结果文件缺失；它同时查 `case_id` 与 `status`。`uncertainties`/`limitations` 可空，其余必填字段不许空。

## 7. 人读产物 `translation.md`

```markdown
# <标题原文> ｜ <标题译文>
> 来源：<文件名> ｜ 段数：N ｜ 术语：M 条 ｜ 状态：complete/partial
## 术语表   | 原文术语 | 译名 | 首次出现 | 依据（原文片段） |
## 双语对照 ### P2（p.3 p03-b012）→ EN：/ ZH：/ 守恒项：12% · 5 min · Eq. (3) · [7]
## 保真说明 | 检查项 | 结果 | 说明 |
## 未决项   p.7 图 5：图内数值无法核验 → 标 UNTRANSLATABLE，待人工读图
```

`translation.md` 与 `result.json` 必须同源：同段号、同 anchor、同术语。两份都写进 `/app/output`。

## 8. 预算与失败处理

预算：64 次请求 / 900 秒 / 单次 16k tokens。先粗后细，每步落盘。

| 情况 | 处置 | status |
|---|---|---|
| 扫描页、无文字层 | 该页标 `[UNTRANSLATABLE: no text layer @ p.N]`，进 `uncertainties` | `partial` |
| 加密或解析失败的 PDF | 写清文件与报错；有 md/txt 副本就改用 | 全无可读 `blocked`，否则 `partial` |
| 超长文（> 30 段） | 按 `--section` 分批读译，每批落盘一次 | 视覆盖情况 |
| 材料已是目标语言 / 语言混杂 | 照录原文，`notes` 写原因；标 `mixed-language`，保留原段号 | `partial` |
| 公式/表格为图片 | 只译题注与可见文字，图内数值进 `uncertainties` | `partial` |

任何失败都留痕：哪一步、哪份材料、什么报错、人工何处接管。

## 9. 最小示例（示意，非正式答案）

合成材料 `## 3. Results` 有一句 `At 25 C, the cell lost 12% capacity after 5 min (Eq. 3), as listed in Table 2.`：

1. `build` → 锚点 `demo-0006`（`lines 12-12`）；术语表加 `capacity → 容量`，引文取原句；
2. 段落写 `target_text: "在 25 C 下，电池 5 min 后容量下降 12%（式 3），见表 2。"`，`protected: ["25 C", "5 min", "12%", "Eq. 3", "Table 2"]`；
3. 同一命题写进 `claims.json`（`claim`=译文，`quote`=原句）→ `check` 输出 `OK ... ok`；`verify` 输出 `contract: PASS`。

完整轨迹见 `examples/minimal_example.md`；示例数字与文献仅为演示，正式案例以 `/input` 真实材料为准。
