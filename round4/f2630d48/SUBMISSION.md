# 提交说明

## 好任务

科研图里的文字标签常有三类问题：拼写/符号错误、单位写法不统一、更换长标签或做中英双语时文字拥挤。本 Skill 面向「**只改文字、不动图形**」这一类任务：输入是原图 + 术语对照表（有位置时附 bbox），产出是改好文字的图 + 逐条核对表。不处理的情况明确排除：重绘图形、改数据、改配色、改版式。

## 好作品

- 入口 `SKILL.md` 给步骤与判定规则；`scripts/relabel_g04.py` 是确定性管线（Pillow，无模型请求）；
- 有 bbox → 原位替换（白底覆盖 + 字号自适应 + 双语格式「中文（English）」）；无 bbox → 底部对照栏，绝不乱写图内区域；
- `scripts/selftest_g04.py` 覆盖两种模式；`references/` 写明术语表与 bbox 格式；`labels_check.md` 逐条可核对；
- 未拿到的术语、放不下的标签写进 `uncertainties`，不臆造。

## 好效果

本机用合成图验证：原位替换模式（2 个标签）`status=PASS`、输出图标签变为「温度（Temperature）」；对照栏模式 `status=PARTIAL` 且 `uncertainties` 明确说明未做原位替换。局限：没有 OCR，输入不给 bbox 时只能做对照栏；极端小 bbox 会跳过并在核对表中标注。

## 输入与交付

输入：`/input/case.json`（terms、labels[].bbox、语言版本）、`/input/figure.png`。
交付：`/app/output/figure.png`、`labels_check.md`、`result.json`（case_id/status/mode/terms/changes/uncertainties/summary）。

## 验证

```bash
python scripts/selftest_g04.py   # 应输出 selftest: 2/2 passed
```

## 一个诚实的边界

本 Skill 不做 OCR：如果输入没有给文字位置，它不会猜图里字在哪，只追加双语对照栏并在 `uncertainties` 说明。这样宁可少改，也不在图上乱涂。
