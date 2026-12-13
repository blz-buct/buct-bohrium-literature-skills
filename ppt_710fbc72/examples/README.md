# 示例：8 页学术汇报（端到端）

这是一个**可完整重跑**的最小案例，全部素材均为自造占位内容，仅用于演示流水线与
检查器，不代表任何真实论文结论。

## 文件

| 文件 | 作用 |
| --- | --- |
| `case.json` | 平台输入：case_id、要求、材料清单、8 页大纲、output_contract |
| `task.md` | 题面样例（受众、时长、硬性约束） |
| `outline.json` | 大纲的独立副本（顶层数组，`extract_spec.py` 也接受这种形式） |
| `materials/paper.md` | 16 行模拟论文，含行号可引用的数字与结论 |
| `materials/tables/results.csv` | 主结果表（BM25 / RAG-window / Ours） |
| `template-spec.json` | 内置学术模板规格：13.333×7.5 in，6 个版式 |
| `setup_example.py` | 把上述内容复制成输入树，并用标准库画一张 960×540 PNG（保持提交包纯文本） |

## 一键运行

在本包根目录执行（`$TMP` 可替换为任意临时目录）：

```bash
R="$TMP/ppt710-example"
python examples/setup_example.py --out "$R/input" --force
mkdir -p "$R/output"

python scripts/extract_spec.py --input "$R/input" --work "$R/output" --out spec.json
python scripts/make_template.py --spec "$R/input/template-spec.json" \
    --out "$R/output/template.pptx" --force --summary
python scripts/build_deck.py --spec "$R/output/spec.json" \
    --template "$R/output/template.pptx" --out "$R/output/deck.pptx" --work "$R/output"
python scripts/render_preview.py --plan "$R/output/deck-plan.json" \
    --out "$R/output/deck-preview.pdf" --summary "$R/output/preview-summary.json" --force
python scripts/check_deck.py --spec "$R/output/spec.json" --deck "$R/output/deck.pptx" \
    --plan "$R/output/deck-plan.json" --report "$R/output/check-report.json" --strict
python scripts/assemble_result.py --spec "$R/output/spec.json" --deck "$R/output/deck.pptx" \
    --work "$R/output" --preview "$R/output/deck-preview.pdf" --out "$R/output/result.json"
```

## 期望产物

| 产物 | 期望 |
| --- | --- |
| `spec.json` | 8 页、3 份材料、`issues=[]`，10 条引用全部 `status=ok` |
| `template.pptx` | 13,237 B 左右，6 个版式，可被 python-pptx 打开 |
| `deck.pptx` | 8 页；python-pptx 后端约 33.9 KB，OOXML 后端约 35.7 KB |
| `deck-preview.pdf` | 8 页、960×540 pt，`preview-summary.json.problems=[]` |
| `check-report.json` | `errors=0 warnings=0`（C01–C14） |
| `result.json` | `status=PASS`、`coverage.references_resolved=10/10`、`contract.complete=true` |

## 无 python-pptx 时

```bash
python scripts/build_deck.py --backend ooxml ...   # 强制标准库后端
# 或 --backend auto：探测 import pptx 失败时自动降级，并打印 WARNING 原因
```

两条后端共用同一份 `deck-plan.json`，检查器对二者都要求真实版式继承。

## 负测试

```bash
python tests/run_negatives.py --work "$TMP/ppt710-negatives"
```

会先跑通上述正向链路，再依次注入「版式错配 / 页数不符 / 缺图 / 编造数字」，
要求四种情况都被检出且退出码非零；全部通过时脚本退出 0。
