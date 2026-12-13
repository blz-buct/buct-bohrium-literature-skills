# Playground 提交包：多步骤科研数据分析 Agent（`agent-6aefb2fd`）

这是一个**平台可挂载的 Skill 包**：把一次科研数据分析做成可复现的四步流水线，
每一步的产物都能被下一步和检查器独立复算。包内没有二进制、没有缓存、没有凭证，
所有数值计算只用 Python 标准库。

- 挑战：`agent-6aefb2fd`（多步骤科研数据分析，需给出结果并保留计算依据）
- 挂载：`/skills/multistep-sci-analysis/`
- 输入：`/input/case.json`、`/input/task.md`
- 工作区：`/app/work`；交付：`/app/output/result.json`
- 预算：64 次模型请求 / 900 秒 / 16384 token（脚本本身不调用模型，确定性执行）

## 包结构（文件字节数）

```
| path | bytes |
|---|---:|
| GITHUB_URL.txt | 68 |
| README.md | 11383 |
| SKILL.md | 7687 |
| SUBMISSION.md | 4482 |
| examples/example_min/expected/answers.md | 1491 |
| examples/example_min/expected/result_expected.json | 1581 |
| examples/example_min/input/case.json | 1541 |
| examples/example_min/input/data/assay.csv | 883 |
| examples/example_min/input/task.md | 971 |
| examples/negative/make_bad_case.py | 7766 |
| scripts/analyze.py | 82642 |
| scripts/assemble_result.py | 17970 |
| scripts/check_analysis.py | 45281 |
| scripts/common.py | 42518 |
| scripts/explore_data.py | 20046 |
| scripts/run_all.py | 2883 |
| scripts/selftest.py | 15215 |
| **total (17 files)** | **264408** |
```

## 四个脚本各自做什么

**`scripts/explore_data.py`** —— 探索与快照。定位 `case.json` 声明的数据（CSV/TSV/JSON/SQLite），
探测分隔符与编码，建立字段字典（列名里的单位如 `activity (U/mL)` 会被识别，缺单位时只告警
不臆造），统计缺失/哨兵值/完全重复行/数值分布，并写出后续所有步骤的唯一事实来源：
`raw_snapshot.csv`（原始行 + `_row_id`）、`field_dictionary.csv`、`work/explore.json`
与 `output/explore.md`。它不改动任何数据，只读。

**`scripts/analyze.py`** —— 分析。读取探索结果，按题面/参数选择分组列与数值列（显式参数
优先，其次数据字典的 `role`，最后自动打分），执行确定性清洗：整行去重、缺失/哨兵/不可解析
剔除、按字典范围剔除、IQR 离群点只标记不删除；随后做描述统计（n/mean/sd/se/median/q1/q3/
min/max/偏度/峰度/95% CI）、Welch t 检验（两组）或单因素 ANOVA（多组）或相关/卡方（按数据
形态自动选择），给出效应量（Cohen's d / Hedges' g / η² / ω² / Cramér's V / r²）、α=0.05 的
决策与不确定度说明；生成 `cleaned.csv`（含纳排审计列）、`analysis.json`（计划、统计量、
claims 与结论编号）、`evidence.json`（逐步计算依据）、纯文本 `figure.svg`、`figure_spec.json`
和 `report.md`。

**`scripts/check_analysis.py`** —— 复算与审计（本包的「第二双眼睛」）。它不信任
`analysis.json`，而是从 `cleaned.csv` 的 `_used_in_analysis=true` 行重新算一遍：每个统计量
比对数值（相对容差 1e-6）、单位、四舍五入保真；每条 claim 比对 p 值、方向、效应量、清洗
计数与 evidence 引用；清洗计数与 `raw_snapshot.csv` 的重复行重新对账；`report.md` 的表格
逐格重算，claim 文本必须逐字存在；`figure.svg` 必须是合法 XML 且箱线统计一致；若
`result.json` 已存在，再按契约逐字段审计（含「summary 与 p 值矛盾」这类结论性错误）。
结果写 `quality.json`，有 error 时退出码 1。

**`scripts/assemble_result.py`** —— 装配。把分析、证据、图、报告组装成契约要求的
`result.json`：`status`（completed/partial/failed）、`summary`（含均值、检验量、df、p、
差值 95% CI、效应量、清洗行数）、`results.primary`、全部 `statistics`、`claims`、`cleaning`、
`evidence`、`figure`、`report`、`uncertainties`、`method`、`reproduce`、`quality` 与 `contract`。
缺失字段/文件会写入 `contract.unfilled_fields`/`missing_files` 并降级 `status`，绝不用
占位符填充；同时写 `manifest.json`（文件清单 + 字节数 + sha256）。`completed` 退出 0，
`partial`/`failed` 退出 1（除非显式 `--allow-partial`/`--allow-failed`，仅用于演练）。

另有两个辅助脚本：`scripts/run_all.py`（按顺序跑四步，首错即停）与 `scripts/selftest.py`
（验收自测：编译、端到端、金标准比对、9 个负测试、体积/二进制/绝对路径检查，全在临时目录）。

## 端到端运行与实测结果

示例：`examples/example_min/`（32 行酶活测定数据，Control vs Inhibitor，含重复行、ND/`<x`
哨兵值与一个超范围值）。命令（在包根目录执行）：

```bash
python scripts/explore_data.py    --input examples/example_min/input --work /tmp/work --output /tmp/out
python scripts/analyze.py         --input examples/example_min/input --work /tmp/work --output /tmp/out
python scripts/check_analysis.py  --input examples/example_min/input --work /tmp/work --output /tmp/out
python scripts/assemble_result.py --input examples/example_min/input --work /tmp/work --output /tmp/out
```

实测输出（原样）：

```text
### explore_data.py (exit 0)
  warning: replicate is numeric but has no unit; results are reported as unitless
explore: case=example-enzyme-assay source=data\assay.csv rows=32 cols=5 duplicates=2 missing_cells=2
explore: snapshot=raw_snapshot.csv dictionary=field_dictionary.csv

### analyze.py (exit 0)
analyze: case=example-enzyme-assay rows_loaded=32 duplicates=2 analyzed=27
analyze: test=welch_t p=4.273e-07 decision=reject_h0
analyze: wrote cleaned.csv analysis.json evidence.json figure.svg figure_spec.json report.md
  uncertainty: IQR 离群点仅标记未剔除（--outlier flag），保留在分析中。

### check_analysis.py (exit 0)
check_analysis: 121 checks, 0 errors, 0 warnings; statistics=30 claims=7
check_analysis: PASS

### assemble_result.py (exit 0)
assemble: case=example-enzyme-assay status=completed fields=13 files=10
assemble: result.json -> /tmp/out/result.json
```

装配完成后再跑一次检查器（此时会把 `result.json` 也纳入审计）：

```text
check_analysis: 228 checks, 0 errors, 0 warnings; statistics=30 claims=7
check_analysis: PASS
```

`result.json` 的关键数字与独立复算（`examples/example_min/expected/answers.md`）：

| 项目 | 值 |
|---|---|
| Control / Inhibitor n | 15 / 12 |
| 均值 | 41.9666666667 / 38.4166666667 |
| 均值差（95% CI） | 3.55 U/mL（[2.4833200623, 4.6166799377]） |
| Welch t / df | 6.8703178514 / 23.9019827785 |
| p | 4.273e-07 |
| Cohen's d / Hedges' g | 2.655175182 / 2.574715328（large） |
| 清洗 | 载入 32、重复 2、缺失 2、超范围 1、进入分析 27 |

`scripts/selftest.py` 会把上面每个值按相对容差 1e-6 与 `expected/result_expected.json`
逐项比对，并断言 `status=completed`、契约 13 个字段非空、`quality.status=passed`、
`contract.unfilled_fields=[]`。

## 负测试证据（结论与数据不符 / 缺依据 / 单位错误）

负测试夹具是 `examples/negative/make_bad_case.py`：它把一份通过的交付拷出来，注入一种
缺陷，检查器必须拒绝（退出码 1）。实测（`python scripts/selftest.py` 中自动执行）：

| 注入的缺陷 | 预期判据 | 实测 `check_analysis.py` | 实测 `assemble_result.py` |
|---|---|---|---|
| `p_value_mismatch`：result.statistics 的 p 改成 0.2（数据仍是 4.273e-07） | E_STAT_VALUE / E_CLAIM_P | exit 1 | — |
| `wrong_unit`：描述统计均值单位改成 `mg`（案例声明 U/mL） | E_UNIT | exit 1 | — |
| `missing_evidence`：删掉 result.evidence | E_MISSING_FIELD / E_EVIDENCE | exit 1 | — |
| `direction_flip`：claim C2 文本「高」改「低」，数字不动 | E_CLAIM_DIRECTION_TEXT | exit 1 | — |
| `inconsistent_claim`：claim C1 的 p 改成 0.9，statistics 不变 | E_CLAIM_P | exit 1 | — |
| `summary_contradiction`：summary 写「差异不显著」（p < α） | E_SUMMARY_CONTRADICTION | exit 1 | — |
| `report_mean`：report.md 表格 Control 均值 41.9667 → 45.0000 | E_REPORT_TABLE | exit 1 | — |
| `report_missing_claim`：删掉 report.md 的方向结论句 | E_REPORT_CLAIM | exit 1 | — |
| `missing_figure`：删除 figure.svg | E_FIGURE + 契约缺文件 | exit 1 | exit 1（status=partial） |

单位错误那次的原文证据：

```text
mutation=wrong_unit expected_verdict=E_UNIT
applied: descriptive mean unit := 'mg' (case declares U/mL)
check_analysis: 228 checks, 1 errors, 0 warnings; statistics=30 claims=7
  error E_UNIT: stored unit='mg' expected unit='U/mL'
check_analysis: FAIL (quality.json written)
exit=1
```

删除图的交付被装配器拒绝：

```text
assemble: case=example-enzyme-assay status=partial fields=13 files=10
  warning: contract files missing: figure.svg
```

## 计算依据怎么用

`result.json` 的每个统计量形如：

```json
{"id": "I1.p_value", "name": "p_value", "kind": "inference", "value": 4.273e-07,
 "unit": "", "reported_text": "4.273e-07", "evidence": ["S5"]}
```

顺 `evidence` 找到 `evidence.steps` 里的一步，例如 S5 给出：输入文件与筛选条件
（`_used_in_analysis=true`、分组列取值）、参数（`alpha=0.05`、Welch 方差校正）、
输出（t、df、p、CI）与复算方式（含可直接执行的代码片段）。因此第三方只需要
`cleaned.csv` + `evidence.json` 就能重放全部结论，不需要读本包源码。

## 已知限制

1. **支持的统计设计**：两组 Welch t、多组单因素 ANOVA、Pearson/Spearman 相关、
   列联表卡方。配对检验、回归、混合模型、多重比较校正未实现——遇到这类题面应如实
   标记为不适用，而不是硬套 t 检验。
2. **自动选列是启发式**：显式 `params.group_column/value_column` 或数据字典 `role`
   优先；都没有时按列名/数值性/取值个数打分。字段含义含糊时可能选错，报告会把选择
   理由写进 `selection.*.reason`，检查器会核对所选列确有数据。
3. **单位识别靠列名/字典**：列名不含单位且字典未给单位时按无量纲处理并告警，
   不会猜测单位。
4. **缺失机制**：按行剔除（complete-case），不做插补；因此 `n` 是实际进入分析的行数，
   与原始行数的差额在 `cleaning.counts` 与 `raw_snapshot.csv` 中完全可追溯。
5. **多重检验**：一次运行只做一组主检验；`secondary` 里的附加检验不校正，报告中
   明确标注为探索性。
6. **数据规模**：纯标准库实现，万行级 CSV 在秒级；十万行以上会明显变慢，但仍远低于
   900 秒预算。
7. **图表**：只输出 SVG（无 PNG 二进制）；复杂图型（热力图、生存曲线）未实现。

## 体积与合规

- 文件数、单文件大小、总量由 `scripts/selftest.py` 自动断言（≤ 50 文件、≤ 500 KB/文件、
  ≤ 2 MB 总量），并检查无二进制扩展名、无本机绝对路径；实测结果见上方包结构。
- 无缓存、无 `.pyc`、无凭证、无网络访问；`GITHUB_URL.txt` 仅两行（仓库地址 + `SKILL.md`）。

## 声明

本包**未提交、未推送**到任何远端仓库；仅在本机构建与验证。
