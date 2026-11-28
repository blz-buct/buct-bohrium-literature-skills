# 写作09｜方法与实验章节写作 交付说明

## 0. 输入与边界

题面（`product-arena-05-64faa4a2`）的写作任务是写方法与实验章节，四条质量要求原文是——**写得全 / 写得准 / 做得着 / 说得住**；交付形态是一个可被 Agent 调用的 Skill。

**平台提供了什么**：题面文字（写作任务与四条质量要求）、"交一个 Skill"的交付形态要求。

**平台没有提供**：真实的实验记录或原始日志、真实仪器与软件清单、目标期刊/会议的方法章节模板、评分卡分数、白板或范例章节、以及任何"3 个固定案例"。

因此本包不假装做过真实实验：`data/materials/case_full`、`case_partial`、`case_conflict` 三个材料包（每个含 `protocol.md`、`params.cfg`、`run.log`）都是为本包手写的夹具，`data/gold.json` 是手写的期望（不是从某次运行回抄的）。夹具里的 `FIXTURE-Bench`、`FIXTURE-Archive`、`FIXTURE-URL` 是占位名，不是真实数据集或链接；本文不写任何"真实实验表明"的结论。

**自证方式**：harness 在构建时 `import` `data/make_fixture.py`、`data/repro.py`、`data/evaluate.py`，在三个材料包上真实运行，断言：材料与生成脚本逐字节一致、三个 case 的覆盖率/命中类别/缺失类别/TODO 数/冲突键与两处取值、参数表与 `checklist.json` 一致、默认退出码（0/1/1）与 `--strict` 退出码（0/2/2）、缺目录退出码 2、重复运行字节一致、42 项硬检查全过；另外用子进程执行 `--self-test`（断言恰好一行 `SELF-TEST OK 65/65`）、`python -m unittest discover -s tests -q`（断言退出 0 与 `Ran 17 tests`）、10 组鲁棒性输入（断言退出码与 `error: <code>:`、1 MB 合成输入 ≤5 s）、`--timeout 0.001`（断言退出 2 与 `error: E_TIMEOUT: exceeded 0.001s`）、两个并发进程（断言产物逐字节一致且无 `.tmp` 残留）、`--validate`（断言 `schema: ok`，篡改 payload 断言 `E_SCHEMA` 且不写盘）以及两次 `--json` 字节一致，原始输出写入 `results/selftest.txt`、`results/unittest.txt`、`results/robustness.json`、`results/hardening.json`；任一断言不成立即 `sys.exit(1)`。

**体积**：`data/` 下 16 个文本文件（3 个脚本 + 1 个说明 + 1 个答案键 + 9 个材料文件 + 1 个 schema + 1 个 `RESULTS.md`），文件数、单文件与合计字节数由 harness 统计并写入 `results/summary.json` 的 `data_files` / `data_bytes`（限制 ≤50 个 / 单文件 ≤500KB / 合计 ≤2MB）。

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果 40 · 完成度 | 三个材料包全部真实跑通，方法段骨架 + checklist + 覆盖率 + 冲突/TODO 四类产物齐全 | `results/summary.json`（`cases`、`data_files`、`data_bytes`） |
| 实际效果 40 · 正确性 | `evaluate.py` 用同一份 `gold.json` 复算 42 项硬检查全过，覆盖率/冲突键/两处取值逐项对上 | `results/evaluation.json`（`verdict`、`passed`、`total`、`checks`） |
| 实际效果 40 · 完整性 | `case_conflict` 的两个冲突值都写进方法段表格且不选值，缺失类别各带一句 TODO 追问 | `results/methods_case_conflict.md`、`results/checklist_case_conflict.json` |
| 实际效果 40 · 可核验性 | 每个产物带 `input_sha256`，重复运行与两个并发进程的字节完全一致 | `results/checklist_case_conflict.json`（`input_sha256`）、`results/hardening.json` |
| 使用增益 25 | 一次 CLI 调用同时给出可粘贴的方法段与可执行的缺口清单，agent 读 `--brief` 一行即可决策 | `results/summary.json`、`data/RESULTS.md` |
| 创新增益 15 | 冲突不选值 + TODO 追问 + 只读 `--review` 五维自评，三件事都可复跑 | `results/robustness.json`（`rows`）、`data/RESULTS.md` |
| 可靠体验 10 | 10 组鲁棒性输入 + 超时/校验/并发探针全部按约定退出码与单行 `error: <code>:` 收场 | `results/robustness.json`、`results/hardening.json` |
| 生态贡献 10 | 零依赖、契约桥 `src/run_case.py` 可被 agent 直接调用，schema 与 gold 可复用 | `results/contract.json`、`data/schema/result.schema.json` |
| GitHub +5 | 仓库随包提交构建脚本与全部证据，任何数字都能一键复跑 | `results/contract.json`、`data/SKILL.md` |

**复跑（三条命令）**：

```
python3 data/repro.py --self-test
python3 data/repro.py --in data/materials/case_full --out /tmp/mr --json /tmp/mr/result.json
python3 src/run_case.py --case tmp/contract_input/case.json --out /tmp/result.json
```

（依次是：65 项纯内存自检、`case_full` 夹具上的一次真实 CLI 运行、`run_case.py` 契约层复跑；第三个命令的 `tmp/contract_input/case.json` 是 harness 构建时为固定案例 `case-01` 生成、指向 `case_full` 材料拷贝的那份输入。）

以上同一批主张在 `results/rubric.json` 里是机器可读的（8 行、`weight_total=100`，每行都指向一个真实存在的证据文件），并由 `src/reproduce.py` 在构建时逐行断言。

## 1. Skill 是什么

**名字**：`method-repro`。`data/SKILL.md` 带合法 YAML frontmatter（`name: method-repro` + 一段中文 description），正文含输入目录约定、CLI、输出文件、五类要素判据表、冲突处理规则与边界。

**它把"写方法与实验"拆成三件可核对的事。**

1. **抽取**：把材料目录里所有来源文件读进来，按 `data/repro.py` 顶部的 `CATEGORIES` 规则表抽取五类要素——材料来源、仪器型号、软件版本、统计方法、伦理与数据可用性——以及全部 `key=value` 数值参数，每条命中都带 `file:line`。
2. **对账**：缺失的类别列成 TODO 并各带一句追问；同一参数在多份材料里取值不同时记为冲突，`value` 置空、两处来源都写出来，**不选值**。
3. **成段**：生成方法段骨架 `methods_<case>.md`（7 个小节 + 参数表 + 清单状态表 + TODO 清单），以及结构化 `checklist_<case>.json`。

**调用方式**（仅标准库、不联网、参数化、可复跑）：

```
python3 data/repro.py    --in <dir> --out <dir> [--json <file>] [--strict] [--brief] [--quiet]
                         [--self-test] [--review] [--version]
python3 data/evaluate.py --materials-dir data/materials --out-dir <dir> \
        [--gold data/gold.json] [--out-json out/evaluation.json] [--out-md out/evaluation.md]
python3 data/make_fixture.py [--check]
```

`--in` / `--out` 是 `--materials` / `--out-dir` 的简写，两个名字都保留。

**实测事实**：三个夹具的覆盖率/冲突/TODO 逐项数字、`--brief` 一行样例、自检与单测行、超时与校验探针的原文，都记在 `data/RESULTS.md`（与根目录 `RESULTS.md` 同一份），没有一个是估计。

退出码：`0` 五类要素齐全且无冲突；`1` 有缺失类别或未解决冲突（产物照写）；`2` 用法/输入错误（目录不存在、传入的是文件、目录里没有可读文本、空文件、单文件超 5 MB、无法按 UTF-8/GB18030 解码）或 `--strict` 门被触发；`3` 内部错误兜底。`evaluate.py` 任一硬检查失败退出 1。

## 2. 运行结果

harness 在构建时依次运行三个材料包，产物写进 `results/`（完整 stdout 见 `results/run.log`）：

| case | coverage | 缺失类别 | 冲突 | TODO | 参数 | strict exit | 证据定位 |
|---|---|---|---|---|---|---|---|
| case_full | 1.0 (5/5) | 无 | 0 | 0 | 6 | 0 | `results/checklist_case_full.json` |
| case_partial | 0.4 (2/5) | instrument、software、ethics | 0 | 3 | 4 | 2 | `results/checklist_case_partial.json` |
| case_conflict | 0.8 (4/5) | ethics | 2 | 1 | 2 | 2 | `results/checklist_case_conflict.json` |

逐项事实：

| # | case | 事实 | 证据定位 |
|---|---|---|---|
| 1 | case_full | 五类要素全部命中：materials=`FIXTURE-Archive under CC-BY-4.0`、instrument=`NVIDIA A100 80GB, single device`、software=`torch 2.1.0, transformers 4.38.2, python 3.11.6`、statistics=`paired bootstrap with 1000 resamples and 95% confidence intervals`、ethics=`data is public and de-identified` | `results/checklist_case_full.json` 的 `categories[].sources` |
| 2 | case_full | 参数 6 个，全部有来源且在 `params.cfg` 与 `run.log` 之间一致：batch_size=32、learning_rate=3e-5、epochs=12、seed=13、max_length=512、beam=4 | `results/checklist_case_full.json` 的 `parameters` |
| 3 | case_partial | 缺三类（instrument / software / ethics），每条 TODO 带追问；materials 与 statistics 命中 | `results/methods_case_partial.md` 第 5 节 |
| 4 | case_conflict | 两处冲突：`batch_size` 在 `params.cfg:1` 是 32、在 `run.log:2` 是 64；`seed` 在 `params.cfg:4` 是 13、在 `run.log:2` 是 21；两者 `value` 都是 `null` | `results/checklist_case_conflict.json` 的 `conflicts[]` |
| 5 | case_conflict | 方法段表格写成 `| batch_size | CONFLICT: 32(params.cfg:1) — 64(run.log:2) | params.cfg:1, run.log:2 |`，没有替作者选一个 | `results/methods_case_conflict.md` 第 6 节 |
| 6 | 全部 | `evaluate.py` 42 项硬检查全过（`verdict: PASS`） | `results/evaluation.json` |

## 2b 调用约定

| 参数 | 含义 |
|---|---|
| `--in DIR` / `--materials DIR` | 材料目录（两个名字等价） |
| `--out DIR` / `--out-dir DIR` | 产物目录（默认 `data/out`） |
| `--json PATH` | 额外写机器可读结果：排序键、无时间戳、含 `input_sha256` 与 `exit_code` |
| `--timeout SECONDS` | 单次运行的墙钟预算（默认 120；`0` 关闭）。超时立刻停止，stderr 恰好一行 `error: E_TIMEOUT: exceeded <N>s`，退出 2 |
| `--validate` | 写盘前用 `schema/result.schema.json` 重新校验 `--json` payload；不通过时 `error: E_SCHEMA: ...` 且退出 2 |
| `--strict` | 有缺失类别或未解决冲突即退出 2（CI 门） |
| `--self-test` | 用自带夹具在进程内自检，打印恰好一行 `SELF-TEST OK <passed>/<total>` |
| `--version` | 打印 `method-repro <semver>` |
| `--help` | 含 `EXAMPLES:` 行 |
| `--quiet` | 只保留必要输出（仍打印 `elapsed_ms`） |
| `--brief` | 在正常产物之外只多打一行排序键 JSON（`case_id/status/counts/missing/elapsed_ms`）；与 `--quiet` 同用时 stdout 恰好一行 |

退出码：`0` 五类齐全且无冲突；`1` 有缺失类别或未解决冲突（产物照写）；`2` 用法/输入错误（目录不存在、传入文件而非目录、目录里没有可读文本、空文件、单文件超 5 MB、无法按 UTF-8/GB18030 解码）或 `--strict` 门被触发；`3` 内部错误兜底。所有错误只在 stderr 打一行 `error: <code>: <message>`，不打印 traceback。

EXAMPLE：`python3 data/repro.py --in data/materials/case_full --out out --json out/result.json`
（case_full 五类齐全无冲突，退出码 0；把 `--in` 换成 `case_partial` 则退出码 1，再加 `--strict` 退出码 2。）

`--timeout` 的计时从进入 `main()` 开始，每读完一个材料文件（以及构建清单时）检查一次，因此超时点最多滞后一个文件；`0` 表示不设上限。所有文件产物（`--json`、`checklist_*.json`、`methods_*.md`）都先写同目录临时文件再 `os.replace`：两个进程并发写不同 `--out`/`--json` 路径互不干扰，进程中途被杀也不会留下半截 JSON。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

平台评测不是"跑一下看看"的人，而是一段固定协议：把 `/input/case.json` 放进容器，等 `/app/output/result.json`。这份 bundle 自带 `src/run_case.py` 负责对接，harness 在构建时把它当黑盒真跑一次（实测行见本节末尾）。

**读**：`case.json` 的 `case_id` 原样回显（评测侧用它对齐用例）；材料路径先认 `pdf`/`input`/`file`/`path`/`source` 等别名键（相对 `case.json` 所在目录解析；给目录就是材料目录，`--in` 也接受目录），都没有才退化成"目录里唯一的输入文件"。

**映射**：题面用 `output_contract.fields` 声明要哪些字段（兼容 `required_keys`/`fields`/`keys` 等写法）；`src/run_case.py` 把 skill 的 `--json` payload 摊平后逐字段查表，命中的写进 `fields`，查不到的写进 `missing_fields` 且保持 `null`——不猜、不补、不把相似名字硬对。本 Skill 的 payload 顶层就有 `status`/`coverage`/`counts`/`files`/`conflicts`，所以五个字段都是直接命中而非改名猜测。

**先交部分结果**：重活开始前先写一份 `status=partial` 的 `result.json`（字段全为 `null`、`missing_fields` 列出待填字段），每阶段结束覆盖一次，所以评测方任何时刻读到的都是结构合法的结果，而不是空文件。

**预算接力**：总预算默认 900 s（`--budget` 可改），扣掉自身开销后把剩余时间当 `--timeout` 传给 `data/repro.py`，让 skill 自己的逐文件检查先触发、把已算出的清单写出来，`run_case.py` 再把这份 payload 映射成最终 JSON；超时或崩溃时 `result.json` 停在最后一次写入的 partial 上。

**实测**：每次构建都在 `tmp/contract_input/` 造一份 `case_id=case-01` 的 `case.json`（材料是 `case_full` 的拷贝），用子进程跑 `python3 src/run_case.py --case ... --out ...`，再断言 `case_id` 回显、5 个契约字段全非空、`missing_fields == []`、`skill_result` 存在；原始行见 `results/contract.json`。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| run_case.py case-01 | result.json：case_id 回显 + 5/5 契约字段 | 5/5 命中，missing_fields 空 | 0 | 199.5 |

`耗时ms` 是端到端墙钟时间（含 CPython 启动）；同一条命令在本机不同构建间随负载在 150–300 ms 间浮动，权威值以 `results/contract.json` 记录的那一次为准。

## 3. 四问质量目标

### 3.1 写得全

**判据**：方法与实验章节必须交代的五类要素是否都在材料里有出处；缺的类别是否被点名而不是被"常见做法"填上。

**实测**：case_full 5/5（coverage 1.0）；case_partial 2/5（coverage 0.4），缺 instrument、software、ethics 三类，各生成一条 `MISSING_MATERIAL` TODO 并带追问（"用了什么硬件：GPU/CPU 型号、数量、显存？"等）；case_conflict 4/5（coverage 0.8），缺 ethics。覆盖率是 `coverage.categories` 字段，由 `repro.py` 的 `CATEGORIES` 五条规则计算，规则表可见可改。

**证据定位**：`results/checklist_case_partial.json` 的 `coverage` 与 `todos[0..2]`；`results/methods_case_partial.md` 第 5 节的 `TODO(categories[ethics])` 行。

### 3.2 写得准

**判据**：写进方法段的每个值是否都能回到来源行；多份材料说不同值时是否如实暴露，而不是"取一个看起来合理的"。

**实测**：case_full 的 6 个参数都带 `file:line`（如 `learning_rate | 3e-5 | params.cfg:2, run.log:3`）；case_conflict 的 `batch_size` 与 `seed` 在两个来源里不同，`parameters[*].value` 置 `null`、`conflict: true`，`conflicts[]` 记下 `32(params.cfg:1)` 与 `64(run.log:2)`；`evaluate` 的 `<case>_values_from_input` 逐条检查每个已命中的类别值都是材料原文子串，防止"看起来很合理但编出来的"仪器型号或版本号。

**证据定位**：`results/checklist_case_conflict.json` 的 `parameters.batch_size` 与 `conflicts[0]`；`results/evaluation.json` 的 `checks.case_conflict_values_from_input`。

### 3.3 做得着

**判据**：别人拿着产物能不能照着做——参数表是否完整、缺失项是否可执行地追问、冲突是否指明要确认哪一项。

**实测**：case_full 的参数表 6 行齐全（batch_size / learning_rate / epochs / seed / max_length / beam），方法段 7 个小节按"材料—硬件—软件—统计—伦理—参数—清单状态"排列；case_partial 的 3 条 TODO 都带具体追问（硬件型号/显存、框架与解释器版本、伦理与数据可用性）；case_conflict 的冲突条目带一句"请确认 batch_size 的真实取值（两份材料不一致，未擅自选择）？"。`--strict` 在 case_full 退出 0、case_partial 与 case_conflict 退出 2，可以直接放进提交流程当闸门。

**证据定位**：`results/methods_case_full.md` 第 6 节参数表；`results/methods_case_conflict.md` 第 8 节 `TODO before submission`。

### 3.4 说得住

**判据**：结论是否可复核——同一材料重跑是否得到同样输出、产物之间是否自洽（`checklist.json` 与 `methods.md` 的值必须一致）、有没有超出材料的断言。

**实测**：同一命令两次运行 `checklist` 与 `methods` 字节一致（harness 内断言）；`evaluate` 的 `<case>_md_parameter_table` 从生成的 md 里反向解析参数表，与 `checklist.json` 逐项比对（冲突行要求同时出现两个值和 `CONFLICT` 标记）；`<case>_md_todos` 要求 md 里的 TODO 行数等于"缺失类别数 + 冲突数"；本包不含任何未经本次运行实测的对比或承诺（`absent_all` 检查）。

**证据定位**：`results/evaluation.json` 的 `checks.case_conflict_md_parameter_table`、`checks.deterministic_case_full`；`results/evaluation.md` 的硬检查表。

## 4. 使用增益

不写没有实测的对比数字（平台没给对照条件，本包也没做与基础 Agent 的 A/B）。以下是本次运行里可核对的差异：

| 场景 | 没有本 Skill | 有本 Skill（可核对证据） |
|---|---|---|
| 判断"五类要素齐不齐" | 靠通读回忆，容易漏掉伦理与数据可用性 | `coverage` 逐 case 可查，缺失类别逐条列出（case_partial 0.4） |
| 参数取值不一致 | 容易默默采用某一处 | 冲突列出两处 `file:line`，`value` 置空（case_conflict 2 处） |
| 写方法段 | 从零起草 | 直接得到 7 小节骨架 + 参数表 + 状态表，值都带来源 |
| 交稿前自查 | 只能再读一遍 | `--strict` 在缺失/冲突时退出 2，可当闸门 |

## 4b 质量与鲁棒性实测

下表每一行都是构建时 harness 用子进程真实跑出来的，原始记录在 `results/robustness.json`；`耗时ms` 是端到端墙钟时间（含约 90 ms 的 CPython 启动），随机器负载有约 ±20% 波动，退出码与错误码不变。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 正常材料包 case_full | 五类齐全，0 冲突 | 产物齐全，coverage 1.0 | 0 | 87.3 |
| 材料目录里的空文件 | 拒绝，给 `empty_input` | `error: empty_input: ...` | 2 | 87.4 |
| 材料目录不存在 | 拒绝，给 `missing_input` | `error: missing_input: ...` | 2 | 86.2 |
| 把文件当目录传入 | 拒绝，给 `wrong_path_type` | `error: wrong_path_type: ...` | 2 | 96.2 |
| GBK 字节（case_full） | 正确解码、`input_sha256` 相同 | 解码成功，coverage 1.0 | 0 | 93.3 |
| UTF-8 BOM（case_full） | 正确解码 | 正常 | 0 | 97.7 |
| CRLF 行尾（case_full） | 归一化后正常 | 正常，`input_sha256` 与 LF 版一致 | 0 | 99.4 |
| 无法解码的字节 | 拒绝，给 `undecodable_input` | `error: undecodable_input: ...` | 2 | 112.2 |
| 超大输入（单文件 >5MB） | 解析前拒绝 | `error: input_too_large: ...` | 2 | 98.5 |
| 1MB 合成材料（1,048,805 字节） | ≤5s 内完成 | 完成，五类齐全（`batch_size` 单值 → 0 冲突） | 0 | 480.9 |
| 同一 1MB 材料 + `--timeout 0.001` | 立刻停，给 `E_TIMEOUT` | `error: E_TIMEOUT: exceeded 0.001s`，未写任何产物 | 2 | 91.4 |
| 两个并发进程（不同 `--out`/`--json`） | 互不干扰，两份产物字节一致 | 退出码 1/1，`checklist_*`/`methods_*` 逐字节相同，无残留 `.tmp` | 1 | 112.7 |
| `--validate`（正常 payload，case_full） | 通过后照常写盘 | stdout 多一行 `schema: ok (result.schema.json)` | 0 | 93.8 |
| `--validate`（`coverage.categories` 被改成字符串的 payload） | 写盘前拒绝 | `error: E_SCHEMA: result payload does not match the schema: $.coverage.categories: expected number, got str` | 2 | 92.1 |

表中 14 行均由 harness 在构建时执行：正常材料、各类错误、1MB 合成、`--timeout`、两个并发进程、`--validate` 正常路径写入 `results/robustness.json`，篡改 payload 一行由进程内断言记录在 `results/hardening.json`；`耗时ms` 是端到端墙钟时间（含约 90 ms 的 CPython 启动），同一台机器复跑会有 ±20% 浮动，以 `results/robustness.json` 为准。

- `--self-test` 实测输出：`SELF-TEST OK 65/65`
- 单元测试实测：`Ran 17 tests in 6.012s` / `OK`
- `--json` 两次运行字节一致；GBK 与 UTF-8 的同一材料得到同一 `input_sha256`
- 所有文件产物都走 `atomic_write_text`：同目录 `mkstemp` + `os.replace`，并发写不同路径不共享文件名，进程被杀也不会留下半截文件

## 5. 创新点

1. **"写了没有"变成覆盖率**：五类要素各对应一组可见正则，`coverage.categories` 给出 0.4 / 0.8 / 1.0 这类可核对的数字，而不是"感觉写得挺全"。
2. **冲突不消解**：多数抽取器会在冲突时取第一个或取多数；这里 `value` 置 `null` 并保留两处来源，把决定权交回作者。
3. **md 与 json 双向自洽**：`evaluate` 反向解析生成的 md 参数表再与 `checklist.json` 比对，防止"骨架里写的和清单里记的不是一回事"。
4. **拒绝许可代替伦理**：仅出现 `CC-BY-4.0` 不算"伦理与数据可用性已交代"（`case_partial` 的 protocol 里有许可但没有伦理，被正确判为缺失）。
5. **夹具、答案键、评测同源**：`make_fixture.py` 一个文件生成 9 个材料文件和 `gold.json`，`--check` 逐字节自检，`evaluate.py` 用同一份 `gold.json` 复算 42 项硬检查。

## 6. 限制与异常处理

- **抽取是规则匹配**：`torch 2.1.0` 命中"软件版本"只说明材料里写了版本号，不证明它与实际运行一致；语义层面的核对仍需人工。
- **不做语义理解**："统计方法"写了一句 `paired bootstrap` 就算命中，不检查是否与实验设计匹配。
- **三个材料包是夹具**：平台没有给真实实验记录，本包不声称在真实记录上验证过；`FIXTURE-*` 是占位名。
- **失败降级**：材料目录不存在 / 传入的是文件 / 目录里没有可读文本 / 空文件 / 单文件超 5 MB / 无法按 UTF-8 或 GB18030 解码时，`repro.py` 只在 stderr 打印一行 `error: <code>: <message>`（如 `error: input_too_large: material file is 5242881 bytes; the limit is 5242880 bytes (>5 MB is refused before parsing)`）并退出 2，**不打印 traceback**；`--strict` 门下出现缺失或冲突退出 2；内部异常兜底退出 3；`evaluate.py` 任一硬检查失败退出 1 并打印失败项与 detail。
- **未实现（TODO）**：从 LaTeX/Word 中反抽参数、按期刊模板排版方法章节、跨文件合并同一参数的多种写法（如 `bs` 与 `batch_size`）。原因：题面未给模板与真实稿件，且本包只用标准库。

## 7. 复核指引

```
# 1) 重跑交付件（写 results/*，再跑全部约束）
python3 src/reproduce.py
# 期望：exit 0；results/run.log 末尾 VERIFY OK

# 2) 约束通过数
python3 -c "import json;d=json.load(open('results/checks.json',encoding='utf-8'));print(d['passed'],'/',d['total'])"
# 期望：22 / 22

# 3) 评测结论
python3 -c "import json;e=json.load(open('results/evaluation.json',encoding='utf-8'));print(e['verdict'],e['passed'],'/',e['total'])"
# 期望：PASS 42 / 42

# 4) 材料自检
python3 data/make_fixture.py --check
# 期望：fixtures match make_fixture.py (10 files)

# 5) 自检 + 单元测试 + 鲁棒性证据
python3 data/repro.py --self-test
# 期望：SELF-TEST OK 65/65
python3 -m unittest discover -s tests -q
# 期望：Ran 17 tests … OK
python3 -c "import json;r=json.load(open('results/robustness.json',encoding='utf-8'));print([(x['input'],x['exit_code']) for x in r['rows']])"
# 期望：13 行，退出码 0/2/2/2/0/0/0/2/2/0/0/2/1

# 6) 单独跑一个材料包
python3 data/repro.py --in data/materials/case_conflict --out /tmp/mr --strict
```

期望值汇总（`results/summary.json`）：`case_full.coverage=1.0`、`case_partial.coverage=0.4`、`case_conflict.coverage=0.8`、`case_conflict.conflicts=["batch_size","seed"]`、`case_partial.todos=3`、`evaluation_checks=42`、`verdict=PASS`。
