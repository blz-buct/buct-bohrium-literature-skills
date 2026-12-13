---
name: multistep-sci-analysis
description: 多步骤科研数据分析 Agent 的可复现 Skill 包：读取 case.json/task.md 指定的数据，完成数据探索、清洗、统计检验、图表与中文报告，并输出带逐步计算依据的 result.json。每一步数字都能由 cleaned.csv 与 evidence.steps 独立复算，检查不通过时如实降级。
---

# multistep-sci-analysis

一个面向「多步骤科研数据分析」挑战（challenge `agent-6aefb2fd`）的提交包。它把
一次数据分析拆成四个可单独运行、可单独审计的步骤：

```
explore_data.py  ->  analyze.py  ->  check_analysis.py  ->  assemble_result.py
```

设计原则只有一条：**结果里的每个数字都必须能从产物复算出来**。检查器不信任分析器，
它从 `cleaned.csv` 重新算一遍全部统计量，并把结论、单位、图表、报告逐项对上。

## 挂载与路径约定

| 位置 | 约定 |
|---|---|
| 本包挂载目录 | `/skills/multistep-sci-analysis/` |
| 平台提交入口 | `/app/submission/SKILL.md`（即本文件） |
| 运行输入 | `/input/case.json`（数据路径、输出契约、字典）与 `/input/task.md`（题面） |
| 工作区 | `/app/work`（中间产物 `explore.json`、`explore.md`、`analysis_plan.json`） |
| 交付目录 | `/app/output`（`result.json` 及全部佐证文件） |

`case.json` 的 `data_path` 可以是绝对路径、相对 `/input` 的路径，或 `/input` 内任意文件；
`task.md` 只用于理解题意，所有代码不得依赖其中未结构化的描述来编造数字。

### 输入契约（读取字段，缺省时按括号内回退）

- `case_id` / `id`：案例 id。
- `challenge_id`：挑战 id（缺失时回退 `case_id`）。
- `data_path` 或 `data_file` / `data` / `dataset`：数据文件（回退：在 `/input` 下找唯一 CSV/TSV/JSON/SQLite）。
- `field_dictionary`：可选数据字典（列名 → 含义、单位、范围、角色）。
- `output_contract`：可选输出契约，`required_fields` 与 `required_files` 以此为准。
- `params`：可选参数（`alpha`、`group_column`、`value_column`、`outliers`、`test` 等）。

### 输出契约（`/app/output/`）

| 文件 | 内容 |
|---|---|
| `result.json` | **主交付**。字段按 `case.json` 的 `required_fields`；无契约时为 13 个规范字段（见下） |
| `report.md` | 中文分析报告：方法、描述统计表、检验、图、结论、不确定性、复现说明 |
| `figure.svg` | 纯文本 SVG 图（箱线图/散点/柱状/直方），不引入二进制 |
| `evidence.json` | 逐步计算依据：每步的输入、参数、输出、复算方法、可执行片段 |
| `figure_spec.json` | 图的取数规格与箱线统计，供检查器重算 |
| `cleaned.csv` / `raw_snapshot.csv` | 清洗后数据与纳排审计视图（含 `_qc_status` 等元列） |
| `field_dictionary.csv` | 从数据推断/读入的字段字典 |
| `analysis.json` | 分析计划、描述统计、检验结果、claims 的结构化记录 |
| `quality.json` / `manifest.json` | 自检结果与交付物清单（字节数、sha256） |

`result.json` 的规范字段：

```
case_id, status, summary, results, statistics, cleaning,
evidence, figure, report, uncertainties, method, reproduce, quality
```

`status` ∈ `completed` / `partial` / `failed`：

- `completed`：推断检验有结果、自检通过、契约字段无空缺、契约文件齐全。
- `partial`：有分析结果，但自检未通过 / 缺字段 / 缺文件 / 样本不足以推断。
- `failed`：没有可报告的统计结果（输入不可读、无可用数值列等）。

## 预算

平台对本题的硬预算，任何步骤都必须守住：

| 资源 | 上限 | 本包的做法 |
|---|---|---|
| 模型请求 | 64 次 | 全部脚本纯确定性，不调用任何模型；本 Skill 只消耗宿主 Agent 的少量工具轮次 |
| 运行时间 | 900 秒 | 示例 32 行 < 1 秒；万行级 CSV 的纯标准库实现仍在秒级 |
| Token | 16384 | 输出证据分级：result.json 精简，细节放 evidence.json / report.md |

## 非协商规则

1. **只用标准库**。`json`、`csv`、`math`、`statistics`、`sqlite3`、`re`、`xml`、`hashlib`
   等；`pandas`/`numpy` 不作为依赖（本机探测到也不使用，保证任何容器可跑）。
2. **输入只读**。只读 `/input`；一切写操作在 `/app/work` 与 `/app/output`。
3. **不修改原始数据**。清洗只做纳排与标记（`_used_in_analysis`），原始行完整保存在
   `raw_snapshot.csv`。
4. **数字可复算**。每个统计量在 `statistics` 里带 `reported_text`、`unit`、`evidence`；
   `evidence.steps` 写清输入行/列、参数、输出与复算方式。
5. **单位必须声明**。数值列若数据字典或列名给出单位，所有带单位统计量必须带该单位；
   无量纲量（t、p、df、d、r、η² 等）单位为空字符串。
6. **不夸大、不因果**。观察性数据只写相关与差异，不写因果；p ≥ α 时不得写成「显著」。
7. **失败要说出来**。任何一步失败：非零退出、`status` 降级、`errors`/`warnings` 写明
   原因；不得用占位符或猜测值填满契约字段。
8. **不联网、不写凭证、不放二进制**。包内只有文本文件。
9. **α 不调**。默认 0.05，可用 `--alpha` 显式指定；不得为得到显著结论而改 α 或删样本。

## 失败诚实规则

- `check_analysis.py` 报错时，流水线不得继续生成「完成」态：`assemble_result.py` 会把
  `status` 降为 `partial` 并以非零退出（除非显式 `--allow-partial`，仅用于演练）。
- 样本量不足（每组 < 3）、方差齐性检验失败且无法选择检验、数据无可解析数值列时：
  写明 `partial`/`failed` 与原因，不产出伪检验。
- 题目要求的产物无法生成（如图表数据不足）时：`figure` 置空并在 `limitations` 说明，
  不伪造一张图。
- 模型或宿主无法读取 `/input` 时：立即以非零退出并说明路径，不尝试猜测数据。

## 快速开始（示例）

```bash
python scripts/explore_data.py    --input examples/example_min/input --work /tmp/work --output /tmp/out
python scripts/analyze.py         --input examples/example_min/input --work /tmp/work --output /tmp/out
python scripts/check_analysis.py  --input examples/example_min/input --work /tmp/work --output /tmp/out
python scripts/assemble_result.py --input examples/example_min/input --work /tmp/work --output /tmp/out
# 或一步到位
python scripts/run_all.py --input examples/example_min/input --work /tmp/work --output /tmp/out
# 验收自测（临时目录中跑完全部正/负测试）
python scripts/selftest.py
```

## 交付验收清单

- [ ] `python -m py_compile scripts/*.py` 全部通过；每个脚本 `--help` 退出 0。
- [ ] 示例端到端四步均退出 0，`result.json` 为 `completed` 且契约字段非空。
- [ ] `check_analysis.py` 独立重算全部统计量通过（0 error），`quality.json.status == "passed"`。
- [ ] `report.md` 的表格数字与 `cleaned.csv` 重算一致；claim 文本逐字存在。
- [ ] `figure.svg` 是合法 XML，箱线统计与数据一致。
- [ ] `evidence.steps` ≥ 3，每步含 id/action/inputs/params/output/recompute。
- [ ] 9 个负测试全部被拒绝（退出码 1），证据见 `README.md`。
- [ ] 包 ≤ 50 文件、单文件 ≤ 500 KB、总量 ≤ 2 MB，无二进制、无缓存、无凭证。
- [ ] 未提交、未推送；`GITHUB_URL.txt` 只声明两行。

## 变更记录

- 1.0.0：首版。四步流水线、9 个负测试、示例与验收自测。
