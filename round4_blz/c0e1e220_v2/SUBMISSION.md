# 统计分析与结果解读 — 提交说明

## 好任务
科研人员拿到的数据很少是干净的：缺失值被当成 0、异常值直接进均值、重复
记录虚增样本量、三组数据塞进两样本 t 检验、正态性与方差齐性从不检验、
报告只有 p 值没有效应量和置信区间、多重比较不校正、字段单位（µg 还是
mg）无人交代、代码换台机器因包版本报错。数字算得出来，却进不了科研流程，
因为过程不可复核、结论不可判断。本题要把「描述统计 + 推断统计 + 效应量
+ 置信区间 + 结果解释」做成可复跑、可核验的 Skill，正是冲着这七类具体
情形（缺失值、异常值、重复记录、统计假设、图表选择、代码运行、数据库
字段）去的。

## 好作品
一个纯 Python 标准库实现的 Skill 包（零第三方依赖，运行时有没有
scipy/numpy 都不影响结果；统计核心开发期与 scipy 逐项核对，28 项最大偏差
约 1e-14，见 examples/validation-vs-scipy.md）：

- **先画像再分析**：CSV/TSV/JSON/SQLite（只读连接 + schema 内省）统一摄入；
  缺失 token、数值强制转换失败、完全重复行、重复 ID、异常值（只标记不
  删除）、单位提示逐项计数并写 cleaning_log，源文件 sha256 固定输入字节。
- **先假设检查再选方法**：正态性（Anderson-Darling + Jarque-Bera + 偏度/
  峰度，大样本用幅度判据）、方差齐性（Brown-Forsythe）、配对/独立、组数、
  样本量共同决定 Welch t / Mann-Whitney（小样本精确 p）/ 配对 t /
  Wilcoxon（精确 p）/ ANOVA / Kruskal-Wallis / 卡方+Fisher / Pearson/
  Spearman / OLS（含 VIF 与残差诊断）；选择理由逐条记录，未选的另一族
  方法必跑敏感性分析，不一致时明确标「结论对方法敏感」。
- **效应量 + 置信区间领衔，p 值随后**：Hedges g、rank-biserial r 与
  P(a>b)、eta²/omega²/epsilon²、Cramér's V、OR、相关系数 Fisher CI、
  回归系数 CI、Wilson 比例 CI、种子固定的 bootstrap 中位数差 CI；
  多重比较 Holm/BH/Bonferroni 三种校正并列报告，headline 方法在计划里
  事先固定。
- **解读有护栏**：显著 ≠ 重要/证明，不显著 ≠ 无差异（写明仍相容的效应
  范围），相关 ≠ 因果，均值 CI ≠ 个体范围；限制逐项具体列出（缺失机制、
  单位未确认、异常值保留、观察性设计等），不静默掩盖。
- **可复算**：报告所有数字由 analysis.json 单一数据源生成；verify.py 用
  独立代码路径从 cleaned.csv 重算均值/SD/中位数/Welch t 并检查 p 范围、
  校正 p ≥ 原始 p、CI 包含估计、n 账目等不变量，FAIL 阻断交付。
- 图表按规则选择（箱线+原始点、直方图、散点、比例条+Wilson 须），SVG
  文本格式可检查可 diff。

输入：案例数据文件 + 分析计划 JSON（模板在 resources/）；输出：
report.md、result.json（含 case_id/status/sources/uncertainty/limitations）、
analysis.json、profile/cleaned/cleaning_log、charts/*.svg、
verification.json。适用：两组/多组比较、配对、分类关联、相关、线性回归、
比例；不适用：生存分析、混合效应、贝叶斯、因果推断——遇到会明确声明并
交付可辩护子集，绝不硬套方法。

## 好效果
- 示例（种子生成的三臂数据，故意埋入缺失 token、完全重复行、异常值、
  右偏生物标志物、分类结局）：全流程一键跑通，verify 独立复算 61/61
  通过；偏态的 biomarker 自动走 Kruskal-Wallis（p=4.9e-04，Holm 校正后
  1.5e-03）而非误用 ANOVA，score 因对照组异常值触发非正态判定同样走
  秩方法并保留 ANOVA 敏感性对照，age 按性别比较正确走 Welch t。
- 配对示例：39 对完整配对 + 1 对不完整被计数排除（不插补），配对 t
  p=5.1e-10，verify 21/21 通过。
- SQLite 输入走同一流水线（只读 + 表结构内省），verify 61/61 通过。
- 与基础 Agent 的典型差异（机制层面）：基础 Agent 容易直接套 t 检验、
  只报 p 值、静默删缺失/异常、重复行照单全收、多重比较不校正、数字
  手写进报告无法复算；本 Skill 把每一步变成有记录、有对照（敏感性
  分析）、有独立复算的固定流程，同一数据同一问题下结论更稳、人工
  核对量更小。正式三案例的对照由平台运行，本包不预制任何答案。
