# SUBMISSION — 统计分析与解读（challenge-c0e1e220）

> 本包只做本地构建：**未提交、未 push**。`GITHUB_URL.txt` 指向团队仓库
> https://github.com/blz-buct/buct-bohrium-literature-skills ，入口文件 `SKILL.md`。

## 好任务：为什么这个问题值得做

平台给出的三个固定科研案例都要求"先做假设检验、再选统计方法、给出效应量与
置信区间、把结论建立在可核验的证据上"。这类任务真正的难点不是跑出一个 p 值，
而是：

1. **方法选择有依据**——同一组数据，正态/方差不齐/样本量小时应换检验；
2. **数字可复核**——p 值、效应量、置信区间必须能从记录下来的统计量重算；
3. **失败要承认**——样本量不足、数据缺失、假设不满足时应报告 blocked 或
   limitation，而不是硬凑一个"显著"结论；
4. **解释不过度**——不把"未拒绝 H0"说成"两组相同"，不把相关说成因果。

这正是当前 LLM 直接写分析最容易出错、也最难被审稿人信任的环节，因此值得把
"方法选择 → 证据链 → 独立验证"做成可复用的 Skill。

## 好作品：我们交付了什么

- **五段式流水线**（`scripts/`）：`explore_data` → `choose_test` →
  `run_test` → `check_analysis` → `assemble_result`，每步单一职责、
  支持 `--help`、参数校验、失败非零退出，默认路径即平台契约
  （`/input`、`/app/work`、`/app/output`）。
- **纯标准库统计引擎**（`scripts/stats_core.py`，约 1300 行）：正态/t/F/χ²
  分布、Shapiro 系列的正态性检验（D'Agostino-Pearson）、Levene、
  Welch/Student t、配对 t、Mann-Whitney、Wilcoxon 符号秩、单因素/Welch
  ANOVA、Kruskal-Wallis、Pearson/Spearman、χ²/Fisher、Holm 校正、
  Cohen d / dz / rank-biserial / Cramér's V / odds ratio 及其区间
  （解析或 bootstrap）。scipy/numpy 若存在只用于报告 backend，不参与结论。
- **假设门控的方法选择**（`scripts/design.py`）：正态性、方差齐性、期望
  频数、配对差值、最小样本量逐项判定并写入 `plan.json`；请求的方法与门控
  冲突时记录 override；`force_method` 记录 violation，`--strict` 拒绝执行。
- **独立验证器**（`scripts/check_analysis.py`）：用"统计量 + df"重算
  t/F/χ² 的 p 值，检查决策与 p 一致、Holm 校正一致、CI 覆盖估计值、结论
  点名实际检验与效应量、证据链与产物齐全；发现造假即 exit 1，禁止装配
  `result.json`。
- **契约装配**（`scripts/assemble_result.py`）：按 case.json 的
  `required_fields` 生成 `result.json`，附数据哈希、方法理由、假设、敏感性
  分析、不确定性与局限；验证未通过时拒绝装配（exit 3）。
- **可复现示例**（`examples/`）：三套固定种子数据 + `expected.json` +
  README，覆盖两组、配对、分类+数值二次结局与 Holm 家族校正。
- **负测试**（`tests/negative_tests.py`）：方法选错、样本量不足、p 值造假、
  事后改方法四种坏分析，全部必须被工具链拒绝。

## 好效果：实测数字（本机 Windows，Python 3.13）

| 指标 | 结果 |
| --- | --- |
| 三个示例五段流水线 | 15/15 退出码 0 |
| check_analysis 校验 | 40 / 40 / 68 项通过，0 失败（各 1 项 skip：秩检验 p 无闭式或单比较无需校正） |
| result.json | 3/3 通过 `verification.passed = true` |
| 方法选择 | 01 Welch t；02 配对 t；03 χ² + Mann-Whitney |
| 关键结论 | 01 t=-3.003, p=0.0040, d=-0.775 → 拒绝 H0；02 t=7.779, p=6.9e-08, dz=1.588 → 拒绝 H0；03 χ²=8.906, p=0.00284（Holm 0.00569）, V=0.201；年龄 p=0.221 → 不拒绝 H0，明确写"absence of evidence" |
| 负测试 | 4 caught / 0 missed（各自 exit 3 / 3 / 1 / 1） |
| py_compile | 全部脚本 exit 0 |
| 体积 | 26 个 UTF-8 文本文件（≤50），最大约 48 KB（≤500 KB），总计约 281 KB（≤2 MB），无二进制/凭证/软链 |

### 实跑命令与关键输出

```bash
python -m py_compile scripts/*.py tests/*.py examples/generate_example_data.py   # exit 0
python tests/negative_tests.py
# N1 method_mismatch              CAUGHT  choose_test exit=3, strict codes=['method_violation']
# N2 insufficient_sample          CAUGHT  run_test exit=3; blocked: group 'control' has n=2, needs >=3
# N3 fake_p_value                 CAUGHT  failed: p matches expected, decision consistent with p, ...
# N4 wrong_method_after_the_fact  CAUGHT  failed: method, method fits assumptions
# negative tests: 4 caught, 0 missed
```

三套示例复制到临时目录后依次执行（每步均 exit 0）：

```bash
python scripts/explore_data.py    --input <case> --work <case>/work --output <case>/out
python scripts/choose_test.py     --input <case> --work <case>/work --output <case>/out
python scripts/run_test.py        --input <case> --work <case>/work --output <case>/out
python scripts/check_analysis.py  --input <case> --work <case>/work --output <case>/out
python scripts/assemble_result.py --input <case> --work <case>/work --output <case>/out
```

实测输出：

```
=== 01_two_group ===
  planned 1 comparison(s): welch_t
  checks: 40 passed, 0 failed (1 skipped)
  result.json written: 1 comparison(s), 1 significant, verification passed
=== 02_paired ===
  planned 1 comparison(s): paired_t
  checks: 40 passed, 0 failed (1 skipped)
  result.json written: 1 comparison(s), 1 significant, verification passed
=== 03_categorical ===
  planned 2 comparison(s): chi_square, mann_whitney
  checks: 68 passed, 0 failed (1 skipped)
  result.json written: 2 comparison(s), 1 significant, verification passed
ACCEPT_FAILURES=0
```

与"让 LLM 直接写分析"相比，本包把可复核性放到流程里：方法选择有门控记录、
每个数字有 basis、验证器独立重算 p 值，造假会被 exit 非零拦截；因此审核者
可以只看 `checks.json` / `check_report.md` 就判断结果是否可信。

## 已知限制

- 秩检验、Fisher 精确检验、置换/bootstrap p 值无法从汇总统计量重算，验证器
  标记 skip，仅检查其证据链；χ² p 可由统计量与 df 重算。
- 假设检验只是门控，不是证明；结论措辞避免因果化。
- `analysis.md` 面向人工阅读，机器契约以 `result.json` 为准。
- case.json 没有 comparisons 时使用启发式提案（每个分组变量最多三个数值
  结局，加配对/相关候选）；结构不支持的案例会 blocked 并给出具体原因。

## 状态

**未提交、未 push。** 构建目录：
`C:\Users\38596\Documents\deepseek-harness\default-workspace\buct\round4\data_c0e1e220`。
