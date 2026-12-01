# evidence-linked-paper-notes

把一篇真实论文变成**章节对齐、字段齐备、结论可回溯**的结构化笔记，而不是一段压缩摘要。面向 Harbor Skill 评测：平台把本目录安装为 `/skills/weekly-skill`，在隐藏案例上由 Agent 调用。

## 安装与依赖

- 运行时：Python 3.9+；**只用标准库**（`pdfmini.py` 自带纯标准库 PDF 文本/版式抽取，不依赖 PyMuPDF、pdftotext、Java）。
- 目录结构：

```text
SKILL.md                        # 操作规程（Agent 读这个）
scripts/pg_index.py             # 材料 → 可引用锚点索引
scripts/pg_contract.py          # 契约 scaffold / verify
scripts/pg_evidence.py          # 命题 → 引文 核验
scripts/pdfmini.py              # 纯标准库 PDF 抽取后端
references/field-dictionary.md  # 字段字典与判定标准
examples/minimal_example.md     # 最小调用示例（示意，非正式答案）
```

## 最小用法

```sh
python3 scripts/pg_index.py    build /input --out /app/work/index.json
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# 读索引、读论文、按节写命题（每条带 anchor_id + 原文引文）
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json
```

产物：`/app/output/result.json`（机器契约）、`/app/output/notes.md`（人读版）、`evidence-check.json`、`contract-check.json`。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`）、`/input/task.md`、实际材料（PDF / Markdown / JATS XML / DOCX / JSON） |
| 输出 | `result.json`（契约字段全覆盖）、`notes.md`（分节笔记 + 关键数值表 + 局限）、两份自检报告 |
| 退出码 | `pg_index` 0=已建索引（有 WARN 仍为 0）；`pg_contract verify` 0=契约通过、1=有缺项；`pg_evidence check` 0=全部命题可回溯、1=有硬失败 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 契约字段齐、全部命题过证据核验、覆盖论文全部章节 |
| `partial` | 覆盖了一部分（如扫描页无法核验、材料截断），且已在 `uncertainties` / `coverage` 写清哪部分没做 |
| `blocked` | 材料不可读（加密、空文件），明确写出原因与人工接管点 |

## 适用范围与已知限制

- 适用：单篇或少量论文的结构化阅读、论文卡片、文献综述证据库。
- 不适用：需要理解图表内部像素信息（索引只给图注与表格行文本，图像内容需人工确认并写入 `uncertainties`）。
- 扫描件没有文字层时，索引会标注该页；此时只能如实降级，不得凭标签猜内容。
- 引文必须是索引锚点文本里的连续片段；跨段支撑需要引用多个锚点，不能把两段拼接成一条引文。

## 自检与维护

- 自检：`python3 scripts/pg_contract.py --help`、`python3 scripts/pg_evidence.py --help`，并用 `examples/minimal_example.md` 的合成材料跑通一遍。
- 版本：1.0；字段字典见 `references/field-dictionary.md`，改动字段语义须同步该文件。
