# SUBMISSION — 科研写作｜专业领域中英术语库建设（C03）

包路径：`buct/round4/4ca18f1d_v2`（本机 workspace 内）
目标平台：Playground / Bohrium Skill 提交
状态：**本地构建与自测完成；未提交、未 push、未访问网络。**

## 0. 证据边界（先说明，避免误读）

- 本包的 `examples/demo` 是**自编合成演示材料**，作者、年份、出版信息均标为“合成演示”，
  不对应真实文献、实验或出版信息；它只用于证明流程可复现，不能当作真实领域案例引用。
- 官方 C03 的 `input.json` 与真实来源卡不在本地，本包**没有**用官方数据复跑；
  正式提交前必须把 `examples/demo` 替换为公开 C03 输入，再执行同一套命令。
- 下面所有命令与输出都是本机实际执行结果；没有为了让结果好看而修改检查器或伪造计数。

## 1. 好任务：为什么值得做

### 1.1 任务来源

12 月赛写作题 C03：给定一批专业材料（题面示例为氮气吸附 / 多孔碳材料），要求建立
可回查的中英术语库，维护旧表，标出未确认项，并交付可复核的证据链。平台同时要求
提交 Skill 包、术语表、待补证表、逐条证据、公开建表任务与 `input.json`、运行记录。

### 1.2 真实痛点

这不是“让模型列几个术语”的题。真正难的是：

1. **术语不是翻译**：`孔容` 对应 `pore volume`，不是 `pore size`；`孔径` 与 `孔径分布`
   是两个概念；一个英文可能对应多个中文词形（`孔容` / `孔体积`）。
2. **证据必须逐字回查**：术语表里的每条定义都要能回到来源原句；不能用“模型记忆”或
   “看起来合理”替代原文。
3. **旧表维护比新建更容易出错**：重复词形要合并、旧英文错配要标记、旧字段缺限定语要补齐，
   但不能静默删除、静默覆盖，也不能把“数量补齐”当成完成。
4. **未确认项必须保留**：只有中文没有英文、只有配对没有定义、旧表与材料冲突，都要进入
   `pending` 并写原因，而不是被删掉或猜一个答案。

本题的评分点（任务定义、作品结构、实际效果）正好对应这三层：概念对应、逐字证据、可维护交付。

### 1.3 输入、输出与边界

| 项目 | 内容 |
|---|---|
| 输入 | `/input/case.json` + `task.md` + `brief.json` + `sources.json` + 来源卡 + 旧表/旧证据/变更请求（可选） |
| 输出 | `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`、`result.json` |
| 覆盖 | 给定离线材料范围内的中英术语抽取、旧表对账、证据锚点、变更记录、待补证 |
| 不做 | 不联网检索；不把中文自行翻译成英文；不判断学术上绝对正确；不覆盖未命中的旧值；不处理材料外主题 |
| 预算 | 64 次请求 / 900 秒 / 16384 token；脚本只用 Python 标准库，不发网络请求 |

### 1.4 难点拆解

- **候选与证据分离**：候选可以来自 `brief.concepts` 或正文配对，但只有“同一句/同一行
  中英共现 + 可引用含义”的候选才能进 `terms`。
- **定义边界**：`definition` / `usage_boundary` 必须是 evidence 的逐字子串；没有边界句时
  只能用固定说明，不能自行补写“适用于所有多孔材料”这类扩大。
- **旧表状态机**：保留、合并、更新、标记错配、待补证、拒绝，每条都要有去向和 before/after。
- **可复核性**：检查器重新加载来源、重算 `quote` 位置，不信任构建器写出的 `location`。

## 2. 好作品：交付物结构

### 2.1 文件树

```text
4ca18f1d_v2/
├── SKILL.md
├── SUBMISSION.md
├── GITHUB_URL.txt
├── README.md
├── references/
│   └── termbank-rules.md
├── examples/
│   ├── README.md
│   ├── demo/
│   │   ├── case.json
│   │   ├── task.md
│   │   ├── brief.json
│   │   ├── sources.json
│   │   ├── existing-library.json
│   │   ├── existing-evidence.json
│   │   ├── change-requests.json
│   │   └── source-cards/
│   │       ├── S-001.md
│   │       └── S-002.md
│   └── expected/
│       ├── terms.json
│       ├── pending.json
│       ├── sources.json
│       ├── evidence.json
│       ├── changes.json
│       ├── run-log.json
│       ├── summary.md
│       └── result.json
└── scripts/
    ├── termbank_lib.py
    ├── build_terms.py
    ├── check_terms.py
    └── assemble_result.py
```

### 2.2 脚本职责

| 脚本 | 职责 | 关键行为 |
|---|---|---|
| `scripts/termbank_lib.py` | 共享库 | 路径安全解析、UTF-8 读取、表格/正文/列表抽取、quote 定位、行号计算、术语与证据校验 |
| `scripts/build_terms.py` | 构建 | 读入口与材料；抽候选；旧表对账；应用变更请求；写七件套；自检 quote；失败非零 |
| `scripts/check_terms.py` | 独立检查 | 重新加载来源；逐条重算 evidence quote；校验 term/pending/changes/result 关联、计数、凭证样式 |
| `scripts/assemble_result.py` | 组装 | 先做无 result 校验，拒绝坏包；写 `result.json`；再做带 result 的完整校验 |

### 2.3 关键机制

1. **逐字证据**
   - 每条 evidence 都有 `file`、`quote`、`location`、`line_start`、`line_end`、`read_scope`、`kind`；
   - `build_terms.py` 写盘前用 `find` 做一次自检，找不到就 `exit 1`；
   - `check_terms.py` 不相信构建器，按 `file` 重新读原文再 `find`，篡改 quote 会被拒。

2. **概念对应**
   - 术语的 `zh` 与 `en` 必须同时出现在同一条 evidence 的 quote 中（英文大小写不敏感）；
   - 只有 `brief.concepts` 点名、但材料没有英文配对的词，进入 `pending` 的
     `no_english_pair` / `source_missing`，不自行翻译；
   - 旧表 `zh` 相同但 `en` 不同 → `concept_mismatch`，同时写 `changes.flag_mismatch`。

3. **定义与边界**
   - `definition` / `usage_boundary` 优先从证据中的“是/指/定义为/表示”结构抽取；
   - 写盘前要求它们是某条 evidence 的逐字子串；找不到就使用固定边界说明或进入 pending；
   - 旧字段只有在证据支持时才自动修订，否则保留旧值并写 pending / rejected。

4. **旧表维护**
   - 稳定 ID：旧条目沿用 `T-OLD-*`，新条目按 `id_prefix` 递增；
   - 合并只由显式 `merge` 请求触发，合并后旧 ID 写入 `old_ids`，不删除历史；
   - `update` 的 after 必须能在该术语证据中找到（`aliases` 除外）；
   - 每条变更都有 `before` / `after` / `reason` / `source` / `status` / `request_id`。

5. **确定性与安全**
   - 纯标准库；不联网；不写材料文件；不读取 `case.json` 目录外的路径；
   - 文件按 UTF-8 读写；JSON 键排序稳定；`run_id` 只由 `case_id + 来源卡 sha256` 决定；
   - 检查器扫描 API key / token / password 样式字符串，防止把凭证写进提交包。

6. **平台契约**
   - `SKILL.md` 写明挂载：`/skills/termbank-builder/`、`/app/submission/SKILL.md`、
     `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output/result.json`；
   - 预算 64 请求 / 900 秒 / 16384 token；
   - 推荐在 `/app/work` 构建，`result.json` 复制到 `/app/output/`。

### 2.4 规范与复用

`references/termbank-rules.md` 固定了字段语义、概念/词形/证据三层、候选抽取、定义边界、
旧表状态机、pending reason 表、质量清单和退出码。换领域时只改 `domain`、`subfield`、
`id_prefix` 和 `brief` 的概念范围；脚本不绑定材料科学。

## 3. 好效果：实际跑过的命令与数字

### 3.1 验收清单

| 验收项 | 命令 | 结果 |
|---|---|---|
| Python 语法 | `python -m py_compile scripts/*.py` | exit 0，4 个文件全部通过 |
| 构建 | `build_terms.py --case ... --out ...` | exit 0，`terms=6 pending=2 evidence=10 changes=8 sources=2` |
| 独立检查 | `check_terms.py --case ... --out ...` | exit 0，`verified=6`，`target 6/6 met=True`，`result: PASS` |
| 组装 | `assemble_result.py --case ... --out ...` | exit 0，`status=partial`，写 `result.json` |
| 带 result 复检 | `check_terms.py --case ... --out ... --result` | exit 0 |
| 期望产物对照 | SHA256 对比 8 个产物 | `expected: byte-identical (8/8)` |
| 负测试 | 篡改 `EV-001.quote` 后跑 check | `result: FAIL`，`negative_exit=1` |
| 凭证/二进制 | 文件扫描 | 无凭证、无二进制；见 3.6 文件树与字节 |

### 3.2 端到端命令

本机实际执行（PowerShell；包根为 `...\4ca18f1d_v2`，临时目录在 `%TEMP%`）：

```powershell
$demo = Join-Path $env:TEMP 'termbank_demo_v2_verify'
Remove-Item -LiteralPath $demo -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $demo | Out-Null
Copy-Item -Path .\examples\demo\* -Destination $demo -Recurse
python scripts\build_terms.py --case (Join-Path $demo 'case.json') --out (Join-Path $demo 'out')
python scripts\check_terms.py --case (Join-Path $demo 'case.json') --out (Join-Path $demo 'out')
python scripts\assemble_result.py --case (Join-Path $demo 'case.json') --out (Join-Path $demo 'out')
python scripts\check_terms.py --case (Join-Path $demo 'case.json') --out (Join-Path $demo 'out') --result
```

实际输出：

```text
build: terms=6 pending=2 evidence=10 changes=8 sources=2
build_exit=0
check: terms=6 pending=2 evidence=10 changes=8 sources=2 verified=6
target: 6/6 met=True
result: PASS
check_exit=0
assemble: status=partial terms=6 pending=2 evidence=10 changes=8 sources=2
assemble_exit=0
check: terms=6 pending=2 evidence=10 changes=8 sources=2 verified=6
target: 6/6 met=True
result: PASS
final_check_exit=0
```

### 3.3 期望产物对照

`examples/expected/` 是同一输入的真实运行结果，8 个文件与重新构建的结果逐字节一致：

```text
expected: byte-identical (8/8)
```

对照方式（本机用 SHA256；Linux 可用 `cmp`）：

```powershell
$names = @('terms.json','pending.json','sources.json','evidence.json',
           'changes.json','run-log.json','summary.md','result.json')
foreach ($n in $names) {
  $a = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $demo ('out\' + $n))).Hash
  $b = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path (Get-Location) ('examples\expected\' + $n))).Hash
  if ($a -ne $b) { throw "mismatch: $n" }
}
```

### 3.4 负测试证据

将 `evidence.json` 的第一条 quote 从原文改为 `__TAMPERED_QUOTE__`，再跑检查：

```text
tampered: EV-001 quote -> __TAMPERED_QUOTE__
check: terms=6 pending=2 evidence=10 changes=8 sources=2 verified=6
target: 6/6 met=True
result: FAIL
ERR: evidence EV-001 quote not found verbatim in source-cards/S-001.md: __TAMPERED_QUOTE__
negative_exit=1
```

关键点：计数和 target 仍然“正常”，但检查器没有放过；退出码是 1，不是 0。
构建侧同样有自检：`build_terms.py` 在写盘前会先确认每条 quote 能在原文中找到。

### 3.5 数字汇总

| 指标 | 数值 |
|---|---:|
| 术语 `terms.json` | 6 |
| 待补证 `pending.json` | 2（`definition_missing` 1，`concept_mismatch` 1） |
| 证据 `evidence.json` | 10 |
| 变更 `changes.json` | 8（merge 1 / update 2 / flag_mismatch 1 / add 4） |
| 来源 `sources.json` | 2（按文件去重） |
| `target_count` | 6 / 达到 6 |
| `result.status` | `partial`（有 pending，不掩盖） |
| 运行日志步数 | 25 |
| 脚本 | 4 个 Python 文件，纯标准库 |
| 预算 | 64 请求 / 900 秒 / 16384 token |

### 3.6 文件树与字节

实际统计（`Get-ChildItem -Recurse -File`）：**27 个文件，180,742 字节，单文件最大 53,414 字节**。
无二进制、无凭证；总大小远低于 2MB，单文件远低于 500KB。

```text
examples\demo\brief.json                          991
examples\demo\case.json                           381
examples\demo\change-requests.json                832
examples\demo\existing-evidence.json              896
examples\demo\existing-library.json               880
examples\demo\source-cards\S-001.md              1055
examples\demo\source-cards\S-002.md              1207
examples\demo\sources.json                        882
examples\demo\task.md                             475
examples\README.md                               4683
examples\expected\changes.json                   3901
examples\expected\evidence.json                  4808
examples\expected\pending.json                   1169
examples\expected\result.json                    3772
examples\expected\run-log.json                   4382
examples\expected\sources.json                   1075
examples\expected\summary.md                     2041
examples\expected\terms.json                     2719
examples\README.md                               4683
GITHUB_URL.txt                                     68
README.md                                        3553
references\termbank-rules.md                    10789
scripts\assemble_result.py                       4916
scripts\build_terms.py                         53414
scripts\check_terms.py                           2974
scripts\termbank_lib.py                        41252
SKILL.md                                        12798
SUBMISSION.md                                  14829
```

### 3.7 已知限制

- **没有官方 C03 真实数据**：demo 是合成的，只证明流程；真实领域覆盖度未验证。
- **规则式抽取**：表格/正文/列表的规则覆盖常见写法，但复杂排版、跨句指代、英文缩写歧义
  仍可能需要人工复核；`verified` 只表示“在给定材料中逐字核对通过”。
- **中英一对多**：只做到“同一句/行共现 + 显式 merge”；没有做大规模词向量或外部词典消歧。
- **旧表字段变更**：只有能逐字回源的 after 才自动应用；更复杂的语义修订需要显式
  `change-requests.json`，脚本不会替领域专家做判断。
- **语言对**：当前实现以中英为硬约束；换其他语言对需要同时改抽取、规范化和检查逻辑。
- **平台规模**：本机只跑了 2 张来源卡、6 条术语；没有在 40 步 / 20 分钟限制下跑大规模真实案例。

### 3.8 提交状态

- 未执行 `git add` / `git commit` / `git push`；
- 未访问网络，未调用任何外部 API；
- 未修改 `buct/round4/4ca18f1d`（旧包）及该目录以外的文件；
- 本包可直接作为 `4ca18f1d_v2` 提交目录，替换真实 `input.json` 后重跑即可。
