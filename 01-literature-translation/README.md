# bilingual-literature-translation

把真实文献译成段落级双语对照 + 锁定术语表 + 保真说明，并让「引文真不真、数字对不对」可由脚本机械复核。平台把本目录安装为 `/skills/weekly-skill`，由 Agent 在固定案例上调用。

## 安装与依赖

- 运行环境：Python 3.9+，**只用标准库**（`pdfmini.py` 自带 PDF 文本/版式抽取，不依赖 PyMuPDF、pdftotext、Java）。
- 安装：整目录拷到 `/skills/weekly-skill` 即可；无需 `pip install`，无需联网。
- 目录结构：

```text
SKILL.md                     # 操作规程（Agent 读这个）
scripts/pg_index.py          # 材料 → 可引用锚点索引（build / show）
scripts/pg_contract.py       # 契约 scaffold / verify
scripts/pg_evidence.py       # 命题（译文段）→ 引文 核验
scripts/pdfmini.py           # 纯标准库 PDF 抽取后端
references/field-dictionary.md       # 字段字典
references/glossary-and-fidelity.md  # 术语表 schema、保真规则、不可译处置
examples/minimal_example.md  # 最小调用轨迹（示意，非正式答案）
```

## 最小用法

```sh
python3 scripts/pg_index.py    build /input --out /app/work/index.json
python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
# 读索引 → 锁术语 → 逐段译（每段带 anchor_id + 原文引文）
python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json --report /app/output/evidence-check.json
python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json --report /app/output/contract-check.json
```

产物全在 `/app/output`：`result.json`、`translation.md`、`evidence-check.json`、`contract-check.json`、`result-checklist.md`。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`，可能带 `direction` / 术语表）、`/input/task.md`、真实材料（PDF / MD / TXT / XML / DOCX / CSV / JSON） |
| 输出 | `result.json`（`required_fields` 全覆盖）、`translation.md`（术语表+对照+保真说明+未决项）、两份自检报告 |
| 退出码 | `pg_index` 0=已建索引（有 WARN 仍 0）；`verify` 0=PASS / 1=缺项或空字段 / 2=文件缺失；`check` 0=无硬失败 / 1=锚点缺失或引文不逐字命中 |

`check` 的数字缺口（number gaps）**不改变退出码**，必须读末行 `evidence: ... (0 hard failures, 0 number gaps)` 才能判定全绿。

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 契约字段齐、全段有 anchor、`0 hard failures` 且 `0 number gaps` |
| `partial` | 覆盖了一部分（扫描页、图内数值、超长文截断、源语言即目标语言），并在 `uncertainties`/`coverage` 写清没做哪部分 |
| `blocked` | 材料完全不可读（加密、空文件、无文字层且无副本），写原因与人工接管点 |

## 适用范围与已知限制

- 适用：单篇或明确段落区间的文献英译中 / 中译英，长文分段、术语锁定、双语对照、译文核验。
- 不做：改写、缩译、润色；也**不判断语义等价**——脚本只证明引文逐字在原文、数字有原文支撑，译得好不好仍需逐段复核。
- 不识别图片文字：图内数值、公式图片只能进 `uncertainties`；不联网，不查 DOI、不核对参考文献真伪。
- 引文必须是锚点文本里的连续片段；截断段只能引可见部分，跨段支撑要引多个锚点。

## 自检与维护

- 自检：三个脚本的 `--help`，再用 `examples/minimal_example.md` 的合成材料跑通全流程。
- 安装后自测：`/input` 放 `case.json` + 一篇 PDF + `task.md`，跑上面四条命令，确认 `contract: PASS`、`0 hard failures`。
- 版本 1.0：字段语义改动同步 `references/field-dictionary.md`，保真口径改动同步 `references/glossary-and-fidelity.md`。
- `scripts/` 四个脚本是与其它阅读类 Skill 共享的核，**不改其 CLI**；本 Skill 只用 `build`/`show`/`scaffold`/`verify`/`check`。
