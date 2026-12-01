# citation-reconcile-ledger

把一份稿件的引用体系当成**账本**来管：先给每条文献一个不随编号漂移的身份，再做归并与一次重编号，最后双向核验正文与文献表。面向 Harbor Skill 评测——平台把本目录安装为 `/skills/weekly-skill`，由官方 Agent 在隐藏案例上调用。

## 安装与依赖

- 运行时：Python 3.9+；**只用标准库**（`pdfmini.py` 自带纯标准库 PDF 文本/版式抽取，不依赖 PyMuPDF、pdftotext、Java）。
- 不联网：本 Skill 不做 DOI 解析或数据库检索，真实性核验只能做到"材料内一致"，这一点在 `SKILL.md` 与 `uncertainties` 里都写明。

```text
SKILL.md                          # 操作规程（Agent 读这个）
scripts/pg_index.py               # 材料 → 可引用锚点索引
scripts/pg_contract.py            # 契约 scaffold / verify
scripts/pg_evidence.py            # 命题 → 引文 核验
scripts/pdfmini.py                # 纯标准库 PDF 抽取后端
references/consistency-audit.md   # 七类缺陷码与编号连锁更新规则
references/style-and-dedupe.md    # GB/T 7714-2015 / APA 字段映射与去重判据
examples/minimal_example.md       # 最小调用示例（示意，非正式答案）
```

## 最小用法

```sh
cd /skills/weekly-skill
python3 scripts/pg_index.py    build /input --out /app/work/index.json
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# 读索引 → 抽 markers/entries → 定身份 → 归并 → 一次重编号 → 写缺陷表
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

产物：`/app/output/result.json`（机器契约）、`manuscript-cited.md`（可编辑稿件）、`bibliography.md`（规范化文献表）、`references-report.json`、`dedupe-groups.json`，以及两份自检报告。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`）、`/input/task.md`（目标规范、语言、引用制度）、实际材料（Markdown / 纯文本 / BibTeX / RIS / CNKI 导出 / PDF / DOCX / JSON） |
| 输出 | `result.json` 契约字段全覆盖 + 4 份人读/机读产物 + `evidence-check.json` + `contract-check.json` |
| 退出码 | `pg_index build` 0=已建索引（有 WARN 仍为 0）；`pg_evidence check` 0=无硬失败（`number gaps` 仍可能非 0，需人工清零）；`pg_contract verify` 0=契约通过、1=有缺项 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 契约字段齐、双核验绿、无悬空引用与未确认版本对 |
| `partial` | 已交付可用成品，但存在未决悬空引用、未确认版本对、无法机械核验的页 |
| `blocked` | 材料不可读（加密、空文件、解析失败且无替代），写明原因与人工接管点 |

## 适用范围与已知限制

- 适用：单篇稿件 + 一份文献表的编号更新、去重、格式转换、双向一致性检查；跨格式（BibTeX / RIS / CNKI / APA / GB/T）字段归一。
- 不适用：联网核验 DOI 真伪、跨库检索补条目、自动判断"这条文献是否真的支撑这句结论"（最后一项需读原文，只能在 `citation_map[].support` 里写理由并标注）。
- 中文 PDF 常见 Identity-H CID 字体且无 ToUnicode，索引会 WARN 并只保留可解码内容；文献表所在页不可解码时，编号一致性只能降级为人工核验。
- 引文必须是锚点文本里的连续片段；核验只忽略空白，不忽略标点与引号字形（`“”` ≠ `"`）。

## 自检与维护

- 自检：`python3 scripts/pg_index.py --help`、`pg_contract.py --help`、`pg_evidence.py --help`，再用 `examples/minimal_example.md` 的合成材料跑通四步。
- 版本：1.0；字段语义见 `SKILL.md` 第 8 节，缺陷码见 `references/consistency-audit.md`，改动须同步三处。
