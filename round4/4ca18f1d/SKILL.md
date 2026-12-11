---
name: termbank-builder
description: Build and maintain a verified Chinese-English terminology bank for a research subfield: collect candidate terms from given literature materials, verify Chinese-English concept correspondence and original usage, merge duplicates, and deliver terms/pending/sources/evidence/changes/run-log/summary with stable IDs, verbatim evidence anchors and honest collection status.
---

# 中英术语库建设：可回查、可维护、不编造

## 1. 适用任务
从一个研究子方向的给定材料（摘要、来源卡、旧表、变更请求）中积累中英术语：候选 → 原文用法核对 → 中英概念对应 → 归并重复 → 输出正式表 + 待补证表 + 逐条证据 + 运行记录。允许人工修订但须保留原始输出与修订记录；不因数量目标编造术语。

## 2. 运行时（评测容器内，必须遵守）
- 输入在 `/input`（`case.json`/`input.json`），材料相对 case 目录：`brief.json`、`sources.json`、`source-cards/`、`existing-library.json`、`existing-evidence.json`、`change-requests.json`、`provenance.json`。
- 工作目录 `/app/work`；结果写 **`/app/output/`**：`terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`，外加统一 `result.json`。
- 预算：样例每案例 ≤40 个 Agent 步骤、≤20 分钟；正式平台按公告预算执行。
- 只读文本材料；docx/pdf 需执行器预转换或容器内解压抽取，并记录来源。

## 3. 流程
1. 读入口 JSON：`case_id`、`domain`/`subfield`、`target_count`（如 6）、`sources`、`existing_library`、`change_requests`。
2. 读 `brief.json`（目标领域、概念主题）、`sources.json` 与 `source-cards/`（来源卡 = 同一材料的阅读版，与 sources.json 不可重复计数）。
3. 候选收集：从材料原文中抽「中文（英文）」配对与上下文，记录文件名、段落/行位置、阅读范围。
4. 概念核对：确认中英对应是否成立；不对应 → `concept_mismatch`；无法确认 → 进 `pending.json` 并写原因；未提供 → `missing`；已有未读 → `unread`；访问失败 → `access_failed`。
5. 归并重复；给稳定 ID（如 `T-<subfield>-001`）。
6. 输出七件套（§4）；`changes.json` 记录合并去向与修改前后值（C03 用）。
7. 自查（§5），跑 `scripts/audit.py` 校验结构与引文逐字命中。

## 4. 输出契约 `/app/output/`
```json
// terms.json
[{"id":"T-PM-001","zh":"孔容","en":"pore volume","subfield":"多孔材料",
  "definition":"单位质量多孔材料内部孔隙的总体积","usage_boundary":"区分总孔容与微孔孔容",
  "aliases":["孔隙体积"],"evidence_ids":["EV-001"],"collected":true,"review_status":"verified|pending"}]
// pending.json
[{"id":"P-001","zh":"回滞环","en":"hysteresis loop","reason":"材料仅提及未给出定义","status":"unverified"}]
// sources.json
[{"source_id":"S-001","title":"…","authors":"…","year":2021,"locator":"doi/…","read_scope":"摘要+第2节"}]
// evidence.json
[{"id":"EV-001","term_id":"T-PM-001","source_id":"S-001","quote":"原文逐字短引文","location":"第2节第1段","read_scope":"摘要+第2节"}]
// changes.json（C03）
[{"change_id":"CH-001","term_id":"T-PM-001","before":"旧字段值","after":"新字段值","reason":"…","source":"change-requests.json#R1"}]
// run-log.json
[{"step":1,"action":"read","target":"brief.json","result":"ok"},{"step":2,"action":"write","target":"terms.json","result":"6 terms"}]
// summary.md
["本案例完成的领域、收集数量、待补证数量、未完成项、限制"]
// result.json
{"case_id":"C0X","result":{"terms":6,"pending":1,"changes":0,"summary":"…"},"evidence":[{"term_id":"T-PM-001","source":"材料文件","quote":"逐字依据"}],"status":"ok|partial|failed","uncertainties":[]}
```
- `quote` 必须逐字来自材料；`collected:true` 只表示整理者收录，评审状态在 `review_status` 单独记。
- 结构检查通过 ≠ 学术核验通过：核对过概念对应才写 `verified`。

## 5. 交付前自查
- [ ] 七件套齐全、合法 JSON；
- [ ] 每条 term 有 evidence_ids，且对应 evidence.quote 能在材料中逐字找到；
- [ ] 待补证项都有原因，不是静默丢弃；
- [ ] 数量达到目标时没有凑数；未达目标时在 summary 说明；
- [ ] `run-log.json` 记录实际工具与未完成部分。

## 6. 参考
`references/termbank-rules.md`：字段规范、对应性判据、状态机。
`scripts/audit.py`：结构校验 + 引文逐字检查（`python3 scripts/audit.py /app/output`）。
`examples/`：合成样例。

## 7. 失败模式（红线）
- 为凑数量编造术语或引文；
- 同一材料在来源卡与 sources.json 重复计数；
- 访问受限时编造全文内容；
- 静默删除待补证条目。
