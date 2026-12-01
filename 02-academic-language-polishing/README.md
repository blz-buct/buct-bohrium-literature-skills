# academic-polish-minimal-edit

学术语言润色的**工序包**：先诊断、再最小编辑、最后机械核验。它不复述"这段话可以怎么改"，而是规定"哪一处必须改、为什么、改动前后哪里必须一模一样"，并让脚本把这三件事查出来。面向 Harbor Skill 评测：平台把本目录安装为 `/skills/weekly-skill`，官方 Agent 在固定案例上按 `SKILL.md` 执行。

## 设计取舍（为什么不是"一键润色器"）

- **不做确定性替换器**：语言判断交给读得懂上下文的 Agent，脚本只做机械核验（引文是否真在材料里、数字有没有变、契约字段是否齐）。规则表是诊断线索，不是"命中即替换"的开关。
- **不做整段重写**：最小编辑 + 一处一规则 + 可回退，是这份包的核心约束；`keep`（看过但不改）与 `edit` 同样要进诊断记录。
- **不伪造证据**：改动台账的每一条原文片段都要能在索引锚点里逐字命中；查不到就说明台账写错了，不是"意思对就行"。
- **诚实降级**：扫描页、无文字层、超范围、整段机器翻译腔，一律写进 `uncertainties` 并把 `status` 降为 `partial`/`blocked`。

## 安装与依赖

- 运行时：Python 3.9+，**只用标准库**（`pdfmini.py` 自带纯标准库 PDF 文本抽取，不依赖 PyMuPDF / pdftotext / Java）。
- 若镜像里没有 `python3` 命令，把命令里的 `python3` 换成 `python` 即可（本包脚本不依赖版本特性）。
- 目录结构：

```text
SKILL.md                          # 操作规程（Agent 读这个）
scripts/pg_index.py               # 材料 → 可引用锚点（md/txt/json/xml/docx/csv/pdf）
scripts/pg_contract.py            # 契约 scaffold / verify
scripts/pg_evidence.py            # 台账 → 原文引文 + 数字守恒核验
scripts/pdfmini.py                # 纯标准库 PDF 抽取后端
references/editing-rules.md       # 16 条规则 + 限定强度阶梯 + 术语表格式 + 自查表
references/result-contract.md     # 字段字典/别名映射/核验报错对照/退出码
examples/minimal_example.md       # 最小调用示例（示意，非正式答案）
```

资源约束：9 个文件，单文件 ≤ 500 KB，合计 < 120 KB，无符号链接。

## 最小用法

```sh
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
python3 scripts/pg_index.py    build /input --out /app/work/index.json
python3 scripts/pg_index.py    show /app/work/index.json --limit 40
# 读材料、逐锚点诊断、逐条最小编辑、写 changes / preserved / diagnostics
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
python3 scripts/pg_index.py    build /app/output --out /app/work/index_out.json --only polished.md
python3 scripts/pg_index.py    show /app/work/index_out.json --grep "92.5%"   # 保护项没丢
```

产物：`/app/output/result.json`（机器契约）、`polished.md` / `changes.md` / `preserved.md`（人读三件）、`evidence-check.json`、`contract-check.json`。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`）、`/input/task.md`（文体、范围、格式约束）、实际材料（Markdown / 纯文本 / JSON 字段 / PDF / DOCX / JATS XML） |
| 输出 | `result.json`（契约字段全覆盖 + 改动台账 + 保护项对照 + 诊断 + 不确定性）、人读三件、两份自检报告 |
| 退出码 | `pg_index.py build` 0=已建索引（有 WARN 仍为 0）；`pg_contract.py verify` 0=契约通过、1=有缺项、2=结果文件缺失；`pg_evidence.py check` 0=无硬失败（**仍可能有数字缺口**）、1=引文/锚点硬失败 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | task 指定范围全部处理、每条改动有锚点、两项核验全绿、无阻断性不确定性 |
| `partial` | 只覆盖一部分（扫描页/截断/超范围/术语冲突/整段需重写），缺口逐条写在 `uncertainties` 与 `diagnostics.scope` |
| `blocked` | 没有可读稿件：不写正文、不编改动，只写原因与人工接管点 |

## 适用范围与已知限制

- 适用：期刊论文、学位论文章节、基金申请书、审稿回复、英文摘要的单语（英语）润色与术语统一；中文稿的结构化润色可用同一工序（规则映射近似）。
- 不适用：代写内容、补实验、判断引用是否真实存在、判断论证质量、图内文字识别。
- PDF 输入按版式块抽取，版式（分栏、双栏跨页、公式排版）不可复原；无 ToUnicode 的 CID 字体页可能整体取不到文字，只能如实标 `partial`。
- 部分 PDF 会让索引在尾部抛 `'int' object is not subscriptable`：此时 `indexed 0 sources -> N anchors`，anchors 可用、`sources` 计数不可信，用 `show` 验证。
- 数字守恒是双向的：改后新增的数字会被 `pg_evidence.py` 抓（改变动记录）；原文有而改后丢的数字靠 `preserved` + 改后索引 grep 抓——后者需要你逐项跑，脚本不会替你枚举全文数字。
- 机器核验的边界：脚本能证明"原文片段逐字来自材料""改动里的数字没被换""契约字段齐"，**不能**证明"这条规则选得对"；规则判断的复核入口是人读的 `changes.md`。
- 非英文稿的规则映射是近似的（中文"公文化"与英文"名词化"不是同一现象），中译英的忠实度需人工终审。

## 自检与维护

- 自检：`examples/minimal_example.md` 里的合成材料可完整复跑（index → scaffold → evidence → contract → 改后索引 grep），四条命令的期望退出码均为 0；示例另附一条被真实抓回的返工记录。
- 改字段语义 → 同步 `references/result-contract.md`；改规则 → 同步 `references/editing-rules.md` 与自查表。
- 版本：1.0。规则编号只用字母（`G-TENSE` `R-REDUND` `H-HEDGE`）：核验器会把 `R-03` 里的 `-03` 读成数字断言，这是本包的实测行为。
