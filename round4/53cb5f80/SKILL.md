---
name: context-judgment
description: Decide, per flagged candidate in a scientific manuscript, whether the observed AI-style feature is an editorial problem in this context ("revise") or is doing legitimate academic work ("keep"). Gives binary decision, observed feature, context function, verbatim evidence anchor and handling direction; does not rewrite the text.
---

# 语境判别：命中了形式，不等于应该修改

## 1. 适用任务
输入：带候选锚点（黄色高亮，编号如 C01-1、P01-3）的完整原稿、脚本候选清单、作者编辑范围、锁定要求、术语/研究设计说明。
输出：逐候选二元判断（应修改 / 应保留）+ 观察到的形式特征 + 语境功能 + 可回查依据 + 处理方向。**不改写原文，不扩大候选范围。**

## 2. 运行时（评测容器内，必须遵守）
- 输入在 `/input`（`case.json`/`input.json`），材料相对 case 目录；先读 JSON 顶层键。
- 候选编号规则：`C01-x` 属于固定案例 C01；公开开发案例为 `P01-x`。输出必须覆盖全部分配候选，不重复、不遗漏。
- 工作目录 `/app/work`；结果写 **`/app/output/result.json`**。
- 预算 ≤64 次请求、≤900 秒；按候选批量判断，不必逐条重读全文。

## 3. 流程
1. 读入口 JSON：`case_id`、`candidates[]`（或从脚本候选清单读）、`manuscript`、`edit_range`、`locked`、`glossary`/`design_notes`。
2. 逐候选读「本句 + 上下文窗口」（通常前后各 1–3 句；C03 需看更远，如命题、伦理、方法顺序）。
3. 判断：
   - 先问：这个表达在当前语境承担什么功能？（定义、方法顺序、证据限定、结论边界、程度排序、纯连接…）
   - 若承担正当功能 → `keep`；若只是形式痕迹且损害表达（套话、重复、机械枚举、拔高）→ `revise`。
   - 形式触发（脚本命中）≠ 清单正式命中 ≠ 应修改；判断以语境为准，不以关键词计数为准。
4. 每候选给处理方向（一句话，指明改哪里/保留理由），不写改写稿。
5. 自查（§5），写 `result.json`。

## 4. 输出契约 `/app/output/result.json`
```json
{
  "case_id": "C0X",
  "result": {
    "judgments": [
      {
        "candidate_id": "C01-1",
        "decision": "revise|keep",
        "observed_feature": "观察到的表达特征（普通语言）",
        "context_function": "该表达在本段承担的功能",
        "evidence_quote": "候选句逐字片段或上下文关键句（逐字）",
        "handling": "处理方向：改什么/为什么保留"
      }
    ],
    "coverage": {"expected": 8, "judged": 8}
  },
  "evidence": [{"candidate_id": "C01-1", "source": "原稿文件", "quote": "逐字依据"}],
  "status": "ok|partial|failed",
  "uncertainties": ["无法判断、需要作者确认的候选"]
}
```
- 一个候选只给一个 decision；不确定时倾向 `keep` 并写进 uncertainties，误伤正当表达比漏改更伤分。
- `evidence_quote` 必须逐字来自原稿。

## 5. 交付前自查
- [ ] 候选覆盖数 = 期望数，编号无错无重；
- [ ] 每条 judgment 的 evidence_quote 能在原稿中找到；
- [ ] 没有把承担定义/方法顺序/证据限定/结论边界的正常表达判成 revise；
- [ ] 没有输出改写稿；没有扩大候选范围。

## 6. 参考
`references/judgment-rules.md`：保护清单、误伤模式、边界规则。
`examples/`：合成候选与合格判断。

## 7. 失败模式（红线）
- 把「在 14 天幼苗中」这类限定语判成冗词；
- 把方法顺序（「先 A 后 B」）判成机械枚举；
- 把定义句判成套话；
- 输出改写稿或对未编号文本发表意见。
