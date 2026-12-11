---
name: fidelity-rewrite
description: Rewrite the numbered, highlighted AI-style passages of a scientific manuscript so the wording is genuinely improved (flatter, more specific, less mechanical) while preserving every fact, condition, citation anchor, evidence relation and claim strength of the original; delivers a drop-in replacement per passage plus a fidelity checklist.
---

# 保真改写：把 AI 式句段改得更好，同时一字不丢含义

## 1. 适用任务
输入：含编辑要求的 Word 原稿转出的文本 + 编号（E01—E08，公开案例可能 9 处）+ 黄色高亮定位说明。
输出：逐段「可直接替换原文」的改写稿 + 每段保真核对表。只改编号段，未编号段不动；必要时可在段内调整衔接，不得挪动编号或跨段改写。

## 2. 运行时（评测容器内，必须遵守）
- 输入在 `/input`：`case.json`（或 `input.json`），材料路径相对 case 目录；先读 JSON 顶层，再读 `manuscript`/`materials` 里的正文文件。
- 若正文本在 docx：评测容器通常已转文本；若只有 docx，用 `/app/work` 下解压 `word/document.xml` 抽 `<w:t>` 文本，并记录来源。
- 工作目录 `/app/work`；最终结果写 **`/app/output/result.json`**。
- 预算 ≤64 次请求、≤900 秒；逐段处理，不重复通读全文。

## 3. 流程
1. 读入口 JSON：`case_id`、`manuscript_path`、`edit_range`（编号清单）、`locked`（锁定段/字符）。
2. 读原稿，定位每个编号段（按编号顺序；公开案例可能 9 处）。对每段先写 3 行「原文要表达什么」：事实/条件、证据关系、论断力度。
3. 改写（每段）：
   - 去套话、去机械结构（如连续「首先/其次/最后」、空洞评价「具有重要意义」「值得深入探讨」）；
   - 压缩无效重复；把抽象表态落到具体命题；
   - 保留全部数字、条件、否定范围、引文落点、研究状态（计划/示例/解释/已完成）与论断强度；
   - 不新增事实、不把计划写成完成、不增强因果或外推、不把例子写成结果；
   - 段内衔接可调；编号段之外一字不动。
4. 保真核对表（逐段）：事实/技术含义、证据与论断、表达改善、锁定范围四项，各写「原句要点 → 改句对应」。
5. 自查（§5），写 `result.json`。

## 4. 输出契约 `/app/output/result.json`
```json
{
  "case_id": "C0X",
  "result": {
    "replacements": [
      {
        "id": "E01",
        "original_excerpt": "原句首 10–20 字（用于定位）",
        "replacement": "可直接替换的改写文本",
        "checklist": {
          "facts_preserved": "原句的事实/条件 → 改句如何保留",
          "evidence_preserved": "引文/证据关系 → 如何保留",
          "claim_strength": "strength 不变/降低/提高？说明",
          "scope_respected": "仅段内改动，编号未动"
        }
      }
    ],
    "fidelity_summary": "整体保真说明（1–3 句）"
  },
  "evidence": [{"id": "E01", "source": "原稿文件", "quote": "原句逐字片段"}],
  "status": "ok|partial|failed",
  "uncertainties": ["无法确认的原文含义、缺失材料等"]
}
```
- `replacement` 必须能直接粘贴替换原段；不要输出 Markdown 表格替代正文。
- `quote` 必须逐字来自原稿。

## 5. 交付前自查
- [ ] 每个编号段都有 replacement，数量与 edit_range 一致；
- [ ] 未编号段未被改动（前后文保持原样）；锁定字符逐字保留；
- [ ] 数字、条件、引文、研究状态、论断强度逐项核对过；
- [ ] 没有新增事实或引用；
- [ ] `result.json` 合法，字段齐全。

## 6. 参考
`references/rewrite-rules.md`：AI 特征清单、保真核对项、常见误改。
`examples/`：合成原段与合格改写。

## 7. 失败模式（红线）
- 删套话时删掉独有事实、必要限定或引文落点；
- 把描述性关系改成因果、把有限发现扩大为普遍结论；
- 改动了编号段以外的文本或锁定位；
- 只删不写（用「……」代替改写）或整段重写成另一主题。
