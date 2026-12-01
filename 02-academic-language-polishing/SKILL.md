---
name: academic-polish-minimal-edit
description: Polish an academic manuscript (journal paper, thesis chapter, grant text, reviewer reply or abstract) with a diagnosis-then-minimal-edit procedure — locate every error to a line/field anchor, change only what is demonstrably wrong under one rule id per edit, and deliver a change ledger (original snippet, revised snippet, rule id, basis) plus a preserved-token check so no number, unit, citation, figure pointer or hedging strength is altered. Use when asked to polish, proofread, fix the English, unify terminology, or de-Chinglish a manuscript without changing its science.
---

# 学术语言润色：诊断 → 最小编辑 → 改动台账 → 守恒核验

这个 Skill 不替你"写一段更好的话"，它管的是**工序**：先把错误定位到可回查的锚点，再一处一处改，每处能解释、能回退，最后用脚本机械核验"原文片段真的来自材料""数字没有被顺手改掉""契约字段一个不少"。

判断由你（Agent）做，核验由脚本做。两者分开，是这套流程能被打分的前提：脚本不做语言判断，所以它不会替你"编"一份润色稿；你也不自证清白，所以"改得对"有第三方可复核的证据。

## 铁律（违反任一条，这份交付就不可用）

1. **最小编辑**：能不改就不改。一个句子能被读懂、语法无硬错、术语与全篇一致，就保留原句并在 `diagnostics.issues` 里记 `action: "keep"`。改动量本身不是成绩，"改掉的每一处都能说出为什么"才是。
2. **意义与数值守恒**：数字、单位、量纲、正负号、百分比、样本量、p 值、公式、引用标记、图表/公式编号、条件从句、否定词、量词（all/most/some）、因果与相关的区别、限定强度（may/suggests/indicates），改动前后必须完全一致。**默认只做同级替换**；任何强度升降都要显式写在 `hedge_delta` 里并进 `uncertainties`。
3. **每处改动可解释、可回退**：一条 `changes[]` 只挂一条规则、只覆盖一个连续片段，带 `anchor_id` + 原文片段 + 改后片段 + 依据。多规则混在一处就拆成多条；改完读不懂的，按 `after` 反查 `before` 就能退回原句。
4. **读不出就写 `uncertainties`**：扫描页、无 ToUnicode 的 CID 字体、图像里的文字、被截断的稿子、术语表内部冲突、目标文体不明——一律如实写位置与处置，**不许猜**，不许用"大概如此"的句子填空。

## 0. 先读契约，再动手

```sh
cat /input/case.json; cat /input/task.md; ls -la /input
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
```

`case.json` 里的 `output_contract.required_fields` 是硬契约：字段名、层级照抄，不改名、不少写。`scaffold` 会把每个必填字段建成空容器，并在 `/app/output/result-checklist.md` 列出待填清单——**它的空值必须被真实内容替换**，留空即判未完成。

`task.md` 决定三件事，先把它们抄进 `diagnostics`：目标文体（期刊论文 / 学位论文章节 / 基金申请书 / 审稿回复 / 英文摘要）、读者、以及**指定处理范围**（哪几节、哪几段、是否要术语表或双语对照）。任务只要求处理 Abstract，就不要顺手改全文——超范围改动会被判"未按任务口径交付"。

若 `required_fields` 与本文件第 6 节的默认字段不同，以 `case.json` 为准，第 6 节只作字段语义参考。

## 1. 建索引：把材料变成可引用的锚点

```sh
python3 scripts/pg_index.py build /input --out /app/work/index.json
python3 scripts/pg_index.py show /app/work/index.json --limit 40
python3 scripts/pg_index.py show /app/work/index.json --grep "removal rate" --limit 20
python3 scripts/pg_index.py show /app/work/index.json --section Abstract
python3 scripts/pg_index.py show /app/work/index.json --source manuscript
```

润色题的输入通常是 Markdown/纯文本手稿、JSON 字段（`{"manuscript": "..."}`）或 PDF 正文。索引给每种材料一个**稳定 id + 人类可读定位**：

| 材料 | 锚点 id 形如 | 定位形如 | 你要用的粒度 |
|---|---|---|---|
| `.md` / `.txt` | `manuscript-0007` | `lines 88-92` | 段（一段一个锚点；标题是 `heading` 锚点） |
| `.json` | `case_fields-0012` | `manuscript.body[2].text`（字段路径） | 字段值 |
| `.pdf` | `paper-0042` | `p.3 p03-b012` | 版式块 |
| `.docx` | `manuscript-0009` | `para 9` | 段 |
| `.xml`(JATS) | `paper-0011` | `JATS id=p-11` | 元素 |

纪律：**后面每一条 `changes[]`、每一条 `diagnostics.issues[]`、每一条 `preserved.items[]` 都必须带一个索引里真实存在的 `anchor_id`，且 `quote` 是该锚点文本里的连续片段**。没有锚点的判断，写到 `uncertainties` 里，不要伪装成定位过的判断。

索引的已知脾气（实测，不是推测）：

- 文件开头的 BOM 会让第一行标题退化成 `paragraph` 锚点（行号仍准确）；不要为了修 BOM 去改正文。
- 部分 PDF 会在抽取尾部抛 `'int' object is not subscriptable`，此时 `indexed 0 sources -> N anchors`：**anchors 已写入可用，`sources` 计数不可信**，用 `show` 验证而不是看计数。
- 中文 PDF 常有 `Identity-H CID 字体且无 ToUnicode` 的 `WARN ... unmappable text`：这些页取不到文字，只能如实降级（见第 9 节）。
- 同一个锚点不能用两次以上拼接的引文；跨段支撑就引用两个锚点。

## 2. 定范围与文体，再动笔

在 `diagnostics` 里先写清四行，后面每个判断都挂在这四行之下：

```json
{"register": "journal-article | thesis-chapter | grant-proposal | reviewer-reply | abstract",
 "audience": "同领域审稿人（默认）",
 "language": "en | zh | en-zh-mixed | translated-from-zh",
 "scope": {"requested": "task.md 指定的范围", "processed": "实际处理的锚点区间", "untouched": "未处理及原因"}}
```

文体决定改法，不是决定"改多少"：

| 文体 | 允许的调整 | 明确不能做的 |
|---|---|---|
| 期刊论文 / 英文摘要 | 压缩冗余、去套话、句长切分、术语统一 | 加解释性从句、加"novel/significant"之类的评价 |
| 学位论文章节 | 衔接词、章节承接、口语化表达升级 | 拆掉作者原有编号体系、改动交叉引用 |
| 基金申请书 | 语气加重到"拟开展"，结构清晰 | 把"拟"改成"已"，把预期成果写成已实现 |
| 审稿回复 | 礼貌度、逐条对应、指代明确 | 替作者认错或反驳，改动审稿人原话 |

## 3. 诊断 pass：先只诊断，不改一个字

逐锚点过一遍，按 7 个维度出 `diagnostics.issues[]`。**这一步不动 `polished_text`**，以免"边改边找错"把整段重写当成润色。规则编号、触发信号、最小改法、误报警示全部在 `references/editing-rules.md`，这里只给维度与判定：

| 维度 | 诊断信号（可举例，不可穷举） | 规则 |
|---|---|---|
| 语法与句法 | 主谓不一致、悬垂修饰、逗号粘连、单复数、冠词缺失或滥用 | `G-SVA` `G-DANGLE` `G-PUNC` `G-PLUR` `G-ART` |
| 时态与语态 | 方法与结果过去时、结论现在时，段内漂移；被动堆叠且施事必要 | `G-TENSE` `V-VOICE` |
| 搭配 | 动名搭配错（do a research / make an experiment）、副词强度不搭（obviously higher） | `K-COLLOC` |
| 冗余与套话 | `in recent years` `more and more` `it is worth noting that` `as can be seen from` 堆叠 | `R-REDUND` |
| 名词化过度 | `the improvement of X was achieved by Y` 一串 of 结构、动词被埋成名词 | `N-NOMINAL` |
| 限定强度 | `may/suggests/indicates` 被写成 `proves/shows/obviously`；或反之被稀释 | `H-HEDGE` |
| 衔接与逻辑 | `Therefore` 每段开头、`However` 无转折、连词与逻辑关系不符 | `C-LINK` |

再补四类高频题面要求（同样出 issue）：中式英语/直译腔 `W-LITERAL`、术语与缩写一致性 `T-TERM`、长句需切分 `S-SPLIT`，以及否定/量词/因果与比较基准 `Q-SCOPE`（`not ... because`、`all` vs `most`、`associated with` 被改成 `caused by`——否定/因果**只报告不建议改**，除非作者授权；`higher than PC-1` 这类明显漏 `that of` 的比较基准可以补）。

每条 issue 的形状（`action` 三选一，`keep` 也是产物）：

```json
{"id": "d-07", "rule": "H-HEDGE", "anchor_id": "manuscript-0003", "where": "lines 5-5 · Abstract 第 3 句",
 "signal": "原文 'may reduce' 在候选改法里变成 'reduces'", "severity": "major",
 "action": "keep", "change_id": null,
 "note": "作者用 may 支撑观察性数据，改成 reduces 属于超证据强度，保持原样"}
```

诊断结束后先数一遍：`diagnostics.counts` 写实际统计（锚点数、句数、issue 数、按 severity 分布）。数字要能对上手数，不许写形容词。

## 4. 编辑 pass：一处一改，边改边记账

按 issue 顺序逐条处理，每个 issue 落成以下之一：

- `edit` → 生成一条 `changes[]`，`diagnostics.issues[].change_id` 指回去；
- `keep` → 不改，写 `note`（说明为什么看着像问题但不是）；
- `escalate` → 不是润色能解决的（整段是机器翻译、论证缺口、术语表冲突），写进 `uncertainties` 并给出人工接管点。

`changes[]` 一条只做一件事：

```json
{"id": "ch-05", "issue_id": "d-03", "anchor_id": "manuscript-0003",
 "where": "lines 5-5 · Abstract 第 2 句",
 "rule": "W-LITERAL", "severity": "major",
 "before": "Tetracycline is a kind of antibiotic which is widely used, and it can not be degraded easily by the traditional treatment methods.",
 "after": "Tetracycline, a widely used antibiotic, resists traditional treatment methods.",
 "rationale": "拆掉 'a kind of ... which is' 直译框；'can not be degraded easily by' 的名词化被动改为动词 resist，主语不变、限定强度不变（仍只说难降解，不说完全不能降解）",
 "basis": "W-LITERAL 触发条件：a kind of / which is 直译框 + 名词化被动；同段第 5 句已用 removal rate 描述指标，术语形态统一（T-TERM 回扫）",
 "hedge_delta": 0, "protected_hit": [], "reversible": true}
```

记账的四条纪律：

1. **规则编号用纯字母**（`G-TENSE` `R-REDUND` `H-HEDGE`）。核验器把 `R-03` 里的 `-03` 读成一个数字断言，会报 `numbers not supported`——这是实测行为，不是风格偏好。同理：**别在台账文本里写档位编号（`L3`）、章节号（`§2`）、行号**，它们会被读成"原文没有的数字"；把位置写进 `where` 字段，档位写"中级档/suggests 档"。
2. **`before` 必须是原文的连续片段，逐字**（空格会被规范化，词序和标点不被规范化）。写成"原文大意是……"会被 `pg_evidence.py` 抓成 `quote not found verbatim`。
3. **`before` / `after` 里出现的每个数字都必须出现在被引用的原文锚点里**。这条同时兜住两个失误：把 92.5% 写成 95%，或在改后文本里凭空补一个原文没有的数字。
4. **`rationale` 写机制，不写评价**。"更地道""更学术""更符合母语习惯"不是依据；"删掉 it is worth noting that，因为该句无信息量且下句已有 However 做转折"是依据。

一次改动的边界：优先改**最短可改片段**（一个词、一个短语），只有整句结构坏了才重写整句；重写整句时，主语、限定词、数字、引用标记必须逐个对回 `before`。句子切分（`S-SPLIT`）导致的句子数变化，要在 `changes[].note` 里说明"1 句 → 2 句，句意未增删"。

改完做一次**回读**：把 `after` 单独拿出来读一遍，问三个问题——(a) 限定强度还是原来那档吗？(b) 数字/单位/引用/图表指向还在原来的位置吗？(c) 这个句子的主语真的能做这个动作吗？三问答不上来就回退成 `keep` 或缩到更小片段。

## 5. 保护清单与守恒核验

动手前先列保护清单，交付时逐项对数。**清单在改前改后必须完全一致**（允许位置移动，不允许增删改）：

| 类别 | 例子 | 核验方式 |
|---|---|---|
| 数值与单位 | `92.5%` `0.20 g/L` `350 °C` `2 h` `5 °C/min` | `changes` 里的数字必须出现在所引锚点（evidence check 自动查） |
| 统计量 | `p < 0.05` `n = 24` `R² = 0.98` | 同上；比较符方向不许翻转 |
| 公式与符号 | `$E = mc^2$` `MnO₂` `N2` `λmax` | 逐字比对，上下标写法保持原样 |
| 引用与交叉指向 | `[1, 2]` `(Smith et al., 2020)` `\cite{...}` `Fig. 2` `Table 1` `Eq. (3)` | 编号不变、指向对象不变；不许"顺手改成 Fig. 3" |
| 专有名词与型号 | `PC-3` `BUCT` `KOH` 商品名/仪器型号 | 大小写与连字符照抄 |
| 术语 | 全篇统一的一种写法 + 缩写首现定义 | 术语表跨段回扫（`T-TERM`） |
| 逻辑算子 | 否定（not/never/none）、量词（all/most/some）、条件（if/unless）、因果 vs 相关 | 人工逐句比对 + `Q-SCOPE` issue 记录 |

`preserved` 的写法：

```json
{"policy": "改动前后多重集相等；位置可变，数量与写法不可变",
 "items": [{"token": "92.5%", "kind": "number", "before_count": 1, "after_count": 1,
            "status": "kept", "anchors": ["manuscript-0003"], "verified_by": "evidence check + output grep"},
           {"token": "Fig. 2", "kind": "crossref", "before_count": 1, "after_count": 1,
            "status": "kept", "anchors": ["manuscript-0005"]}],
 "summary": {"checked": 12, "kept": 12, "missing": [], "changed": []}}
```

守恒核验是**双向**的，两个方向都要跑：

1. 原文方向（不许新增）：`pg_evidence.py` 会把 `changes` 里出现的每个数字与所引锚点比对，出现原文没有的数字就报 `numbers not supported by the cited passages`。
2. 改后方向（不许丢失）：把润色稿单独建一份索引，用 grep 逐个确认保护项还在：

```sh
python3 scripts/pg_index.py build /app/output --out /app/work/index_out.json --only polished.md
python3 scripts/pg_index.py show /app/work/index_out.json --grep "92.5%"
python3 scripts/pg_index.py show /app/work/index_out.json --grep "Fig. 2"
```

每个保护项都必须命中至少一个锚点；`0 matching anchors` 就是丢了，退回第 4 节找回，并在 `preserved.summary.missing` 里如实记录（如果确实找不回，`status` 不能是 `complete`）。

## 6. 结果 JSON 的字段语义

以 `case.json` 的 `required_fields` 为准；下表是默认语义参考，字段名对不上时按语义映射，不要改字段名。

| 字段 | 内容 | 判定标准 |
|---|---|---|
| `case_id` | 照抄 `case.json` | 逐字一致 |
| `status` | `complete` / `partial` / `blocked` | 覆盖 task 指定范围且两项核验全绿才 `complete` |
| `polished_text` | 润色后全文（段落顺序、标题层级与原文一一对应） | 不能是片段、不能是"改动摘录"；未改动段落原样保留 |
| `changes` | 改动台账：`id`/`issue_id`/`anchor_id`/`where`/`rule`/`severity`/`before`/`after`/`rationale`/`basis`/`hedge_delta`/`reversible` | 一条一个片段一条规则；`before` 逐字来自锚点 |
| `preserved` | 保护项前后对照（见第 5 节） | `summary.kept == summary.checked`，否则 `status` 降级 |
| `diagnostics` | `register`/`audience`/`language`/`scope`/`counts`/`issues`/`terminology` | 每个 issue 有规则、锚点、处置；`keep` 与 `edit` 都要在册 |
| `anchors` | 实际引用到的锚点 `{id, locator, quote}` | 只列真正用到的，不堆整个索引 |
| `uncertainties` | 读不出/冲突/需人工确认的项 `{where, issue, handling}` | 空数组可以，但字段必须在；写现象 + 处置，不写"暂无" |

三点容易踩空：

- **契约字段名不同**：要 `revised_text` 就把全文写进去，要 `revision_table` 就把台账写进去，要 `issues` 就写诊断；不要因为名字不同就留空，也不要新增同义顶层字段（额外顶层字段只产生 WARN，但同义重复会被判"没有按契约交付"）。
- **术语表**：需要时写在 `diagnostics.terminology`（不是新的顶层字段），每项 `{term, form_kept, first_use_defined, variants_removed, anchors}`，与 `T-TERM` 的 issue 一一对应。
- **`status` 与证据一致**：`complete` 却留着未处置的 `uncertainties`，`pg_contract.py verify` 会 WARN，评委也会扣"可靠体验"。

## 7. 交付前双核验（两步都必须绿）

把台账写成 claims 再核验——**每条"这里改了因为……"都要能引用原文与规则依据**：

```json
{"claims": [
  {"id": "ch-05", "kind": "change",
   "claim": "Tetracycline is a kind of antibiotic which is widely used, and it can not be degraded easily by the traditional treatment methods. -> Tetracycline, a widely used antibiotic, resists traditional treatment methods. 规则 W-LITERAL；数值与限定强度不变",
   "anchors": [{"anchor_id": "manuscript-0003",
                "quote": "Tetracycline is a kind of antibiotic which is widely used, and it can not be degraded easily by the traditional treatment methods."}]}
]}
```

```sh
# 7a. 证据核验：原文片段是否真在材料里、数字有没有被改
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
# 7b. 契约核验：字段齐、case_id 一致、status 与证据相符
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

读结果的方式（实测）：

- **退出码不是判据**。`pg_evidence.py check` 只在"锚点不存在 / 引文不在锚点里 / 没有引文"这类硬失败时返回 1；纯数字缺口（`numbers not supported`）返回 **0**。所以必须逐行读输出：任何 `FAIL` 行都是要修的地方，`evidence: N/N fully anchored` 里的 N 必须等于总条数。
- `quote not found verbatim in <anchor>` → 你改写了引文。回去把 `before` 换成逐字原文（连字符、标点、空格都会被规范化，词序不会）。
- `numbers not supported by the cited passages: 95%` → 你要么改了数字，要么在 claim 里写了原文没有的数字，要么规则编号带了数字。
- `required field is empty: changes` → 台账没填；`case_id mismatch` → 照抄 `case.json`。
- 有硬失败时**改台账，不改核验结果**。核验报告（`evidence-check.json` / `contract-check.json`）要留在 `/app/output` 里给人看。
- 区分"核验失败"和"路径写错"：`pg_evidence.py check` / `pg_index.py show` 的文件名写错会抛 `FileNotFoundError` 回溯并 exit 1，不打印 `FAIL` 行。看到回溯先 `ls` 修路径，不要误当成证据不过。
- 边界说明：脚本能机械核验"原文片段是否逐字来自材料""数字是否被改动""契约字段是否齐"；**"规则选得对不对"仍由人读 `changes.md` 判断**。所以台账的 `rule`、`rationale`、`basis` 必须写成人能复核的形式，不要指望核验器替你背书。

## 8. 人读产物（三件，与 `result.json` 同源同数）

```markdown
<!-- /app/output/polished.md -->
# <标题照抄原文>
> 来源：manuscript.md ｜ 处理范围：Abstract + §3.2 ｜ 状态：complete ｜ 改动 11 处

（正文全文，段落与标题层级与原文一致；未改动段落原样保留）
```

```markdown
<!-- /app/output/changes.md -->
| # | 位置 | 规则 | 原文片段 | 改后片段 | 依据 | 强度 |
|---|---|---|---|---|---|---|
| ch-05 | Abstract 第 2 句 | W-LITERAL | Tetracycline is a kind of antibiotic which is widely used, … | Tetracycline, a widely used antibiotic, resists traditional treatment methods. | 拆直译框；动词 resist 替名词化被动；easily 的弱化含义不变 | 0 |
```

```markdown
<!-- /app/output/preserved.md -->
| 保护项 | 类别 | 改前 | 改后 | 位置 | 结论 |
|---|---|---|---|---|---|
| 92.5% | number | 1 | 1 | Abstract / 结果句 | kept（evidence check + output grep 双确认） |
```

三份文件与 `result.json` 必须同源：同一批 `changes`、同一批 `preserved`（数字相同、`before`/`after` 字符相同）。`changes.md` 是评委判"这处该不该改"的主要入口，不要写成摘要。

## 9. 预算与失败处理

预算：64 次模型请求 / 900 秒 / 单次回复 16384 tokens。

排程（先落盘，再改进）：

1. scaffold 落盘（30 秒内），有一个合法的 `result.json` 兜底；
2. `pg_index.py build` + `show --limit 40` 看结构，确认处理范围与锚点编号；
3. 诊断 pass 按 `show --limit 12` 分批读（不要一次把全文塞进上下文），每批写完就把该批 issue append 到工作稿；
4. 编辑 pass 按批写 `changes`，每批落盘；
5. 全文 `polished_text` 最后拼装一次（未改段落直接抄原锚点文本，避免重新生成引入漂移）；
6. 7a / 7b 双核验 + 三份人读产物。

失败与降级（每种都要写进 `uncertainties`，并让 `status` 说实话）：

| 情形 | 处置 | `status` |
|---|---|---|
| 输入是 PDF，正文被版式切成碎块 | 用 `show --grep` 拼接同段；不重排版式、不补断掉的词；在 `scope` 写清按块处理 | `partial`（除非文本层完整且段落可复原） |
| 无文字层 / `CID 字体无 ToUnicode` | 该页不润色，`uncertainties` 写页码与原因，其余照做 | `partial` |
| 稿件超长（>300 段） | 只处理 task 指定范围，其余在 `scope.untouched` 写明未处理 | `partial` |
| 非英文稿（中文润色） | 同一工序适用；`W-LITERAL` 换成"公文化/口语化/直译腔"，保护清单不变 | 按覆盖度 |
| 中译英任务 | 先出译文，再对译文做一次最小编辑 pass；`changes` 的 `rule` 标 `W-LITERAL` 并把"译"与"改"分开记，`uncertainties` 写清哪些判断依赖译者的选择 | `complete` 需两层都过核验 |
| 整段是机器翻译腔 | 逐句最小编辑，但一段内 >60% 句子需重写时标 `escalate`，写明"建议整段重写，本 Skill 只做最小编辑"，不擅自重写 | `partial` |
| 术语表内部冲突 / 目标文体不明 | 不猜，取保守写法（保留原文用词），冲突写进 `uncertainties` 请人工裁定 | `partial` |
| `/input` 没有可读稿件 | `pg_index.py build` 输出 `indexed 0 sources -> 0 anchors` 即为信号：不写 `polished.md`，不编正文，`changes`/`preserved` 留空并说明 | `blocked` |
| 索引或 claims 路径写错 | 抛 `FileNotFoundError` 回溯（exit 1），不是核验失败；先确认文件确实生成（`ls /app/work`）再重跑 | 修路径后重跑 |
| `pg_index.py show` 没有任何命中 | 说明材料里确实没有该词，或索引不是这份材料建的；不要据此猜内容 | 复查材料 |

出问题也留下可人工接管的痕迹：哪一步、哪个锚点、什么报错、你改成了什么。

## 10. 最小示例（示意，不是正式答案）

见 `examples/minimal_example.md`：一段带典型中式英语的合成摘要，走完 index → scaffold → 诊断 → 编辑 → 台账 → 双核验，含一条被核验器抓回来的真实返工。示例里的文字与数字都是演示用的，正式案例一律用 `/input` 下的真实材料。

## 随包资源

- `scripts/pg_index.py` — 材料 → 可引用锚点（md/txt/json/xml/docx/csv/pdf）
- `scripts/pg_contract.py` — 契约 scaffold / verify
- `scripts/pg_evidence.py` — 台账 → 原文引文 + 数字守恒核验
- `scripts/pdfmini.py` — 纯标准库 PDF 文本抽取后端
- `references/editing-rules.md` — 16 条规则的触发条件、最小改法、误报警示、限定强度阶梯、术语表格式
- `references/result-contract.md` — 字段字典、别名映射、核验报错对照表
