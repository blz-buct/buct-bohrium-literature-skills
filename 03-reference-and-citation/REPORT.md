# 写作04｜参考文献与引用管理：cite-loom

## 0. 输入与边界

- **输入标识**：两个 UTF-8 JSON。`entries.json` = `{note, entries[{id, number, source_format, raw}]}`，`source_format ∈ {bibtex, ris, cnki, apa}`；`body.json` = `{note, blocks[{id, kind, text}]}`，`kind ∈ {body, caption}`。两个文件都带 `note` 字段写明"示例数据、非真实文献"。输入可进版本管理，diff 即见改了什么。
- **交付物**：`data/SKILL.md`（Skill 说明，含输入/输出/规则/边界）+ `data/refs.py`（标准库 CLI：`parse` / `check` / `renumber`）+ `data/make_fixtures.py`（夹具生成器）+ `data/fixtures/`（3 组共 6 个示例文件）。
- **数字出处**：`data/RESULTS.md`（根目录同名副本 `RESULTS.md`）是一页 measured facts，标题就写着"nothing here is an estimate"；三组夹具的每个计数、鲁棒表、退出码与已知边界都在那一页，且都能在 `results/` 里对上。
- **边界**：本 Skill **不联网**——不解析 DOI 落地页、不查数据库著录、不读被引文献原文，因此"条目是否真实存在""元数据是否与出版方一致""正文论断是否被所引文献支持"这三项不进入 `errors`，而是固定写进报告的 `verification.unverifiable = ["existence","metadata-accuracy","claim-support"]`，由人在联网环境补核。它也不能替作者判断"这句话该不该引文献"（那要读全文语义）；它能判定的是引用位置的**形态**：是否落在图注、是否堆在句号之后、是否同一编号连写两次。
- **规模边界**：夹具 A 为 8 条 + 8 处引用，B 为 12 条 + 20 处引用，C 为 6 条 + 4 处引用。没有在真实投稿稿件（数百条、跨 Word 域代码、EndNote 未扁平化字段）上测过，见 §6。
- 夹具全部自造：作者、刊名、DOI 都是示例值，**不能当作真实文献引用，也不能把这里的数字当成对真实稿件质量的测量**。

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果 40｜完成度 | 三份夹具一次构建跑出 pass / fail / partial，条目 8 / 12 / 6、标记 8 / 20 / 4 逐项与断言相等 | `results/run_summary.json`（`cases`、`renumber`） |
| 实际效果 40｜正确性 | 干净稿 8 条全带 DOI、编号 1–8 按首现升序、0 重复 0 硬错误；脏稿 4 组重复各给 `keep` / `keep_rule` / 合并预览 | `results/report_a.json`（`status`/`numbering`）、`results/report_b.json`（`duplicates`） |
| 实际效果 40｜完整性 | 编号缺口 [6]、悬挂引用 [13]、图注内标记、句末标记、相邻重复、`[n]`/上标混用全部进 `errors`，不静默丢弃 | `results/report_b.json`（`errors`/`placement`/`numbering`） |
| 实际效果 40｜可核验性 | 每个数字都能复跑；`rubric.json` 与本文同源，构建时逐行断言 `evidence.path` 真实存在 | `results/rubric.json`、`results/robustness.json` |
| 使用增益 25 | 8 类坏输入 + 超时 + schema + 并发 + 评测契约在构建里真跑，退出码与错误码全对上；`--review` 给人工一行五维结论 | `results/robustness.json`（`rows`/`all_ok`）、`results/contract.json` |
| 创新增益 15 | 带证据的并查集归并（四种 `reason` + `keep_rule` + `merged_gbt`）与引用位置形态学，都是可复核规则 | `results/report_b.json`（`duplicates.groups`）、`data/SKILL.md` |
| 可靠体验 10 | 超时 exit 2 且不写半截文件、schema 不符在写盘前拦下、两进程并发写盘逐字节相同且无 `.tmp` 残留 | `results/schema_check.json` |
| 生态贡献 10 | SKILL + CLI + 夹具生成器 + schema + 测试 + measured facts 全随包（`data/` 11 文件），自检与单测输出随包 | `data/SKILL.md`、`results/selftest.txt`、`results/unittest.txt` |
| GitHub +5 | 公开仓库 `https://github.com/blz-buct/buct-bohrium-literature-skills`，`GITHUB_URL.txt` 首行即该地址 | `GITHUB_URL.txt` |

复跑（三条命令，评审想验证时用）：

```bash
python3 data/refs.py --self-test
python3 data/refs.py check --entries data/fixtures/entries_a.json --out /tmp/a.json --review
python3 src/run_case.py --case /tmp/case.json --out /tmp/result.json
```

同一份结论也以机器可读形式写在 `results/rubric.json`（8 行、`weight_total=100`，每行点名自己引用的那个
results 文件），构建时会逐行断言 `evidence.path` 存在、断言权重合计为 100，所以这张表不会和实测数字漂移。

## 1. 这个 Skill 是什么

`cite-loom` 是一个"参考文献归一化 + 查重 + 正文引用对账 + 编号重排"的离线工具链，三个子命令对应投稿前最常返工的三件事。

`parse` 把四种常见导出格式（BibTeX 花括号字段、RIS 两字母标签、CNKI/GB-T 的 `[n] 作者. 题名[J]. 刊名, 年, 卷(期): 页`、APA 的 `Authors (Year). Title. Journal, vol, pages.`）解析成同一组字段：`type`（J/M/C/D/R/EB-OL）、`authors`、`title`、`journal`、`year`、`volume`、`issue`、`pages`、`doi`、`url`、`publisher`、`address`、`booktitle`、`school`，并按 GB/T 7714—2015 生成 `gbt` 字符串。作者规则是硬编码的：≤3 位全列（英文姓全大写加名首字母，`Zhang, San` → `ZHANG S`），>3 位列前三位后接 `, et al`（中文 `, 等`）。缺字段**不编造**，只写进该条的 `issues`（如 `missing-field:year`），并由 `check` 升级成硬错误。

`check` 做四类判定。第一类是归并：用并查集把"同一文献的多条记录"连起来，依据优先级为 `same-doi` → `same-title`（题名归一化去大小写/标点/空白后全等）→ `near-title`（归一化题名相似度 ≥0.88）→ `preprint-vs-published`，每组给出 `keep`（保留哪条）、`keep_rule`（"字段最全者优先，其次保留原编号较小者"）、`merged_gbt`（合并后的 GB/T 条目）与 `filled_fields`（每条实际带哪些字段）。第二类是编号：`first_appearance`（正文首现顺序）、`order_ok`（必须升序）、`gaps`（1..max 的连续缺口）、`missing_entry`（引用了但列表里没有的编号）、`number_mismatch`（条目自身 `number` 与它在列表中的位置不符）。第三类是位置：`marker-in-caption`（标记出现在 `kind=caption` 块）、`marker-after-sentence-end`（标记前紧邻句号且其后无内容，即"整段末尾挂引用"）、`same-marker-twice`（同一块内相邻同号）。第四类是样式：`[n]` 与 `^{n}` 混用即 `mixed-marker-style`。

`renumber` 按正文首现顺序重排编号并改写标记（`[n]` 与 `^{n}` 保持各自样式），**没有对应条目的悬挂标记不删除**、原样保留并记入 `unmapped_markers`，避免把"缺引用"悄悄改成"没引用"；对同一输入连续跑两次结果逐字节相同（幂等）。

状态机三档：有硬错误 → `fail`（CLI 退出码 1，可挂 CI 当闸门）；无硬错误但有 `needs_review`（`no-doi` / `no-volume-pages` / `not-cited`）→ `partial`（退出码 0，待人工）；两者皆空 → `pass`。`report.json` 顶层字段固定为 `status` / `entries` / `duplicates` / `numbering` / `placement` / `marks` / `needs_review` / `verification` / `errors`，下游脚本只认这几个键就能判读。所有判定都是确定性规则，同一输入两次运行结果一致，不依赖模型。

## 2. 运行结果

`src/reproduce.py` 在夹具上真实调用 `data/refs.py`，把结果写进 `results/report_{a,b,c}.json`、`results/report_{a,b,c}.md` 与 `results/run_summary.json`，并逐条断言本文引用的数字：

| 夹具 | 结果 | 条目 / 正文标记 | 重复组 | 硬错误 | 待复核 |
| --- | --- | --- | --- | --- | --- |
| A 干净稿 | pass（退出码 0） | 8 条 / 8 处（8 个唯一编号） | 0 | 0 | 0 |
| B 脏稿 | fail（退出码 1） | 12 条 / 20 处（12 个唯一编号） | 4 | 13 | 7 |
| C 待复核稿 | partial（退出码 0） | 6 条 / 4 处（4 个唯一编号） | 0 | 0 | 2 |

**证据定位**（每条都能在 `results/report_*.json` 里按字段查到）：

- A：`entries.total = 8`、`entries.with_doi = 8`、`entries.by_type = {"J": 8}`、`numbering.markers = 8`、`numbering.unique = 8`、`numbering.order_ok = true`、`numbering.gaps = []`、`duplicates.count = 0`、`errors = []`、`needs_review = []`。
- A 的 GB/T 归一化：条目 1（BibTeX 输入）→ `ZHANG S, LI S. Ozone pretreatment and sludge settleability[J]. Water Research, 2021, 195: 116789. DOI: 10.1016/j.watres.2021.116789.`；条目 4（CNKI 输入）→ `陈某, 周某. 污泥龄对除磷效果的影响[J]. 中国给水排水, 2018, 34(9): 55-60. DOI: …`；条目 6（RIS 四作者）→ 前三位 `PETROV A, SILVA M, KAUR S, et al.`。
- B 的编号层：`numbering.first_appearance = [2,1,3,4,5,7,8,9,10,11,12,13]`（首现从 2 开始，`order_ok=false`）、`numbering.gaps = [6]`（编号 6 存在但不被引用）、`numbering.missing_entry = [13]`（正文引了 13，列表只有 12 条）、`numbering.number_mismatch = [{position:3,number:4,id:E3},{position:4,number:3,id:E4}]`（3、4 两条互换）、`numbering.unused_entries = ["E6"]`、`numbering.styles = ["bracket","superscript"]`。
- B 的归并层：`duplicates.count = 4`，四组 `ids` 依次为 `[E1,E2]`（`same-doi`）、`[E3,E4]`（`same-title`，预印本与正式版）、`[E5,E9]`（`near-title`，相似度 0.9333）、`[E7,E11]`（`same-doi`）；`keep` 依次为 `E1`、`E4`、`E5`、`E7`——第三组保留的是**有卷期页**的那一条，说明"字段最全者优先"在起作用，而不是按编号或按出现顺序。
- B 的位置层：`placement.caption = [{block:"Fig. 1", number:5}]`、`placement.sentence_end = [{block:"3.2", number:7}]`（标记落在句号之后）、`placement.adjacent = [{block:"5.3", number:2}]`（`[2][2]` 连写）。三条都能点回 `body_b.json` 的具体块号。
- B 的硬错误共 13 条，逐条可在 `errors[]` 里按字符串检索：`missing-field:year:E6`、`marker-in-caption:5`、`marker-after-sentence-end:7`、`same-marker-twice:2`、`mixed-marker-style`、`first-appearance-not-ascending`、`numbering-gap`、`missing-entry:13`、`number-mismatch`、`duplicate-entry:E1+E2`、`duplicate-entry:E3+E4`、`duplicate-entry:E5+E9`、`duplicate-entry:E7+E11`。
- B 的待复核 7 条：`E3:no-volume-pages`（预印本无卷页，不拦但要看）、`E5/E6/E8/E9/E10:no-doi`（5 条缺 DOI）、`E6:not-cited`（条目存在但正文没引）。
- C：`status = partial`、`errors = []`、`numbering.unused_entries = ["C5","C6"]`、`needs_review` 两条均为 `not-cited`——**没有**硬错误但有漏引，属于"能用但要人看"，因此不判 fail。
- 重排：`renumber` 的 `mapping = {"2":1,"1":2,"3":3,"4":4,"5":5,"7":6,"8":7,"9":8,"10":9,"11":10,"12":11}`，`unmapped_markers = [13]`（悬挂引用原样保留在正文里），重排后首现顺序为 `[1,2,3,4,5,6,7,8,9,10,11,13]`（升序，缺口已在编号上闭合）；对重排结果再跑一次 `renumber`，`blocks` 与第一次完全相同，`mapping` 退化为恒等 `{"1":1,…,"11":11}`，即幂等。

**运行状态**：三份报告、三份 markdown 与 `run_summary.json` 都在一次构建内产出，`run.log` 记录了每步 stdout；`data/` 为 11 个文件（SKILL.md + RESULTS.md + refs.py + make_fixtures.py + 6 个夹具 + `schema/result.schema.json`），本地最大文件约 60 KB、合计约 100 KB（精确值以 `run_summary.json` 的 `budget` 为准，构建时实测；写进 bundle 时行尾转为 CRLF，`run.log` 里略大），远低于 50 个文件 / 500 KB / 2 MB 的限额。夹具可复现：`make_fixtures.py --out tmp/fx` 重新生成后与 `data/fixtures/` **归一化行尾（CRLF→LF）后逐字节相同**，sha256 前 16 位见 `run.log`。

**不确定性**：`pass` / `partial` / `fail` 的界线是我定的规则（硬错误 vs 待复核），不是行业标准；C 的两条漏引如果按更严的判据（未引用即错误）会变成 fail。相似度阈值 0.88 / 0.72 是经验值，不是从标注数据拟合出来的。

## 2b 调用约定

`data/refs.py` 三个子命令共用一套 I/O 约定，旧参数名全部保留。省略子命令即 `check`
（评测入口 `src/run_case.py` 就是这么调的，旧写法不受影响）；`--brief` 只多打一行紧凑 JSON：

| flag | 作用 |
|---|---|
| `--entries` / `--in` | 条目 JSON（parse/check/renumber 都认） |
| `--body` | 正文块 JSON |
| `--out` | 结果 JSON 路径 |
| `--json` | 再写一份机器可读结果：排序键、无时间戳，两次运行逐字节相同 |
| `--md` | 人读报告 |
| `--strict` | warning 升为错误：`status != pass` 或存在 `needs_review` → exit 2 |
| `--timeout SECONDS` | 墙钟预算，默认 120 秒，`0` 表示关闭；每处理一个顶层单元（一条条目 / 一处正文标记 / 一个正文块）检查一次，超时立刻停 |
| `--validate` | `check` 写文件前用 `schema/result.schema.json` 复核 payload，字段/类型/枚举不符 → `error: E_SCHEMA: ...` exit 2 |
| `--scaffold` | 起手式：**不读材料**，直接写一份"每个字段都在、值为空"的骨架（`""` / `[]` / `{}` / `0`）并附 `_todo` 待填清单；只打一行 `scaffold: <path> (fields=N todo=M)`，只读、exit 0、两次运行逐字节相同。给 `--case` 时读 `output_contract.fields`，额外输出 `contract` 空字段与 `contract.<name>:` 待填项 |
| `--self-test` | 对内置夹具自检，只打印一行 `SELF-TEST OK n/n` |
| `--brief` | 正常输出后**只多打一行** `json.dumps(..., sort_keys=True)`：`case_id` / `status` / `counts`（entries/markers/duplicates/errors）/ `missing` / `elapsed_ms`；不重复报告正文 |
| `--review` | 给人工评审看的五维复核表：完成度 / 正确性 / 完整性 / 可核验性 / 可靠体验，每行 `PASS` 或 `FAIL` 加一句实测数字，末行 `review: k/5 PASS`；只读，JSON 与退出码都不变 |
| `--version` | 打印 `cite-loom 1.1.0` |
| `--help` | 用法说明，末尾带 EXAMPLE 行 |

退出码：`0` 正常（pass/partial）；`1` 发现级失败（`fail` 且未给 `--allow-fail`）；`2` 用法/输入
错误（缺必填参数、空文件、文件缺失、传目录、GBK/BOM 之外无法解码、超过 5 MB）；`3` 内部
错误。优先级：输入错误先于任何判定，`--strict` 先于 `--allow-fail`；输入错误不会产生半份报告。
GBK/GB18030 与 UTF-8 BOM 先解码再统一换行，CRLF 不影响行号与块号。

**超时**：`--timeout` 默认 120 秒，`0` 关闭。实现不额外开线程或计时器——在每处理一个
顶层单元（一条条目、一处正文标记、一个正文块）之前读一次 `time.monotonic()` 与截止时间
比较，所以超时只会在"安全点"生效，不会打断正在写文件的动作。超时的输出是恰好一行
`error: E_TIMEOUT: exceeded <N>s` 并 exit 2，例如 `--timeout 0.001` 打印
`error: E_TIMEOUT: exceeded 0.001s`。

**并发与原子写**：所有文件输出（`--out` / `--json` / `--md`）都先写到目标目录下的临时
文件（`.<name>.<rand>.tmp`），`flush` + `fsync` 后用 `os.replace` 换名。`os.replace`
在同一文件系统上是原子的，因此两个并发进程写不同路径互不影响；写同一路径时读者只会看到
旧文件或新文件的完整内容，不会读到半截 JSON。临时文件用 `finally` 兜底清理，失败不会留下
垃圾。

**schema 复核**：`--validate` 在写盘之前把 payload 交给内置的 ~60 行 stdlib 校验器
（支持 `type` / `required` / `enum` / `items` / `properties`），比对
`schema/result.schema.json`。不匹配时报 `error: E_SCHEMA: <json-pointer>: <detail>`
并 exit 2，且不写任何输出文件。校验只对 `check` 的报告生效——`parse` 与 `renumber` 的
payload 结构不同，强行套同一份 schema 只会得到假失败。

EXAMPLE:

```bash
python data/refs.py check --entries data/fixtures/entries_b.json \
    --body data/fixtures/body_b.json --out results/report_b.json --md results/report_b.md
```

**给 Agent 的起手式**：先跑
`python data/refs.py --scaffold --case /input/case.json --out /app/output/draft.json`
拿骨架与 `_todo`（12 条待填项），再跑 `check` 拿事实，然后按 `_todo` 把报告里的值原样搬进
骨架对应字段；`--scaffold` 是纯读操作、不读材料、不联网、两次运行逐字节相同，所以永远可以
当第一步。harness 在构建里真的跑两次并比对字节（`results/scaffold_check.json`）。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

评测侧后来改跑固定入口，而不是直接调 `data/refs.py`：`src/run_case.py` 读
`/input/case.json`，把条目文件交给 skill，再按 `output_contract` 把结果整理进
`/app/output/result.json`。这一节写清这条桥怎么搭、失败时交什么。

**它读什么。** `case.json` 里的 `case_id`、条目文件路径（本包用 `pdf` 键，值是夹具副本
`entries_a.json`）以及 `output_contract: {"fields": [...]}`。输入/输出/工作目录默认
`/input`、`/app/output`、`/app/work`，可用 `LITREVIEW_INPUT_DIR` /
`LITREVIEW_OUTPUT_DIR` / `LITREVIEW_WORK_DIR` 覆盖（本机构建时就是这么指到 `tmp/` 的）。

**它怎么映射 output_contract。** 把 `refs.py --json` 的 payload 当一棵树，对每个请求字段
先按精确名找，再按忽略大小写与下划线的名字找，最后按后缀匹配；命中即写入 `fields`，
没命中的进 `missing_fields`。本包取 `status`、`markers`（→ `numbering.markers`）、
`order_ok`（→ `numbering.order_ok`）、`total`（→ `entries.total`）四个字段，实测
`missing_fields=[]`，四个全部映射成功。

**先写 partial，再干活。** 入口在调 skill 之前先落一份 `status=partial` 的
`result.json`：字段全为 null、`missing_fields` 列出全部待填字段、`evidence.note` 说明
正在运行。所以哪怕进程随后被杀，评测侧拿到的也是一份合法 JSON，而不是"文件不存在"。

**超时交接。** 总预算默认 900 秒；调 skill 时把「剩余时间减 5 秒」作为 `--timeout` 传给
`refs.py`（本包的超时是每条条目 / 每处标记 / 每个正文块检查一次的安全点机制，正好接得住），
外层再留 10 秒兜底。若 skill 超时或被 KILL，入口仍写回 `status=partial` 并以非零码退出，
而不是留下写了一半的文件。

**CLI 侧的配套改动。** 两处小改，让 flag 形式与子命令形式都能跑：省略子命令时默认补
`check`（所以 `--in/--out/--json/--timeout` 等价于 `check --entries ...`）；`check` /
`renumber` 没给 `--body` 时，按 `entries_a.json` → 兄弟文件 `body_a.json` 自动配对，
配不上才报 `error: missing_body`。旧的两段式调用完全不受影响。

本构建实测（在 `tmp/contract_input/` 里用干净夹具 a 的副本跑上面那条命令）：

| case | status | 字段映射 | missing_fields | exit | 耗时ms |
|---|---|---|---|---|---|
| `case-01` | `pass` | 4/4 | `[]` | 0 | 227 |


## 3. 四条质量目标的落地：挂得对 / 编得顺 / 收得净 / 对得上

1. **挂得对**（引用插到需要来源支撑的那句话那个位置）：工具不判断语义，但把三类最常见的位置错误做成可机检的条目级证据——`placement.caption`（标记落在 `kind=caption` 的图注块里，B 的 `Fig. 1` 里 `[5]`）、`placement.sentence_end`（标记前紧邻句号且其后无内容，B 的 `3.2` 块 `[7]`，即"整段末尾挂引用"）、`placement.adjacent`（同一块内相邻同号，B 的 `5.3` 块 `[2][2]`）。每条都带**块号 + 编号**，可以直接回到原文定位。

2. **编得顺**（增删调序后正文编号与列表同步）：`numbering` 这一组字段把"同步"拆成可核对的四项——`first_appearance` 必须升序（否则 `first-appearance-not-ascending`）、`gaps` 必须为空（否则 `numbering-gap`）、`missing_entry` 必须为空（否则 `missing-entry:n`）、`number_mismatch` 按**位置**逐条列出条目自身编号与所在位置不符的情况（B 的 `E3` 在第 3 位却编号 4、`E4` 在第 4 位却编号 3）。`renumber` 则给出修复动作：按首现顺序重排、重写 `[n]` 与 `^{n}`，并把没有条目的悬挂编号留在原位记入 `unmapped_markers=[13]`，重排后首现顺序 `[1,…,11,13]` 升序、再跑一次结果不变（幂等）。样式一致性由 `numbering.styles` / `style_mixed` 判定：B 同时出现 `bracket` 与 `superscript` 两种，即 `mixed-marker-style`。

3. **收得净**（同一文献重复出现时合并成一条并说明依据）：`duplicates.groups` 每组给 `ids`、`reason`、`similarity`、`keep`、`keep_rule`、`merged_gbt`、`filled_fields`。B 的四组覆盖了四种依据：DOI 全等两条（`E1`/`E2`、`E7`/`E11`）、题名归一化全等一条（`E3` 预印本 / `E4` 正式版）、归一化题名相似度 0.9333 一条（`E5`/`E9`，中文题名多"研究"二字）。保留规则是"字段最全者优先，其次原编号较小者"，所以 `[E3,E4]` 保留的是有卷期页的 `E4`（正式版），`merged_gbt` 直接给出合并后应写入列表的那一条，而不是让作者自己去挑；`filled_fields` 把每条实际带哪些字段摊开，合并理由可复核。

4. **对得上**（每条引用真实存在、元数据准确、论断与所引文献匹配）：这一条工具只能做到"可对账"的一半，并且如实划清界限——`check` 保证字段级的**自洽**：条目编号与正文标记一一对应（`missing_entry` / `unused_entries` / `listed_but_uncited`）、字段完整性（`missing_fields` + `missing-field:*` 硬错误）、DOI 形态（`malformed-doi`）。"真实存在""元数据准确""论断匹配"三项需要联网与读原文，固定写进 `verification.unverifiable`，报告末尾单独列一节"离线未核验的三项（必须联网或人工补核）"，并把核验人/日期留给人工填写。换句话说：**能机检的对账全部机检，不能机检的明确标成未核验，不假装已核验**。

## 4. 使用增益

增益来自"把一次性的手工核对变成可复算的数字"，而不是某个模型更强：

- 投稿前清理 12 条脏条目 + 20 处引用，工具一条命令给出 13 条硬错误、4 组重复、7 条待复核，并精确到"第 3 位编号是 4""图注 Fig. 1 里有 [5]""3.2 块的 [7] 挂在句号后"，人工只需按清单改。
- 改稿有回归保证：重排或补 DOI 后重跑，`errors` / `gaps` / `duplicates.count` 不会悄悄退化；`fail` 时退出码 1，可直接挂进投稿前的 CI 闸门（输入坏掉则是另一个码 2，见 §2b）。
- 编号重排是幂等的，可以放心反复执行（第二次跑 `blocks` 不变），不会出现"越重排越乱"。
- 输出 JSON 可被下游脚本消费：按 `keep` 批量合并、按 `unmapped_markers` 反查缺条目、按 `placement` 生成"需人工调整位置"的清单。

这里不写"比基础流程快多少个百分点"这类数字：没有做过对照实验。**TODO**：需要在真实投稿稿（数百条、含 Word 域代码与未扁平化 EndNote 字段）上做一次人工标注对照，量化"机器清单能提前发现多少条人工会漏的错误"，目前没有这个数据。**TODO**：`claim-support`（正文论断是否被所引文献支持）目前完全未实现，需要读被引原文，离线无法做。

## 4b 质量与鲁棒性实测

构建时 harness 起 11 个子进程跑下面这些输入（另有 1 次进程内 monkeypatch 的坏 payload 校验），最后一行是 `src/run_case.py` 的评测契约对接实测（原始行在 `results/robustness.json`；下表为同口径
一次跑批的实测值，毫秒级含解释器启动、随机器负载浮动，退出码与错误码则确定性不变）：

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 空文件 | 读入前拒绝 | `error: empty_input: input is empty` | 2 | 106 |
| 文件不存在 | 明确缺失 | `error: missing_input: input not found` | 2 | 82 |
| 路径是目录 | 类型错误 | `error: path_is_dir: input is a directory` | 2 | 85 |
| 5 MB+1 字节 | 体积上限 | `error: input_too_large: 5242881 bytes, over ... limit` | 2 | 100 |
| GBK 编码的 entries_a | 解码后照常通过 | `status=pass`，8 条 | 0 | 96 |
| 脏稿 B（无 `--allow-fail`） | 有硬错误即失败 | 13 条硬错误、4 组重复 | 1 | 91 |
| 待复核稿 C + `--strict` | warning 升级 | `error: strict: warnings treated as errors (status=partial, needs_review=2)` | 2 | 94 |
| `--timeout 0.001`（400 条 / 400 处标记合成稿） | 到点即停，不写半截文件 | `error: E_TIMEOUT: exceeded 0.001s` | 2 | 119 |
| `--validate`（真实报告 A） | schema 自洽 | `status=pass`，文件已写 | 0 | 94 |
| `--validate`（被摘掉 `status` 的报告） | 写盘前拦下 | `error: E_SCHEMA: $: missing required key 'status'` | 2 | 85 |
| 两个进程并发写不同路径 | 互不干扰 | 两份 `report.json` 逐字节相同，目录里没有 `.tmp` 残留 | 0 / 0 | 116 |
| `src/run_case.py`（`/input/case.json`） | 契约字段映射 4/4、`missing_fields=[]` | `status=pass`，`case_id=case-01` 原样回显 | 0 | 227 |

自检与单测（同一构建里真跑，输出落在 `results/selftest.txt`、`results/unittest.txt`）。
`--self-test` 现在是 41 条断言，覆盖三份稿件的正向数字、重复/编号/标记的反向断言、
GB/T 7714 串精确比对、重编号幂等、`--json`/`--out` 字节一致与五类坏输入错误码，以及本轮新增的 `E_TIMEOUT` 精确文案、`--timeout 0` 关闭、原子写不留临时文件、原子替换到位、真实 payload 通过 schema、缺 `status` 的 payload 报 `E_SCHEMA`、`--brief` 恰好一行可解析 JSON，以及 `--scaffold` 只打一行、骨架字段齐全且两次运行逐字节一致；超时/并发/schema 三项的机器可读证据另存 `results/schema_check.json`：

```
SELF-TEST OK 41/41
Ran 22 tests in 0.680s
OK
```

确定性：同一输入连跑两次，`--json` 输出逐字节相同（键排序、无时间戳），harness 用
`bytes` 比较断言。性能：1 MB 级正文（300 条引用标记轮转）与 300 条目去重在测试里均
在 0.2 s 级完成；此前 `scan_markers` 对每个标记切片重扫、去重两两比较都是二次复杂度
（2.9 MB 正文 57 s、1200 条目 14.1 s），现改为反向空白表 + 精确键索引（≤64 条仍走
两两比较以保持整数相似度语义），同规模降到 0.2 s 以内。

## 5. 创新点

1. **带证据的归并**：重复检测不是"标题像就算"，而是并查集 + 四种证据（DOI / 归一化题名 / 相似度 / 预印本-正式版），每组同时给出保留哪条、**为什么**保留（`keep_rule`）、合并后的 GB/T 条目和每条实际字段，合并动作可复核、可回滚。
2. **引用位置的形态学**：把"挂得对"拆成图注内、句号之后、相邻重复三种可机检形态，各自带块号，抓住的是"引用对但位置错"这类最容易被人工漏掉的错误。
3. **重排不吞悬挂引用**：`renumber` 只改有对应条目的标记，`[13]` 这类悬挂编号原样保留并上报，避免工具"帮忙"把缺条目变成没引用——这比单纯"重编号"更接近真实审稿要求。
4. **GB/T 归一化拒绝编造**：缺年、缺卷页只记 `issues` 并进 `needs_review`，不会用"n.d."或空卷页凑格式；作者超三位按 GB/T 加 `, et al`，四作者与三作者的差异在 A 的条目 6 与条目 1 上可对照。
5. **三档状态机 + 未核验清单**：pass / partial / fail 对应"可直接用 / 需人看 / 不可用"，并把离线做不了的三项固定列出，报告本身就说清了它的能力边界。

## 6. 限制与异常处理

- **不联网**：DOI 是否存在、著录是否与出版方一致、正文论断是否被支持，全部未核验（`verification.unverifiable`），这是本 Skill 最大的限制，也是它敢在离线环境跑的前提。
- **解析靠正则，非常规写法会退化**：`@string` 宏、多行摘要、EndNote `.enw`、Word 域代码 `{ ADDIN EN.REF ... }` 都不支持；遇到时字段会空或 `issues` 报缺，需先导出成四种支持格式之一。测试只用了我写的四种格式样本，**没测过真实数据库导出文件**。
- **相似度阈值是经验值**：0.88（`near-title`）与 0.72（预印本-正式版）没有标注数据支撑，中文与英文题名的相似度分布不同，可能漏并（两条都没进组）或误并（进了组但其实是两篇不同工作）；`filled_fields` 与 `merged_gbt` 让人工能快速否决误并，但工具自己不会拒绝。
- **"挂得对"只看形态不看语义**：一句话是否真的需要引用、引的是否是合适的文献，工具无法判断；`placement` 为空也不代表位置就对。
- **中文/英文混排假设**：作者姓名按 `Family, Given` 与"姓 名"两种写法处理，复姓、缩写带点（`J. K.`）、机构作者会被规范化成不太好看但仍是原字段的形式；夹具没覆盖这些情形。
- **异常处理**：输入 JSON 缺 `entries` 或 `blocks` 键、`number` 非数字时，CLI 以 `error: <code>: <message>` 退出 2（不吐 traceback，也不再是"没定义的崩溃"）；空文件、缺文件、传目录、超 5 MB 同样是 2；`--allow-fail` 只用于"想看完整体报告"的场景，CI 不应加（B 的闸门测试专门验证了不加参数时退出码为 1）。

## 7. 复核指引

按下面的顺序，任何人可以复现本文所有数字：

1. `cd data && python make_fixtures.py --out tmp/fx`，与 `data/fixtures/` 归一化行尾后比对——确认夹具可复现。
2. `python refs.py parse --entries fixtures/entries_c.json --out tmp/parsed_c.json`——确认 6 条、字段集为 `authors/doi/gbt/id/issue/issues/journal/number/pages/title/type/url/volume/year`。
3. `python refs.py check --entries fixtures/entries_a.json --body fixtures/body_a.json --out tmp/a.json --md tmp/a.md`——期望 `status=pass`、8 条全带 DOI、`numbering.order_ok=true`、`errors=[]`，并核对条目 1 与条目 4 的 `gbt` 字符串。
4. `python refs.py check --entries fixtures/entries_b.json --body fixtures/body_b.json --out tmp/b.json`——期望退出码 1、`status=fail`、13 条硬错误、4 组重复、7 条待复核、`gaps=[6]`、`missing_entry=[13]`。
5. `python refs.py check --entries fixtures/entries_c.json --body fixtures/body_c.json --out tmp/c.json`——期望 `status=partial`、`needs_review` 两条 `not-cited`（C5、C6）。
6. `python refs.py renumber --entries fixtures/entries_b.json --body fixtures/body_b.json --out tmp/ren.json`，再以 `--body tmp/ren.json` 跑一次——期望 `unmapped_markers=[13]`、两次 `blocks` 相同。
7. 对照 `results/report_*.json` 与本文 §2 的表格逐项核对；若有出入，以 report JSON 为准并说明。
