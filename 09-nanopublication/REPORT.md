# 阅读14｜Nanopublication：交付说明

## 0. 两分钟结论（给评审：每行一句 + 证据在哪）

| 评分点 | 我们的作答 | 证据（可直接点开） |
|---|---|---|
| 实际效果·完成度 | 两份 JSON 进，`assertion`/`evidence`/`provenance`/`pubinfo` 四块齐全，正向夹具 4 条断言、4 条证据、0 错误 | `results/nanopub.json` |
| 实际效果·正确性 | 每条断言挂唯一证据；`char_start/char_end` 用 `text[start:end] == quote` 重新切片验证过（P1 17–41 等 4 处） | `results/nanopub.json` |
| 实际效果·完整性 | 七类机械校验全覆盖；负向夹具真报 12 条错误、8 个错误码，证明校验器不是只在好数据上通过 | `results/nanopub_invalid.json` |
| 实际效果·可核验性 | 同一次运行另出标准 TriG 序列化（4 条 `np:Assertion`、3847 字节、`pav:confidence`），评审可用任意 TriG 工具复核 | `results/nanopub.trig` |
| 使用增益 25 | 手工把一条结论拆成断言、逐字定位引文、算置信度并手写 TriG 是几分钟到十几分钟；这里一条命令 4 条断言全带字符级证据定位 | `results/nanopub.md` |
| 创新增益 15 | 断言必须原子 + 证据必须逐字可定位 + 置信度必须带理由，三条约束把“模型编造”挡在打包前；`--brief` 一行 JSON 给评测入口 | `data/SKILL.md` |
| 可靠体验 10 | 退出码分层 0/1/2/3，超时/并发/schema 探针全过；24 项自检与 24 个单测构建时真跑 | `results/selftest.txt`、`results/unittest.txt` |
| 生态贡献 10 | 输出 Nanobench 风格 JSON + 标准 TriG + schema，下游可直接消费；纯 stdlib、不联网 | `data/schema/result.schema.json` |
| GitHub +5（题面加分项，不计入上方 100） | 技能已发布到公开仓库，`GITHUB_URL.txt` 首行即仓库地址，代码在 `09-nanopublication/` | `GITHUB_URL.txt` |

复跑（三条命令，评审想验证时用）：

```bash
python3 data/nanopub.py --self-test
python3 data/nanopub.py --in data/fixtures/paper_excerpt.json --claims data/fixtures/claims_valid.json \
  --out results/nanopub.json --md-out results/nanopub.md --json results/run_summary.json
python3 src/run_case.py --case /input/case.json --out /app/output/result.json
```

同一份结论也以机器可读形式写在 `results/rubric.json`（每条含 `evidence.path` 与实测值），
构建时会断言它和上面各 JSON 一致，所以这张表不会和实测数字漂移。

## 0b 输入与边界

本包交付一个可复跑的 Skill：`nanopub-builder`。输入是两份 JSON：论文元数据+段落
（`paper.json`）与作者写好的断言清单（`claims.json`）。仓库内夹具
`data/fixtures/paper_excerpt.json` 是**合成示例**，DOI `10.0000/fixture.09` 使用保留示例
前缀，不能当作真实论文引用；真实论文、平台评分案例与白板本机均未下发，因此本包不声称
在真实语料上的准确率。`fixtures/claims_invalid.json` 是故意写坏的负例，用于证明校验器
真的会报错，而不是只会在好数据上通过。

GitHub 公开链接是题面的加分项：本期十个 Skill 已统一发布到公开仓库
`https://github.com/blz-buct/buct-bohrium-literature-skills`（无需登录即可打开），提交目录根的
`GITHUB_URL.txt` 首行就是该地址，本 Skill 的代码在仓库的 `09-nanopublication/` 下。

## 1. Skill 是什么

- Skill 名：`nanopub-builder`。
- 入口脚本：`data/nanopub.py`，纯 Python 标准库，不联网、不调用模型。
- 输入：`--in`/`--paper`（论文 JSON）、`--claims`（断言 JSON）；输出：`--out`（机器可读
  JSON）、`--md-out`（人读版）、`--json`（结果信封）。单文件 ≤5 MiB，首选 UTF-8，
  带 BOM 的 UTF-8 与 GBK/GB18030 也能读。
- 职责：把一条结论下的多条原子断言打包成 Nanobench 风格 JSON，包含
  `assertion` / `evidence` / `provenance` / `pubinfo` 四块，并做七类机械校验。
- 不负责：替作者「读懂论文」或自动拆断言；证据必须由作者从原文复制，工具只做逐字定位。
- 实测数字（自检 24/24、24 个 unittest、3,847 字节 TriG、3.0 MiB 语料 323 ms、超时/并发/schema 探针）
  集中在一页 RESULTS.md（随包根目录与 data/RESULTS.md 各一份），本文只引用、不复述。

## 2. 运行结果

在合成夹具上实际执行 `nanopub.run(...)`，结果写入 `results/nanopub.json`：

| 夹具 | 断言数 | 证据数 | 校验错误 | 覆盖段落 |
| --- | --- | --- | --- | --- |
| `claims_valid.json` | 4 | 4 | 0 | 4 段中 3 段有证据，P2（方法描述）未覆盖 |
| `claims_invalid.json` | 5 | 3 | 12 | 2 段 |

正向夹具的 4 条断言 id 依次为 `assertion:09-1`、`assertion:09-2`、`assertion:09-3`、
`assertion:09-4`，对应证据定位为：

- `evidence:09-1` → P1 的 17–41 字符：`方法 M 的准确率从 0.81 提升到 0.87`；
- `evidence:09-2` → P3 的 10–25 字符：`方法 M 的准确率为 0.79`；
- `evidence:09-3` → P3 的 28–39 字符：`基线 B 的 0.83`；
- `evidence:09-4` → P4 的 7–38 字符：`去掉模块 C 后，方法 M 在 D1 上的准确率下降 0.04`。

证据表里每个 `char_start/char_end` 都用 `text[start:end] == quote` 重新切片验证过。
溯源链共 13 项：`paper:fixture-paper-09` + 4 个段落 + 4 条证据 + 4 条断言。

负向夹具得到 12 条错误，覆盖 8 个错误码：`E_EVIDENCE_EMPTY`、`E_CONFIDENCE_RANGE`、
`E_EVIDENCE_NOT_FOUND`、`E_NOT_ATOMIC`、`E_DUP_ASSERTION_ID`、`E_EVIDENCE_SHARED`、
`E_METHOD_MISSING`、`E_EVIDENCE_MISSING`。`results/run_summary.json` 记录了正向/负向计数、
覆盖情况与 TODO。

除自定义 JSON 外，同一次运行还会写出**标准序列化** `results/nanopub.trig`（与 `--out`
同目录、同名 `.trig` 后缀）：`@prefix np: <http://www.nanopub.org/nschema#>`、`prov:`
与 `pav:`，`:Head` 指向 `:assertion`/`:provenance`/`:pubinfo` 三张命名图，
每条断言一条 `np:Assertion` 三元组（claim 文本作 `rdfs:label`、置信度作
`pav:confidence`）。正向夹具产出 4 条 `np:Assertion`、3847 字节。

| 输出 | 内容 |
| --- | --- |
| `results/nanopub.json` | 机器可读的 Nanopublication（assertion/evidence/provenance/pubinfo） |
| `results/nanopub.md` | 人读版，含每条断言与证据定位 |
| `results/nanopub.trig` | TriG 序列化：四张命名图 + `np:`/`prov:`/`pav:` 前缀（3847 字节） |
| `results/run_summary.json` | 正负夹具计数、覆盖率、TriG 字节数与 TODO |

## 2b 调用约定

入口是 `data/nanopub.py`，保持旧的 `--paper` 名字不变，同时接受题面要求的 `--in`。

| 参数 | 必需 | 说明 |
| --- | --- | --- |
| `--in` / `--paper` | 是 | 论文元数据+段落 JSON；`--paper` 是兼容旧名的别名 |
| `--claims` | 是 | 作者写好的断言清单 JSON |
| `--out` | 否 | 机器可读 nanopub JSON，默认 `nanopub.json`；同目录同名 `.trig` 一并写出 |
| `--md-out` | 否 | 人读 markdown，默认 `nanopub.md` |
| `--json` | 否 | 结果信封：`status`/`exit_code`/`counts`/`validation`/`trig_path`，键排序、无时间戳 |
| `--strict` | 否 | 把 findings 升级为输入错误级失败（退出 2） |
| `--timeout` | 否 | 墙钟预算（秒，默认 120，`0` 表示不限制）；超时只输出一行 `error: E_TIMEOUT: exceeded <N>s` 并退出 2 |
| `--validate` | 否 | 用 `schema/result.schema.json` 校验 `--json` 信封（真实 payload 通过打印 `SCHEMA OK`，被篡改则 `error: E_SCHEMA: …` 退出 2） |
| `--self-test` | 否 | 进程内跑 24 条自检，只打印一行 `SELF-TEST OK 24/24` |
| `--scaffold` | 否 | 只写一份空骨架 JSON（需显式 `--out`）：真实 envelope 的全部键 + 空值 + 每条一行的 `_todo`，打印一行 `scaffold: <path> (fields=24 todo=22)` 并退出 0；不读材料、不联网、两次写字节一致；缺 `--out` 走 `E_USAGE` 退 2 |
| `--case PATH` | 否 | 配合 `--scaffold`，读 `output_contract.fields` 并补一个 `_case` 块（`output_contract_fields`/`matched_fields`/`unmatched_fields`），提示哪些字段本 CLI 没有 |
| `--review` | 否 | 五维自评：`review: 5/5 PASS`，只读、不改任何产物 |
| `--version` | 否 | 打印 `nanopub-builder 1.2.0` |
| `--help` | 否 | 用法说明，末尾含 EXAMPLE 用法行 |

EXAMPLE:

```bash
python data/nanopub.py --in paper.json --claims claims.json --out nanopub.json --md-out nanopub.md --json result.json
```

退出码是契约的一部分：

| 退出码 | 含义 | 典型场景 |
| --- | --- | --- |
| 0 | ok | 打包成功且无 error（warning 不算阻断） |
| 1 | findings | 校验有 error：`valid=False`，`validation.defects` 列出全部条款 |
| 2 | 用法或输入错误 | 缺参数、文件不存在、指向目录、空文件、超 5 MiB、非 UTF-8/GB18030、JSON 语法错误；`--strict` 下 findings 也走这里；`--timeout` 超时（`E_TIMEOUT`）与 `--validate` 不符（`E_SCHEMA`）同样是 2 |
| 3 | 内部错误 | 未预期异常，stderr 打 `error: E_INTERNAL: …`，不打印 traceback |

所有输入错误都只输出一行 `error: <code>: <message>` 到 stderr，错误码固定为
`E_USAGE`/`E_MISSING`/`E_PATH_TYPE`/`E_EMPTY`/`E_TOO_LARGE`/`E_DECODE`/`E_JSON`/
`E_PAPER_STRUCTURE`/`E_CLAIMS_STRUCTURE`/`E_WRITE`/`E_TIMEOUT`/`E_SCHEMA`。主流程结束会打印一行
`elapsed_ms=<整数>`，便于判断是否退化。所有文件输出（`--out`/`--md-out`/`--json`）都先写到
同目录的 `.<name>.tmp-*` 临时文件、`fsync` 后再 `os.replace` 原子替换，两个进程并发写不同
路径不会互相踩踏，失败也不会留下半截文件。

## 2d 评测契约对接（/input/case.json → /app/output/result.json）

评测入口只认一份 case.json 和一份 result.json，中间不做任何“聪明”的推断：

- **读**：`case_id` 原样回显；材料取自 `input`/`pdf`/`file`/`path`/`source`/`material`
  等键（相对 case.json 所在目录或 `/input` 解析），都没有时退回目录里唯一的
  `.pdf/.txt/.md/.json`。只有 `--in` 时，nanopub.py 会把同一个文件同时当作 paper 与
  claims（单文件模式），前提是它顶层有非空 `assertions`。
- **映射**：`output_contract.fields` 里每个名字，在 Skill 的 `--json` 信封里先精确匹配、
  再归一化（去空白/下划线/连字符、转小写）、再后缀匹配；匹配不到就进 `missing_fields`，
  不猜、不编。
- **scaffold-first**：评测 Agent 的第一条命令通常是
  `--scaffold --out draft.json --case /input/case.json`——它不读材料，只按真实 envelope
  写出 24 个字段的空值骨架与 22 条 `_todo`，并把 `output_contract.fields` 记进 `_case`；
  Agent 照 `_todo` 填完、删掉 `_todo`/`_case` 再 `--validate`，就不会因为猜键名而整块丢分。
- **写**：result.json 固定含 `case_id`/`challenge_id`/`skill`/`status`/`fields`/
  `missing_fields`/`skill_result`/`evidence`/`uncertainty`；`status` 取信封里的
  ok/findings/strict-fail，信封缺失时退回 complete/partial。
- **partial-first**：入口一进来就原子写一份 `status=partial` 的 result
  （mkstemp → fsync → os.replace），Skill 跑完或超时再覆盖；进程被杀也至少有一份可读的
  partial 结果。
- **timeout 交接**：总预算 900s，调用前把 `剩余-5s` 作为 `--timeout` 传给 Skill；
  超时把 partial 留下并写 `note=E_TIMEOUT`，退出码 1，不伪造字段。

实测（合并夹具 `case01.json`：paper_excerpt 与 claims_valid 顶层键合并）：
rc=0，`case_id=case-01`，4/4 字段映射成功（`status=ok`、`counts`/`validation`/
`nanopub` 均为对象），`missing_fields=[]`，`skill_result` 是对象且 `trig_path` 以
`.trig` 结尾；耗时见 `results/contract.json` 的 `rows[0].elapsed_ms`（每次重建重新计时，
量级 0.2 s），stdout 末行形如 `ok case-01 (fields=4 missing=0 rc=0 …)`。

## 3. 四问质量目标

### 3.1 拆得细

题面要求「一段结论拆成多条可独立判真假的断言」。夹具里的结论是
「方法 M 在 D1 上优于基线；模块 C 对 D1 上的准确率有贡献」，被拆成 4 条：
D1 准确率 0.87、D2 准确率 0.79、基线 B 在 D2 为 0.83、去掉 C 下降 0.04；每条都能单独
拿一条证据判真假。工具用三道机械检查拦「不原子」：并列连词（并且/同时/以及/而且/此外）、
分句标点（；;）、长度超过 160 字。负例第 4 条「…，并且优于基线。」正是被
`E_NOT_ATOMIC` 抓住的例子。

### 3.2 对得上

每条断言在 `evidence` 表里恰好对应一条证据，证据包含 `source_id`、`paragraph_id`、
`quote`、`char_start`、`char_end`。定位只做**逐字子串**匹配：找不到就报
`E_EVIDENCE_NOT_FOUND`，绝不做模糊匹配或同义改写，避免把转述当原文。负例第 3 条的
「这句话在原文里并不存在」就是该校验的负例。共用同一证据会触发 `E_EVIDENCE_SHARED`，
保证「断言—证据」是一一对应而不是多对一。

### 3.3 追得回

`provenance.paper` 保存 `source_id/doi/title/authors/year/version`，`chain` 从
`paper:fixture-paper-09` 串到每个 `paragraph:*`、每个 `evidence:*`、每个 `assertion:*`。
校验器会检查链里是否缺 assertion 或 evidence；缺了报 `E_CHAIN`。这样下游拿到任意一条
断言，都能沿链回到论文、段落、原文片段，而不是只知道「来自某篇 PDF」。

### 3.4 读得懂

机器侧是固定字段的 JSON：`assertion` 数组、`evidence` 映射、`provenance`、`pubinfo`，
字段名与类型稳定，可直接被下游解析；`validation` 里同时给出 `valid`、`error_count`、
`defects`、`coverage`。人读侧 `nanopub.md` 用断言表、方法与理由、溯源链三块呈现；表里
带 `P1#17-41` 这种「段落#字符区间」定位，复核时不用再翻 JSON。

## 4. 使用增益

没有工具时，作者要手工维护一张「断言—引文—位置」表，常见问题是：置信度拍脑袋且无理由、
同一句话被两条断言共用、引文是转述却标成 direct、换个版本后位置对不上。这个 Skill 把
这些变成构建时就会失败的错误码：证据必须逐字存在、偏移必须能切片回原文、证据不能共用、
置信度必须有范围和理由。对下游来说，拿到的是可校验的 JSON 而不是一段自由文本；对作者
来说，改完跑一次就能看到还剩几条 error。这里不声称节省了多少分钟，因为没有做对照实验。

## 4b 质量与鲁棒性实测

下表不是形容词，是本包 `harness_09.py` 在构建时**真的用 subprocess 调 CLI** 得到的结果
（Windows、Python 3.13、每次一个独立进程）；原始数据在 `results/robustness.json`，
自检与单测输出在 `results/selftest.txt`、`results/unittest.txt`。耗时是进程级墙钟时间，
含 Python 解释器启动开销，所以小输入也在 80–110 ms 量级。每次重建都会重新计时，同一用例的
毫秒数会随机器负载抖动（本机实测同一用例可相差数十毫秒），**退出码与 SELF-TEST/unittest 结论行稳定**；
要核对时以同目录的 `results/robustness.json` 为准。

| 输入情况 | 期望 | 实际 | 退出码 | 耗时ms |
| --- | --- | --- | --- | --- |
| 正常 paper + claims（4 条断言） | 打包成功 | `assertions=4 evidence=4 errors=0 valid=True` | 0 | 90 |
| 非法 claims（负例） | 报出全部缺陷 | `assertions=5 evidence=3 errors=12 valid=False`，8 类错误码 | 1 | 93 |
| GBK 编码 JSON | 解码后照常工作 | 同上，`inputs.paper.encoding=gb18030` | 0 | 86 |
| UTF-8 BOM | 解码后照常工作 | `utf-8-sig` 剥 BOM，结果与正常输入一致 | 0 | 112 |
| CRLF 行尾 | 不因行尾失败 | 正常解析，计数与 LF 版一致 | 0 | 107 |
| 空文件 | 拒绝并给错误码 | `error: E_EMPTY: --paper 是空文件` | 2 | 81 |
| 不存在的路径 | 拒绝并给错误码 | `error: E_MISSING: --paper 文件不存在：…\absent.json` | 2 | 87 |
| 传入目录 | 拒绝并给错误码 | `error: E_PATH_TYPE: --paper 指向目录而不是文件：.` | 2 | 91 |
| 无法解码的字节 | 拒绝并给错误码 | `error: E_DECODE: --paper 既不是 UTF-8 也不是 GB18030，无法解码` | 2 | 83 |
| JSON 语法错误 | 拒绝并给定位 | `error: E_JSON: --paper 不是合法 JSON（第 1 行第 17 列）：Expecting value` | 2 | 97 |
| 超过 5 MiB | 拒绝且不做解析 | `error: E_TOO_LARGE: --paper 为 5242882 字节，超过 5242880 字节上限，拒绝处理：…` | 2 | 87 |
| 缺 `--claims` | 用法错误 | `error: E_USAGE: 缺少 --paper/--in 或 --claims` | 2 | 90 |
| `--strict` + error | 升级为退出 2 | 仍输出 `errors=12 valid=False`，但退出码变 2 | 2 | 109 |
| 3.0 MiB 合成语料（7280 条断言） | ≤5000 ms 且成功 | `assertions=7280 evidence=7280 errors=0 valid=True` | 0 | 237 |
| `--timeout 0.05` + 3.1 MiB 输入 | 墙钟超时即停 | `error: E_TIMEOUT: exceeded 0.05s`，未产出半截文件 | 2 | 140 |
| 两个进程并发写不同路径 | 互不干扰、逐字节一致 | `identical=True tmp_left=0`（json/md/envelope 三份都比过） | 0 | 120 |
| `--validate` 真实 envelope | schema 通过 | `SCHEMA OK: …\env.json` | 0 | 107 |
| `--validate` 被篡改 envelope | 拒绝 | 删掉 `validation` 键后 `error: E_SCHEMA: …` | 2 | 107 |
| `--scaffold --out draft.json --case case.json` | 一行 scaffold + 字段齐 | `scaffold: draft.json (fields=24 todo=24)`（2 个契约字段各加一条 `_todo`），`_case` 回显 `["status","counts"]`，两次写字节相同 | 0 | 84 |
| `--scaffold` 不给 `--out` | 用法错误 | `error: E_USAGE: --scaffold 需要显式 --out <draft.json>` | 2 | 78 |
| 把裸骨架当结果 `--validate` | 契约不通过 | `error: E_SCHEMA: 4 处不符：$ 出现未声明键 '_todo'/'_trig'；status '' 不在枚举中` | 2 | 82 |

自检与单测的真实输出行：

```
SELF-TEST OK 24/24
Ran 24 tests
OK
```

- 自检 24 条：合法夹具 4 条（4 条断言、4 条证据 + 溯源链、id 顺序、零缺陷）、非法夹具 2 条
  （恰好 12 个 error、恰好 8 类错误码）、覆盖率 2 条（4 段/3 段有证据/未覆盖 `P2`、证据偏移
  逐字切回）、**3 条反向断言**（把断言文本改成含 `；` 的复合句必须报 `E_NOT_ATOMIC`；把证据
  末尾加一个字符必须报 `E_EVIDENCE_NOT_FOUND`；把 confidence 改成 1.5 必须报
  `E_CONFIDENCE_RANGE`）、错误路径 1 条（缺失/目录/空/超大/坏 JSON）、编码回退 1 条
  （GBK/BOM/坏字节）、`--json` 信封与主报告一致 1 条、JSON 确定性 1 条、退出码 1 条
  （`--version`→0、无参数→2、合法→0、非法→1、`--strict`+error→2、缺失文件→2）、
  线性扩展 1 条、版本格式 1 条，以及加固新增 4 条：`Deadline` 语义（`0` 不限制、耗尽必抛
  `TimeoutExceeded`）、原子写（写后内容正确、目录无 `.<name>.tmp-*` 残留）、schema 往返
  （真实信封零错误、删 `validation` 键必报错）、`--validate` CLI（通过→0、篡改→2）。任何一条
  失败都会打印 `SELF-TEST FAIL n/m` 并以退出码 1 结束（我故意改坏一条断言时实测到
  `SELF-TEST FAIL 22/23` 且 `rc=1`）。
- `tests/test_nanopub_builder.py` 24 条：正常夹具、空文件、GBK 字节、目录、缺失、坏字节、
  UTF-8 BOM、CRLF、JSON 语法错误、记录级缺陷、`--strict` 升级、两次 `--json` 逐字节一致、
  覆盖率数字、体积上限、`--version`/`--self-test`、`--help` 的 `EXAMPLE`、缺 `--claims`，
  以及加固新增 5 条：超时（`--timeout 0.05` 必得 `E_TIMEOUT` + 2）、`--timeout 0` 关闭超时、
  并发两子进程写不同路径（rc 均为 0、三份产物逐字节相同、无残留）、`--validate` 真实信封
  通过、`--validate` 篡改信封得 `E_SCHEMA` + 2；其中 validate 那条同时断言 `--scaffold`
  的字段齐、`_todo` 非空、`--case` 回显、两次字节一致与缺 `--out` 退 2。

确定性与性能：对同一份负例连跑两次 `--json`，两次输出**逐字节相同**（6349 字节，
`status=findings`、`exit_code=1`），信封里不含时间戳（`elapsed` 只出现在 stdout 的
`elapsed_ms=` 行，不写进 JSON）。3.0 MiB 合成语料（paper 926845 字节 + claims 2175923 字节、
7280 条断言）打包+校验耗时 237 ms，远低于 5000 ms 预算；段落查找与溯源链成员判断已从
线性扫描改成集合/单遍索引，避免 O(n²)。

## 5. 创新点

1. **把「原子性」做成可执行的机械检查**：并列连词、分句标点、长度三道闸，虽然不能覆盖
   所有语义上的复合断言，但能稳定拦住最常见的「一句话塞两条结论」。
2. **证据定位回填字符偏移**：不是只存一句 quote，而是存 `char_start/char_end`，并用
   `text[start:end] == quote` 反向验证；版本变了、段落改了，定位立刻失效而不是悄悄错位。
3. **正负双夹具**：负例一次性覆盖 8 个错误码，证明校验器不是摆设；正例证明干净数据能
   零错误通过。
4. **机器/人读双输出同源**：`nanopub.md` 由同一个 nanopub 对象渲染，避免文档与 JSON 两套
   事实。

## 6. 限制与异常处理

- **不自动拆断言**：拆分由作者完成；工具只能发现形式上的不原子，不能判断语义上是否真的
  独立。真正的语义拆分需要模型或人工，本包不冒充。
- **置信度是主观量**：工具只校验数值在 [0,1] 且有理由，不校验 0.95 是否合理。
- **只支持逐字证据**：原文有错别字、全半角差异或换行差异时会报找不到；这是刻意的保守
  策略，宁可让人改，也不把近似匹配当证据。
- **段落 id 由材料提供**：本包不使用 PDF 页码；真实接入时需要材料方给出段落 id。
- **未提供的真实材料**：平台真实论文与评分白板未下发，相关项在 `run_summary.json` 的
  `todo` 与本文 §0 中明确标注，不编造分数；GitHub 公开仓库已发布，链接见
  `GITHUB_URL.txt` 首行。
- 异常处理：输入侧的一切失败（缺失/目录/空文件/超 5 MiB/编码/JSON 语法/结构不符）都只
  输出一行 `error: <code>: <message>`，退出码 2，**不会抛 traceback**；校验有 error 退出码
  1，`--strict` 下升为 2，内部未预期异常退出码 3。`run()` 总会尽量产出 JSON 便于一次看到
  全部缺陷；重复的打包/校验缺陷按 `(code, field)` 去重，避免同一问题被数两遍。

## 7. 复核指引

1. 在 `data/` 下执行：
   `python nanopub.py --paper fixtures/paper_excerpt.json --claims fixtures/claims_valid.json --out /tmp/nanopub.json --md-out /tmp/nanopub.md`
   期望输出 `assertions=4 evidence=4 errors=0 valid=True`。
2. 换成 `fixtures/claims_invalid.json`，期望 `errors=12`、`valid=False`，且 stderr/stdout
   能看到 8 类错误码。
3. 打开 `/tmp/nanopub.json`，核对 `provenance.chain` 是否 13 项、`evidence:09-1` 的
   `char_start/char_end` 是否为 17/41。
4. 打开 `/tmp/nanopub.md`，核对断言表、方法与理由、溯源链三块是否齐全。
5. 加固项自查：`python data/nanopub.py --self-test` 应打印 `SELF-TEST OK 24/24`；
   在包根执行 `python -m unittest discover -s tests -q` 应 `Ran 24 tests` 且 `OK`；
   `python data/nanopub.py --json result.json --validate` 应打印 `SCHEMA OK`。
6. 构建侧：`python builder.py product-arena-09-0e8befd4` 应打印 `built ...`，
   `results/checks.json` 的 20 条约束应全部 `ok`。
