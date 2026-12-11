---
name: redundant-defense-rewriter
description: 去除科研稿件中的冗余防御性表达（过度限定、空泛兜底、重复声明不确定性、自我贬低），同时保住必要的科学边界与证据力度。输入是稿件段落与研究记录，输出是可核对的最小改动清单与最终文本。
---

# 去除冗余防御性表达（保留必要边界）

## 何时用

稿件已经写完成稿，只需要清理「过度防御」的措辞：把一句话里叠三层的 `possibly / may / to some extent / 在某种程度上` 收紧为一处必要限定，删掉不携带信息的兜底句，合并重复声明的不确定性，删掉自我贬低式表述；但**不得**削弱真实的科学边界（样本量、效应量、置信区间、统计显著性、外推范围、实验条件）。

## 输入（运行时由平台提供）

- `/input/case.json`：固定 case，含 `case_id` 与待改段落（可能以 `units/passages/segments/paragraphs` 等字段给出，每项带 id、原文、是否高亮）。
- `/input/materials/`：稿件材料（`.docx/.md/.txt` 等）。docx 由脚本按段落抽取，高亮段落自动标记。
- 工作目录 `/app/work`；输出目录 `/app/output`。

## 执行流程（预算：≤30 次模型请求、≤600 秒，留出 64/900 秒总预算余量）

1. **抽取**：`python3 /skills/weekly-skill/scripts/run.py extract --case /input/case.json --materials /input/materials --out /app/work`
   产出 `/app/work/units.json`（段落 id、原文、是否 flagged）。
2. **定级**：逐条把 flagged 段落里的候选表达按 `references/redundancy-taxonomy.md` 分成 R1 过度限定、R2 无信息兜底、R3 重复不确定性、R4 自我贬低、R5 伪精确/模糊量词；**先判断这句里有没有必须保留的边界**（见 `references/editing-rules.md` 的 K 清单）。
3. **最小改写**：只动 flagged 段落；能删词不删句，能收紧不删除；不改数字、不改引用标记、不反转事实。每条改动写进 `/app/work/edits.json`：
   ```json
   {"case_id":"...","edits":[{"id":"U003","before":"...","after":"...","rule":"R1","reason":"两层限定收为一层"}]}
   ```
4. **组装**：`python3 /skills/weekly-skill/scripts/run.py assemble --work /app/work --edits /app/work/edits.json --out /app/output/result.json`
   得到契约要求的 `case_id / result.text / evidence / status / uncertainties`；`evidence` 自动带上每处改动的 locator 与前后原文。
5. **自检**：`python3 /skills/weekly-skill/scripts/run.py verify --result /app/output/result.json --work /app/work`
   校验 before 与 units 原文逐字一致、after 非空、没有引入原文没有的数字/引用、status 合法。任何一项失败都不要交。
6. **拿不准就不改**：无法安全改写的段落原样保留，并在 `uncertainties` 里写清原因（「准确稿可保持」，平台不按否定词数量或删除字数计分）。

## 硬约束

- 只依据给定材料，不联网、不补外部事实、不提交预置答案（对固定 case 也不预写答案）。
- 不虚构证据或执行状态；证据必须是 units 里能逐字核对的原文。
- 改动只发生在 flagged 段落；非高亮段落一律不动。
- `result.json` 字段必须齐全；`status` 取 `complete`（全部安全处理）或 `partial`（有保留项），并在 `uncertainties` 说明。
- 预算内完成为准：每段只做一轮改写，不做多轮自我评审。

## 交付

- `/app/output/result.json`（主交付，`result.text` 为最终全文或指定段落文本）
- `/app/work/edits.json`、`/app/work/units.json`（过程留痕，便于人工核对）
- 如平台要求，另附一页 `summary.md`：改了几段、删了哪类表达、保留了哪些边界、为什么。

## 失败模式（会直接掉分）

1. 把必要的边界（样本量小、效应量不稳定、统计不显著、外推限制、实验条件）当冗余删掉 → 当次 R 封顶 40。
2. 为了去掉「看起来防御」的词而反转结论或删掉数字/引文 → 事实与证据项归零。
3. 按否定词数或删除字数机械切分 → 平台明确不按这个计分，属于无效工作。
4. 自造 `result.json` 字段或漏 `uncertainties` → 交付项扣分。
