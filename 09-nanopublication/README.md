# nanopub-atomic-provenance

把一篇论文拆成**一条条能各自判断真假的原子断言**，每条绑定**逐字引文 + 精确定位**，附来源链，导出可被下游程序直接解析的 nanopublication：`nanopub.trig`（TriG 四图）+ `result.json` + `assertions.md`。面向 Harbor Skill 评测：平台把本目录安装为 `/skills/weekly-skill`。

## 它解决什么问题

基础 Agent 做"从论文抽断言"最常见的三种失败：

1. **整段当一条断言**：200 字摘要塞进一个 `claim` 字段，无法逐条判真假。
2. **证据不精确**：引文是改写过的意思、或引了整段 800 字、或没有可指的位置。
3. **来源链断**：断言→证据→论文→版本之间缺环，别人回不到原文；DOI 缺失时凭标题猜一个。

本 Skill 用五问闸门（单主体/单关系/限定归位/可判真假/数值齐）控制粒度，用"逐字引文 + 锚点 id + 字符偏移"控制证据，用四图 TriG 承载 provenance，并明确：**外部给的现成断言清单只能当线索，不能当结果**。

## 安装与依赖

- 运行时：Python 3.9+，**只用标准库**（`pdfmini.py` 自带纯标准库 PDF 抽取，不依赖 PyMuPDF / pdftotext / Java）。
- 不需要网络、不需要 RDF 库（TriG 以文本生成，人读 + 下游可解析）。
- 目录结构：

```text
SKILL.md                                    # 操作规程（Agent 读这个）
scripts/pg_index.py                         # 论文 → 可引用锚点索引
scripts/pg_contract.py                      # 契约 scaffold / verify
scripts/pg_evidence.py                      # 断言 → 引文 核验
scripts/pdfmini.py                          # 纯标准库 PDF 抽取后端
references/atomicity-and-evidence-rules.md  # 原子判据、证据四态、受控关系词表、反模式
references/field-and-trig-dictionary.md     # 字段字典、TriG 规范、一致性规则
examples/minimal_example.md                 # 最小调用示例（合成材料，示意）
```

## 最小用法

```sh
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
python3 /skills/weekly-skill/scripts/pg_index.py    build /input --out /app/work/index.json
python3 /skills/weekly-skill/scripts/pg_index.py    show /app/work/index.json --grep "accuracy" --limit 20
# 按 SKILL.md 第 2–6 节拆断言、绑证据、写 provenance、导出 TriG
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json
python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json
```

`claims.json` 的 id 与 TriG 的断言节点、`assertions.md` 的行号**三处同 id**，因此核验器的逐行输出就是 TriG 的验收单。

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`、`/input/task.md`、论文材料（PDF / Markdown / JATS XML / DOCX / JSON） |
| 输出 | `/app/output/result.json`、`nanopub.trig`、`assertions.md`、`evidence-check.json`、`contract-check.json` |
| 退出码 | `pg_index build` 0=已建索引（有 WARN 仍 0）；`pg_evidence check` 0=无硬失败、1=有硬失败；`pg_contract verify` 0=契约通过、1=有缺项 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 全部断言有直接/间接证据且过核验、四图 TriG 齐、无 `insufficient`、warning 仅限缺元数据 |
| `partial` | 有扫描页未抽、材料只有片段、表行未结构化、DOI 缺失（已记 warning） |
| `blocked` | 材料完全不可读（全篇扫描/加密/空文件）——写清人工接管点，不输出伪造断言 |

## 关键判据（详见 references）

- **五问闸门**：可判真假 / 单主体 / 单关系 / 限定词归位 / 数值齐。
- **证据最小充分**：够支撑的最短连续片段；表内数值要"表头 + 数据行"两条证据；跨段不许拼。
- **四态**：`direct` / `indirect`（写清一步推理）/ `conflicting`（两处都引）/ `insufficient`（不进结果）。
- **受控关系词表**：`has_value` / `higher_than` / `lower_than` / `associated_with` / `causes` / `uses_method` / `evaluated_on` …；否定用 `not_` 前缀。
- **一致性**：TriG 断言 id == `claims.json` id == `assertions.md` 行；引文逐字一致；每个 `anchorId` 在索引里存在。

## 适用范围与已知限制

- 适用：单篇或少量论文的断言抽取、证据绑定、nanopublication 打包、断言质量复核。
- 不适用：需要理解图内像素信息的结论（索引只给图注与表行文本）；需要 OCR 的扫描件。
- 含表格结构的 PDF：`table-row` 锚点是否存在取决于 PDF 结构。引用表内数值前先 `--grep` 该数值确认落在锚点里；不在就不得引用，`coverage.tables_parsed=0`。若 build 报 `WARN <file> failed`，此时 `counts.sources` 可能显示 0 而 `counts.anchors` 仍有数百——以 `show` 能否命中为准。
- PDF 抽取会出现丢字（`in uence`、`signi cant`、`Modi ed`）：引文必须照抄丢字形态，修正会导致逐字核验失败——这是特性，不是 bug。
- TriG 以文本生成，不经过 RDF 库校验；结构正确性由 `references/field-and-trig-dictionary.md` 的 4.3 一致性规则与人工复核保证。
- 核验器只证明"引文确实在这段文本里、数字被引文支撑"；**引文是否在语义上支持断言**仍需按第 3 节逐条人读确认。

## 自检与维护

```sh
python3 /skills/weekly-skill/scripts/pg_index.py    --help
python3 /skills/weekly-skill/scripts/pg_contract.py --help
python3 /skills/weekly-skill/scripts/pg_evidence.py --help
```

用 `examples/minimal_example.md` 的合成材料可跑通全流程（约 4 次命令、5 秒）。版本 1.0；改字段/TriG 语义须同步 `references/field-and-trig-dictionary.md`，改原子判据须同步 `references/atomicity-and-evidence-rules.md`。
