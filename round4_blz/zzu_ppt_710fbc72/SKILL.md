---
name: academic-ppt-template-adapter
description: >
  Breakthrough academic presentation template and layout adaptation skill (v4.0) equipped with a
  Post-Render Geometry Eye for text-only agents. Inspects real theme1.xml colors/fonts, SlideMaster
  and SlideLayout placeholder geometries, non-placeholder decorative keep-out zones, and any
  starting deck numeric/citation inventory first; enforces genuine master inheritance, visual
  assertion-evidence design, <a:ea> CJK XML injection, strict aspect-ratio fitting, and iterative
  PyMuPDF/pdfplumber post-render PDF bounding-box overlap/overflow/font-substitution verification.
version: 4.0.0
tags: [pptx-template, geometry-eye, pymupdf, slide-master, layout-adaptation, python-pptx]
---

# Academic Presentation Template & Layout Adaptation (v4.0) — 渲染几何眼 + 科学汇报工艺

为什么很多看似“格式检查全绿”的学术 PPT 在审阅与评分中拿不到高分？因为两大原因：
1. **纯文本 Agent 看不见渲染画面**：`python-pptx` 保存的坐标不等于 LibreOffice 渲染后的真实字块高度与换行碰撞；只有检查**真实导出的 PDF 文本块/图像 bbox 与嵌入字体**，才能“看见”文字重叠、溢边界、隐性字体替换或白边裁剪；
2. **仅有技术过关不等于好科研汇报**：把论文拆成一页页干瘪列表、丢失母版主题色、`Blank` 乱放框、或改丢起始稿的实验数字与图表引用，都会在科学质量评判中被大幅扣分。

> 容器挂载路径：`/skills/weekly-skill`
> - **核心突破工具（非阻塞只读核验+渲染几何眼，`exit 0`）**：`/skills/weekly-skill/scripts/ppt_geometry_eye.py`
> - 精简参考规范（按需查阅）：
>   - [`references/ADAPTATION_AND_RUBRIC_SPEC.md`](references/ADAPTATION_AND_RUBRIC_SPEC.md) — 版式几何映射、等比公式与 16 项交付自检表
>   - [`references/EXAMPLES_AND_FALLBACKS.md`](references/EXAMPLES_AND_FALLBACKS.md) — 合成教学示例与缺版式/缺字体/无 `soffice` 分级回退

---

## 一、五条刚性工程与科学汇报原则

1. **先做 `deep-inspect` 勘察主题色、装饰禁区与起始稿内容（绝不盲目清页）**：
   - 运行 `deep-inspect` 获取三类关键事实：
     1) `theme_colors`（`dk1`, `lt1`, `accent1`..`accent6`）与主题字体；
     2) **母版/版式非占位符装饰保护区 `keep_out_zones[]`**（例如校徽 Logo、顶部色带、页脚版权条坐标）——任何正文、图片、表格严禁侵入这些禁区；
     3) 是否存在真实起始演示稿（Mode B）。
   - **Mode A（论文+空白/示范模板）**：用 `drop_rel` + `del sldIdLst[i]` 安全清除示范样页，100% 保留全部 `slide_masters` 与 `slide_layouts`；
   - **Mode B（起始演示稿 + 目标模板/改版要求）**：**绝不误删起始稿内容！** 先清单化保留原稿所有页面标题、关键数字（如 `24.3%`、`p<0.01`、`n=12`）、图号引用（`Fig. 2`、`Table 1`）、插图与备注，逐页无损迁移至目标模板真实 `SlideLayout` 占位符，并在 `render-and-see --starting <start.pptx>` 验证 `missing_source_tokens == []`。
2. **真实母版继承 + 按几何匹配版式（禁止全册 `Blank` 或硬编码 `layouts[0]`）**：
   - 根据 `deep-inspect` 返回的占位符 `(idx, type, name, left_in, top_in, width_in, height_in)` 选择匹配版式（Cover / Section / Title+Content / Two-Content / Title-Only 放宽表宽图）；
   - 每页保留母版装饰与配色基调，文字主色优先沿用模板 `theme_colors["dk1"]` 与 `accent1`，保存前**务必删除本页未使用的空占位符 XML 节点**，彻底清除“Click to add...”幽灵框。
3. **科学汇报黄金视觉规则（拒绝大段堆字与连续三页纯列表）**：
   - **Assertion-Evidence 结论式标题**：页标题用简练科研结论（如 `"Catalyst B Raises Conversion by 24.3% Without Selectivity Loss"`），不要用 `"Results"` 或 `"Method"` 空洞标题；
   - **每页视觉锚点 + 严控单页字数**：核心结果/方法页尽量做到“左论点右图”或“原论文高分抽图 + KPI 核心指标卡片 / 原生 `python-pptx` 精简数据对比表”；从源 PDF 提取真实高分辨率图表可用 `pymupdf`（`page.get_images()`）或 `pdftoppm` 裁剪，**绝不编造数据重绘**；
   - **严守固定条件与来源注脚**：严格落实 `/input/task.md` 指定的听众、报告时长、固定页数；每页内容页底角或固定页脚写清论文出处（如 `Source: Sec. 3.2, Fig. 2A (p. 5)`），全部内容页配写互补 `speaker_notes`（讲清“为什么重要、怎么过渡、何时分配几秒”）。
4. **严格等比缩放 + Linux `<a:ea>` 中文字体防豆腐块**：
   - 任何插图必须按原像素比例 `scale = min(box_w / pw, box_h / ph)` 缩放，纵横比误差 `< 0.5%`；
   - 含中文/东亚字符时，**必须把容器实测安装字体同时写入 `run.font.name` 与 `<a:ea typeface="..."/>` XML**，且避开 `keep_out_zones[]`。
5. **Render → Geometry Eye → 修清问题 → Re-Render 闭环**：
   - 必须通过 `ppt_geometry_eye.py render-and-see` 在真实生成的 `.pdf` 上检查：
     - `pdf_text_overlaps == []`（真实渲染字块零重叠）
     - `pdf_boundary_overflows == []`（真实渲染字块零出界）
     - `pdf_keepout_collisions == []`（未遮挡母版 Logo/装饰带）
     - `unused_placeholders == 0`、`max_aspect_distortion_pct < 1.0`、`ea_font_ok == True`、`notes_coverage == 1.0`、`missing_source_tokens == []`
   - 若工具缺失（如缺 `soffice`），诚实写入 `uncertainty[]` 并置 `status="partial"`，绝不伪造 PDF/PNG。

---

## 二、4 阶段预算节奏（Budget Pacing: 64 req / 900s）

- **Phase 1（Req 1–7）— 勘察母版几何、主题色板与起始稿/论文事实**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/ppt_geometry_eye.py env-check
  python3 -B /skills/weekly-skill/scripts/ppt_geometry_eye.py deep-inspect --pptx /input/<template.pptx> [--starting /input/<starting.pptx>]
  ```
  同时通读 `/input/case.json`（只取 `case_id` 和 `output_contract`）、`/input/task.md` 与 `/input/` 原论文 PDF（`pdftotext -layout` / `pymupdf` 抽图），定下全册精确逐页规划表。
- **Phase 2（Req 8–22）— 原生 `python-pptx` 生成初稿并第一次渲染+几何眼扫描**：
  - 使用下方“原生核心代码片段”编写 `/app/work/build_deck.py`，产出 `/app/output/<deck>.pptx` 与初版 `/app/output/result.json`（早落盘防超时）；
  - 立即执行几何眼自审：
    ```bash
    python3 -B /skills/weekly-skill/scripts/ppt_geometry_eye.py render-and-see \
      --pptx /app/output/<deck>.pptx --out-dir /app/work/previews \
      --template /input/<template.pptx> [--starting /input/<starting.pptx>]
    ```
- **Phase 3（Req 23–44）— 根据几何眼精确坐标报告逐项微修重渲染**：
  - 按 `render-and-see` 指出的精确页码、字体替换警告、碰撞坐标、越界超距（如 `"Slide 4 overflow bottom +14pt"` / `"Text overlap on Slide 3"`）和装饰区侵入坐标，定向微调文本框高度/字号/图片安全区并重跑 `build_deck.py` 与 `render-and-see`，直到所有碰撞与溢框清零。
- **Phase 4（Req 45+）— 完善页级溯源与非阻塞契约验证**：
  - Mode B 时运行 `diff --before /input/<starting.pptx> --after /app/output/<deck>.pptx`；
  - 将最终真实渲染 PDF/PNG、`slide_evidence_mapping[]`、`fidelity_report`、`sources`、`uncertainty` 与 `change_records` 写入 `/app/output/result.json`，执行终检：
    ```bash
    python3 -B /skills/weekly-skill/scripts/ppt_geometry_eye.py validate --result /app/output/result.json --case /input/case.json --output-dir /app/output
    ```

---

## 三、原生 `python-pptx` 核心片段（高可控、零外部依赖）

```python
import io
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from xml.sax.saxutils import escape as xml_escape

def clear_sample_slides_keep_masters(prs):
    # 仅在 Mode A 清理模板自带空白示范页时调用；Mode B 保留起始稿全量内容！
    sldIdLst = prs.slides._sldIdLst
    for i in range(len(sldIdLst) - 1, -1, -1):
        prs.part.drop_rel(sldIdLst[i].rId)
        del sldIdLst[i]

def remove_empty_placeholders(slide):
    for ph in list(slide.placeholders):
        if ph.has_text_frame and not ph.text_frame.text.strip():
            sp = ph._element
            sp.getparent().remove(sp)

def set_text_with_cjk(shape, lines, max_pt=16, min_pt=11.5, cjk_font="Noto Sans CJK SC", bold=False, hex_color=None):
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    box_h_pt = max(24.0, (shape.height or 914400) / 12700.0)
    box_w_pt = max(60.0, (shape.width or 914400) / 12700.0)
    pt = float(max_pt)
    while pt > min_pt:
        cpl = max(12.0, box_w_pt / (pt * 0.65))
        est_lines = sum(max(1.0, len(s) / cpl) for s in lines) + 0.4 * max(0, len(lines) - 1)
        if est_lines * pt * 1.32 <= box_h_pt * 0.90:
            break
        pt -= 1.0
    rgb = RGBColor.from_string(hex_color.lstrip("#")) if hex_color else None
    safe_font = xml_escape(cjk_font, {'"': "&quot;", "'": "&apos;"})
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(4)
        run = p.add_run()
        run.text = line
        run.font.size = Pt(pt)
        run.font.bold = bold
        run.font.name = cjk_font
        if rgb is not None:
            run.font.color.rgb = rgb
        rPr = run._r.get_or_add_rPr()
        for old in rPr.findall(qn("a:ea")):
            rPr.remove(old)
        rPr.append(parse_xml(f'<a:ea xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="{safe_font}"/>'))

def add_picture_fit_box(slide, img_path, box_left, box_top, box_w, box_h):
    with Image.open(img_path) as im:
        pw, ph = im.size
    ratio = pw / max(1, ph)
    target_w = box_w
    target_h = int(target_w / ratio)
    if target_h > box_h:
        target_h = box_h
        target_w = int(target_h * ratio)
    left = int(box_left + (box_w - target_w) / 2)
    top = int(box_top + (box_h - target_h) / 2)
    return slide.shapes.add_picture(str(img_path), left, top, width=target_w, height=target_h)
```
