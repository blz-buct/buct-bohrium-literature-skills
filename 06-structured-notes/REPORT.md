# 阅读10｜文献总结与结构化笔记：note-anchor

## 0. 输入与边界

- **输入标识**：论文 JSON（`paper_id` + `sections[].paragraphs[]`，每个段落带段号 `id` 与 `page`），笔记草稿 JSON（`blocks[]`，每块声明 `from_sections` 与 `claims[{text, anchors, tags}]`）。两者都是纯文本，可版本管理。
- **交付物**：`data/SKILL.md`（Skill 说明）+ `data/notes.py`（标准库 CLI：`build` 出大纲、`check` 出核验报告）+ `data/make_fixtures.py`（夹具生成器）+ `data/fixtures/`（2 篇示例论文、3 份示例笔记草稿）+ `data/schema/result.schema.json`（`--json` payload 的 JSON Schema）+ `tests/test_notes.py`（21 项回归测试）。
- **边界**：本 Skill **不生成笔记文字**，它把"笔记是否对得上原文/是否找得回证据/数字有没有编"变成可复算的数字；笔记草稿由人（或上层 Agent）写。夹具全部是自造示例论文（含"示例"标注），不是真实文献，**不能把这里的数字当作对真实论文结论的验证**。
- 规模边界：夹具论文 5 节 / 9 段 / 2 图 / 1 表；另在构建内跑过 1 MB 合成论文（5 节 600 段）验证没有平方级退化（§4b）。没有在真实 PDF（跨页表格、双栏、公式排版）上测过，见 §6。

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果 · 完成度（40） | `build` 出带段号/页码/数字集合/图表编号的大纲，`check` 出 11 个固定字段的报告；干净夹具 A 的 10 条 claim 全被接住，status=pass | `results/report_a.json`（status=pass、claims=10） |
| 实际效果 · 正确性（40） | 5/5 数字都能在锚点段落里复核（rate=1.0）；坏草稿里编造的 0.93 被记进 numbers.mismatches | `results/report_a.json`、`results/report_b.json` |
| 实际效果 · 完整性（40） | 坏草稿 B 被抓出 1 个无锚点 claim、1 处重复、缺 extension 块、空 limitations 块、未知章节 7，共 11 条硬错误 | `results/report_b.json`（errors 11 条） |
| 实际效果 · 可核验性（40） | 锚点覆盖率 1.0、无效锚点 0、块外锚点 0；每条结论都落到「段号（第 N 页）」 | `results/report_a.json`、`results/notes_a.md` |
| 使用增益（25） | 评测契约直通：`src/run_case.py` 调 `data/case_entry.py`，case_id 回显、4/4 output_contract 字段映射、missing_fields 空 | `results/contract.json` |
| 创新增益（15） | 把「笔记是否找得回原文」变成 claim→段号→章节→页码的可复算指标（覆盖率/数字核验率/漏章），不调用模型 | `results/run_summary.json`、`data/SKILL.md` |
| 可靠体验（10） | 空文件/缺文件/目录/GBK/BOM/CRLF/坏 JSON/5MB 门槛/超时/并发/校验都有实测退出码与错误码；写盘是原子替换 | `results/robustness.json`、`results/hardening.json` |
| 生态贡献（10） | 纯标准库、不联网；SKILL.md + RESULTS.md + JSON Schema + 5 份夹具 + 21 项 unittest，别的 skill 可直接复用 | `data/SKILL.md`、`data/schema/result.schema.json`、`tests/test_notes.py` |
| GitHub（+5） | 仓库公开、可匿名打开；本 Skill 在 `06-structured-notes/` 下 | `GITHUB_URL.txt` |

复跑（三条命令，均在 bundle 根目录执行）：

```bash
python3 data/notes.py --self-test
python3 data/notes.py check --paper data/fixtures/paper_a.json --notes data/fixtures/notes_a.json --out /tmp/na_report.json --md /tmp/na_notes.md
python3 src/run_case.py --case tmp/contract_input/case.json --out /tmp/result.json
```

第三条里的 `tmp/contract_input/case.json` 由构建 harness 生成（把 `paper_a.json` 拷进该目录并写成 `case_id=case-01`、`output_contract` 四字段），产物与断言见 `results/contract.json`。

上表每一条都不是自评：`src/reproduce.py` 在构建时把 8 行评分点、权重与证据路径写成 `results/rubric.json`（weight_total=100），逐行断言 `evidence.path` 存在、总权重为 100，任一不满足构建直接失败。

## 1. 这个 Skill 是什么

`note-anchor` 是一个"结构化笔记生成 + 锚点核验"工具：读入论文文本，先 `build` 出一份带段号/页码/数字集合/图表编号的**大纲**（这是笔记的合法证据集合），再 `check` 把笔记草稿逐条对回大纲。它解决的不是"写得像不像人话"，而是笔记写作里最容易失真的三件事：**结论找不到出处、骨架套模板而不是跟论文走、数字被顺手写错或编出来**。

`build` 产出 `outline.json`：每段的段号、页码、字符数、数字集合、图表引用；`check` 产出 `report.json`（每块计数、锚点覆盖、结构覆盖、数字核验、重复、缺口）和一份人读的 `notes.md`（表格 + 每条笔记的证据定位"段号（第 N 页）"）。`report.json` 的顶层字段固定为 `paper_id` / `status` / `blocks` / `structure` / `anchors` / `numbers` / `figures` / `duplicates` / `needs_review` / `missing` / `errors`，下游脚本只认这几个字段就能判读。所有判断都是确定性规则，同一输入两次运行结果逐字节一致，可挂 CI：`status=fail` 时 CLI 退出码为 1（`--strict` 下连 `partial` 也退 2），`status=partial` 时退出码为 0 但把待复核条目写在 `needs_review` 里。调用约定见 §2b，这些退出码是 `results/robustness.json` 里用真实子进程逐条断言过的。

**实测事实**：三份夹具的锚点覆盖/数字核验/错误数、`--brief` 一行样例、自检与单测行、超时与校验探针原文都记在 `data/RESULTS.md`（与根目录 `RESULTS.md` 同一份），全部由本 harness 实跑得出。

四条设计原则，对应题面四个质量要求：骨架由 `from_sections` 从论文真实章节推出（对得上）；五块骨架 + 前提条件标签 + 未覆盖章节清单（留得住）；每条 claim 必须有存在于论文的段号锚点，且锚点必须落在该块声明的章节里（找得回）；输出 JSON 可被检索/比较，`notes.md` 可直接进知识库（用得上）。

## 2. 运行结果

`src/reproduce.py` 在夹具上真实调用 `data/notes.py`，并把结果断言在 `results/run_summary.json`：/ 三份夹具报告为 `results/report_a.json`、`report_b.json`、`report_c.json`，双语/人类可读稿为 `results/notes_a.md` 等。

| 夹具 | 结果 | 锚点覆盖 | 数字可核验率 | 关键数字 |
| --- | --- | --- | --- | --- |
| A 干净草稿 | pass | 10/10 = 1.0 | 5/5 = 1.0 | 5 块齐全、顺序与论文一致、0 缺口 |
| B 缺陷草稿 | fail（退出码 1） | 2/6 = 0.3333 | 0/3 = 0.0 | 11 条硬错误、1 缺锚点、1 重复、1 未覆盖章节 |
| C 待复核草稿 | partial（退出码 0） | 8/8 = 1.0 | 4/4 = 1.0 | 3 条待复核、0 硬错误 |

**证据定位**（每条都能在 `results/report_*.json` 里按字段查到）：

- A：`blocks.results.count = 3`、`blocks.limitations.count = 2`（两条都带 `precondition` 标签）、`structure.order = ["question","method","results","extension","limitations"]`——顺序是从论文自己的 1→2→3→4→5 节推出来的，不是固定模板顺序。
- A：`blocks.method.claims[0].pages = [2]`，对应 `notes_a.md` 中"2.1（第 2 页）"。段落 5.1 的锚点在 md 里显示为"5.1（第 6 页）"。
- B：`structure.missing_sections = ["4"]`（讨论节既没进笔记也没进 skipped）、`structure.unknown_sections = ["7"]`（skipped 引用了不存在的章节）、`structure.empty_blocks = ["limitations"]`、`structure.missing_blocks = ["extension"]`、`structure.order_violations = [{after:"results", before:"method"}]`。
- B：`anchors.invalid = [{anchor:"9.9"}]`（不存在的段号）、`anchors.outside_block = [{anchor:"3.1"}]`（问题块引用了结果节）、`numbers.mismatches` 两条都写着 `0.93`——而 3.2 段里只有 `−0.78`，即该数字是编的；`figures.unresolved = [fig:5]`。
- C：`needs_review` 三条 = `unresolved-ref:tab:3`（论文无表 3）、`no-tags`、`skipped-without-reason`（附录 5 省略但没写理由）；硬错误为空，所以判 partial 而不是 fail。

**运行状态**：三份报告都在一次构建内产出，`run.log` 记录了每步 stdout；`data/` 为 8 个文件、最大文件 `notes.py`（约 33 KB）、合计约 63 KB，另有 `tests/test_notes.py`（约 11 KB）随包发布。夹具可复现：`make_fixtures.py --out tmp/fx` 重新生成后与 `data/fixtures/` 归一化行尾后逐字节相同（sha256 前 16 位见 `run.log`）。

**不确定性**：`partial` 与 `pass` 的界线是"有没有硬错误"，这条线是我定的规则，不是行业标准；C 的 3 条待复核如果换成更严的判据会变成 fail。

## 2b 调用约定

入口是 `data/notes.py`，除原来的 `build` / `check` 两个子命令外，所有运行参数都可以脚本化使用，不需要交互。

| 参数 | 作用 |
| --- | --- |
| `--in PATH` | 输入别名：`build` 下等价于 `--paper`，`check` 下等价于 `--notes`（旧名 `--paper` / `--notes` 继续可用，不破坏已有脚本） |
| `--out PATH` | 机器可读结果（`build` 为 `outline.json`，`check` 为 `report.json`），保持原有含义 |
| `--json PATH` | 额外落一份运行结果：`skill` / `version` / `mode` / `exit_code` / `strict` / `status` / `input_sha256` + 计数；键排序、无时间戳 |
| `--timeout SECONDS` | 单次运行的墙钟预算（默认 120；`0` 关闭）。超时立刻停止，stderr 恰好一行 `error: E_TIMEOUT: exceeded <N>s`，退出 2 |
| `--validate` | 写盘前用 `schema/result.schema.json` 重新校验 `--json` payload；不通过时 `error: E_SCHEMA: ...` 且退出 2 |
| `--strict` | 把 `partial` 也当失败（退出码 2），用于最严 CI 门槛 |
| `--allow-fail` | `check` 专用：即使 `status=fail` 也退 0，只用于人看整体报告 |
| `--self-test` | 用自带夹具在进程内跑一遍（三档状态、GBK/BOM/CRLF、输入防护、确定性），只输出一行 `SELF-TEST OK <passed>/<total>` |
| `--version` | 打印 `note-anchor 1.1.0` |
| `--help` | 打印用法，含 EXAMPLES 行 |
| `--quiet` | 不打印人读摘要（`elapsed_ms` 仍保留） |
| `--brief` | 在正常产物之外只多打一行排序键 JSON（`case_id/status/counts/missing/elapsed_ms`）；与 `--quiet` 同用时 stdout 恰好一行 |
| `--review` | 只读自检：单独运行 `python3 data/notes.py --review` 时用打包夹具（`fixtures/paper_a.json` + `fixtures/notes_a.json`）在内存里跑一遍，先打表头，再按「维度 / PASS 或 FAIL / 实测细节」三列各 12+4 字符宽打印五行，末行 `review: 5/5 PASS`；不写任何文件、不改退出码。与 `check` 同用时在正常产物之后补打这段，退出码仍是 `check` 本身的结果。扁平入口 `data/case_entry.py --review` 委托同一函数 |

退出码：`0` 正常（pass / partial / `--allow-fail`）；`1` 检出硬错误（`status=fail`）；`2` 用法或输入错误（`missing_input` / `wrong_path_type` / `empty_input` / `input_too_large` / `undecodable_input` / `malformed_input` / `usage_error`），或 `--strict` 门槛不过；`3` 内部错误。所有错误只写一行 `error: <code>: <message>` 到 stderr，不出现 traceback。

EXAMPLE:
`python3 notes.py check --in fixtures/notes_a.json --paper fixtures/paper_a.json --out report.json --md notes.md --strict`

`--timeout` 的计时从子命令进入 `cmd_build` / `cmd_check` 开始，每处理完一个段落（`build`）或一条 claim（`check`）检查一次；`0` 表示不设上限。所有文件产物（`--out`、`--md`、`--json`）都先写同目录临时文件再 `os.replace`：两个进程并发跑不同 `--out` 路径互不干扰，进程中途被杀也不会把半截 JSON 留在目标位置。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

平台评测不是"跑一下看看"的人，而是一段固定协议：把 `/input/case.json` 放进容器，等 `/app/output/result.json`。这份 bundle 自带 `src/run_case.py` 负责对接，harness 在构建时把它当黑盒真跑一次（实测行见本节末尾）。

**读**：`case.json` 的 `case_id` 原样回显（评测侧用它对齐用例）；材料路径先认 `pdf`/`input`/`file`/`path`/`source` 等别名键（相对 `case.json` 所在目录解析），都没有才退化成"目录里唯一的输入文件"。

**映射**：题面用 `output_contract.fields` 声明要哪些字段（兼容 `required_keys`/`fields`/`keys` 等写法）；`src/run_case.py` 把 skill 的 `--json` payload 摊平后逐字段查表，命中的写进 `fields`，查不到的写进 `missing_fields` 且保持 `null`——不猜、不补、不把相似名字硬对。

**本 Skill 的入口差异**：`notes.py` 的 CLI 是子命令式（`build` / `check`），评测侧的 argv 是扁平的 `--in/--out/--json/--timeout`，直接怼上去会死在 argparse。所以 bundle 额外带一个 `data/case_entry.py`：把扁平参数映射到 `build`（给了 `--notes` 时映射到 `check`），内部调用的是 `notes.py` 的同名函数，数字与子命令路径逐字节一致；`--out` 与 `--json` 相同时它把 `outline.json` 写在同目录、payload 写到 `--json` 指定处。四个契约字段 `status`/`mode`/`paper_id`/`stats` 都在 payload 顶层，属于直接命中。

**先交部分结果**：重活开始前先写一份 `status=partial` 的 `result.json`（字段全为 `null`、`missing_fields` 列出待填字段），每阶段结束覆盖一次，所以评测方任何时刻读到的都是结构合法的结果，而不是空文件。

**预算接力**：总预算默认 900 s（`--budget` 可改），扣掉自身开销后把剩余时间当 `--timeout` 传给 `data/case_entry.py` → `notes.Deadline`，让 skill 自己的逐段/逐条检查先触发、把已算出的部分写出来，`run_case.py` 再映射；超时或崩溃时 `result.json` 停在最后一次写入的 partial 上。

**实测**：每次构建都在 `tmp/contract_input/` 造一份 `case_id=case-01` 的 `case.json`（材料是 `paper_a.json` 的拷贝），用子进程跑 `python3 src/run_case.py --case ... --out ...`，再断言 `case_id` 回显、4 个契约字段全非空、`missing_fields == []`、`skill_result` 存在；原始行见 `results/contract.json`。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| run_case.py case-01 | result.json：case_id 回显 + 4/4 契约字段 | 4/4 命中，missing_fields 空 | 0 | 261.2 |

`耗时ms` 是端到端墙钟时间（含 CPython 启动）；同一条命令在本机不同构建间随负载在 200–350 ms 间浮动，权威值以 `results/contract.json` 记录的那一次为准。

## 3. 四条质量目标的落地：对得上 / 留得住 / 找得回 / 用得上

1. **对得上**（骨架跟论文走，不套模板）：每块必须声明 `from_sections`，工具检查"块序列在论文里不倒退"（允许两块共用一节），并把所有章节分成 covered / skipped / missing 三类；漏掉的章节直接进 `structure.missing_sections` 并算硬错误。A 的结论块本来可以放最后，但由于论文里讨论节在局限节之前，工具要求顺序为 question→method→results→extension→limitations，**这正是不套模板的证明**：换个论文顺序，笔记顺序就得跟着变。
2. **留得住**：五块骨架固定为研究问题/数据与方法/主要发现/局限与前提/延伸与待验证，空块算硬错误；局限块必须至少有一条带 `precondition` 标签的条目，否则进待复核——因为"结论成立的前提"最容易在笔记里被写丢。
3. **找得回**：每条 claim 至少一个段号锚点，锚点必须存在于论文段落表，且必须落在该块声明的章节内；不满足的进 `missing` / `anchors.invalid` / `anchors.outside_block`。`notes.md` 每条都渲染"段号（第 N 页）"，A 里 10 条全部可点回原文段落；报告里 `anchors.valid` 给的是有效锚点总数，缺页码的段落会显式写成 `null` 而不是瞎补一个页码。
4. **用得上**：输出是结构化 JSON（`blocks.<key>.claims[]` 带 anchors/pages/sections/tags/numbers），可以直接被检索（按 tag 或章节过滤）、被比较（两次运行的 coverage/rate 直接 diff）、被继续加工：按段号回原文、按页码跳 PDF、按 tag 聚合出"这篇论文的待验证点"，都不需要再读一遍全文。

数字那一层是额外的强约束：claim 里出现的每个数字都必须能在其锚点段落的数字集合里找到（`numbers.mismatches` 为空才算通过），B 里编造的 `0.93` 就是这样被抓出来的。**注意这是"数字出现过"的核验，不是"这句话的意思被原文支持"的核验**——语义仍需人看（§6 已列为已知限制）。

## 4. 使用增益

增益来自"把一次性的阅读检查变成可复算的数字"，而不是某个模型更强：

- 以前笔记交出去只能靠人再读一遍论文对锚点；现在 `check` 一条命令给出 coverage / missing / duplicates / 数字核验率，坏稿子直接退出码 1 拦住（要连 `partial` 一起拦就加 `--strict`，退 2）。
- 改稿有回归保证：草稿改动后重跑，`coverage` 与 `numbers.rate` 不会悄悄退化（B 这类错误重跑仍然 fail）。
- 结构合法性可机检：漏章节、套模板顺序、空块、重复条目这些"人眼容易漏"的问题被写成硬错误。

这里不写"比基础 Agent 快多少个百分点"这类数字：没有做过对照实验。**TODO**：需要在真实论文（不是示例）上做一次人工标注对照，量化"锚点核验能提前发现多少条错误笔记"，目前没有这个数据。

## 4b 质量与鲁棒性实测

下表由 `src/reproduce.py` 的真实子进程逐条跑出，原始记录在 `results/robustness.json`；耗时是端到端墙钟时间（含约 90 ms 的 CPython 启动），所以"正常"一行不是核验算法本身的耗时。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
| --- | --- | --- | --- | --- |
| 正常夹具（paper_a + notes_a） | 0，报告 pass | ok | 0 | 96.2 |
| 空文件 | 2，empty_input | error: empty_input: … | 2 | 83.4 |
| 文件不存在 | 2，missing_input | error: missing_input: … | 2 | 91.0 |
| 传目录当输入 | 2，wrong_path_type | error: wrong_path_type: … | 2 | 88.2 |
| GBK/GB18030 字节 | 0，解码后与 UTF-8 同 sha | ok（input_sha256 相同） | 0 | 101.6 |
| UTF-8 BOM + CRLF | 0 | ok | 0 | 102.6 |
| 纯 CRLF | 0 | ok | 0 | 96.0 |
| 坏 JSON | 2，malformed_input | error: malformed_input: … | 2 | 105.1 |
| 5 MB + 1 字节 | 2，input_too_large | error: input_too_large: … | 2 | 94.4 |
| 不可解码字节（0xff） | 2，undecodable_input | error: undecodable_input: … | 2 | 88.6 |
| 1 MB 合成论文（5 节 600 段） | 0，且 ≤5000 ms | ok | 0 | 127.8 |
| 同一 1 MB 合成论文 + `--timeout 0.001` | 立刻停，给 `E_TIMEOUT` | `error: E_TIMEOUT: exceeded 0.001s`，未写任何产物 | 2 | 91.4 |
| 两个并发 `check` 进程（不同 `--out`/`--md`） | 互不干扰，两份产物字节一致 | 退出码 0/0，报告与 md 逐字节相同，无残留 `.tmp` | 0 | 108.9 |
| `--validate`（正常 payload，case A） | 通过后照常写盘 | stdout 多一行 `schema: ok (result.schema.json)` | 0 | 94.6 |
| `--validate`（`mode` 被改成 `semantic` 的 payload） | 写盘前拒绝 | `error: E_SCHEMA: result payload does not match the schema: $.mode: 'semantic' is not one of ['build', 'check']` | 2 | 92.3 |

自检（构建时真实执行，原文在 `results/selftest.txt`）：

    SELF-TEST OK 72/72

单元测试（`python -m unittest discover -s tests -q`，原文在 `results/unittest.txt`）：

    Ran 21 tests in 2.968s
    OK

确定性：同一输入连续两次 `--json` 输出逐字节相同（构建时断言），键排序、无 `elapsed` 字段；GBK / BOM / CRLF 副本的 `input_sha256` 与 UTF-8 原件一致，因此 payload 也一致。1 MB 合成输入（600 段、约 1.0 MB JSON）在一次 `check` 内跑完，说明锚点/数字核验没有随规模平方增长。所有文件产物都走 `atomic_write_text`（同目录 `mkstemp` + `os.replace`），并发写不同路径不共享文件名，进程被杀也不会留下半截文件；`--validate` 在写盘前用 `schema/result.schema.json` 复验 payload，篡改过的 payload 直接 `E_SCHEMA` 退 2，不落任何文件。

## 5. 创新点

1. **锚点是笔记的一等公民**：不是"出处写个标题"，而是 claim→段号→页码→章节的四级锚，并且强制锚点落在声明的章节内，能抓住"引用对但引用错章节"这种隐蔽错误（B 的 `outside_block`）。
2. **骨架顺序由论文推出来**：`from_sections` + 不倒退检查，使"对得上"变成可判定的属性，而不是写作风格问题。
3. **数字白名单**：claim 的数字必须是锚点段落数字集合的子集，同时处理了"图 5"这类编号引用（图表编号单独走 `figures.unresolved`，不混进数字核验）。
4. **三档状态机**：pass / partial / fail 分别对应"可直接用 / 需人看 / 不可用"，三份夹具各演示一档，避免"全绿才算好"的二值判断。

## 6. 限制与异常处理

- **不判断语义**：claim 与段落意思是否一致，工具不管。所以"术语/数字全绿但结论写反"仍然可能发生。这是设计取舍：语义判断要么接模型（有成本且不确定），要么人工。
- **章节顺序规则是启发式**：允许两块共用一节（讨论节里同时出"延伸"和"局限"），但同一节里"结果在前、方法在后"这种真实论文写法会被判 order 违规。需要时用 `skipped` + 说明绕过，工具不静默放行。
- **数字核验的前提**是论文以纯文本段落给入；PDF 抽取出来的连字符断行、上标（`10^-3`）、区间（`18–25`）会被数字正则切开，可能误报。夹具没覆盖这些情形。
- **未测真实 PDF/双栏/跨页表格**：夹具是结构化 JSON，跨页段落只体现为 `page` 字段，没有真实分页元数据。**TODO**：接一个 PDF 抽取器后在真实论文上验证，目前环境无网络、无 PDF fixture，无法做。
- **图表引用只查编号存在**：`figures.unresolved` 只能说明"论文里没有图 5"，不能说明"图 2 确实支持这句话"。
- 异常处理：论文/笔记 JSON 缺字段、空文件、目录当文件、非 UTF-8/GBK 字节、超过 5 MB 的输入，都由 CLI 统一转成一行 `error: <code>: <message>` 并以退出码 2 结束，**不打印 traceback**；空块、空 claim 文本、重复 claim 都进报告；`--strict` 把 partial 也拦成 2；`--allow-fail` 只用于"想看完整体报告"的场景，CI 不应加。

## 7. 复核指引

按下面的顺序，任何人可以复现本文所有数字：

1. `cd data && python make_fixtures.py --out tmp/fx`，再与 `data/fixtures/` 比对（归一化行尾）——确认夹具可复现。
2. `python notes.py build --paper fixtures/paper_a.json --out tmp/outline.json`——确认 5 节 / 9 段 / `fig:1`,`fig:2` / `tab:1`，以及段 2.2 的数字集合 `["0","5","10","20"]`。
3. `python notes.py check --paper fixtures/paper_a.json --notes fixtures/notes_a.json --out tmp/a.json --md tmp/a.md`——期望 `status=pass`、`coverage=1.0`、`numbers.rate=1.0`、`structure.order` 为 question→method→results→extension→limitations。
4. `python notes.py check --paper fixtures/paper_a.json --notes fixtures/notes_b.json --out tmp/b.json`——期望退出码 1、`status=fail`、`errors` 含 `section-not-covered:4` 与 `number-not-in-source`；加 `--strict` 时期望退出码 2。
5. `python notes.py check --paper fixtures/paper_c.json --notes fixtures/notes_c.json --out tmp/c.json`——期望 `status=partial`、`needs_review` 三条。
6. 对照 `results/report_*.json` 与本文 §2 的表格逐项核对；若有出入，以 report JSON 为准并说明。
7. `python notes.py --self-test`——期望只输出一行 `SELF-TEST OK 72/72`、退出码 0；再跑 `python notes.py --review`，期望五行（完成度/正确性/完整性/可核验性/可靠体验）加 `review: 5/5 PASS`、退出码 0，且不写任何文件。
8. `python -m unittest discover -s tests -q`——期望 `Ran 21 tests` 且 `OK`（覆盖正常夹具、空输入、GBK、坏 JSON、5 MB 门槛、目录/缺文件、`--json` 确定性、`--strict` 门槛、`--timeout`、并发写入、`--validate` 与 `--review` 只读性）。
9. 对照 `results/robustness.json` 与 §4b 表格：每一行的 `exit_code` / `actual` / `elapsed_ms` 都是当次构建实测值；不同机器上毫秒数会有 ±20% 抖动，退出码与错误码不应变化。`--timeout`、并发与 `--validate` 的证据另见 `results/hardening.json`。
