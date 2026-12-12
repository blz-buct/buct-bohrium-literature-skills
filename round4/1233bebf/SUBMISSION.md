# 提交说明

## 场景

案例给的是一张意思对、但**箭头方向乱/布局乱**的流程或机制图，外加一份节点与关系数据（case.json、task.md 关系表、graph.json 等）。要求：保持内容和文字不变，只把箭头方向、连线关系、布局理对，重画一张审稿人可核对的图。

## 输入与怎么做

- 输入：`/input/case.json`（nodes/edges/output_contract）、`/input/task.md`（关系表/箭头的文字说明）、可选 `graph.json`、`nodes.csv`。
- 做法：`inspect_g02.py` 解析数据 → `plan_g02.py` 分层布局 → `render_g02.py` 渲染 PNG/SVG → `check_g02.py` 自检 → `write_g02.py` 按契约写 `result.json`。
- 关键约束：箭头方向只来自关系表；输入里没有的节点/边不画；解析失败如实标 `PARTIAL`。

## 交付物

```
/app/output/figure.png     2x 超采样位图，清晰可放大
/app/output/figure.svg     矢量版（路径 + marker + 文本）
/app/output/result.json    case_id/status/checks/notes（+ 契约要求字段）
/app/output/notes.md       节点数、连线数、自检结论、缺失说明
```

## 验证（可复现）

```bash
python scripts/selftest_g02.py     # 4 条合成用例，应输出 selftest: 4/4 passed
```

另在 `/app/work/` 里保留 `inspect.json / layout.json / check_report.json`，评审可逐条核对「关系表 → 布局 → 图像」是否一致。

## 好任务

读图的人真正要的是「这张图能不能对着关系表逐条核对」：节点数量对不上、箭头指反向、回退边画成前向边，都会让审稿人误读机制。这个任务把「重画」拆成可核对的四步（数据 → 布局 → 渲染 → 自检），把最容易被模型猜错的箭头语义变成关系表里的确定数据。

## 好作品

- 输入兼容 case.json / graph.json / nodes.csv / task.md 表格 / 箭头行五种形态，解析来源写进 `inspect.json`；
- 箭头方向只来自关系数据，不按「看起来顺」重排；
- SVG 与 PNG 同时产出，箭头、T 线、虚线都可放大核对；
- 缺数据时不编造，`notes` 如实说明。

## 好效果

4 条合成用例全部通过 `selftest: 4/4 passed`；图内自检逐节点查墨迹、逐边查线与箭头端，`result.json` 的 `checks` 与关系表逐行可对。评审若想复核，跑一遍 `scripts/selftest_g02.py` 即可看到同一结论。

## 一个诚实的边界

`check_g02.py` 只做像素级机检（框内有墨、边中有线、线末有头），它不能判断「箭头语义是否正确」——语义正确靠关系表解析。若输入本身没有关系数据，本 Skill 只画节点、不画边，并在 `notes` 明确写出，不用想象补全。
