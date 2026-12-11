---
name: discussion-drafting
description: Draft a scientific paper's discussion section from research records, an outline whose items carry source-status, and style/scope constraints. Separates established findings, unverified questions and future recommendations; keeps design boundaries, negative results and real limitations; never turns an outline's unverified hypothesis into a stated defect of the study.
---

# 讨论起草：把研究发现写清楚

## 1. 适用任务
把「研究记录 + 带来源状态的讨论提纲 + 文体/字数要求」写成一段可直接继续编辑的讨论正文。
原则：**观察到的写成事实，没核实的写成问题，没做的写成建议**；设计边界、阴性结果、真实限制必须保留；不得编造数据、文献或未报告的缺陷。

## 2. 运行时（评测容器内，必须遵守）
- 输入在 `/input`（入口通常是 `/input/case.json` 或 `/input/input.json`）。若不存在，依次找 `/app/input`、当前目录、`CASE_PATH` 环境变量；找到后用 Python `json` 读取并先打印顶层键。
- 材料路径相对入口 JSON 所在的 case 目录解析；只读 `.json/.md/.txt/.yaml/.csv` 文本。
- 工作目录 `/app/work`；最终结果写 `/app/output/result.json`（目录不存在先创建）。
- 预算：≤64 次模型请求、≤900 秒。先读结构、再读材料、一次成稿、写结果、自查，通常 6–10 次工具调用完成。

## 3. 流程
1. 读入口 JSON：`case_id`、`materials[]`（记录/提纲/文体/字数）、`request`。
2. 逐份读材料。提纲每条先分类：
   - `established`：材料里有记录/数据支持 → 写成研究发现；
   - `unverified`：提纲写「待核实/是否/可能」→ 写成开放问题或研究局限，**不得写成研究缺陷**；
   - `recommendation`：未来工作/建议 → 写成建议或限制说明。
3. 按文体（如 discussion 正文、正式学术语气）与字数范围成稿：先给研究发现与适用范围，再讲与既有工作的关系（材料里没有就写「本文未直接比较」），最后限制与展望。
4. 回读自查（见 §5），写 `result.json`。

## 4. 输出契约 `/app/output/result.json`
```json
{
  "case_id": "C0X",
  "result": {
    "text": "完整讨论正文（可直接替换/继续编辑）",
    "outline_items": [
      {"id": "O1", "status": "established|unverified|recommendation", "in_text": "正文中对应句/段的位置说明"}
    ],
    "boundaries_kept": ["保留的边界/阴性结果/限制，逐条"],
    "word_count": 0
  },
  "evidence": [
    {"claim": "正文里的关键命题", "source": "材料文件", "quote": "材料中的原文片段（逐字）"}
  ],
  "status": "ok|partial|failed",
  "uncertainties": ["材料没覆盖、需要作者确认的点"]
}
```
- `evidence.quote` 必须逐字来自给定材料；找不到原文就写进 `uncertainties`，不得编造。
- 材料缺失/读取失败：`status=partial`，说明缺什么。

## 5. 交付前自查
- [ ] 提纲每条都有归类，且 `in_text` 能定位；
- [ ] 没有把 unverified 写成研究缺陷；没有新增数字/文献/引文；
- [ ] 设计边界、阴性结果、真实限制在正文中可见；
- [ ] 字数在要求范围内；
- [ ] `result.json` 是合法 JSON，字段齐全。

## 6. 参考
`references/drafting-rules.md`：分类判据、常见误写、范文骨架。
`examples/`：合成样例与合格输出。

## 7. 失败模式（红线）
- 把「会不会还有其他因素」写成「本研究存在其他因素混杂」；
- 为凑字数编造数据、样本量、统计量或引文；
- 删除作者给出的真实限制或阴性结果；
- 只交正文、漏写 `result.json`。
