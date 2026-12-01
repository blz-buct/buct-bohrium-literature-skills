# evidence-anchored-introduction

从**给定材料**写出可逐句复盘的引言与相关工作：背景收敛出可测量的问题、相关工作按路线分组比较、空白由已引工作的缺口交集推出、贡献一一对到稿内证据。面向 Harbor Skill 评测——平台把本目录安装为 `/skills/weekly-skill`，由官方 Agent 在隐藏案例上调用。

## 安装与依赖

- 运行时：Python 3.9+；**只用标准库**（`pdfmini.py` 自带纯标准库 PDF 文本/版式抽取，不依赖 PyMuPDF、pdftotext、Java）。
- 不联网：**不检索、不补引**材料之外的文献。找不到出处的工作，宁可不写。

```text
SKILL.md                            # 操作规程（Agent 读这个）
scripts/pg_index.py                 # 材料 → 可引用锚点索引
scripts/pg_contract.py              # 契约 scaffold / verify
scripts/pg_evidence.py              # 陈述 → 引文 核验
scripts/pdfmini.py                  # 纯标准库 PDF 抽取后端
references/four-part-structure.md   # 四段结构、分组维度、空白推导链
references/evidence-discipline.md   # 贡献-证据对齐、引用纪律、自检清单
examples/minimal_example.md         # 最小调用示例（示意，非正式答案）
```

## 最小用法

```sh
cd /skills/weekly-skill
python3 scripts/pg_index.py    build /input --out /app/work/index.json
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# 三张台账 → 分组比较 → 空白链 → 贡献对齐 → 四段成稿
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
    --report /app/output/evidence-check.json
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json \
    --report /app/output/contract-check.json
```

产物：`/app/output/result.json`（机器契约）、`introduction.md`（四段成稿）、`related-work-matrix.md`、`contribution-evidence.md`、`evidence-map.json`，以及两份自检报告。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`）、`/input/task.md`（语言、篇幅、引用制度）、实际材料（稿件节选 + 相关工作摘要 / PDF / Markdown / JSON / DOCX） |
| 输出 | `result.json` 契约字段全覆盖 + 4 份人读/机读产物 + `evidence-check.json` + `contract-check.json` |
| 退出码 | `pg_index build` 0=已建索引（有 WARN 仍为 0）；`pg_evidence check` 0=无硬失败（`number gaps` 仍可能非 0，需人工清零）；`pg_contract verify` 0=契约通过、1=有缺项 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 四段齐、双核验绿、无未确认转述 |
| `partial` | 成稿可用，但存在材料不足、未确认转述、PDF 部分不可读 |
| `blocked` | 稿件的 Methods/Results 等关键证据缺失或无可用材料，写明原因与人工接管点 |

## 适用范围与已知限制

- 适用：期刊/会议论文的引言与相关工作起草或重构；研究空白陈述；贡献条目与图表对齐检查；跨语言（中文材料写英文引言）时的术语一致性。
- 不适用：文献检索与补引（不联网）、替代作者判断"哪条路线更重要"、在没有稿件数据的情况下编造贡献。
- 材料只有摘要时要如实降级：只陈述摘要支撑得住的内容，"摘要未涉及"写进 `limitations` 与 `uncertainties`。
- 中文 PDF 常见 Identity-H CID 字体无 ToUnicode，索引会 WARN 并只保留可解码内容；此时只能引用已解出的锚点。
- 引文必须是锚点文本里的连续片段；核验只忽略空白，不忽略标点与引号字形（`“”` ≠ `"`）。

## 自检与维护

- 自检：`python3 scripts/pg_index.py --help`、`pg_contract.py --help`、`pg_evidence.py --help`，再用 `examples/minimal_example.md` 的合成材料跑通四步；最后过一遍 `SKILL.md` 第 6c 节的七条人工清单。
- 版本：1.0；字段语义见 `SKILL.md` 第 5 节，结构与自检规则见 `references/`，改动须同步三处。
