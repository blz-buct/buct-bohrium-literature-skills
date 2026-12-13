# 提交说明（Playground / challenge `agent-6aefb2fd`）

## 提交了什么

一个可挂载的 Skill 包：`multistep-sci-analysis`。它把「多步骤科研数据分析」做成
四步确定性流水线——探索 → 分析 → 复算审计 → 装配——最终产出平台契约要求的
`/app/output/result.json`，并附带中文报告、SVG 图、逐步计算依据、清洗审计视图与自检报告。

```
/ 根目录
├── SKILL.md               # 挂载入口：路径约定、预算、非协商规则、验收清单
├── SUBMISSION.md          # 本文件
├── GITHUB_URL.txt         # 两行：仓库地址 + SKILL.md
├── README.md              # 使用说明、实测证据、负测试、限制
├── scripts/               # 四步流水线 + run_all + selftest
└── examples/              # 可端到端跑通的最小案例与负测试夹具
```

## 为什么这是一个「好任务」

- **有真实的科学工作流**：数据探索、清洗纳排、假设选择、统计检验、图表、结论与不确定度，
  每一步都有独立价值，也都能被单独评价。
- **可验证**：交付带逐步计算依据，评审可以只用产物复算，不需要相信作者。
- **有陷阱**：重复行、ND/`<x` 哨兵、超范围值、单单位列、α 与效应量、观察性数据不支持因果；
  这些陷阱会惩罚「直接跑一个 t 检验就交」的做法。
- **预算明确**：64 次请求 / 900 秒 / 16384 token，迫使方案走确定性脚本而不是多轮试错。

## 为什么这是一个「好作品」

1. **复算闭环**：`check_analysis.py` 是独立第三方视角，从 `cleaned.csv` 重算全部统计量，
   与报告、图表、claims、`result.json` 交叉对账；示例上 228 项检查 0 error。
2. **失败诚实**：`completed/partial/failed` 三态，缺字段/缺文件/自检失败都会降级并写明原因，
   负测试证明它不会「带病交付」。
3. **可移植**：只用 Python 标准库，不依赖 pandas/numpy，不写本机绝对路径；`--help`、
   参数校验、非零退出码齐备。
4. **可审计的清洗**：原始快照与纳排标记保留，重复/缺失/超范围逐行可查，计数守恒。

## 怎么复现

```bash
# 1) 端到端（示例）
python scripts/run_all.py --input examples/example_min/input --work /tmp/work --output /tmp/out

# 2) 分步执行（等价）
python scripts/explore_data.py    --input /input --work /app/work --output /app/output
python scripts/analyze.py         --input /input --work /app/work --output /app/output
python scripts/check_analysis.py  --input /input --work /app/work --output /app/output
python scripts/assemble_result.py --input /input --work /app/work --output /app/output

# 3) 全量验收（编译、端到端、金标准、9 个负测试、体积与合规）
python scripts/selftest.py
```

## 交付契约映射

`case.json` 的 `output_contract.required_fields` 优先；未声明时输出 13 个规范字段：
`case_id, status, summary, results, statistics, cleaning, evidence, figure, report,
uncertainties, method, reproduce, quality`。每个统计量带 `value / unit / reported_text /
evidence`；每条结论带 `evidence` 指向 `evidence.steps` 的具体步骤；`quality` 记录自检
通过与否，`contract` 记录契约字段/文件的填充情况。

## 验证证据（本机实测）

- `py_compile` 全部脚本通过；每个脚本 `--help` 退出 0。
- 示例四步全部退出 0；`result.json` 为 `completed`，13 个契约字段非空。
- 独立复算：t = 6.8703178514、df = 23.9019827785、p = 4.273e-07、d = 2.655175182、
  差值 95% CI = [2.4833200623, 4.6166799377]，与 `examples/example_min/expected/` 一致。
- 9 个负测试（结论与数据不符、单位错误、缺依据、方向翻转、报告篡改、删图）全部被拒绝，
  退出码 1；详见 `README.md` 的负测试表。
- 体积：文件数 / 单文件 / 总量均在限制内，无二进制、无缓存、无凭证。

## 为什么这是一个「好效果」

以 `examples/example_min`（32 行、两处理组）实测：

- 分析路径可解释：自动选择 Welch t（方差不齐、样本量不等），而不是默认套 t 检验；
  p = 4.273e-07、d = 2.655、差值 95% CI = [2.4833, 4.6167]，与金标准逐位一致。
- 复算可独立完成：`check_analysis.py` 从 `cleaned.csv` 重算 30 个统计量、7 条 claims、
  9 步证据与报告表格，228 项检查 0 error；不信任 `analysis.json`。
- 清洗可追溯：32 行 → 去 2 条重复 → 27 行进入分析，原始快照与纳排标记保留，
  计数守恒（输入行 = 清洗 + 隔离）。
- 失败会被拦住：9 个负测试（p 值篡改、单位错误、缺依据、方向翻转、报告/图表篡改、
  删图）全部 exit 1，不会带病交付。

## 已知限制

配对检验、回归、混合模型、多重比较校正、插补、复杂图型未实现；数据字段含义极度含糊时
自动选列可能偏离预期（报告会写明选择理由）。遇到不支持的设计，包会如实标记 `partial`
并说明原因，而不是给出看似完整的错误结论。

## 状态

**未提交、未 push**。仓库地址仅写在 `GITHUB_URL.txt`，未执行任何远端操作。
