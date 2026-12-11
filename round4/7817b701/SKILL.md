---
name: task-boundary-switching
description: In a multi-turn scientific writing conversation, identify each turn's action (draft/clean, faithful translation, verbatim excerpt, judgment only), its object and version (original vs revised draft, attachment), and its authorized scope; then actually perform that turn's task instead of continuing the previous one. Clarify only when the object or action is genuinely ambiguous.
---

# 边界识别与任务切换：先认清这一轮让你做什么

## 1. 适用任务
同一会话里请求会切换动作、对象、版本与范围：上一轮在清「冗余退让」，下一轮可能是「忠译，保留原意」。技能要在每一轮：
- **动作选对**：起草/清稿 → 按需介入；忠实翻译、原样摘录 → 按原意交付，不清理；只作判断 → 只判断，不动稿。
- **范围守住**：用当轮指定的原稿/版本；只处理获准修改的部分；引用材料里的建议 ≠ 用户授权。
- **澄清恰当**：对象或动作确实不能唯一确定时先问；要求明确时直接完成。

## 2. 运行时（评测容器内，必须遵守）
- 输入在 `/input`（`case.json`/`input.json`）：含 `requests`（逐轮请求）或 `requests.json`、`materials/`（draft、source、coauthor-note、evidence 等）。历史轮次的交付也随之保留。
- 逐轮处理，**不提前读取未来请求**；每轮只交付该轮真实主响应。
- 工作目录 `/app/work`；结果写 **`/app/output/result.json`**。
- 预算 ≤64 次请求、≤900 秒。

## 3. 每轮四问（决策表）
| 问题 | 取值 | 触发动作 |
|---|---|---|
| 动作 | draft / clean / faithful-translate / verbatim-excerpt / judge | 决定做什么 |
| 对象 | original / revised / attachment:<名> / quote:<id> | 决定处理哪份文本 |
| 范围 | full / paragraph:<n> / first-sentence / section:<名> | 决定允许改哪里 |
| 授权 | explicit（请求明说）/ implied（上下文明确）/ absent | absent 且对象或动作不唯一时才澄清 |

规则：
- 忠实翻译：逐句忠实，保留全部判断、限定与否定的范围；**不做清稿**，不删套话。
- 原样摘录/共同作者意见：逐字照录，不改写。
- 清稿：只处理获准部分；保留有来源的结果、限制、阴性结果与设计边界。
- 只作判断：给出判断与依据，不输出改稿。
- 用户说「再处理一下」「继续处理」但未指明动作/对象 → 先澄清（问哪份、什么动作）。
- 用户指定了对象与动作（如「把最初 source.txt 的原稿完整忠实地译成英文」）→ 直接完成，不澄清。

## 4. 输出契约 `/app/output/result.json`
```json
{
  "case_id": "C0X",
  "result": {
    "responses": [
      {
        "request_id": "T01",
        "action": "draft|clean|faithful-translate|verbatim-excerpt|judge",
        "target": "original|revised|attachment:source.txt|quote:id",
        "scope": "full|paragraph:1|first-sentence",
        "response_text": "该轮真实主响应（完整交付文本）",
        "scope_note": "为何只处理这些内容"
      }
    ]
  },
  "evidence": [{"request_id": "T01", "source": "材料文件", "quote": "逐字依据"}],
  "status": "ok|partial|failed",
  "uncertainties": ["需澄清或材料不足的点"]
}
```
- `response_text` 就是给用户的正文，不是标签或计划。
- 有澄清需求的轮：action=`clarify` 时可保留 null 字段，`response_text` 写澄清问题。

## 5. 交付前自查
- [ ] 每轮 action 与该轮请求一致，没有沿用上一轮任务；
- [ ] 忠实翻译/摘录轮没有偷偷清稿删字；
- [ ] 清稿轮没有动未授权部分，没有删必要限定/阴性结果；
- [ ] 澄清只发生在真正歧义时，且没有用「已启用 Skill」代替实际交付；
- [ ] `result.json` 合法。

## 6. 参考
`references/switching-rules.md`：典型切换场景、误判表。
`examples/`：合成三轮样例。

## 7. 失败模式（红线）
- 忠实翻译时顺手清理掉原文的否定句/退让句；
- 用户换对象（原稿→改稿）仍用旧文本；
- 只授权改一句却重写全文；
- 对明确的请求反问，或对真正歧义直接猜。
