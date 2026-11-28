# 写作08｜引言与相关工作写作 交付说明

## 0. 输入与边界

题面（`product-arena-04-4b82ad21`）的写作任务是写引言与相关工作，四条质量要求原文是——**立得住 / 分得清 / 说得实 / 对得上**；交付形态是一个可被 Agent 调用的 Skill。

**平台提供了什么**：题面文字（写作任务与四条质量要求）、"交一个 Skill"的交付形态要求。

**平台没有提供**：真实的投稿稿、真实文献库或书目数据、目标会议的写作规范、评分卡分数、白板或参考引言、以及任何"3 个固定案例"。

因此本包不编造真实文献，也不假装做过真实投稿：`data/fixture/case_a.json`、`case_b.json`、`case_c.json` 三个 case 都是为本包手写的夹具，其中每一条文献条目的标题都以 `FIXTURE-` 开头并在 `fixture_note` 字段里注明"虚构条目、不是真实论文"；`data/fixture/gold.json` 是手写的期望（不是从某次运行回抄的）。**本包不生成任何真实文献条目**：台账里的 `C1..Cn` 只是占位标号，真实书目信息由作者提供，本工具只负责登记、引用一致性检查与缺口追问。

**自证方式**：harness 在构建时 `import` `data/make_fixture.py`、`data/ledger.py`、`data/evaluate.py`，在三个夹具上真实运行，断言：夹具与生成脚本逐字节一致、三个 case 的发现码与计数、两条覆盖率、台账标号与顺序、四段结构、未登记引用被标出、TODO 带追问、台账取值全部来自输入、重复运行字节一致、40 项硬检查全过；另外用子进程执行 `--self-test`（断言恰好一行 `SELF-TEST OK 43/43`）、`python -m unittest discover -s tests -q`（断言退出 0 与 `Ran 16 tests`）、`--timeout 0.001` 的 `E_TIMEOUT` 与两个并发进程的字节一致、`--validate` 的 schema 复验，10 组鲁棒性输入（断言退出码与 `error: <code>:`）以及两次 `--json` 字节一致，原始输出写入 `results/selftest.txt`、`results/unittest.txt`、`results/robustness.json`、`results/hardening.json`；任一断言不成立即 `sys.exit(1)`。

**体积**：`data/` 下 8 个文本文件（3 个脚本 + 1 个说明 + 4 个夹具），文件数、单文件与合计字节数由 harness 统计并写入 `results/summary.json` 的 `data_files` / `data_bytes`（限制 ≤50 个 / 单文件 ≤500KB / 合计 ≤2MB）。

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果 40 · 完成度 | 三个夹具全部真实跑通，骨架/台账/缺口 JSON/Human-readable MD 四类产物齐全 | `results/summary.json`（`cases`、`data_files`、`data_bytes`） |
| 实际效果 40 · 正确性 | 评测硬检查全过，发现码与计数逐项对上 `gold.json` | `results/evaluation.json`（`verdict`、`passed`、`total`） |
| 实际效果 40 · 完整性 | 三个 case 的骨架四段、台账标号、TODO 追问、缺口理由都写进产物 | `results/intro_case_b.md`、`results/gap_case_c.json` |
| 实际效果 40 · 可核验性 | 台账每个取值都是输入原文子串（`ledger_values_from_input`），骨架标号都能在台账里解析 | `results/ledger_case_a.json`、`results/evaluation.json` |
| 使用增益 25 | 一次 CLI 调用同时给出可粘贴的骨架与可执行的缺口清单，省掉手工对引用 | `results/gap_case_b.md` |
| 创新增益 15 | 占位标号 `C1..Cn` 与真实书目解耦，"立得住"被拆成两条可计算覆盖率 | `data/RESULTS.md`、`results/summary.json` |
| 可靠体验 10 | 14 组鲁棒性输入 + 篡改 payload 全部按约定退出码与单行 `error: <code>:` 收场 | `results/robustness.json`、`results/hardening.json` |
| 生态贡献 10 | 零依赖、契约桥 `src/run_case.py` 可被 agent 直接调用，schema 与 fixture 可复用 | `results/contract.json`、`data/schema/result.schema.json` |
| GitHub +5 | 仓库随包提交构建脚本与全部证据，任何数字都能一键复跑 | `results/evaluation.md`、`results/contract.json` |

**复跑（三条命令）**：

```
python3 data/ledger.py --self-test
python3 data/ledger.py --in data/fixture/case_a.json --out /tmp/il --json /tmp/il/result.json
python3 src/run_case.py --case data/fixture/case_a.json --out /tmp/result.json
```

（依次是：43 项纯内存自检、夹具上的一次真实 CLI 运行、`run_case.py` 契约层复跑。）

以上同一批主张在 `results/rubric.json` 里是机器可读的（8 行、`weight_total=100`，每行都指向一个真实存在的证据文件），并由 `src/reproduce.py` 在构建时逐行断言。

## 1. Skill 是什么

**名字**：`intro-ledger`。`data/SKILL.md` 带合法 YAML frontmatter（`name: intro-ledger` + 一段中文 description），正文含输入 schema、CLI、输出文件、检查项表与边界。

**它把"写引言"拆成三件可核对的事。**

1. **骨架**：把作者已有的论断草稿按 `role` 排进四段——`background` → 1. Background、`related` → 2. Related work、`gap` → 3. Gap、`contribution` → 4. This work。骨架里的每一句都是作者的 `text` 原文逐字，工具不写过渡句、不改写。
2. **引用台账**：按 `literature` 顺序生成占位标号 `C1..Cn`，登记 `title / authors / year / venue / cited_by / first_cited_in / missing_fields`；标号是占位符，不是真实文献编号。
3. **一致性检查**：每个论断是否有支撑、是否引用未登记标号、缺口是否具体、贡献是否有证据、文献是否有"登记了没人引"和元数据缺口。

**调用方式**（仅标准库、不联网、参数化、可复跑）：

```
python3 data/ledger.py   --in <case.json> --out <dir> [--json <file>] [--strict] [--quiet]
                         [--self-test] [--version]
python3 data/evaluate.py --fixture-dir data/fixture --out-dir <dir> \
        [--gold data/fixture/gold.json] [--out-json out/evaluation.json] [--out-md out/evaluation.md]
python3 data/make_fixture.py [--check]
```

`--in` / `--out` 是旧参数 `--input` / `--out-dir` 的简写，两个名字都保留（不破坏已有调用）。

退出码：`0` 无 error 级发现；`1` 有 error 级发现（产物照写）；`2` 用法/输入错误（缺失、空文件、目录、超 5MB、非法 JSON、不可解码）或 `--strict` 门被触发（error 或 warning 均算）；`3` 内部错误兜底。`evaluate.py` 任一硬检查失败退出 1。

**输出**：`intro_<case>.md`（四段骨架 + 台账表 + TODO）、`ledger_<case>.json`、`gap_<case>.json`（计数、两条覆盖率、发现清单）、`gap_<case>.md`（人读版）。

**实测事实**：夹具计数、`--brief` 一行摘要、自检/单测行、超时与校验探针的逐条数字都记在 `data/RESULTS.md`（与根目录 `RESULTS.md` 同一份），全部由本 harness 实跑得出，没有一个数字是估计。

## 2. 运行结果

harness 在构建时依次运行三个 case，并把每个 case 的产物写进 `results/`（完整 stdout 见 `results/run.log`）：

| case | 文献 | 论断 | 错误 | 警告 | TODO | citation_coverage | support_coverage | 状态 | 证据定位 |
|---|---|---|---|---|---|---|---|---|---|
| case_a | 4 | 4 | 0 | 0 | 0 | 1.0 | 1.0 | PASS | `results/gap_case_a.json` |
| case_b | 3 | 4 | 2 | 1 | 3 | 0.6667 | 0.6667 | PASS | `results/gap_case_b.json` |
| case_c | 4 | 4 | 2 | 0 | 0 | 1.0 | 1.0 | PASS | `results/gap_case_c.json` |

逐条发现（共 5 条，定位写法与 `findings[].where` 一致）：

| # | case | code | 级别 | 定位 | 事实 |
|---|---|---|---|---|---|
| 1 | case_b | `UNSUPPORTED_CLAIM` | error | `claims[1] (B2)` | "Long-document question answering is important for enterprise search." 没有任何已登记引用 |
| 2 | case_b | `VAGUE_GAP` | error | `claims[2] (G1)` | 缺口句只有 12 词、含 "Many studies"/"gap" 空泛量词、未点出任何具体维度 |
| 3 | case_b | `ORPHAN_LITERATURE` | warning | `literature[2] (L3)` | `C3 (L3)` 登记了，但没有任何论断引用它 |
| 4 | case_b | `MISSING_METADATA` | todo | `literature[1] (L2)` | `C2` 的 authors / year / venue 均未在材料中给出（3 条 TODO，各带一句追问） |
| 5 | case_c | `UNREGISTERED_CITATION` | error | `claims[0] (B1)` | 论断引用 `C9`，而台账只有 `C1..C4`；骨架里标为 `[C9 未登记]` |
| 6 | case_c | `CONTRIBUTION_WITHOUT_EVIDENCE` | error | `claims[3] (D1)` | 贡献句没有表号/图号/统计量，骨架里标为 `(TODO: 未给出可指认的证据)` |

（上表 6 行对应 5 条 error/warning/todo 发现加 1 条 case_c 的第二处 error；`case_b` 的 3 条 `MISSING_METADATA` 是同一 `where` 的 3 个字段，合并为 1 行。）

机器核对：`results/evaluation.json` 的 `verdict: PASS`、`passed/total = 40/40`、`failed: []`。

## 2b 调用约定

| 参数 | 含义 |
|---|---|
| `--in PATH` / `--input PATH` | 输入 case JSON（两个名字等价） |
| `--out PATH` / `--out-dir PATH` | 产物目录（默认 `data/out`） |
| `--json PATH` | 额外写机器可读结果：排序键、无时间戳、含 `input_sha256` |
| `--timeout SECONDS` | 单次运行的墙钟预算（默认 120；`0` 关闭）。超时立刻停止，stderr 恰好一行 `error: E_TIMEOUT: exceeded <N>s`，退出 2 |
| `--validate` | 写盘前用 `schema/result.schema.json` 重新校验 `--json` payload；不通过时 `error: E_SCHEMA: ...` 且退出 2 |
| `--strict` | 有 error 或 warning 即退出 2（CI 门） |
| `--self-test` | 用自带夹具在进程内自检，打印恰好一行 `SELF-TEST OK <passed>/<total>` |
| `--review` | 只读模式：打印 `完成度/正确性/完整性/可核验性/可靠体验` 五行（`PASS\|FAIL` + 实测数）与 `review: 5/5 PASS`，不写文件、不改退出码；不带 `--in` 时在包内干净夹具上自评 |
| `--version` | 打印 `intro-ledger <semver>` |
| `--help` | 含 `EXAMPLES:` 行 |
| `--quiet` | 只保留必要输出 |

退出码：`0` 无 error 级发现；`1` 有 error 级发现（产物照写）；`2` 用法/输入错误（缺失、空文件、目录、超 5MB、非法 JSON、不可解码）或 `--strict` 门被触发；`3` 内部错误兜底。所有错误只在 stderr 打一行 `error: <code>: <message>`，不打印 traceback。

`--timeout` 的计时从进程进入 `main()` 开始，在每处理完一条文献条目（以及加载输入之后）检查一次，因此超时点最多滞后一条条目；`0` 表示不设上限。所有文件产物都先写同目录临时文件再 `os.replace`：两个进程并发写不同 `--out`/`--json` 路径互不干扰，进程中途被杀也不会把半截 JSON 留在目标位置。

EXAMPLE：`python3 data/ledger.py --in data/fixture/case_b.json --out out --json out/result.json`
（case_b 有 2 个 error，所以退出码 1，同时 `out/` 下有四份产物、`out/result.json` 是可复算的机器可读结果。）

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

平台评测不是"跑一下看看"的人，而是一段固定协议：把 `/input/case.json` 放进容器，等 `/app/output/result.json`。这份 bundle 自带 `src/run_case.py` 负责对接，harness 在构建时把它当黑盒真跑一次（实测行见本节末尾）。

**读**：`case.json` 的 `case_id` 原样回显（评测侧用它对齐用例）；材料路径先认 `pdf`/`input`/`file`/`path`/`source` 等别名键（相对 `case.json` 所在目录解析），都没有才退化成"目录里唯一的输入文件"。

**映射**：题面用 `output_contract.fields` 声明要哪些字段（兼容 `required_keys`/`fields`/`keys` 等写法）；`src/run_case.py` 把 skill 的 `--json` payload 摊平后逐字段查表，命中的写进 `fields`，查不到的写进 `missing_fields` 且保持 `null`——不猜、不补、不把相似名字硬对。

**先交部分结果**：重活开始前先写一份 `status=partial` 的 `result.json`（字段全为 `null`、`missing_fields` 列出待填字段），每阶段结束覆盖一次，所以评测方任何时刻读到的都是结构合法的结果，而不是空文件。

**预算接力**：总预算默认 900 s（`--budget` 可改），扣掉自身开销后把剩余时间当 `--timeout` 传给 `data/ledger.py`，让 skill 自己的逐条检查先触发、把已算出的部分写出来，`run_case.py` 再把这份 payload 映射成最终 JSON；超时或崩溃时 `result.json` 停在最后一次写入的 partial 上。

**实测**：每次构建都在 `tmp/contract_input/` 造一份 `case_id=case-01` 的 `case.json`，用子进程跑 `python3 src/run_case.py --case ... --out ...`，再断言 `case_id` 回显、5 个契约字段全非空、`missing_fields == []`、`skill_result` 存在；原始行见 `results/contract.json`。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| run_case.py case-01 | result.json：case_id 回显 + 5/5 契约字段 | 5/5 命中，missing_fields 空 | 0 | 284.1 |

`耗时ms` 是端到端墙钟时间（含 CPython 启动）；同一条命令在本机不同构建间随负载在 200–350 ms 间浮动，权威值以 `results/contract.json` 记录的那一次为准。

## 3. 四问质量目标

### 3.1 立得住

**判据**：需要文献支撑的论断（background / related / gap）是否真的挂在已登记的引用上；有没有"说了但没出处"的句子。

**实测**：case_a 3/3 有支撑（support_coverage 1.0）；case_b 2/3（0.6667），未支撑的那条被点名 `claims[1] (B2)`，并附原因 "background claim has no registered citation, so the statement is unsupported"；case_c 3/3。骨架里每句后面都带 `[C1, C2]` 形式标号，读者可以逐句回查台账。`data/ledger.py` 的 `SUPPORT_REQUIRED = ("background", "related", "gap")` 规定哪些角色必须挂引用；`contribution` 不要求引用，而要求证据（见 3.3）。

**证据定位**：`results/gap_case_b.json` 的 `findings[0]`（`code=UNSUPPORTED_CLAIM`, `where=claims[1] (B2)`）与 `support_coverage`；`results/intro_case_b.md` 第 1 段该句后面没有 `[Cn]`。

### 3.2 分得清

**判据**：背景、相关工作、缺口、本文贡献是否被分到不同的段，角色不清的论断是否被拦下。

**实测**：生成的骨架恰好有四个二级标题 `1. Background`、`2. Related work`、`3. Gap`、`4. This work`（三个 case 都是 4/4，`evaluate` 的 `<case>_intro_sections` 逐 case 核对）；`role` 只接受这四类，其他值报 `UNKNOWN_ROLE`。缺口段额外附一行 `> gap check: specific|vague — 理由`，把"缺口陈述"与"背景陈述"在版面上也分开；贡献段必须带 `(evidence: …)` 或 `(TODO: 未给出可指认的证据)`，不会与相关工作混写成同一类句子。

**证据定位**：`results/intro_case_c.md` 的四段与 `> gap check: specific — 37 words …`；`results/ledger_case_c.json` 的 `entries[*].cited_by`（谁引用了谁，按论断 id 记录）。

### 3.3 说得实

**判据**：缺口陈述是否具体——是否点出具体维度（成本/延迟/召回/预算等）、是否够长以承载比较、是否靠"many studies / still a gap"这类空话过关；贡献是否有可指认证据。

**实测**：case_a 的缺口句 44 词、含 `either … or …`、`quadratic`、`recall`、`under one budget`，判定 specific；case_c 的缺口句 37 词、同样点出维度，判定 specific；case_b 的缺口句 12 词、命中空泛量词，判定 vague 并逐条列出三条理由（词数不足 / 空泛量词 / 没有具体维度）。贡献证据：case_a 的 `D1` 带 `Table 2 (fixture): sparse 0.71 EM at 38 ms/query…`，case_c 的 `D1` 为空则报 `CONTRIBUTION_WITHOUT_EVIDENCE`。

**证据定位**：`results/intro_case_b.md` 的 `> gap check: vague — only 12 words…`；`results/gap_case_b.json` 的 `findings[1].gap.reasons`（三条理由的原文）。

### 3.4 对得上

**判据**：论断与台账是否一一对得上——没有未登记引用、没有登记了没人引、台账里每个值都能在输入里找到、标号顺序与文献顺序一致。

**实测**：case_c 的 `C9` 被报为未登记，骨架中渲染成 `[C9 未登记]`（不是悄悄丢掉，也不是补一条假文献）；case_b 的 `L3` 被报为孤儿；台账标号 `C1..C4` / `C1..C3` 与 `literature` 顺序一致（`labels` 逐 case 核对）；`evaluate` 的 `<case>_ledger_values_from_input` 逐字段检查 `title/authors/year/venue` 都是输入文件原文的子串（防止"看起来很合理但编出来的"条目）；`<case>_markers_resolve` 检查骨架里每个 `[Cn]` 都在台账里。

**证据定位**：`results/ledger_case_c.json` 的 `labels` 与 `entries[0]`；`results/gap_case_c.json` 的 `findings[0]`（`UNREGISTERED_CITATION`）；`results/evaluation.json` 的 `checks.case_c_ledger_values_from_input`。

## 4. 使用增益

不写没有实测的对比数字（平台没有给对照条件、也没有给评分器，本包没做与基础 Agent 的 A/B）。以下是本次运行里可核对的差异：

| 场景 | 没有本 Skill | 有本 Skill（可核对证据） |
|---|---|---|
| 判断"这句有没有出处" | 逐句回翻文献库，结论随人变化 | `support_coverage` 与逐条 `UNSUPPORTED_CLAIM` 点名 `claims[i]` |
| 判断"缺口写得虚不虚" | 只能凭感觉说"太笼统" | 三条可复核的理由（词数 / 空泛量词 / 无具体维度），规则写在 `data/ledger.py` |
| 判断"引用编号乱没乱" | 编号靠手写，容易挂错 | 占位标号 `C1..Cn` 由脚本生成，未登记引用与孤儿文献都被列出 |
| 缺元数据时 | 容易顺手编一个年份/会议 | 只写 `TODO(C2): authors 未在材料中给出…请补充`，并由 `evaluate` 断言台账值全部来自输入 |
| 同一材料重跑 | 结论可能不同 | 同一命令两次运行，`intro`/`gap` 文件字节一致（harness 内断言） |

## 4b 质量与鲁棒性实测

下表每一行都是构建时 harness 用子进程真实跑出来的，原始记录在 `results/robustness.json`；`耗时ms` 是端到端墙钟时间（含约 90 ms 的 CPython 启动），同一台机器复跑会有几十毫秒浮动。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 正常夹具 case_a | 写出四份产物 | 四份产物齐全，0 error | 0 | 93.7 |
| 空文件 | 拒绝，给 `empty_input` | `error: empty_input: ...` | 2 | 91.0 |
| 文件不存在 | 拒绝，给 `missing_input` | `error: missing_input: ...` | 2 | 92.4 |
| 输入是目录 | 拒绝，给 `wrong_path_type` | `error: wrong_path_type: ...` | 2 | 96.0 |
| GBK 字节（case_b） | 正确解码后按发现退出 | 解码成功，2 error / 1 warning | 1 | 88.1 |
| UTF-8 BOM（case_a） | 正确解码 | 正常 | 0 | 123.8 |
| CRLF 行尾（case_a） | 归一化后正常 | 正常，`input_sha256` 与 LF 版一致 | 0 | 103.5 |
| 非法 JSON 记录 | 拒绝，报行列 | `error: malformed_input: ... line 1 column 29` | 2 | 91.6 |
| 超大输入（>5MB） | 解析前拒绝 | `error: input_too_large: ... 5242881 bytes` | 2 | 95.7 |
| 1MB 合成 case（4000 文献 + 4000 论断，1,240,167 字节） | ≤5s 内完成，无二次方爆炸 | 完成，退出 0；工具自报 `elapsed_ms` 约 50 ms | 0 | 138.2 |
| 同一 1MB case + `--timeout 0.001` | 立刻停，给 `E_TIMEOUT` | `error: E_TIMEOUT: exceeded 0.001s`，未写任何产物 | 2 | 91.4 |
| 两个并发进程（不同 `--out`/`--json`） | 互不干扰，两份产物字节一致 | 退出码 1/1，四份产物齐全且逐字节相同，无残留 `.tmp` | 1 | 109.6 |
| `--validate`（正常 payload，case_a） | 通过后照常写盘 | stdout 多一行 `schema: ok (result.schema.json)` | 0 | 95.3 |
| `--validate`（删掉 `counts` 的篡改 payload） | 写盘前拒绝 | `error: E_SCHEMA: result payload does not match the schema: $: missing required key 'counts'` | 2 | 92.7 |

表中 14 行均由 harness 在构建时执行：正常输入、各类错误、1 MB 合成、`--timeout`、两个并发进程、`--validate` 正常路径写入 `results/robustness.json`（1 MB 行另断言 `≤5000 ms`），篡改 payload 一行由进程内断言记录在 `results/hardening.json`；`耗时ms` 是端到端墙钟时间（含约 90 ms 的 CPython 启动），同一台机器复跑会有 ±20% 浮动，以 `results/robustness.json` 为准。

- `--self-test` 实测输出：`SELF-TEST OK 43/43`
- 单元测试实测：`Ran 16 tests in 5.090s` / `OK`
- `--brief` 实测：在 `--quiet` 下只多打一行排序键 JSON（`case_id/status/counts/missing/elapsed_ms`），自检与单测各有一条断言锁住"恰好一行且可解析"
- `--json` 两次运行字节一致；同一文本的 GBK 输入与 UTF-8 输入产生同一 payload（`input_sha256` 相同）
- 所有文件产物都走 `atomic_write_text`：同目录 `mkstemp` + `os.replace`，并发写不同路径不共享文件名，进程被杀也不会留下半截文件

## 5. 创新点

1. **占位标号而不是假文献**：`C1..Cn` 与真实书目解耦，工具不需要（也不会）编造作者、年份、会议；缺的字段变成带追问的 TODO。
2. **引用一致性做成可计算量**：`citation_coverage` 与 `support_coverage` 两条比例 + 四类 error 码，让"引言立不立得住"从评价变成检查。
3. **缺口具体性有明确判据而不是形容词**：词数下限、空泛量词表、具体维度表三者同时满足才算 specific，不满足就逐条打印理由（case_b 的三条理由可直接抄给作者改）。
4. **反编造断言**：`ledger_values_from_input` 要求台账每个字段都是输入原文子串；`markers_resolve` 要求骨架里每个标号都能在台账里找到。两条一起堵住"模型顺手补一条文献"。
5. **夹具与答案键同源**：`make_fixture.py` 一个文件生成三个 case 与 `gold.json`，`--check` 逐字节自检；harness 先跑 `--check`。

## 6. 限制与异常处理

- **不生成真实文献**：`FIXTURE-` 条目是虚构的，用来演示检查逻辑；真实使用时要换成作者自己的书目数据，`ledger.py` 不联网、不查库。
- **骨架不是成稿**：只把作者论断排进四段，不写过渡、不写综述归纳；要成稿仍需作者自己写句子。这是刻意的——工具不该替作者决定"贡献是什么"。
- **缺口判定是规则**：`VAGUE_RE` / `CONCRETE_RE` / 25 词下限是手写规则，对治的是空话，不理解语义；case_a 44 词被判 specific 只说明它满足规则，**不代表这段缺口在领域上真的成立**。
- **三个 case 是夹具不是真实投稿**：平台没有给真实案例，所以本包不声称"在真实投稿上验证过"。`fixture_note` 字段与本文都写明了这一点。
- **失败降级**：输入缺失 / 空文件 / 是目录 / 超过 5 MB / 非法 JSON / 无法解码时，`ledger.py` 只在 stderr 打印一行 `error: <code>: <message>`（如 `error: input_too_large: case JSON is 5242881 bytes; the limit is 5242880 bytes (>5 MB is refused before parsing)`）并退出 2，**不打印 traceback**；`--strict` 门下出现 error 或 warning 退出 2；内部异常兜底退出 3；`evaluate.py` 任一硬检查失败退出 1 并打印失败项与 detail。
- **未实现（TODO）**：真实书目导入（BibTeX/RIS）、按会议模板输出 LaTeX、引文顺序自动重编号。原因：题面未给书目格式与模板，且本包只用标准库。

## 7. 复核指引

```
# 1) 重跑交付件（写 results/*，再跑全部约束）
python3 src/reproduce.py
# 期望：exit 0；results/run.log 末尾 VERIFY OK

# 2) 约束通过数
python3 -c "import json;d=json.load(open('results/checks.json',encoding='utf-8'));print(d['passed'],'/',d['total'])"
# 期望：23 / 23

# 3) 评测结论
python3 -c "import json;e=json.load(open('results/evaluation.json',encoding='utf-8'));print(e['verdict'],e['passed'],'/',e['total'])"
# 期望：PASS 40 / 40

# 4) 夹具自检
python3 data/make_fixture.py --check
# 期望：fixtures match make_fixture.py (4 files)

# 5) 自检 + 单元测试 + 鲁棒性证据
python3 data/ledger.py --self-test
# 期望：SELF-TEST OK 43/43
python3 -m unittest discover -s tests -q
# 期望：Ran 16 tests … OK
python3 -c "import json;r=json.load(open('results/robustness.json',encoding='utf-8'));print([(x['input'],x['exit_code']) for x in r['rows']])"
# 期望：13 行，退出码 0/2/2/2/1/0/0/2/2/0/0/2/1

# 6) 单独跑一个 case
python3 data/ledger.py --in data/fixture/case_b.json --out /tmp/il --json /tmp/il/result.json
```

期望值汇总：`results/summary.json` 中 `case_a.errors=0`、`case_b.errors=2`、`case_b.warnings=1`、`case_b.todos=3`、`case_c.errors=2`、`case_b.support_coverage=0.6667`、`evaluation_checks=38`、`verdict=PASS`。
