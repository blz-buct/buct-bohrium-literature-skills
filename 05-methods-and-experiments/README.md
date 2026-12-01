# methods-repro-provenance

把散落的实验材料（协议 / 配置 / 日志 / 代码 / 数据说明）写成**可复做、每个参数都能回溯到原文**的方法与实验章节。面向 Harbor Skill 评测：平台把本目录安装为 `/skills/weekly-skill`，官方 Agent 在隐藏案例上按 `SKILL.md` 的工序执行。

## 它解决什么问题

基础 Agent 写方法章节能写出通顺段落，但常见三类失败：

1. **补造参数**：材料没给升温速率/版本号/随机种子，模型凭常识填一个合理值。
2. **段落与材料脱钩**：数值看着专业，但追不回是哪份材料的哪一行。
3. **漏要素当成简洁**：对照条件、重复类型、统计阈值整类消失。

本 Skill 的做法是把"写"改成"先抽要素、再写"，并让核验机械可判：每条参数都要 `anchor_id + 逐字引文`，缺的进待补清单而不是编。

## 安装与依赖

- 运行时：Python 3.9+，**只用标准库**（`pdfmini.py` 自带纯标准库 PDF 文本/版式抽取，不依赖 PyMuPDF、pdftotext、Java）。
- 不需要网络、不需要 GPU、不需要安装任何 pip 包。
- 目录结构：

```text
SKILL.md                                  # 操作规程（Agent 读这个）
scripts/pg_index.py                       # 材料 → 可引用锚点索引
scripts/pg_contract.py                    # 契约 scaffold / verify
scripts/pg_evidence.py                    # 命题 → 引文 核验
scripts/pdfmini.py                        # 纯标准库 PDF 抽取后端
references/six-elements-and-provenance.md # 六类要素判据、生效性阶梯、复现体检
references/field-dictionary.md            # 结果字段字典、映射规则、正文骨架
examples/minimal_example.md               # 最小调用示例（合成材料，示意）
```

## 最小用法

```sh
python3 /skills/weekly-skill/scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
python3 /skills/weekly-skill/scripts/pg_index.py    build /input --out /app/work/index.json
python3 /skills/weekly-skill/scripts/pg_index.py    show /app/work/index.json --grep "0.1 M" --limit 20
# 按 SKILL.md 第 2–7 节抽六类要素、写参数表、写正文、写缺口
python3 /skills/weekly-skill/scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json
python3 /skills/weekly-skill/scripts/pg_contract.py verify /input/case.json /app/output/result.json
```

## 输入 / 输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id` + `output_contract.required_fields`）、`/input/task.md`、材料（PDF / Markdown / 配置 / 日志 / JSON / DOCX / CSV） |
| 输出 | `/app/output/result.json`、`methods.md`、`parameter_provenance.md`、`gaps.md`、`evidence-check.json`、`contract-check.json` |
| 退出码 | `pg_index build` 0=已建索引（有 WARN 仍为 0）；`pg_evidence check` 0=无硬失败、1=有硬失败；`pg_contract verify` 0=契约通过、1=有缺项 |

## 三态语义

| status | 什么时候用 |
|---|---|
| `complete` | 六类要素全部有锚点支撑、每个含数值句过核验、无未处理冲突 |
| `partial` | 有缺口或冲突（正常情况：真实材料几乎总有缺口），已在 `gaps`/`conflicts`/`coverage` 写清 |
| `blocked` | 材料不可读（加密/空文件/全部扫描页），写清人工接管点 |

**有缺口时用 `partial` 是正确答案，不是扣分项**——评审判的是"缺口是否被显式标出并交作者确认"，不是"是否声称完美"。

## 核心判据（详见 references）

- **六类要素**：E1 材料设备与软件版本 / E2 样本与分组 / E3 参数设置 / E4 步骤序列 / E5 测量与统计 / E6 重复与盲法。
- **生效性阶梯**：日志实测 L1 > 命令行 L2 > 配置 L3 > 协议 L4 > 正文 L5 > 代码默认 L6；正文取最高级别，冲突并列不平均。
- **单位与有效数字**：表内保留原文形态，换算另列并注明因子；正文数值与表同值。
- **复现体检 12 问**：每问三态（ok/missing/ambiguous），missing 必须指向缺口 id。

## 适用范围与已知限制

- 适用：实验型/计算型研究的方法与实验章节、参数溯源表、复现清单、缺口追问。
- 不适用：纯理论推导章节、需要读图才能得到的数值（图内数值无法从文字层核验，只能进 `uncertainties`）。
- 扫描件无文字层时该页无锚点，只能如实降级，不得凭标签猜内容。
- 含表格结构的 PDF：`table-row` 锚点是否存在取决于 PDF 结构（有时只有表注 `kind: table`）。引用表内数值前先 `--grep` 该数值，确认它落在某个锚点文本里；不在就不得引用，并在 `coverage` 记 `tables_parsed=0`。若 build 报 `WARN <file> failed`，先 `show --source` 看能否命中再判断。此时 `index.json` 的 `counts.sources` 可能显示 0，而 `counts.anchors` 仍有数百——以 `show` 能否命中为准。
- 引文必须是同一锚点内的连续片段；跨段支撑要引用多个锚点，不能拼接。
- 索引器不做语义理解：它只保证"这句话确实在这份材料的这个位置"，能不能算参数由 Agent 按六类判据判断。

## 自检与维护

```sh
python3 /skills/weekly-skill/scripts/pg_index.py    --help
python3 /skills/weekly-skill/scripts/pg_contract.py --help
python3 /skills/weekly-skill/scripts/pg_evidence.py --help
```

用 `examples/minimal_example.md` 的合成材料可跑通全流程（约 4 次命令、5 秒）。版本 1.0；改字段语义须同步 `references/field-dictionary.md`，改判据须同步 `references/six-elements-and-provenance.md`。
