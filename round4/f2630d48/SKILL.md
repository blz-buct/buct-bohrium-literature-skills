---
name: label-bilingual-fix
description: 按输入给定的中英对照表与文字位置，把图内标签改成双语/译文（原位替换或底部对照栏），保持图形、数据与版式不变，并输出标签核对表与 result.json。
---

# 图内文字修正与中英双语排版 Skill

你负责把图内文字标签按**输入的术语对照表**改成正确写法（补译、替换、双语），不碰图形、数据、配色与版式。核心风险有三：**改错术语**、**文字压住图形/越出画布**、**改动范围超出允许**。本 Skill 用「数据 → 原位替换 → 尺寸自适应 → 核对表」四步把前两类变成可检查的。

## 1. 读输入

- **图**：`/input` 下的 `figure.png` 等（`case.json.image` 或目录里第一张图片）。
- **术语表**：`terms|translations|对照表`，形如 `[{source, target}]` 或 `{中文: English}`。
- **文字位置**：`labels|texts|text_boxes`，形如 `[{text, bbox:[x0,y0,x1,y1], font_size}]`；有 bbox 才能原位替换。
- **语言版本要求**：中文 / 英文 / 双语（默认双语「中文（English）」）。
- **允许修改范围**：只允许改标签文字，刻度数值、单位、图例符号、图形一律不动。

## 2. 两种模式（按输入自动选）

- **A 原位替换（有 bbox）**：对每个标签的 bbox 覆盖白底 → 写「原词（译词）」→ 字号自适应 bbox（最小 8px，宁可换行也不越界）。
- **B 对照栏（无 bbox）**：不改图内区域，在图片底部追加一行一条的「中文 → English」对照栏；在 `result.json.uncertainties` 说明「未拿到图内文字位置，未做原位替换」。

模式选择不由意愿决定，只由输入是否有 bbox 决定；B 模式绝不在原图区域乱写文字。

## 3. 固定命令

```bash
python scripts/relabel_g04.py --input-dir /input --out-dir /app/output --work-dir /app/work
```

- 先跑 `python scripts/selftest_g04.py`（A/B 两条合成用例）确认脚本可用。
- 输出：`/app/output/figure.png`、`/app/output/labels_check.md`、`/app/output/result.json`。
- 预算：≤3 分钟、不需要模型请求（纯 Pillow）。

## 4. 渲染规则

- 标签颜色统一深灰（#141414），白底覆盖范围只限 bbox，不外扩；
- 字号先按 bbox 高度估算，再逐级缩小直到文字宽高都放进 bbox；
- 双语格式固定「中文（English）」，中英文同字号；
- 不改动 bbox 之外的任何像素；对照栏加在图片底部空白处，不遮挡原图。

## 5. 交付前的核对（必须）

1. 逐条对照：`labels_check.md` 里每行「原文字 → 处理后」都能在 `terms` 里找到依据；
2. 术语表未覆盖的专有名：保留原文并写进 `uncertainties`，不擅自翻译；
3. 若某标签 bbox 过小（<4px）无法放字：跳过并写进 `uncertainties`，不要硬挤；
4. `result.json.status`：全部完成 → `PASS`；用了对照栏或有未处理项 → `PARTIAL`；无术语表且无标签 → `FAIL` 并说明。

## 6. 失败模式红线

- 不得改数据、单位、刻度数值、图例符号；
- 不得为塞下文字缩小到不可读，也不得让文字越出画布或压住曲线/图形；
- 不得臆造术语表里没有的译名；
- 不得把整张图重绘或重排版式——只改标签。
