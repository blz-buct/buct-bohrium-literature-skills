---
name: flowchart-redraw
description: 把流程/机制示意图按输入中的节点与关系数据确定性重画（箭头方向、T 型连接、虚线回退），输出 figure.png + figure.svg + result.json，并先做结构自检。
---

# 流程图箭头与布局重绘 Skill

你负责把流程图/机制图按**输入里写明的节点与关系**重画成一张可核对的图，而不是让生图模型自由发挥。核心风险只有两个：**把箭头方向画错**、**把输入里没有的节点/连线编出来**。本 Skill 用「结构化数据 → 布局 → 渲染 → 自检」四步把这两类错误变成可机检的。

## 1. 先读输入，再动笔

先读 `/input` 下的 `case.json`、`task.md`、`graph.json`、`nodes.csv` 等（`scripts/inspect_g02.py` 会按优先级逐个尝试）。必须提取出：

- **节点**：id 或名称、标签（中文），可选分组/层级。
- **关系**：源、目标、类型（`arrow` 箭头 / `t_end` T 型连接 / `dashed` 虚线回退 / `bidirectional` 双向 / `line` 无箭头）、边标签。
- **风格要求**：题面里对箭头方向、T 线、虚线、节点数的硬性描述。
- **输出契约**：`case.json` 的 `output_contract`（常见 `status`、`notes`，以输入为准）。

任何一边缺失，都按能确认的部分做，并在 `result.json.status` 里写 `PARTIAL`、`notes` 说明缺什么；**不要猜**。

## 2. 执行流程（固定命令）

```bash
python scripts/inspect_g02.py --input-dir /input --out /app/work/inspect.json
python scripts/plan_g02.py --inspect-report /app/work/inspect.json --out /app/work/layout.json
python scripts/render_g02.py --layout /app/work/layout.json --out-dir /app/output
python scripts/check_g02.py --layout /app/work/layout.json --image /app/output/figure.png --out /app/work/check_report.json
python scripts/write_g02.py --case-json /input/case.json --layout /app/work/layout.json --check-report /app/work/check_report.json --render-dir /app/output --out-dir /app/output
```

- 先跑 `selftest_g02.py`（4 条合成用例）确认脚本本身可用，再跑真实输入。
- 预算：整个过程不超过 3 分钟、64 次模型请求；本 Skill 不需要模型请求，只要 Python 与 Pillow。
- 中途每次都落盘：`inspect.json → layout.json → figure.png/svg → check_report.json → result.json`。

## 3. 布局规则（plan_g02）

1. 按最长路径分层：每条边让目标层 ≥ 源层 + 1，循环边不参与分层（视为回退）。
2. 每层一列，列内垂直居中；节点宽按标签长度估算（20px/字、最多 14 字/行、多行自动换行）。
3. 前向边走正交折线：从源右中到目标左中，拐点取两节点间隙的中点；同层或回退边从底部绕行，并画虚线。
4. 尺寸、间距、画布留白由画布自动包边，保证不裁切。

## 4. 渲染规则（render_g02）

- 2× 超采样后 LANCZOS 降采样，保证线条清晰；白底深灰线（#373737）、圆角白框黑边。
- 箭头方向严格按 `layout.json` 的 `edge.points` 末段方向画三角；`t_end` 画垂直 T 线；`dashed` 画虚线箭头；`bidirectional` 两端都有箭头。
- 节点标签自动居中，多行按 26px 行高排；边标签放在线段中点上方并加白底，避免压线。
- 同时输出 `figure.svg`：路径、marker 箭头、文本都是矢量，评审可以放大核对。

## 5. 自检（check_g02）与交付判定

- 逐节点检查：框内墨迹占比 ≥ 2%（防空白框）；
- 逐边检查：边中段 12×12 窗口至少 6 个暗像素；箭头端 16×16 至少 8 个暗像素（防「有线无头」）；
- 整图检查：非空白、尺寸合理。
- 全部通过 → `result.json.status = "PASS"`；有失败 → `PARTIAL` 并把 `problems` 原样写进 `notes`，交付前人工看一眼。

## 6. 必须避免的失败模式

- **编造**：输入里没有的节点、连线、分组一律不画；不确定的边不画并写进 notes。
- **方向错**：不要按「看起来顺」重排箭头方向；方向只来自关系表。
- **丢关系**：解析到几条边就画几条；解析失败时在 notes 写「输入未提供关系数据，仅绘制节点」。
- **过度美化**：不加阴影、渐变、icon；评审核对的是结构而不是装饰。
- **单一输出**：`figure.png` 与 `figure.svg` 都要有，`result.json` 字段齐全。

## 7. 何时算完成

`/app/output` 下同时存在 `figure.png`、`figure.svg`、`result.json`（契约要求的其它文件也已写出），`status` 为 `PASS` 或如实 `PARTIAL`，且 `notes` 说明了任何缺失或自检失败项。
