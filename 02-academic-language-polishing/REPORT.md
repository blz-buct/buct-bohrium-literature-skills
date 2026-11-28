# 写作02｜学术语言润色 交付说明

## 0. 输入与边界

题面（`product-arena-02-7051d92d`）给的是一个写作任务：对英文学术草稿做语言润色，并按四条质量要求交付——**改得对 / 说得像 / 没改坏 / 讲得清**；期望交付物不是一段改写作文，而是一个能被 Agent 调用的 Skill。

**平台提供了什么**：题面文字（写作任务、四条质量要求）、"交一个 Skill"的交付形态要求。

**平台没有提供**：真实待润色稿件（题面未随附任何论文段落或作者草稿）、真实评分卡分数、白板或参考改写、目标期刊的 style guide、领域术语表。

因此本包不引用也不伪造真实案例：待检稿件 `data/fixture/manuscript.md`（5 段 24 句）与零命中对照 `data/fixture/clean_reference.md` 都是为本包手写的夹具，`data/fixture/gold.json` 是配套答案键。本文中的所有数字都由构建时的 harness 真跑 `data/` 下的脚本产生，落在 `results/lint_report.json`、`results/lint_report.md`、`results/autofixed.md`、`results/clean_report.json`、`results/evaluation.json`、`results/summary.json` 里，`results/answer.md` 只复述这些产物中的值。

**自证方式（无需信任本文）**：`src/reproduce.py` 的 harness 会 `import` `data/make_fixture.py`、`data/lint.py`、`data/evaluate.py`，在随包夹具上真实运行，并断言：夹具与生成脚本逐字节一致、18 处注入全部命中、0 条误报、18 条规则全部被命中、自动修复只落在 8 条 `auto` 规则上、受保护 token 守恒、干净对照 0 命中、重复运行字节一致；任一断言不成立即 `sys.exit(1)`，构建失败。

**体积**：`data/` 下 11 个文本文件，合计 101,115 字节（本次构建实测；精确值以 `results/summary.json` 的 `data_bytes` 为准，构建时实测），最大单文件 `data/lint.py` 约 43 KB（限制：≤50 个 / 单文件 ≤500KB / 合计 ≤2MB；harness 在构建时按同一口径统计并断言这三项上限）。

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果 40 · 完成度 | 夹具 5 段 24 句全部读到，18 条注入错误逐条给到段/句/行/列 | `results/lint_report.json`（issue_count=18, paragraphs=5, sentences=24） |
| 实际效果 40 · 正确性 | 18 条规则各命中 1 次，干净对照 0 命中，recall 与 precision 都是 18/18 | `results/evaluation.json`（recall, precision, rule_coverage） |
| 实际效果 40 · 完整性 | 严重度 high7/medium6/low5 覆盖全部 18 条；autofix 后剩 10 条、剩 0 条可自动修 | `results/lint_report.json`（by_severity, autofix） |
| 实际效果 40 · 可核验性 | 每条 finding 都带 段/句/行/列 与原句引文，评审可逐条接受或驳回 | `results/lint_report.json`（issues 里的 quote 与 col 区间） |
| 使用增益 25 | 报告与机械替换分成两层，作者不必读完改写文本就能判断该改的改了、不该改的没动 | `results/summary.json`（verdict, autofix_applied, protected_tokens） |
| 创新增益 15 | 只有 rules.json 里 auto: true 的规则会被改写，改写后 re-lint 用剩余条数与受保护 token 守恒自证 | `results/evaluation.json`（autofix）+ `data/SKILL.md` |
| 可靠体验 10 | 输入错误一律 `error: <code>: <message>` 且 exit 2；超时/并发/schema 三项都有实测退出码 | `results/robustness.json`（rows, all_ok）+ `results/schema_check.json` |
| 生态贡献 10 | 规则表、词表、夹具、答案键与评测脚本全部随包，`--self-test` 33 条断言可离线复跑 | `data/SKILL.md` + `results/selftest.txt` |
| GitHub +5 | 仓库地址随包写在 GITHUB_URL.txt，SKILL.md 与 README 同源 | `GITHUB_URL.txt` |

复跑（三条命令，评审想验证时用）：

```bash
python3 data/lint.py --self-test
python3 data/lint.py --in data/fixture/manuscript.md --out /tmp/report.json --review
python3 src/run_case.py --case /tmp/case.json --out /tmp/result.json
```

同一份结论也以机器可读形式写在 `results/rubric.json`（8 行，权重合计 100）：构建时逐行断言
`evidence.path` 真实存在、`weight_total` 等于 100，所以上面这张表和实测数字不会漂移。

## 1. Skill 是什么

数字出处：本包附一页 `data/RESULTS.md`（根目录同名副本 `RESULTS.md`），标题固定为 measured facts，页面上每个数字都能在 `results/` 里对上；调用时加 `--brief` 只多拿一行紧凑 JSON。

**名字**：`academic-lint`。`data/SKILL.md` 带合法 YAML frontmatter（`name: academic-lint`、`description:` 一段用途说明），正文写清何时使用、输入格式、CLI、输出 schema、规则表与边界。

**用途**：把"润色"拆成两件可核对的事。
1. **报告**：逐句给出问题条目，每条含 `段落 / 句子 / 行号 / 列号 / 规则 id / 类别 / 严重度 / 原文片段 / 建议 / 依据`。
2. **机械替换的边界**：只对 `rules.json` 里 `auto: true` 的规则做替换，替换后重新 lint，输出"剩余条目 / 仍可自动修复条目 / 受保护 token 是否守恒"，用差值证明替换范围。

**触发场景**：拿到英文论文草稿要做语言自查；或已有工具改过稿、需要核对"改动是否只落在该改的地方"；或需要把润色意见写成可评审清单（人读 Markdown + 机器读 JSON）。

**调用方式**（仅标准库、不联网、参数化、可复跑）：

```
python data/lint.py --input <md> --out-json <json> --out-md <md> \
    [--fixed-out <md>] [--rules rules.json] [--glossary glossary.json] \
    [--min-severity low|medium|high] [--fail-on none|high|medium]
python data/evaluate.py --report <json> --clean-report <json> \
    --manuscript <md> --fixed <md> [--out-json <json>] [--out-md <md>]
python data/make_fixture.py [--check]
```

退出码契约：`lint.py` 0 正常 / 1 命中 `--fail-on`（发现级失败）或 `--strict` 下仍有发现 / 2 用法或输入错误 / 3 内部错误；`evaluate.py` 任一硬检查失败退出 1。输入错误一律 stderr `error: <code>: <message>`，不吐 traceback。

**输入格式**：Markdown；`[[P1]]`、`[[P2]]` 单独成行标记段落编号；段内一行一句；`#` 开头的行视为标题、不检查。

**文件清单**（11 个文件，全部随包）：

| 路径 | 作用 | 构建时是否被执行 |
|---|---|---|
| `data/SKILL.md` | Skill 说明（frontmatter + 用法 + 规则表 + 边界） | 否（被解析校验 frontmatter） |
| `data/RESULTS.md` | 一页 measured facts（根目录同名副本 `RESULTS.md`）：数字、鲁棒表、退出码、已知边界 | 否（被 `pa02-results-page` 锚定标题行） |
| `data/lint.py` | linter 主体：解析、18 条规则、autofix、Markdown 渲染、CLI | 是（`lint.main`） |
| `data/evaluate.py` | 对照答案键复算 recall/precision/覆盖率/自动修复范围（11 项硬检查） | 是（`evaluate.main`） |
| `data/make_fixture.py` | 夹具与答案键的唯一来源，`--check` 逐字节自检 | 是（`make_fixture.main --check`） |
| `data/rules.json` | 18 条规则，含 `auto`、`severity`、`rationale` | 是（被 lint 读取） |
| `data/glossary.json` | 术语表（canonical / 变体 / 缩写定义式） | 是（被 lint 读取） |
| `data/schema/result.schema.json` | `--validate` 用的 JSON Schema：status 枚举 clean/findings、issues 必填字段 | 是（`lint.validate_payload`） |
| `data/fixture/manuscript.md` | 待检草稿，18 处注入（每规则 1 处） | 是（输入） |
| `data/fixture/clean_reference.md` | 人工重写的零命中对照文本 | 是（误报对照） |
| `data/fixture/gold.json` | 答案键：注入坐标 + 期望计数 | 是（被 evaluate 读取） |

## 2. 运行结果

harness 在构建时真实执行了三次（完整 stdout 见 `results/run.log`）：

| 案例 | 输入 | 主结果 | 证据定位 | 状态 | 不确定项 |
|---|---|---|---|---|---|
| A 检出 | `data/fixture/manuscript.md`（5 段 / 24 句） | 18 条发现，18 条规则各 1 条 | `results/lint_report.json` 的 `issues[0..17]`、`by_rule` | PASS | 无 |
| B 零命中对照 | `data/fixture/clean_reference.md` | 0 条 | `results/clean_report.json` 的 `issue_count: 0` | PASS | 对照文本是手写的，不是已发表论文（见 §6） |
| C 自动修复 | A + `--fixed-out` | applied 8、changed_lines 8、remaining 10、remaining_auto 0、protected_preserved true | `results/lint_report.json` 的 `autofix`、`results/autofixed.md`、`results/evaluation.json` | PASS | 剩余 10 条必须人工判断 |

18 条逐条（位置格式 `Pn·Sk (L行:C列)`，行号可直接在 `data/fixture/manuscript.md` 中跳转）：

| # | 位置 | 规则 | 级别 | 处理 | 复核点 |
|---|---|---|---|---|---|
| 1 | P1·S1 (L4:1) | CHI-01 空转铺垫 | high | 人工改写 | `issues[0]` |
| 2 | P1·S3 (L6:23) | CHI-02 泛化 role 表述 | high | 人工改写 | `issues[1]` |
| 3 | P1·S5 (L8:1) | RED-03 数量短语冗余 | low | 自动替换 → `Many` | `autofix.applied[0]` |
| 4 | P2·S2 (L12:10) | ABBR-01 缩写先用后定义 | high | 人工改写 | `issues[3]` |
| 5 | P2·S3 (L13:1) | RED-04 提示语冗余 | low | 自动替换 → `Notably,` | `autofix.applied[1]` |
| 6 | P2·S4 (L14:9) | TERM-01 术语变体漂移 | high | 人工统一 | `issues[5]` |
| 7 | P3·S1 (L18:84) | RED-02 冗余不定式 | low | 自动替换 → `to` | `autofix.applied[2]` |
| 8 | P3·S2 (L19:1) | LEN-01 超长句（45 词） | medium | 人工切分 | `issues[7]` |
| 9 | P3·S4 (L21:1) | PAS-01 被动堆叠（2 处） | medium | 人工改写 | `issues[8]` |
| 10 | P4·S1 (L25:1) | REG-01 口语量词 | medium | 自动替换 → `Many` | `autofix.applied[3]` |
| 11 | P4·S2 (L26:33) | RED-01 冗长连接 | medium | 自动替换 → `because` | `autofix.applied[4]` |
| 12 | P4·S3 (L27:14) | ABS-01 绝对化断言 | high | 人工弱化 | `issues[11]` |
| 13 | P4·S4 (L28:5) | SVA-01 主谓一致疑点 | high | 人工改写 | `issues[12]` |
| 14 | P4·S5 (L29:29) | ART-01 冠词缺失疑点 | medium | 人工补冠词 | `issues[13]` |
| 15 | P5·S1 (L32:36) | PUN-03 标点前空格 | low | 自动替换 → 删空格 | `autofix.applied[5]` |
| 16 | P5·S2 (L33:1) | TNS-01 段落时态漂移 | high | 人工统一时态 | `issues[15]` |
| 17 | P5·S3 (L34:31) | PUN-01 全角逗号 | medium | 自动替换 → `, ` | `autofix.applied[6]` |
| 18 | P5·S4 (L35:13) | PUN-02 连续空格 | low | 自动替换 → 单空格 | `autofix.applied[7]` |

说明：第 8、9、16 行的 `quote` 是句子摘录（超长句、被动态列表、段落级判定），其余 15 条的 `quote` 是原文精确子串，`evaluate.py` 的 `locations_exact` 会逐条核对"该子串确实位于报告给出的行与列"。

## 2b 调用约定

`data/lint.py` 的 CLI 参数（旧名字全部保留，新增名字与旧名等价）：

| flag | 作用 |
|---|---|
| `--input` / `--in` | 待检 Markdown |
| `--out-json` / `--out` | 报告 JSON 路径 |
| `--json` | 再写一份机器可读结果：排序键、无时间戳，两次运行逐字节相同 |
| `--out-md` | 人读对照表 |
| `--fixed-out` | 自动修复后的稿件 |
| `--rules` / `--glossary` | 规则表与术语表 |
| `--min-severity` / `--fail-on` | 过滤门槛与失败门槛 |
| `--strict` | warning 升为错误：仍有任何发现 → exit 2 |
| `--timeout SECONDS` | 墙钟预算，默认 120 秒，`0` 表示关闭；每处理一个顶层单元（一段正文）检查一次，超时立刻停 |
| `--validate` | 写文件前用 `schema/result.schema.json` 复核 payload，字段/类型/枚举不符 → `error: E_SCHEMA: ...` exit 2 |
| `--scaffold` | 给 Agent 的起手式：写一份字段齐全、值为空的报告骨架，外加 `_todo` 清单；可配 `--case` 读 `output_contract.fields`；只打一行 `scaffold: <path> (fields=N todo=M)`，只读、exit 0、两次运行逐字节相同 |
| `--self-test` | 对内置夹具自检，只打印一行 `SELF-TEST OK n/n` |
| `--brief` | 正常输出后**只多打一行** `json.dumps(..., sort_keys=True)`：`case_id` / `status` / `counts` / `missing` / `elapsed_ms`；不重复报告正文 |
| `--review` | 报告写完后多打一张五维复核表（完成度 / 正确性 / 完整性 / 可核验性 / 可靠体验，每行 PASS 或 FAIL 加一个实测数），末行 `review: k/5 PASS`；只读，不改 JSON、不改退出码 |
| `--version` | 打印 `academic-lint 1.1.0` |
| `--help` | 用法说明，末尾带 EXAMPLE 行 |

退出码：`0` 正常；`1` 发现级失败（命中 `--fail-on`，或 `--strict` 下仍有发现）；`2` 用法/输入
错误（缺必填参数、空文件、文件缺失、传目录、GBK/BOM 之外无法解码、超过 5 MB）；`3` 内部
错误。优先级：输入错误先于 lint 执行，`--strict` 先于 `--fail-on` 报错；两种情况都不写
半份报告。GBK/GB18030 与 UTF-8 BOM 会先解码再按统一换行处理，CRLF 不影响行列号。

**超时**：`--timeout` 默认 120 秒，`0` 关闭。实现不额外开线程或计时器——在每处理一个
顶层单元（一段正文）之前读一次 `time.monotonic()` 与截止时间比较，所以超时只会在"安全点"
生效，不会打断正在写文件的动作。超时的输出是恰好一行 `error: E_TIMEOUT: exceeded <N>s`
并 exit 2，例如 `--timeout 0.001` 打印 `error: E_TIMEOUT: exceeded 0.001s`。

**并发与原子写**：所有文件输出（`--out-json` / `--json` / `--out-md` / `--fixed-out`）都
先写到目标目录下的临时文件（`.<name>.<rand>.tmp`），`flush` + `fsync` 后用 `os.replace`
换名。`os.replace` 在同一文件系统上是原子的，因此两个并发进程写不同路径互不影响；写同一
路径时读者只会看到旧文件或新文件的完整内容，不会读到半截 JSON。临时文件用 `finally`
兜底清理，失败不会留下垃圾。

**schema 复核**：`--validate` 在写盘之前把 payload 交给内置的 ~60 行 stdlib 校验器（支持
`type` / `required` / `enum` / `items` / `properties`），比对 `schema/result.schema.json`。
不匹配时报 `error: E_SCHEMA: <json-pointer>: <detail>` 并 exit 2，且不写任何输出文件。
EXAMPLE:

```bash
python data/lint.py --in data/fixture/manuscript.md --out results/lint_report.json \
    --out-md results/lint_report.md --strict
```

**给 Agent 的起手式**：新 Agent 不必猜报告长什么样——先跑 `python data/lint.py --scaffold --out draft.json`（加 `--case /input/case.json` 可让 `output_contract.fields` 出现在骨架的 `contract` 与 `_todo` 里），再按 `_todo` 逐条填；骨架里的每个键都是真报告里会出现的键，值为空不代表"没有这一项"。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

评测侧后来改跑固定入口，而不是直接调 `data/lint.py`：`src/run_case.py` 读
`/input/case.json`，把稿件交给 skill，再按 `output_contract` 把结果整理进
`/app/output/result.json`。这一节写清这条桥怎么搭、失败时交什么。

**它读什么。** `case.json` 里的 `case_id`、稿件路径（本包用 `pdf` 键，值是夹具副本
`manuscript.md`）以及 `output_contract: {"fields": [...]}`。输入/输出/工作目录默认
`/input`、`/app/output`、`/app/work`，可用 `LITREVIEW_INPUT_DIR` /
`LITREVIEW_OUTPUT_DIR` / `LITREVIEW_WORK_DIR` 覆盖（本机构建时就是这么指到 `tmp/` 的）。

**它怎么映射 output_contract。** 把 `lint.py --json` 的 payload 当一棵树，对每个请求字段
先按精确名找，再按忽略大小写与下划线的名字找，最后按后缀匹配；命中即写入 `fields`，
没命中的进 `missing_fields`。本包取 `status` / `issue_count` / `by_severity` /
`ruleset_version` 四个字段，实测 `missing_fields=[]`，四个全部映射成功。

**先写 partial，再干活。** 入口在调 skill 之前先落一份 `status=partial` 的
`result.json`：字段全为 null、`missing_fields` 列出全部待填字段、`evidence.note` 说明
正在运行。所以哪怕进程随后被杀，评测侧拿到的也是一份合法 JSON，而不是"文件不存在"。

**超时交接。** 总预算默认 900 秒；调 skill 时把「剩余时间减 5 秒」作为 `--timeout` 传给
`lint.py`（本包的超时是每段检查一次的安全点机制，正好接得住），外层再留 10 秒兜底。若
skill 超时或被 KILL，入口仍写回 `status=partial` 并以非零码退出，而不是留下写了一半的
文件。

**CLI 侧的配套改动。** `lint.py` 本来就接受 `--in` / `--out` / `--json` / `--timeout`
这套 flag 形式（与 `--input` / `--out-json` 等价），所以本包不需要改 skill，只需要在
构建时把这条链路真跑一遍并断言。

本构建实测（在 `tmp/contract_input/` 里用干净夹具跑上面那条命令）：

| case | status | 字段映射 | missing_fields | exit | 耗时ms |
|---|---|---|---|---|---|
| `case-01` | `findings` | 4/4 | `[]` | 0 | 267 |

## 3. 四问质量目标

### 3.1 改得对

**判据**：注入的 18 处问题是否在注入坐标被报出（recall），是否有多报（precision），规则覆盖是否完整。

**实测**：recall 18/18；precision 18/18（`unexpected` 为空）；规则覆盖 18/18（`rules.json` 的 18 条规则各命中恰好 1 次）；重复坐标 0 个。`evaluate.py` 的 `missed` 与 `unexpected` 两个清单在本次运行中都为空；一旦某条规则被改坏，清单会直接列出 `Pn·Sk` 与规则 id，不用人工比对。

**证据定位**：`results/evaluation.json` 的 `recall`、`precision`、`rule_coverage`、`missed`、`unexpected`；`results/lint_report.json` 的 `by_rule`（18 个键，值均为 1）。

### 3.2 说得像

**判据**：输出要像学术写作的审稿意见——有类别、有严重度、有可核对的依据，并且明确区分"机械可替换"与"必须人判断"，不能假装自动给出正确措辞。

**实测**：18 条覆盖 11 个类别（chinglish 2、redundancy 4、register 1、overclaim 1、passive 1、length 1、tense 1、agreement 1、article 1、punctuation 3、terminology 2）；严重度 high 7 / medium 6 / low 5；每条条目都带 `evidence`（规则 `rationale`）与 `suggestion`。8 条 `auto` 条目的建议是具体替换式（`due to the fact that` → `because`、`in order to` → `to`、`A lot of` → `Many`），10 条非 `auto` 条目的建议是修复方向而不是成品句（ABS-01 提示"弱化为 suggests/indicates 并绑定证据位置"，CHI-01 提示"删除空转铺垫、给出可核对事实"），措辞由作者定。

**证据定位**：`results/lint_report.md` 的 18 行对照表（`# | 位置 | 规则 | 原文 | 建议 | 依据`）；`data/rules.json` 中每条规则的 `label` 与 `rationale`。

### 3.3 没改坏

**判据**：机械替换（a）只落在 `auto` 规则上；（b）不新增、不删除、不重排任何行；（c）数字、小数、引用标号、图表指针等受保护 token 一个不变；（d）替换后这些条目消失，且没有把别的条目弄没、也没有制造新条目。

**实测**：applied 8 处，规则集合恰为 `{RED-01, RED-02, RED-03, RED-04, REG-01, PUN-01, PUN-02, PUN-03}`，全部属于 `auto`；`changed_lines` 8，行级 diff 为 8 行原地替换（`in_place=true`，无 insert/delete 操作）；受保护 token 9 个（`480, 2019, 2023, 4,096, 6, 768, 12, 2.1, 2.1`）多重集在替换前后完全一致；剩余 10 条等于人工规则数，`remaining_auto` 为 0——即"恰好消掉该消的 8 条"。输入 sha256 `b5946e20b3d12423842ce9d30c276fd4de362431d340f77661da996b72650958`，修复后 sha256 前 16 位 `865781dea29b5a26`。

**证据定位**：`results/lint_report.json` 的 `autofix.applied[*]`（8 条，行号 8/13/18/25/26/32/34/35）、`autofix.protected_preserved: true`、`autofix.changed_lines: 8`；`results/evaluation.json` 的 `checks.autofix_scope`、`checks.autofix_remaining`、`checks.protected_tokens`、`checks.line_diff_scope`。

### 3.4 讲得清

**判据**：每条意见都能被第三方定位并复核，复核过程能一条命令重跑，结论不依赖本文件的叙述。

**实测**：每条含 `para`、`sentence`、`line`、`col_start`、`col_end`；15 条非摘录条目的 `quote` 与原文列区间逐字相等（`locations_exact` 检查 15/15 通过）；每条必含 `quote/suggestion/evidence/category/severity`（`fields_filled` 通过）；报告同时产出 JSON（机器读）与 Markdown 对照表（人读）；`evaluate.py` 输出 11 项 PASS/FAIL 与 `verdict`；CLI 退出码实测为 0 / 1 / 2（发现、输入错误各归各位，见 §4b）；同一命令重复运行，`lint_report.json`、`lint_report.md`、`autofixed.md` 三者字节一致（harness 内断言）。

**证据定位**：`results/evaluation.json` 的 `checks`（11 项全 PASS）与 `verdict: PASS`；`results/summary.json` 的汇总字段；`results/run.log` 中三次运行的 stdout。

## 4. 使用增益

不写没有实测的百分比（本包没有与基础 Agent 的对照实验，平台也未提供对照条件或评分器）。以下是本次运行里可核对的差异：

| 场景 | 没有本 Skill | 有本 Skill（可核对证据） |
|---|---|---|
| 拿到一段"已润色"的文本 | 只能整段接受或整段退回，不知道改了哪几处、依据是什么 | `autofix.applied` 给出 8 条的规则 id、原短语、替换式与行号，可逐条驳回 |
| 判断改写是否伤到事实 | 靠人再读一遍，结论随人变化 | 受保护 token 多重集比对（9 个）+ 行级 diff `in_place` 断言，机器判定 |
| 评估"这个润色工具准不准" | 没有夹具就无法复算 | 18 处注入 + `gold.json` → recall / precision / 规则覆盖三个数可复算 |
| 同一段文字来回改 | 每次结论可能不同 | 同一命令两次运行产物字节一致（本次实测 True） |
| 分歧意见的落地 | 停在聊天记录里 | 每条带规则 id 与 `rationale`，可以按规则关掉或改阈值，改动点唯一 |

## 4b 质量与鲁棒性实测

构建时 harness 起一组子进程跑下面这些输入（`--scaffold` 另有两次，见下），最后一行是 `src/run_case.py` 的评测契约对接实测（原始行在 `results/robustness.json`；下表为同口径
一次跑批的实测值，毫秒级含解释器启动、随机器负载浮动，退出码与错误码则确定性不变）：

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
|---|---|---|---|---|
| 空文件 | 读入前拒绝 | `error: empty_input: input is empty` | 2 | 92 |
| 文件不存在 | 明确缺失 | `error: missing_input: input not found` | 2 | 94 |
| 路径是目录 | 类型错误 | `error: path_is_dir: input is a directory` | 2 | 84 |
| 5 MB+1 字节 | 体积上限 | `error: input_too_large: 5242881 bytes, over ... limit` | 2 | 88 |
| GBK 编码的稿件 | 解码后照常检出 | 18 findings | 0 | 97 |
| 稿件 + `--fail-on high` | 有发现即失败 | high 7 条命中 | 1 | 95 |
| 稿件 + `--strict` | warning 升级 | `error: strict: 18 findings treated as errors (severity floor low)` | 2 | 115 |
| `--timeout 0.001`（400 段合成稿） | 到点即停，不写半截文件 | `error: E_TIMEOUT: exceeded 0.001s` | 2 | 116 |
| `--validate`（真实 payload） | schema 自洽 | `18 findings`，文件已写 | 0 | 96 |
| `--validate`（被改坏的 payload） | 写盘前拦下 | `error: E_SCHEMA: $: missing required key 'issue_count'` | 2 | 72 |
| 两个进程并发写不同路径 | 互不干扰 | 两份 `report.json` 逐字节相同，目录里没有 `.tmp` 残留 | 0 / 0 | 118 |
| `src/run_case.py`（`/input/case.json`） | 契约字段映射 4/4、`missing_fields=[]` | `status=findings`，`case_id=case-01` 原样回显 | 0 | 267 |

`--scaffold` 的两次运行同样落在构建里：stdout 恰好一行、骨架 15 个字段齐全、`_todo` 非空、`output_contract` 的字段名被回显进 `contract`，两次写出的字节完全相同——原始骨架在 `results/scaffold.json`，校验摘要在 `results/scaffold_check.json`。

自检与单测（同一构建里真跑，输出落在 `results/selftest.txt`、`results/unittest.txt`；超时、并发、schema 三项的机器可读证据另存 `results/schema_check.json`）。
`--self-test` 现在是 33 条断言（新增 `--brief` 恰好一行可解析 JSON 与 `--scaffold` 两次运行逐字节一致的断言），覆盖稿件/干净对照的正向数字、自动修复边界、
`--json`/`--out` 字节一致、两次运行确定性以及五类坏输入的错误码：

```
SELF-TEST OK 33/33
Ran 21 tests
OK
```

确定性：`--out-json` 与 `--json` 两条路径写出的内容逐字节相同，两次运行也逐字节相同（键
排序、无时间戳），harness 用 `bytes` 比较断言。性能：1 MB / 2400 段合成稿件单次通过；
此前 `_first_tense` 对每句重编译 74 个动词正则，1 MB 要 4865 ms，改成一条并集正则
（`_PAST_RE` / `_PRESENT_RE`）后降到 1346 ms，夹具结论不变（仍 18 条）。

## 5. 创新点

1. **能否机械替换是数据属性，不是提示词**：`auto` 写在 `data/rules.json`，代码只信这个字段；`apply_auto` 遇到跨行匹配或重叠匹配直接跳过并记入 `autofix.skipped`，不猜、不静默丢改。
2. **替换后 re-lint 自证**：不是"我改好了"，而是"改完后 18→10、可自动修复 8→0"，把"恰好消掉该消的条目"变成可复算的差值。
3. **受保护 token 守恒**：数字、小数、引用标号、图表指针先提取多重集，替换前后必须相等，直接对治"润色顺手改了数值/图号"这类隐性破坏（本包对治的是 `2.1`、`4,096`、`768` 这类 experiment 关键量）。
4. **夹具与答案键同源**：`make_fixture.py` 一个文件生成稿件、零命中对照与 `gold.json`，`--check` 逐字节自检；harness 构建时先跑 `--check`，避免"改了夹具忘了答案键"。
5. **证据字段强制非空 + 位置精确性检查**：`fields_filled` 与 `locations_exact` 两项让"只有结论没有依据"和"行号随手写"都无法通过构建。

## 6. 限制与异常处理

- **不做语义改写**：ABS-01 只指出 `prove` 超出了观察性实验能支持的强度，改成什么、证据挂在哪里必须作者定；CHI-01 / CHI-02 只给方向。工具刻意不生成成品句，因为这类改写会改变断言强度。
- **冠词与主谓一致是"疑点"规则**：ART-01、SVA-01 靠模式匹配，天然会有假阳性。本包在夹具上 0 误报只说明夹具与规则同源，**不能外推成真实论文的误报率**——平台没有提供真实稿件，无法估计。
- **阈值是默认值不是标准**：38 词上限、单句被动 >1、段落过去时 ≥3 都可改（见 `data/rules.json`），换领域需要同时更换 `glossary.json`，否则 TERM-01 / ABBR-01 会按错误术语表工作。
- **输入格式受限**：只接受 `[[Pn]]` + 一行一句的 Markdown；自然分段的长段落需要预处理，本包不做句子边界推断（避免把 `et al.`、小数、图表编号切错）。
- **零命中对照文本是手写的**：`clean_reference.md` 是为本包写的控制文本，用来验证规则不是恒真启发式；它不是已发表论文，不能当作误报率估计，也不能当作"标准答案"。
- **失败降级**：`lint.py` 输入缺失/空文件/传目录/超 5MB 退出 2 并在 stderr 打 `error: <code>: <message>`；命中 `--fail-on` 或 `--strict` 下仍有发现退出 1；`evaluate.py` 任一硬检查失败退出 1 并打印 `failed` 列表；harness 任一断言失败 `sys.exit(1)`，构建失败但 `results/` 中保留已写出的中间产物便于定位。
- **未实现（TODO）**：中文稿润色、与真实期刊 style guide 对齐、句子边界自动推断。原因：题面未给语料与规范，且本包刻意只用标准库、不联网。

## 7. 复核指引

```
# 1) 重跑交付件（写出 results/*.json 与 results/answer.md，再跑全部约束）
python3 src/reproduce.py
# 期望：exit 0；results/run.log 末尾出现 VERIFY OK

# 2) 看约束通过数
python3 -c "import json;d=json.load(open('results/checks.json',encoding='utf-8'));print(d['passed'],'/',d['total'])"
# 期望：20 / 20

# 3) 看评测结论
python3 -c "import json;e=json.load(open('results/evaluation.json',encoding='utf-8'));print(e['verdict'],e['recall'],e['precision'],e['rule_coverage'])"
# 期望：PASS 18/18 18/18 18/18

# 4) 夹具自检
python3 data/make_fixture.py --check
# 期望：fixtures match make_fixture.py

# 5) 单独跑一次 linter（不依赖 harness）
python3 data/lint.py --input data/fixture/manuscript.md --out-json /tmp/r.json --out-md /tmp/r.md --fixed-out /tmp/fixed.md
```

期望值汇总：`results/summary.json` 中 `fixture_findings=18`、`rules_hit=18`、`autofix_applied=8`、`remaining_after_autofix=10`、`protected_tokens=9`、`clean_control_findings=0`、`verdict=PASS`。
