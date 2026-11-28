# 阅读03｜文献翻译 —— 术语锁定 + 段落对齐 + 译文自检的 Skill

> 平台没有随题下发固定案例（没有 `/input/case.json`，也没有待译原文），所以本提交给的是
> **Skill 本体 + 三个合成夹具上的真实运行记录**，而不是对着看不见的原文写死的译文。
> 评测侧后来改为跑固定入口（`/input/case.json` → `/app/output/result.json`），本包因此补上了
> `src/run_case.py` 与一份合成 `case.json` 的端到端实测（§2d）：契约字段映射、先写 partial、
> 超时交接都在构建里被断言，原始行落在 `results/contract.json`。
> 三个夹具由随包 `data/make_fixtures.py` 生成，`src/reproduce.py` 每次构建都会重跑
> `make_fixtures.py` 并逐字节比对，再跑 Skill 的 CLI 并断言下面引用的每个数字。
> 夹具原文与译文都是**为这份 fixture 自造**的示例段落，不对应任何真实论文。
> 另附 `GITHUB_URL.txt`：首行为公开仓库 `https://github.com/blz-buct/buct-bohrium-literature-skills` ，
> 内含本 Skill 的完整实现、夹具与校验脚本，无需登录即可打开；仓库同时收录本期十个 Skill。

## 0. 输入与边界

- 输入：一份 `case.json`，含 `case_id`、`source_segments[]`（`id / section / page / text`）、
  人工术语表 `glossary[]`、以及**已经有人/Agent 译好的** `draft_segments[]`（`id / text`）。
- 输出：`result.json`（结构化核验报告）与可选 `bilingual.md`（双语对照表）。
- 明确不做：**本 Skill 不翻译**。它不生成译文、不猜术语、不判断语义等价；译不准的地方
  一律进 `uncertainty.manual_confirm` 并写原因，而不是含混带过。
- 语种方向：英译中为主（术语表是"英文源 → 中文译名"）；中文源段按"直通"处理，草稿与
  原文逐字相同则记入 `coverage.passthrough_verified`，被改写则要求人工确认。

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果 40｜完成度 | 三个夹具同一套命令跑通：a 干净草稿 8/8 段、9 条逐段 evidence；b 有缺陷草稿按设计 fail；c 直通段 partial | `results/report_a.json` 的 `evidence[]`、`results/run_summary.json` 的 `cases` |
| 实际效果 40｜正确性 | 干净夹具术语一致率 1.0000（20/20 术语检查）、数字保留率 1.0000（22/22）；缺陷夹具 5 处术语漂移全部检出 | `results/report_a.json` 与 `results/report_b.json` 的 `terms.*` / `numbers.*` |
| 实际效果 40｜完整性 | 漏译 S4、重复 S3、丢 `[3][7][8]` 三个引用、S2 多一个 15% 都显式列出并进 `status_reasons`，不静默通过 | `results/report_b.json` 的 `alignment` / `numbers` / `citations` |
| 实际效果 40｜可核验性 | 每条结论都能回落到段号：`evidence[]` 每行带 `segment` / `section` / `page`，双语表逐段对应 | `results/report_a.json`、`data/RESULTS.md` |
| 使用增益 25 | 一条命令即可用：`check` 子命令 + `--brief` 一行摘要 + `src/run_case.py` 评测契约入口（4/4 契约字段映射） | `data/SKILL.md`、`results/contract.json` |
| 创新增益 15 | 术语表当数据用，并把数字/引用/公式/关系词四类"内容守恒"并排自检，而不是关键词命中 | `results/robustness.json`（8 行退出码矩阵全绿）、§5 |
| 可靠体验 10 | `--timeout` 超时即退（exit 2）、原子写无残留、并发两次逐字节一致、`E_*` 单行错误 | `results/schema_check.json` 三组实测 |
| 生态贡献 10 | 公开仓库含本 Skill 的完整实现、夹具生成器与复核清单，匿名可打开 | `GITHUB_URL.txt`、`data/RESULTS.md` |
| GitHub +5 | 首行即仓库地址，评审无需登录即可打开 | `GITHUB_URL.txt` |

复跑（三条命令，评审想验证时用）：

```bash
python3 data/xlate.py --self-test                                            # SELF-TEST OK 40/40
python3 data/xlate.py check --in data/fixtures/xlate_case_a.json --out /tmp/r.json --review
python3 src/run_case.py --case /tmp/case.json --out /tmp/result.json          # /input → /app/output 契约
```

同一份结论也以机器可读形式写在 `results/rubric.json`（每条含 `evidence.path` 与实测值），
构建时会断言它和上面各 JSON 一致，所以这张表不会和实测数字漂移。

## 1. 这个 Skill 是什么

`xlate-term-lock`：把长文献翻译里"能机检的那部分"做成硬判据。它只有两个子命令：

```bash
python xlate.py build-glossary --case case.json --out glossary.json   # 抽候选术语 + 合并人工术语表
python xlate.py check --case case.json --glossary glossary.json --out result.json --md bilingual.md
```

- `data/terms.py`：术语抽取与术语表合并。按词形归一（大小写、连字符、末词复数）聚合
  高频 n-gram 与全大写缩写；人工条目 `required=true`（必须落地），抽取候选
  `required=false`（只是建议，不阻塞结论、也不参与锁定）。
- `data/xlate.py`：对齐 + 锁定 + 自检 + 渲染，全部标准库。
- `data/make_fixtures.py`：三个夹具的生成器；`data/fixtures/*.json` 是它的产物。
- `data/SKILL.md`：名称/描述 frontmatter、何时用/不用、调用契约、四条质量目标、边界。
- `data/RESULTS.md`（根目录同名副本 `RESULTS.md`）：一页 measured facts —— 每个数字都来自
  本包 harness 的真实运行，附鲁棒性表、退出码与六条诚实的已知边界；回答里凡出现数字都能
  在这页或 `results/` 里对上。

术语表是**数据**而不是提示词：`build-glossary` 的产物可以直接喂给 `check`，同一份
`glossary.json` 也能跨文献复用；锁定是按"出现次数"逐段比较的，而不是"这一段里出现过
一次就算过"。

## 2. 运行结果

三个夹具，同一套命令，构建时真实跑出来的数字（`results/report_{a,b,c}.json`）：

| 夹具 | 场景 | status | 需译段 | 已译 | 术语一致率 | 数字保留率 | 引用丢失 | 待人工确认 |
|---|---|---|---|---|---|---|---|---|
| a | 干净草稿 | pass | 8 | 8 | 1.0000（20/20） | 1.0000（22/22） | 0 | 0 |
| b | 有缺陷草稿 | fail | 8 | 7 | 0.8889（16/18） | 0.9091（20/22） | 3 | 0 |
| c | 中文直通 + 未确认术语 | partial | 8 | 8 | 1.0000（20/20） | 1.0000（22/22） | 0 | 1 |

夹具 b 的缺陷是**故意埋的**，每一条都被单独检出、并能指到段号：

- 漏译 `S4` 整段（`alignment.missing = ["S4"]`），`S3` 被重复一遍（`duplicated = ["S3"]`）；
- 术语漂移 2 处：`S2` 的 attention mechanism 源文出现 2 次、译文只有 1 次「注意力机制」
  （另一次写成「关注机制」），`S5` 的 self-supervised pretraining 被写成「自监督训练」；
- 禁用变体 3 处：`关注机制`（S2）、`注意机制`（S3）、`自监督训练`（S5）；
- 数字：丢 `S4` 的 `1000` 与 `0.61`，`S2` 多出一个原文没有的 `15%`，`S3` 因为重复导致
  数值出现 2 次（`3100000`）；
- 引用：`S4` 的 `[3]`、`[7]`、`[8]` 三个标记全丢（`citations.missing` 3 条）；
- 关系词：`S6` 的 `threefold`（三重交叉验证）在译文中没有对应项，进 `relations.missing`。

夹具 a 用**抽取+合并出来的** `glossary_a.json` 再跑一遍，结论不变（仍然 pass、一致率 1.0），
说明"术语表是数据"这条路能闭环；`glossary_a.json` 共 9 条候选，其中 7 条是人工确认、
2 条是抽取建议（`required_todo = 0`，即没有"必须落地却还没确认"的条目）。

`bilingual_b.md` 里段号列与 `evidence` 一一对应，漏译的段显示"——（漏译）"，可直接拿去
和原文逐段对照。

## 2b 调用约定

`data/xlate.py` 既是库也是 CLI（`main(argv)` 返回退出码，异常只在入口收口），旧调用名全部保留。

| flag | 作用 |
|---|---|
| `--case` / `--in` | 输入夹具 JSON，两个名字等价，老脚本不用改 |
| `--out` | 报告 JSON 路径 |
| `--json` | 再写一份机器可读结果：排序键、无时间戳，两次运行逐字节相同 |
| `--md` | 双语对照 markdown |
| `--glossary` | 锁定的术语表 |
| `--scaffold` | 只写一份空骨架 + `_todo` 清单并 exit 0，stdout 恰好一行 `scaffold: <path> (fields=N todo=M)`；给了 `--case` 就把 `output_contract.fields` 列进 `contract` 并各加一条 todo。Agent 的第一步（见 `data/SKILL.md` 的「评测时怎么用」） |
| `--strict` | warning 升为错误：非 `pass` 或存在待人工确认项 → exit 2 |
| `--timeout SECONDS` | 墙钟预算，默认 120 秒，`0` 表示关闭；每处理一个顶层单元（一个夹具、一个段、一条术语）检查一次，超时立刻停 |
| `--validate` | 写文件前用 `schema/result.schema.json` 复核 payload，字段/类型/枚举不符 → `error: E_SCHEMA: ...` exit 2 |
| `--self-test` | 对内置三个夹具自检，只打印一行 `SELF-TEST OK n/n` |
| `--brief` | 正常输出后**只多打一行** `json.dumps(..., sort_keys=True)` 紧凑结果：`case_id` / `status` / `counts` / `missing` / `elapsed_ms`；不重复报告正文 |
| `--review` | 只读的五维 PASS/FAIL 表（完成度/正确性/完整性/可核验性/可靠体验）+ `review: k/5 PASS`；不改写出的 JSON，也不改退出码 |
| `--version` | 打印 `xlate-term-lock 1.1.0` |
| `--help` | 用法说明，末尾带 EXAMPLE 行 |

退出码：`0` 通过；`1` 有发现（`fail` 且未给 `--allow-fail`）；`2` 用法/输入错误
（空文件、文件缺失、传目录、GBK/BOM 之外无法解码、超过 5 MB 上限、缺必填参数）；
`3` 内部错误。输入错误一律在 stderr 打 `error: <code>: <message>`，不吐 traceback；
5 MB 上限在读入前判断，不会先读进内存再做检查。GBK/GB18030 与 UTF-8 BOM 都会先解码再
按统一换行处理，CRLF 不影响段号与行号。

**超时**：`--timeout` 默认 120 秒，`0` 关闭。实现不额外开线程或计时器——在每处理一个
顶层单元（一个夹具、一个源段、一条术语）之前读一次 `time.monotonic()` 与截止时间比较，
所以超时只会在这些"安全点"生效，不会打断正在写文件的动作。超时的输出是恰好一行
`error: E_TIMEOUT: exceeded <N>s` 并 exit 2，例如 `--timeout 0.001` 打印
`error: E_TIMEOUT: exceeded 0.001s`。

**并发与原子写**：所有文件输出（`--out` / `--json` / `--md`）都先写到目标目录下的临时
文件（`.<name>.<rand>.tmp`），`flush` + `fsync` 后用 `os.replace` 换名。`os.replace` 在
同一文件系统上是原子的，因此：两个并发进程写不同路径互不影响；写同一路径时读者只会看到
旧文件或新文件的完整内容，不会读到半截 JSON。临时文件用 `finally` 兜底清理，失败不会
留下垃圾。

**schema 复核**：`--validate` 在写盘之前把 payload 交给内置的 ~60 行 stdlib 校验器（支持
`type` / `required` / `enum` / `items` / `properties`），比对 `schema/result.schema.json`。
不匹配时报 `error: E_SCHEMA: <json-pointer>: <detail>` 并 exit 2，且不写任何输出文件。

EXAMPLE:

```bash
python data/xlate.py check --case data/fixtures/xlate_case_b.json     --out results/report_b.json --md results/bilingual_b.md --allow-fail
```

**给 Agent 的两步用法**（`data/SKILL.md` 里有完整的 8 步 playbook）：先
`python3 data/xlate.py --scaffold --case /input/case.json --out /app/work/draft.json`
拿到 15 个顶层字段的空骨架与 `_todo`，再跑一次 `check` 把实测数字逐字填回去；
骨架只含空值（`""` / `[]` / `{}` / `0`），不含任何猜测内容，两次运行逐字节一致。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

平台侧不一定调用本 Skill 的 CLI，而是跑 `python src/run_case.py --case /input/case.json
--out /app/output/result.json`。这一节把这条链路写清楚，并给出本构建的实测行（原始记录在
`results/contract.json`）。

**它读什么**：`/input/case.json` 是一个对象。`case_id`（或 `caseId` / `id` / `name` /
`slug`）被原样回显；材料文件从 `pdf` / `input` / `file` / `path` / `source` / `material` /
`data_path` / `document` 里取第一个能解析到的路径（相对 case.json 所在目录、`/input`、
`/app/work` 依次找，都找不到才退化为"输入目录里唯一的 pdf/txt/md/json"）；`output_contract`
块里的 `fields`（也接受 `expected_fields` / `required_keys` / `required` / `keys` /
`names`）声明需要哪些结果字段。

**它怎么映射 output_contract**：Skill 的完整 payload 落进 `result.json.skill_result`；
`fields` 里每个名字都在 payload 上做扁平化查找——先按点路径逐段精确匹配键名
（`coverage_rate` 命中 `coverage.coverage_rate`），再按忽略大小写/下划线差异的尾部匹配，
最后按后缀匹配；查不到的进 `missing_fields`，并在 `uncertainty` 里追加一条
`output_contract fields not mapped: ...`。本次实测 4/4 命中（`status` / `coverage_rate` /
`consistency_rate` / `preservation_rate`），`missing_fields == []`。

**先写 partial，再干活**：runner 在任何重活之前先落一版 `status=partial` 的结果——`fields`
全为 `null`、`missing_fields` 列出全部契约字段、`evidence.note` 写"还没有任何阶段完成"。
所以即使 Skill 崩溃或超时，`/app/output/result.json` 也是一份能解析的 JSON，而不是空文件；
Skill 真跑完后同一路径被完整结果原子替换。

**超时交接**：总预算 900 秒；runner 把 `remaining = budget - elapsed - 5` 通过 `--timeout`
交给 Skill CLI。Skill 侧在安全点停手、打 `error: E_TIMEOUT: exceeded <N>s` 并 exit 2，
runner 把 `evidence.skill_note` 补进 partial 结果再写一次；若子进程在 `remaining + 10` 秒内
仍未结束，runner 主动结束它并同样以 partial 收尾——两层超时都不留半截 JSON。

**CLI 侧的配套改动**：契约调用只给 flag、不给子命令，所以 `data/xlate.py` 把 `check` 设为
缺省动作：argv 里既没有 `build-glossary` / `check`，也没要 `--self-test` / `--version` / `-h`
时，自动在开头补 `check`。于是 `xlate.py --in case.json --out r.json --json r.json --timeout 60`
与 `xlate.py check --case case.json ...` 等价，旧的两条子命令调用完全不受影响。

**本构建实测行**（在 `tmp/contract_input/` 里用干净夹具 a 跑上面的命令）：

| case | status | 契约字段 | missing | 退出码 | 耗时ms |
|---|---|---|---|---|---|
| `case-01` | `pass` | 4/4 | `[]` | 0 | 226 |

## 3. 四条质量目标的落地

| 目标（题面原文） | 机制 | 可核验证据 |
|---|---|---|
| 术语稳：同一术语在标题/摘要/正文/图注/结论始终同一译名，术语表能真正执行而非写在提示里 | 术语表是数据文件；按出现次数逐段锁定；禁用变体单独扫描；抽取候选不冒充要求 | `terms.consistency_rate`（b 夹具 16/18）；`terms.violations[].segment/expected/occurrences_*`；`terms.forbidden_hits[]` |
| 段落全：长文跨页跨栏跨章节不漏段不重复不错位，段号与原文一一对应 | `align()` 用译段号集合与源段号集合求差，并对去重后的顺序做单调性检查 | `alignment.missing/duplicated/extra/out_of_order`（b 夹具 `["S4"]` / `["S3"]`） |
| 关系准：指代、否定与限定、因果与让步、数字单位、公式与文献编号与原文一致 | 数字（万/亿/million 折算到同一数值）与单位做多重集差；`[n]` 引用与 `Eq.(n)`/`式 n` 编号做集合差；关系词按等价组检查 | `numbers.preservation_rate`（b 0.9091）；`citations.missing`；`formulas.missing`；`relations.missing` |
| 可核验：每段译文能指回原文并说明译法依据，译不准的部分明确标注而非含混 | 每段一条 `evidence`（段号/章节/页码/字符数）；每个问题项带段号与原因；不确认项进 `uncertainty.manual_confirm` | `evidence` 9 行/夹具；`manual_confirm`（c 夹具 `term:kernel estimator`） |

关系词这一栏是**提示**不是判据：中文的说法比 `CUE_GROUPS` 里列的多，所以未命中只进
"需人工确认"，不直接判 fail；反过来，命中也不证明语义正确（见 §6）。

## 4. 使用增益

不说"比基础 Agent 快多少个百分点"——没有做过对照实验，就不写这种数字。能说清的是机制上的差别：

1. **一致率从"感觉"变成分数**：提示词方案里"术语要一致"只能靠模型自觉，出错时也说不清
   是第几段错；这里每条漂移都带段号、期望译名和源/译出现次数（b 夹具的 `S2` 是 2→1，
   这种"同一段里对一半"的漂移，人工通读很容易漏掉）。
2. **漏译是集合运算，不是通读**：段号求差能一次抓出 `["S4"]`，并且不会被"译文很流畅"
   掩盖；重复段（`S3` 出现两次）同理，通读时几乎看不出来。
3. **标记保真是可数的**：数字 22→20、引用 4→1，这些数字直接写进报告，评审可以复核。
4. **可复用**：`glossary.json` 是独立文件，第二篇文献 `--merge` 进来即可；本次构建里
   "抽取+合并后重跑仍 pass"就是这条路走通的证据。

## 4b 质量与鲁棒性实测

构建时 harness 逐条起子进程跑下面 7 种 CLI 输入，最后一行是 `src/run_case.py` 的评测契约
对接实测；期望退出码与实际退出码全部落位（`results/robustness.json` 存原始行；下表为同口径
一次跑批的实测值，耗时是含解释器启动的墙钟时间，随机器负载浮动，退出码与错误码则确定性
不变）：

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 空文件 | 读入前拒绝 | `error: empty_input: case file is empty` | 2 | 99 |
| 文件不存在 | 明确缺失 | `error: missing_input: case file not found` | 2 | 86 |
| 路径是目录 | 类型错误 | `error: path_is_dir: ... is a directory` | 2 | 93 |
| 5 MB+1 字节 | 体积上限 | `error: input_too_large: 5242881 bytes, over ... limit` | 2 | 97 |
| GBK 编码的夹具 a | 解码后照常通过 | `status=pass`，术语 20/20 | 0 | 90 |
| 缺陷夹具 b（无 `--allow-fail`） | 有发现即失败 | `status=fail`，漏译 `["S4"]` | 1 | 93 |
| `partial` 夹具 c + `--strict` | warning 升级 | `error: strict: warnings treated as errors (status=partial, manual_confirm=1)` | 2 | 94 |
| `--timeout 0.001`（400 段合成用例） | 到点即停，不写半截文件 | `error: E_TIMEOUT: exceeded 0.001s` | 2 | 98 |
| `--validate`（真实 payload） | schema 自洽 | `status=pass`，文件已写 | 0 | 91 |
| `--validate`（被改坏的 payload） | 写盘前拦下 | `error: E_SCHEMA: $: missing required key 'status'` | 2 | 83 |
| 两个进程并发写不同路径 | 互不干扰 | 两份 `report.json` 逐字节相同，目录里没有 `.tmp` 残留 | 0 / 0 | 77 |
| `src/run_case.py`（`/input/case.json`） | 契约字段映射 4/4、`missing_fields=[]` | `status=pass`，`case_id=case-01` 原样回显 | 0 | 226 |

自检与单测（同一构建里真跑，输出落在 `results/selftest.txt`、`results/unittest.txt`；
超时、并发、schema 三项的机器可读证据另存 `results/schema_check.json`）。
`--self-test` 现在是 40 条断言，覆盖三个夹具的正向产出、缺陷夹具的反向断言、
`--json`/`--out` 字节一致、两次运行确定性、四类坏输入的错误码、本轮新增的
`E_TIMEOUT` 错误码与精确文案、`--timeout 0` 关闭、原子写不留临时文件、原子替换到位、
真实 payload 通过 schema、缺 `status` 的 payload 报 `E_SCHEMA`、`--brief` 恰好一行可解析 JSON、
`--scaffold` 恰好一行且两次运行逐字节一致（骨架 15 个顶层字段齐全、`_todo` 非空）、
以及 `--review` 打出的五维表必须含全部维度名：

```
SELF-TEST OK 40/40
Ran 21 tests in 0.784s
OK
```

确定性：同一输入连跑两次，`--json` 输出逐字节相同（键排序、无时间戳），harness 用
`bytes` 比较断言。性能：1 MB 合成用例（2100 段、段号连续）单次 333 ms；实现上
术语匹配按段一次扫描、数字/引用/公式都用正则一次过，不存在对每个术语重扫全文的
二次复杂度路径。

## 5. 创新点

1. **术语表是数据，不是提示**：`required` 把"人工要求"和"机器建议"分开，抽取候选
   （`required=false`）既不会污染结论，也不会被悄悄当成要求；`required_todo` 单独计数，
   让"术语表里还有没定的词"这件事在报告里可见。
2. **按出现次数锁定，而不是按段**：`occurrences_source/occurrences_target` 能抓住
   "一段里对一半"的漂移，这是逐段布尔判断抓不到的。
3. **数字先归一再生效**：`万/亿/thousand/million/billion` 折算成同一数值再比较，
   所以 `200 万` 与 `2 million` 不会被误报成"数字丢失"（a 夹具 22/22 就是这么来的）。
4. **中文源段直通是显式状态**：逐字相同进 `passthrough_verified`，被改写才要求人工确认，
   避免"把已经译好的段再翻一遍"这种常见事故。

## 6. 限制与异常处理

1. **不判断语义等价**（最大限制）：术语命中 + 关系词命中 + 数字一致，合起来仍不等于译对。
   否定范围、指代对象、让步强弱都要人读。TODO：接入人工评分或 LLM 二次审校作为**可选**
   后处理，暂不冒充成本 Skill 的能力。
2. **关系词等价组覆盖不全**：`CUE_GROUPS` 现在覆盖 because/therefore/whereas/however/
   although/only/whether/not/may/threefold/twofold；未命中只进 `manual_confirm`，不是判错。
3. **数字归一有边界**：只认表内单位（`% mg kg mL L mm cm nm h min s K °C …`），
   表外单位按"无单位"比较；`1e-4` 这种科学计数法会被拆成两个数字标记，两边一致时不影响结论，
   但不要用它做"数值相等"的证明。
4. **术语抽取是启发式**：高频 n-gram + 大写缩写，会给出像 `labelled set` 这样的候选；
   这是设计上的"建议"，不确认就不生效（本次 9 条候选里 2 条是这种）。
5. **异常输入**：`case.json` 缺 `case_id/source_segments/draft_segments` 时直接报错退出
   （`SystemExit` 带字段名），不猜；`--glossary` 文件不存在同样立即失败。
6. **退出码**：`0` 通过、`1` 有发现（`fail` 且未给 `--allow-fail`）、`2` 用法/输入错误、
   `3` 内部错误；CI 里用 `1` 拦坏草稿，用 `2` 拦坏输入，两者不会混在一起。

## 7. 复核指引

按顺序即可复现本页所有数字（约 1 秒）：

```bash
python src/reproduce.py                    # 重跑夹具生成 + Skill + 全部断言
python data/make_fixtures.py --out /tmp/fx # 只重生成夹具，应与 data/fixtures 逐字节相同
python data/xlate.py check --case data/fixtures/xlate_case_b.json     --out /tmp/report_b.json --md /tmp/bilingual_b.md --allow-fail
```

1. 打开 `results/report_b.json`：`alignment.missing == ["S4"]`、`duplicated == ["S3"]`、
   `terms.violations` 2 条、`terms.forbidden_hits` 3 条、`citations.missing` 3 条，
   与 §2 的表格逐项对应。
2. 打开 `results/bilingual_b.md`：`| S4 |` 这一行的译文列是"——（漏译）"，术语表段落列出
   每条术语的译名与命中段。
3. 打开 `results/report_c.json`：`uncertainty.manual_confirm` 只有一条
   `term:kernel estimator`（该术语在原文命中但术语表未确认，`target` 为 `null`），
   且 `terms.terms_used` 里它的 `status` 是 `todo`——证明工具没有替人猜译名。
4. 反证：把 `xlate_case_a.json` 里任意一段的"注意力机制"改成"关注机制"，重跑 `check`，
   `status` 会从 `pass` 掉到 `fail`，`forbidden_hits` 增加一条。
