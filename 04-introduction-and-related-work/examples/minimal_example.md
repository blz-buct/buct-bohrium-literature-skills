# 最小示例（示意，非正式答案）

下面是**合成稿件 + 合成工作摘要 + 一篇真实 PDF** 上的一次完整调用轨迹，用来展示接口与工序；正式案例一律以 `/input` 下的真实材料为准。示例里的稿件是编的，工作摘要也是编的，只有 PDF 是真实文件——所以它只演示流程，不作为任何论文的答案。

## 示意输入

`case.json`：

```json
{"case_id": "demo-04",
 "output_contract": {"required_fields":
  ["case_id","status","introduction","sections","contributions","contribution_evidence",
   "related_work_matrix","gap_derivation","citation_map","uncertainties"]}}
```

材料：`manuscript.md`（含 试验方法 / 前兆指标 / 结果 / 局限 四节，有 0.32→0.18、42 s、0.87、0.11 等数值与图 1、表 1）、`related_work.md`（5 篇工作的摘要式要点，每篇明说局限）、一份真实 PDF（仅部分文字层可解）。

## 示意调用（真实输出）

```sh
$ python3 scripts/pg_index.py build /input --out /app/work/index.json
indexed 3 sources -> 165 anchors (/app/work/index.json)
  WARN pdf missing content in /input/sanxia_review.pdf: {'item': 'unmappable text', 'page': 1,
        'reason': '该页使用 Identity-H CID 字体且无 ToUnicode，无法还原 Unicode，按 missing 上报，不做猜测'}

$ python3 scripts/pg_index.py show /app/work/index.json --grep "平静期"
1 matching anchors (showing 1)
[related_work-0005] paragraph  lines 9-9  ...指出累计计数类指标在破坏前存在"平静期"到"加速期"的转折...

$ python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
scaffolded /app/output/result.json: 10 required fields (8 created now) -> /app/output/result.json
  created: introduction, sections, contributions, contribution_evidence, related_work_matrix, gap_derivation, citation_map, uncertainties
  checklist: /app/output/result-checklist.md
```

PDF 的 WARN 不是失败：该文的**题名、作者、年期**仍解出了独立锚点（`sanxia_review-0001` 题名、`-0014` 作者 `董学晟 夏熙伦`、`-0012` `1999年 第2期`），所以题录可以核验；正文段落不可解码 → 写进 `uncertainties`，不据页眉猜结论。

## 示意分组（`related_work_matrix` 节选）

| 工作 | 路线 | 问题设定 | 数据与尺度 | 评价指标 | 局限（材料原话） |
|---|---|---|---|---|---|
| W1 | 力学判据 | 是否达到临界应力 | 理论推导 | 临界应力判据 | 未考虑结构面；未给出时间维度预警指标 |
| W2 | 室内试验 + 累计指标 | 声发射与损伤的对应 | 砂岩室内试样 | 累计撞击数、累计能量 | 未计算 b 值；未讨论不同围压下前兆差异 |
| W3 | 室内试验 + b 值 | 破裂过程的声发射现象 | 实验室尺度 | b 值 | 结论限于实验室尺度；未涉及工程应用与实时识别 |
| W4 | 数据驱动 | 岩爆等级预测 | 216 组案例、勘察指标 | 测试集准确率 0.91 | 未包含实时监测信号；可解释性弱；跨岩性外推未知 |
| W5 | 工程尺度试验研究 | 高边坡试验与加固回顾 | 工程尺度 | —（无前兆量化指标） | 可读部分未涉及 b 值等前兆量化指标 |

分组依据：方法路线。组内比较轴：问题设定 / 数据与尺度 / 评价指标 / 局限。

## 示意空白链（`gap_derivation` 节选）

```
target_scene          → 深部砂岩三轴加卸载下的实时前兆识别，需要降幅、提前时间、误报率三个量
coverage              → W3 给了 b 值下降但限于实验室尺度且未报告提前时间
coverage              → W2 用累计指标、未计算 b 值
coverage              → W4 输入不含实时信号
coverage              → W5 工程尺度但未涉及前兆量化
unresolved_constraint → 缺一组在同一试验内同时可比的量 + 跨围压对照
why_existing_fails    → 实验室结论给不出工程可用的提前时间；累计指标不反映尺度迁移；数据驱动缺实时输入
scope                 → 中粒砂岩、围压 20/40 MPa、声发射 b 值；不外推到其他岩性
```

## 示意贡献（`contribution_evidence` 节选）

| 贡献 | 证据（稿件原文） | 锚点 | 可核验 |
|---|---|---|---|
| C1 方法 | b 值采用最大似然法计算，滑动窗口长度取 500 个声发射事件，步长 50 个事件。 | `manuscript-0004` | 是 |
| C2 结果 | 20 MPa 围压下，b 值在失稳前由 0.32 降至 0.18，前兆提前时间为 42 s。 | `manuscript-0008` | 是 |
| C3 结果 | LSTM 分类器在测试集上的准确率为 0.87，误报率为 0.11。 | `manuscript-0008` | 是 |

## 示意 claims 与核验

```json
{"claims": [
 {"id": "w1-condition", "kind": "condition",
  "claim": "该理论解适用于围岩均质、断面为圆形的理想情形，且未给出时间维度的预警指标。",
  "anchors": [{"anchor_id": "related_work-0003",
   "quote": "适用于围岩均质、断面为圆形的理想情形。未考虑节理、层理等结构面，也未给出时间维度的预警指标"}]}
]}
```

```sh
$ python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
      --report /app/output/evidence-check.json
OK   c1     related_work-0006,related_wo ok
OK   c2     related_work-0007            ok
FAIL c4     related_work-0004,related_wo quote not found verbatim in related_work-0005:
            '指出累计计数类指标在破坏前存在“平静期”到“加速期”的转折'
evidence: 10/11 fully anchored (1 hard failures, 0 number gaps)

$ python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
      --report /app/output/contract-check.json
case_id: 'demo-04' | status: 'partial' | contract fields: 10
  sections                     list     4
  contributions                list     3
  contribution_evidence        list     7
  gap_derivation               list     8
contract: PASS
```

上面那条 `FAIL` 是**真实发生过的**：claim 里用了中文弯引号 `“平静期”`，材料里是 ASCII 引号 `"平静期"`，核验只忽略空白、不忽略字形。改成照抄原文的引号后重跑 → `evidence: 11/11 fully anchored (0 hard failures, 0 number gaps)`。这就是"逐字"的含义。

## 常见错误（会被核验器或评委抓住）

| 错误 | 表现 | 修法 |
|---|---|---|
| 引入材料外文献 | 参考文献里出现材料没有的作者/年份 | 删；只保留 `works[]` 内的条目 |
| 稿内位置用了 `[n]` | 贡献句写成"… [6]"却没有第 6 条文献 | 改成"见 §3"或"图 1" |
| 转述夸大 | 材料说"限于实验室尺度"，成稿写"具有工程普适性" | 照材料写，边界抄局限节 |
| 空白无依据 | "目前还没有人研究…" | 改成"未见同时给出 A、B、C 的工作"并锚定三条局限原话 |
| 贡献对不上证据 | 贡献说"跨岩性验证"，稿件只有一种岩性 | 删该贡献或改 `planned`；边界处写清 |
| 数字无引文支撑 | 引文里没有 0.91，claim 却写 0.91 | 让引文含该数值，或删数字 |
| 引号字形不一致 | `“”` vs `"` | 照抄原文 |
| `case_id` 自定义 | `case_id mismatch` | 照抄 `case.json` |
