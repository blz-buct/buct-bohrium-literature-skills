# 规则表：破坏性最小、可解释、可回退

> 16 条规则，按"诊断维度 → 规则 → 最小改法 → 守恒要求 → 误报警示"组织。
> 规则编号只用字母，因为核验器会把 `R-03` 里的 `-03` 当成一个数字断言。

每条规则的通用约束：**一条改动只挂一条规则**；跨规则才改得对的句子，拆成多条 `changes[]`，各自带自己的 `before`/`after` 片段。

## 一、语法与句法

| id | 触发信号 | 最小改法 | 不许动 | 误报警示 |
|---|---|---|---|---|
| `G-SVA` | 主谓不一致（`The results shows`）；集合名词与谓语数冲突 | 只调动词形态 | 主语本身、时态 | 学科惯用复数（`data are`）不是错；`the number of X is` vs `a number of X are` 分清 |
| `G-ART` | 可数单数裸用（`We used electrode`）；特指用 `a`；不可数加 `an` | 只加/换冠词 | 名词与后置修饰 | 标题、图注、专有名词组合（`in situ` `in vitro`）不加冠词；`at 350 °C` 不需要冠词 |
| `G-PLUR` | 可数性错（`literatures` `equipments` `researches`） | 换不可数形式或换成具体复数（`studies`） | 指代对象的范围 | `works`（著作）、`findings`（发现）本身合法 |
| `G-PUNC` | 逗号粘连（两个完整句只用逗号）；分号/冒号误用；`e.g.`/`i.e.` 后标点 | 加连词、改分号或断句 | 句意、列举项数 | 作者有意用的破折号插入语不要改成括号；`Fig. 2` 的点不能删 |
| `G-DANGLE` | 悬垂分词/不定式（`Using the model, the error decreased`）；修饰语错位（`only` `almost` 位置） | 补施事主语或移动修饰语到被修饰词旁 | 主语所指、`only` 的作用域 | 被动句里隐去施事是学科惯例时不算悬垂 |
| `S-SPLIT` | 单句 > 40 词或 ≥3 个从句，读者要回读 | 在逻辑边界处断成 2 句（保留原连词） | 句数变化要记账（`1 句 → 2 句`）、因果链不许断 | 方法部分的一句式流程描述可以长；断句后若指代（`this`）失主，必须补明名词 |

## 二、时态与语态

| id | 触发信号 | 最小改法 | 不许动 | 误报警示 |
|---|---|---|---|---|
| `G-TENSE` | 方法与结果过去时里混入现在时；结论段全用过去时；段内时态漂移 | 按"方法/结果=过去，结论/普遍事实=现在"统一 | 时间状语（`in 2020`）与它约束的时态必须匹配 | `Fig. 2 shows`（图表现在时）合法；`it has been reported` 现在完成不许改成一般现在 |
| `V-VOICE` | 一段内 ≥3 个被动且施事必要；或主动句主语是"本文"造成拟人（`This paper thinks`） | 只把**必要**的被动改主动；`this paper` 换成 `here`/`in this work` | 施事（谁做的）、动作对象 | 材料与方法里被动是规范（`The sample was heated`），不要为了"生动"改主动；`it is assumed that` 是数学惯例，保留 |

## 三、用词与搭配

| id | 触发信号 | 最小改法 | 不许动 | 误报警示 |
|---|---|---|---|---|
| `K-COLLOC` | 动名搭配错（`do a research` `make an experiment` `solve the problem of pollution` 过宽）；形容词与名词不搭（`obviously higher` 修饰数据） | 换成该领域固定搭配（`conduct a study` `perform an experiment`）；`obviously` 换 `clearly`/删 | 论点的强度、比较对象 | `perform` / `carry out` / `conduct` 都可；不要把作者的技术术语换成"通用同义词"（`adsorption` 不能变 `absorption`） |
| `R-REDUND` | 套话与空信息（`in recent years` `more and more` `it is worth noting that` `as can be seen from Fig. X` `plays an important role`） | 删套话保留事实；`more and more serious` → `increasingly serious` | 转折/因果信息（删 `However` 前先确认它承载转折） | 摘要首句的 `in recent years` 有时是必要的背景时间限定，删之前看它是否与具体年份冲突 |
| `N-NOMINAL` | 一串 `of` 结构、动词被埋成名词（`the improvement of the efficiency was achieved by the optimization of`）；`by means of` `with the aim of` 冗余 | 把动作还给动词：`X improved efficiency` 或 `optimizing Y improved efficiency` | 施事、因果方向、被动/主动所隐含的责任 | 方法名本身是名词化（`determination of X`）且是章节惯例，保留 |
| `W-LITERAL` | 直译腔：`a kind of` `which is widely used` 定语从句堆积；`can not be degraded easily by`；`it is very necessary to`；`This phenomenon can be attributed to the fact that` | 拆框、动词化、去 `the fact that`：`resists degradation` / `X is needed` / `This is likely because` | 限定强度（`easily` 的强弱）、否定范围 | 中文稿常见的"通过…实现"在英文里可以是 `via`；不要把作者有意保留的中文概念译名换成英文常用词 |
| `T-TERM` | 同一概念多种写法（`removal rate` / `removal efficiency`；`PC-3` / `PC3`）；缩写首现未定义或后文又用全称 | 先定术语表，再全篇回扫统一；缩写首现 `porous carbon (PC)` | 概念区分（若原文两词确有不同含义，**不要合并**，写进 `uncertainties`） | 大小写属专有名词的部分（`MnO2` 的 2 是下标）不算拼写变体 |

## 四、语气、限定与逻辑

| id | 触发信号 | 最小改法 | 不许动 | 误报警示 |
|---|---|---|---|---|
| `H-HEDGE` | 观察性数据配绝对动词（`proves` `demonstrates conclusively`）；`obviously` `clearly` 修饰结论；或反向稀释（`may suggest` 叠两层） | **同级替换**：`proves` → `indicates`/`supports`；`obviously` → 删或 `clearly`；不轻易升降级 | 强度档位（`hedge_delta` 必须为 0，升降级要作者授权） | `significantly` 在统计语境里是 `p < 0.05` 的意思，改成 `substantially` 会丢统计含义；`we believe` 在回复信里是礼貌语，不是弱化 |
| `Q-SCOPE` | 否定范围（`not ... because` 歧义）；量词（`all` vs `most` vs `some`）；因果被写成相关（`X caused Y` vs `X was associated with Y`）；条件句被删；比较基准缺失（`higher than PC-1` 是拿指标与材料比，补 `that of`） | 否定/量词/因果**只报告，默认不改**；比较基准属明显漏词时补 `that of`（不涉结论方向） | 否定词、量词、因果/相关、条件、比较基准 | 这一段最容易"改得通顺、改坏科学"，宁可 `action: keep` + `uncertainties` |
| `C-LINK` | 段首 `Therefore` 无因果；`However` 用于并列；`Moreover/Furthermore` 每段一个；`On the one hand` 无配对 | 换成与逻辑相符的连接词，或直接删 | 逻辑关系本身（不能把并列改成转折） | 学科里 `Thus`/`Hence` 高频是风格不是错误；删连词前确认句子仍能衔接 |

## 限定强度阶梯（`H-HEDGE` 的判断依据）

只允许**同级替换**；跨级必须由作者授权并记 `hedge_delta`（+1 加强 / -1 减弱）。

| 档 | 典型动词/副词 | 能支撑的证据 |
|---|---|---|
| L5 断言 | `proves` `demonstrates conclusively` `always` `never` `undoubtedly` | 形式化证明或全覆盖实验（论文里极少合法） |
| L4 强 | `shows` `confirms` `establishes` `significantly` (p<0.05) | 有对照、有重复、统计检验支持 |
| L3 中 | `indicates` `suggests` `supports` `is consistent with` | 单一实验、趋势一致但机制未定 |
| L2 弱 | `may` `might` `could` `appears to` `is likely to` | 观察性数据、外推、跨体系迁移 |
| L1 记录 | `was observed` `was recorded` `under these conditions` | 只陈述发生了什么，不作解释 |

常见漂移：`may reduce` → `reduces`（L2→L4，改坏）；`suggests` → `shows`（L3→L4，改坏）；`tended to increase` → `increased`（删掉趋势限定，改坏）。反向稀释（L3→L2）同样是错误：它削弱了作者已有的证据。

## 名词化还原对照（`N-NOMINAL` / `W-LITERAL`）

| 原文（名词化/直译） | 还原（动词化） | 守恒点 |
|---|---|---|
| `the improvement of the removal rate was achieved by the increase of the dosage` | `increasing the dosage improved the removal rate` | 因果方向、两个变量的关系 |
| `Tetracycline can not be degraded easily by the traditional treatment methods` | `Tetracycline resists conventional treatment` | `easily` 的弱化含义（难，不是不能） |
| `This phenomenon can be attributed to the fact that more active sites could be provided` | `This is likely because a higher dosage provides more active sites` | `could` 的不确定性（`likely` 保留） |
| `It is very necessary to develop an efficient photocatalyst` | `An efficient photocatalyst is therefore needed` | 必要性强度（`necessary` 保留） |

## 术语表格式（`diagnostics.terminology[]`）

一个概念一行，先定后用；`T-TERM` 的每条 issue 指向一行。

```json
{"term": "tetracycline removal",
 "form_kept": "removal rate（不用 removal efficiency）",
 "first_use_defined": "§Abstract 首次出现即用 removal rate",
 "variants_removed": ["removal efficiency", "removing rate"],
 "anchors": ["manuscript-0003", "manuscript-0007"],
 "note": "作者在 §3.2 用过 efficiency，属同义混用；两词在本稿中无技术区分"}
```

判定："两个写法是否有技术区分"必须给出依据（上下文、公式符号、图表轴标）。给不出就保留原写法并把冲突写进 `uncertainties`——**合并术语是改变科学含义的高风险动作**。

## 交付前自查表（16 项，逐项打勾）

| # | 检查 | 通过标准 |
|---|---|---|
| 1 | 处理范围 | 与 `task.md` 指定范围一致，超范围改动为 0 |
| 2 | 段落一一对应 | `polished_text` 段数/标题层级与原文一致 |
| 3 | 每条改动一个规则 | 无"一条改动挂两个规则"或"整段替换" |
| 4 | `before` 逐字 | 全部能在所引锚点里找到连续片段 |
| 5 | 数字守恒 | 改动中无原文没有的数字；无被改写的数值 |
| 6 | 单位与量纲 | 单位写法、上下标、正负号不变 |
| 7 | 引用与交叉指向 | `[n]`、`Fig./Table/Eq.` 编号与对象不变 |
| 8 | 限定强度 | `hedge_delta` 全为 0（或有授权的记录） |
| 9 | 否定与量词 | 逐句比对，`Q-SCOPE` issue 已处置 |
| 10 | 术语一致 | 术语表每行有回扫锚点，变体为 0 |
| 11 | `keep` 也在册 | 看着像问题但决定不改的，有 issue + note |
| 12 | 无评价性理由 | `rationale` 里没有"更地道/更学术/更符合习惯" |
| 13 | 未读内容 | 扫描页/乱码/截断逐条进 `uncertainties` |
| 14 | 证据核验 | 0 条 `FAIL`，`N/N fully anchored` |
| 15 | 契约核验 | `contract: PASS`，`case_id` 一致 |
| 16 | 人读三件同源 | `polished.md` / `changes.md` / `preserved.md` 与 `result.json` 数字一致 |

## 已知边界（不要在这些地方过度承诺）

- 规则是**诊断线索**，不是判定器：`G-ART`、`G-SVA`、`K-COLLOC` 靠模式与语感，天然有假阳性；本表给的是"看到这个信号要停下来判断"，不是"命中就必须改"。
- 不覆盖图表内部像素信息，不覆盖公式的数学正确性，不覆盖引用是否真实存在（只保证编号与指向没变）。
- 不判断论证质量与创新性；发现论证缺口只 `escalate`，不代写。
- 非英文稿的规则映射是近似的（中文的"公文化"与英文的"名词化"不是同一现象），中译英的忠实度只能靠人工终审。
