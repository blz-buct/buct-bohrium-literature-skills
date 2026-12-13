---
name: academic-ppt-generator-editor
description: >
  Self-contained academic presentation generation and surgical editing skill (v4.0). Features
  genuine PDF embedded-figure extraction via PyMuPDF, run-level format-preserving in-place XML
  editing (preserve_run_replace) that keeps original <a:rPr> font/color/bullets intact, SlideMaster
  and SlideLayout inspection, starting-deck numeric/citation retention checks, <a:ea> CJK XML
  injection, and a PyMuPDF post-render PDF geometry audit loop to guarantee zero overlaps,
  zero boundary overflows, and clean multi-version diff logs.
version: 4.0.0
tags: [ppt-editing, ppt-generation, surgical-xml, pdf-figure-extraction, pymupdf, python-pptx]
---

# Academic Presentation Generation & Editing (v4.0) — 真抽图 + 原位保格式精修 + PDF 几何眼

本 Skill 面向 `Academic Presentation Generation and Editing` 赛题。核心直击“生成新页缺原图、改旧页毁原版式、多轮迭代无法核对前后改动”三大顽疾，将**源 PDF 真高清抽图**、**Run 级原位保格式改写（不破坏原有字体颜色与项目符号）**与**渲染后真 PDF 几何眼**集成一体。

> 容器挂载路径：`/skills/weekly-skill`
> - 核心工具（可 `import` + 可选非阻塞 CLI，`exit 0`）：`/skills/weekly-skill/scripts/ppt_surgical_editor.py`
> - 规范与自检参考：[`references/EDIT_AND_RUBRIC_SPEC.md`](references/EDIT_AND_RUBRIC_SPEC.md)

---

## 一、生成与编辑双模式铁律

1. **先判别工况再动手（Generate vs. Surgical Edit）**：
   - 先读 `/input/case.json`（只取 `case_id` 和 `output_contract`）、`/input/task.md`（受众、时长、固定页数、压缩/扩写/翻译/局部改图要求）及 `/input/` 全部文件。
   - **Generate Mode（无起始稿，论文+模板新建）**：先用 `inspect` 摸清模板版式与主题色；再用 `extract-pdf-figures` 从原论文 PDF 抽出真实高分图（**严禁画空白“图占位框”或凭空伪造曲线**）；最后基于真实母版版式构建结论式学术页面。
   - **Edit Mode（有起始 `.pptx` 需要改写/压缩/换受众/翻译/局部更新）**：**绝不推倒重建丢失原版式或实验数字！** 优先原位加载起始 `.pptx`：
     - 对修改到的文本框，调用 `from ppt_surgical_editor import preserve_run_replace`（逐段覆盖新文字同时继承原首段 `<a:rPr>` 字体/字号/加粗/主题色与项目符号缩进，并自动按中文补注入 `<a:ea>`）；
     - 未被指令涉及的页面 100% 保持原样不动；
     - 增删或重排页面时必须同步更新 `change_records[]` 并用 `diff` 输出逐页前后对照日志。
2. **数据事实、图号与比例刚性校验**：
   - 页面数字、单位、有效样本数、图注编号与引用章节必须与源论文和起始稿完全一致；
   - 嵌入图像一律用真实像素比例缩放（纵横比误差 `< 0.5%`）；
   - 保存前删尽未用空占位符（`unused_placeholders == 0`），每页配写互补 `speaker_notes`（说明口头节奏与补充依据，不复读正文）。
3. **Render → PDF Geometry Eye → 定向微修 → Re-Render**：
   - 使用 `render-and-see` 在 `soffice` + `pdftoppm` 真实渲染 PDF 上跑行级碰撞与溢框检测，同时检查 `missing_source_tokens`（防止改写把原数字或 `Fig. X` 删漏），全部清零后再交付 `result.json`。工具缺失时诚实置 `status="partial"`，绝不造假截图。

---

## 二、4 阶段操作流水线（预算 64 req / 900s）

- **Phase 1（Req 1–8）— 探环境、抽论文原图、盘点模板或起始稿**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/ppt_surgical_editor.py env-check
  python3 -B /skills/weekly-skill/scripts/ppt_surgical_editor.py inspect --pptx /input/<deck_or_tpl.pptx>
  python3 -B /skills/weekly-skill/scripts/ppt_surgical_editor.py extract-pdf-figures --pdf /input/<paper.pdf> --out-dir /app/work/extracted_figs
  ```
- **Phase 2（Req 9–24）— 生成或原位手术改稿，早落盘初版 `.pptx` 与 `result.json`**：
  - Edit Mode 脚本内导入核心函数示例：
    ```python
    import sys
    sys.path.insert(0, "/skills/weekly-skill/scripts")
    from ppt_surgical_editor import preserve_run_replace, fit_picture_in_box, remove_unused_placeholders
    ```
  - 跑首轮渲染+几何眼核验：
    ```bash
    python3 -B /skills/weekly-skill/scripts/ppt_surgical_editor.py render-and-see \
      --pptx /app/output/<edited>.pptx --out-dir /app/work/previews \
      --template /input/<tpl_or_start.pptx> --starting /input/<start_if_any.pptx>
    ```
- **Phase 3（Req 25–44）— 按几何眼报告修清重叠、溢框、丢字与空框后重渲染**：
  - 重点排查：`pdf_text_overlaps`、`pdf_boundary_overflows`、`missing_source_tokens`、`unused_placeholders`、`aspect_ratio_distortion`、`ea_font_ok` 与 `notes_coverage`。
- **Phase 4（Req 45+）— 多版本 `diff` 记录与非阻塞终检**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/ppt_surgical_editor.py diff --before /input/<start.pptx> --after /app/output/<edited>.pptx
  python3 -B /skills/weekly-skill/scripts/ppt_surgical_editor.py validate --result /app/output/result.json --case /input/case.json --output-dir /app/output
  ```
