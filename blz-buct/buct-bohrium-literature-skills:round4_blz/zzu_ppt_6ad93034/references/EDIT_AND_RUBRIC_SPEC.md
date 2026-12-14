# PPT 生成与原位保格式精修规范（Skill 07 v4.0）

## 一、16 项自检清单（对应 `Original16rubric`）

1. **[Create/Edit 分支准确]** 论文新建先抽真图配真版式；起始稿改写优先调用 `preserve_run_replace` 原位保留字色/字号/项目符号。
2. **[真实母版继承]** 继承真实 `SlideMaster`/`SlideLayout`，绝不退化 `Blank` 伪适配。
3. **[零空白占位框]** `unused_placeholders == 0`。
4. **[真抽图禁假画]** 图片源于 `extract-pdf-figures` 或高分页面裁剪，禁用空白占位框或自编曲线。
5. **[数值与图号保真]** `missing_source_tokens == []`，不四舍五入改数。
6. **[受众/时长/页数严守]** 压缩/扩写/改受众严格符合 `/input/task.md` 硬约束。
7. **[中文 `<a:ea>` 注入]** `ea_font_ok == True`，无豆腐块。
8. **[等比插图]** `max_aspect_distortion_pct < 0.5%`。
9. **[PDF 行级零重叠]** `pdf_text_overlaps == []`。
10. **[PDF 四边零溢框]** `pdf_boundary_overflows == []`。
11. **[演讲备注互补]** `notes_coverage == 1.0`，解释过渡与论据而非复读页面文字。
12. **[全册批量一致]** 跨页标题坐标、页脚出处与字体阶梯一致。
13. **[版本对比与回退日志]** 多轮修改留存 `diff` 与 `change_records[]`。
14. **[真实渲染检查]** `soffice` + `pdftoppm` 真实生成 PDF/PNG（缺失时诚实降级不造假）。
15. **[输出契约完整]** 透传 `case_id` 及全部 `output_contract` 字段。
16. **[诚实不确定性]** 材料缺图或环境缺渲染器时披露 `uncertainty[]` 并置 `status="partial"`。

---

## 二、合成教学示例与分级回退（【合成教学示例】，切勿带入正式病例）

- **Edit Mode 示例**：给定 `/input/start_deck.pptx`（第 2 页有加粗 `22pt` 深蓝字体列有 `"Throughput +31.5% (n=6)"`）要求压紧要点并用中文展示：调用 `preserve_run_replace(shape, ["吞吐量提升 +31.5%（n=6）", "能耗下降 18.2%（p<0.01）"], cjk_font="Noto Sans CJK SC")`，完整继承加粗与深蓝主题色并写入 `<a:ea>`；随后运行 `render-and-see --starting /input/start_deck.pptx` 验证 `missing_source_tokens == []` 且 `pdf_text_overlaps == []`、`pdf_boundary_overflows == []`。
- **分级回退**：若论文图表是矢量画在 PDF 内无位图 XObject，改用 `pymupdf` `page.get_pixmap(clip=rect, dpi=200)` 按图注坐标裁剪高清 PNG；若无 `soffice` 无法导出 PDF，完成静态保真检查并置 `status="partial"`。
