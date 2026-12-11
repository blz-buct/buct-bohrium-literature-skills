# 术语库字段规范与状态机

## terms.json 字段
| 字段 | 必填 | 说明 |
|---|---|---|
| id | ✓ | 稳定 ID，如 T-PM-001；合并后旧 ID 记入 changes |
| zh / en | ✓ | 中文术语 / 英文术语 |
| subfield | ✓ | 子方向（与 brief 一致） |
| definition | ✓ | 简要定义（≤50 字） |
| usage_boundary | ✓ | 使用边界（与近义术语区分） |
| aliases | | 别名列表 |
| evidence_ids | ✓ | 关联 evidence.json 的 id |
| collected | ✓ | true=整理者收录 |
| review_status | ✓ | verified / pending（与 collected 分开记） |

## 状态机（来源与条目）
- missing：材料未提供该内容；
- unread：材料有但本次未读；
- access_failed：访问失败；
- concept_mismatch：中英概念确实不对应；
- unverified：无法确认 → pending.json + 原因。

## 对应性判据
1. 原文同时出现中英配对，或来源卡给出规范译名 → 可收录；
2. 仅中文出现：可收录，en 写「待补」，evidence 引中文原文；
3. 仅英文出现：同上反写；
4. 中英各自出现但语境不一致（如「孔容」对 «pore size»）→ concept_mismatch，不合并。

## changes.json
- 每次修订一行：change_id、term_id、before、after、reason、source（change-requests.json#R1 等）；
- 合并条目：term_id 写保留的 ID，before 写被合并 ID 与字段，after 写合并后字段；
- 不得静默删除；删除也要一行（after=null，reason=删除理由）。

## 数量与质量
- 达到 target_count 后停止收集，不多凑；
- 未达 target_count 时 summary 写明「实际上限/材料不足」，不编造。
