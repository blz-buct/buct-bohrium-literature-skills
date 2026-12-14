#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entry point: case.json + paper/materials -> .pptx + evidence map + result.json.

    python scripts/build_deck.py --input /input --work /app/work --out /app/output

Pipeline
  1. read case.json (+ any md/txt/docx/pdf material under /input)
  2. extract_outline  -> outline.json          (headings, bullets, figures, numbers)
  3. plan_deck        -> deck_plan.json + evidence_map.json (verbatim quotes)
  4. render deck.pptx -> python-pptx when importable, else pure-stdlib OOXML
  5. render_preview   -> preview/ (honest fidelity label)
  6. check_deck       -> check_report.json      (exit 3 if it fails)
  7. assemble_result  -> result.json + summary.md

No network, no pip install, no credentials. Exit codes: 0 ok, 1 fatal (no deck),
3 deck produced but self-check failed (result.json documents it).
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _util as U  # noqa: E402
import extract_outline as EO  # noqa: E402
import plan_deck as PD  # noqa: E402
import check_deck as CD  # noqa: E402
import assemble_result as AR  # noqa: E402

INK = "1F2937"
NAVY = "1F3864"
ACCENT = "2563EB"
MUTED = "6B7280"
RULE = "E5E7EB"
LIGHT = "CBD5E1"

DEFAULT_CONTRACT = {
    "case_id": "", "status": "", "slides": "", "outputs": "",
    "evidence": "", "limitations": "", "summary": "",
}


# --------------------------------------------------------------------------- pptx backend
def _load_pptx():
    # Escape hatch used by the package's own tests (and by users who want to
    # exercise the zero-dependency path on a machine that has python-pptx).
    if os.environ.get("PPTX_FORCE_STDLIB") == "1":
        return False
    try:
        import pptx  # noqa: F401
        return True
    except Exception:
        return False


def _px():
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.oxml.ns import qn, nsdecls
    from pptx.oxml import parse_xml
    return Presentation, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, qn, nsdecls, parse_xml


def _style_run(run, size, color=INK, bold=False, italic=False, font="Microsoft YaHei"):
    Presentation, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, qn, nsdecls, parse_xml = _px()
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = font
    try:
        run.font.color.rgb = RGBColor.from_string(color)
    except Exception:
        pass
    rpr = run._r.get_or_add_rPr()
    if rpr.find(qn("a:ea")) is None and font:
        try:
            rpr.append(parse_xml('<a:ea %s typeface="%s"/>' % (nsdecls("a"), font)))
        except Exception:
            pass


def _autofit(tf):
    """Ask PowerPoint to shrink text instead of overflowing the box."""
    try:
        from pptx.oxml.ns import qn, nsdecls
        from pptx.oxml import parse_xml
        body = tf._txBody.find(qn("a:bodyPr"))
        if body is None:
            return
        for tag in ("a:noAutofit", "a:spAutoFit", "a:normAutofit"):
            el = body.find(qn(tag))
            if el is not None:
                body.remove(el)
        el = parse_xml('<a:normAutofit %s/>' % nsdecls("a"))
        body.insert(0, el)
    except Exception:
        pass


def _box(slide, l, t, w, h, anchor=None):
    Presentation, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, qn, nsdecls, parse_xml = _px()
    tb = slide.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor or MSO_ANCHOR.TOP
    _autofit(tf)
    return tb


def _rect(slide, l, t, w, h, color):
    Presentation, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, qn, nsdecls, parse_xml = _px()
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(l), Inches(t), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = RGBColor.from_string(color)
    shp.line.fill.background()
    try:
        shp.shadow.inherit = False
    except Exception:
        pass
    return shp


def _run_paras(tb, items, size, color=INK, bold=False, italic=False, space=8, glyph="",
               align=None, font="Microsoft YaHei", line=1.05):
    Presentation, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, qn, nsdecls, parse_xml = _px()
    tf = tb.text_frame
    first = True
    for item in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.space_after = Pt(space)
        p.line_spacing = line
        if align is not None:
            p.alignment = align
        run = p.add_run()
        run.text = (glyph + item).strip() if glyph else item
        _style_run(run, size, color=color, bold=bold, italic=italic, font=font)


def _add_notes(slide, text):
    try:
        slide.notes_slide.notes_text_frame.text = text
    except Exception:
        pass


ROLE_LABEL = {"background": ("背景", "Background"), "method": ("方法", "Method"),
              "results": ("结果", "Results"), "experiment": ("实验", "Experiment"),
              "limitation": ("局限", "Limitations"), "conclusion": ("结论", "Conclusion"),
              "related": ("相关工作", "Related work"), "discussion": ("讨论", "Discussion"),
              "gap": ("问题", "Problem"), "overview": ("概览", "Overview"),
              "agenda": ("目录", "Agenda")}


def _design_slide(prs, s, total, lang):
    Presentation, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, qn, nsdecls, parse_xml = _px()
    blank = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank)
    W, H = 13.333, 7.5
    role = s.get("role") or "content"
    if role in ("title", "closing"):
        _rect(slide, 0, 0, W, H, NAVY)
        _rect(slide, 0.9, 1.02 if role == "title" else 2.12, 1.3, 0.06, ACCENT)
        title_len = len(s.get("title") or "")
        size = 36 if title_len <= 14 else (32 if title_len <= 24 else 28)
        title = _box(slide, 0.9, 1.22 if role == "title" else 2.32, 12.0, 2.1)
        _run_paras(title, [s.get("title", "")], size, color="FFFFFF", bold=True, space=0)
        sub = s.get("subtitle") or ""
        if sub:
            box = _box(slide, 0.92, 3.62 if role == "title" else 4.05, 11.6, 0.9)
            _run_paras(box, [x.strip() for x in sub.split("\n") if x.strip()],
                       16 if role == "title" else 18, color=LIGHT, space=6)
        src = s.get("source") or ""
        if src:
            box = _box(slide, 0.92, 6.5, 11.0, 0.4)
            _run_paras(box, [src], 10, color=LIGHT, space=0)
        _add_notes(slide, s.get("notes", ""))
        return slide

    _rect(slide, 0.0, 0.0, W, 0.10, ACCENT)
    title_box = _box(slide, 0.9, 0.38, 10.4, 0.85)
    _run_paras(title_box, [s.get("title", "")], 25, color=NAVY, bold=True, space=0)
    tag = ROLE_LABEL.get(role) if role != "agenda" else None
    if tag:
        label = _box(slide, 11.05, 0.5, 1.4, 0.4)
        _run_paras(label, [tag[0] if lang == "zh" else tag[1]], 9, color=MUTED, space=0,
                   align=PP_ALIGN.RIGHT)
    _rect(slide, 0.9, 1.28, 11.53, 0.014, RULE)

    bullets = s.get("bullets") or []
    take = s.get("takeaway") or ""
    visual = s.get("visual") or {}
    has_pic = bool(visual.get("exists") and visual.get("path"))
    if role == "agenda":
        _design_agenda(slide, bullets)
    else:
        body_w = 5.45 if has_pic else 11.55
        body = _box(slide, 0.9, 1.80, body_w, 3.55)
        if not bullets and not has_pic:
            _run_paras(body, [take or s.get("title", "")], 20, color=INK, space=8, line=1.25)
        elif bullets:
            size, space = U.fit_bullets(bullets, body_w, 3.45)
            _run_paras(body, bullets, size, color=INK, space=space, glyph="\u2022  ", line=1.2)
    if take:
        _rect(slide, 0.9, 5.55, 11.55, 0.92, "EEF2FF")
        _rect(slide, 0.9, 5.55, 0.07, 0.92, ACCENT)
        band = _box(slide, 1.12, 5.60, 11.15, 0.82, anchor=MSO_ANCHOR.MIDDLE)
        tf = band.text_frame
        p = tf.paragraphs[0]
        p.space_after = Pt(0)
        r1 = p.add_run()
        r1.text = "本页结论  " if lang == "zh" else "Takeaway  "
        _style_run(r1, 11, color=ACCENT, bold=True)
        r2 = p.add_run()
        r2.text = take
        _style_run(r2, 14, color=NAVY, bold=True)
    if has_pic:
        try:
            slide.shapes.add_picture(visual["path"], Inches(6.6), Inches(1.62),
                                     Inches(5.8), Inches(3.35))
        except Exception:
            pass
        cap = _box(slide, 6.6, 5.02, 5.8, 0.36)
        _run_paras(cap, [visual.get("caption") or visual.get("label") or ""], 9,
                   color=MUTED, space=0)
    footer = _box(slide, 0.9, 7.0, 9.6, 0.34)
    _run_paras(footer, [s.get("source") or ""], 9, color=MUTED, space=0)
    num = _box(slide, 11.9, 7.0, 0.6, 0.34)
    _run_paras(num, ["%d / %d" % (s.get("index", 0), total)], 9, color=MUTED, space=0,
               align=PP_ALIGN.RIGHT)
    _add_notes(slide, s.get("notes", ""))
    return slide


def _design_agenda(slide, items):
    """Numbered two-column agenda cards; fills the slide instead of one thin column."""
    Presentation, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, qn, nsdecls, parse_xml = _px()
    items = [x for x in items if str(x).strip()]
    cols = 2 if len(items) > 4 else 1
    per = (len(items) + cols - 1) // cols
    card_w = 5.55 if cols == 2 else 11.3
    for i, item in enumerate(items):
        col, row = divmod(i, per)
        x = 0.9 + col * 6.0
        y = 2.0 + row * 1.30
        _rect(slide, x, y, card_w, 1.10, "F8FAFC")
        _rect(slide, x, y, 0.06, 1.10, ACCENT)
        num = _box(slide, x + 0.20, y + 0.21, 0.7, 0.68, anchor=MSO_ANCHOR.MIDDLE)
        _run_paras(num, ["%02d" % (i + 1)], 20, color=ACCENT, bold=True, space=0)
        label = _box(slide, x + 0.95, y + 0.19, card_w - 1.12, 0.72,
                     anchor=MSO_ANCHOR.MIDDLE)
        _run_paras(label, [item], 19, color=NAVY, bold=False, space=0)


def generate_designed(plan, out_path, lang="zh"):
    Presentation, *_ = _px()
    prs = Presentation()
    prs.slide_width = 12192000
    prs.slide_height = 6858000
    slides = plan.get("slides", [])
    for s in slides:
        _design_slide(prs, s, len(slides), lang)
    prs.core_properties.title = plan.get("title", "")
    prs.core_properties.author = "academic-deck-skill"
    prs.save(str(out_path))
    return {"backend": "python-pptx", "mode": "designed", "images": 0}


def _pick_layout(prs, kind):
    from pptx.enum.shapes import PP_PLACEHOLDER
    layouts = list(prs.slide_layouts)
    if not layouts:
        return None
    if kind == "title":
        return layouts[0]
    body_types = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE}
    for lay in layouts:
        try:
            if any(p.placeholder_format.type in body_types for p in lay.placeholders):
                return lay
        except Exception:
            continue
    return layouts[min(1, len(layouts) - 1)]


def _fill_placeholder(ph, items, glyph="", italic=False):
    tf = ph.text_frame
    tf.clear()
    first = True
    for item in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        run = p.add_run()
        run.text = (glyph + item) if glyph else item
        run.font.italic = italic
    _autofit(tf)


def generate_from_template(plan, template, out_path):
    Presentation, *_ = _px()
    from pptx.enum.shapes import PP_PLACEHOLDER
    prs = Presentation(str(template))
    slides = plan.get("slides", [])
    for i, s in enumerate(slides):
        kind = "title" if s.get("role") == "title" else "content"
        layout = _pick_layout(prs, kind)
        slide = prs.slides.add_slide(layout) if layout is not None else prs.slides.add_slide(prs.slide_layouts[0])
        title_ph = slide.shapes.title
        if title_ph is not None:
            _fill_placeholder(title_ph, [s.get("title", "")])
        role = s.get("role")
        if role == "title":
            sub = [x.strip() for x in (s.get("subtitle") or "").split("\n") if x.strip()]
            body = None
            for ph in slide.placeholders:
                if ph.placeholder_format.idx == 1 and ph is not title_ph:
                    body = ph
                    break
            if body is not None and sub:
                _fill_placeholder(body, sub)
            continue
        body = None
        for ph in slide.placeholders:
            if ph is title_ph:
                continue
            try:
                if ph.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT):
                    body = ph
                    break
            except Exception:
                continue
        if body is not None:
            if s.get("bullets"):
                _fill_placeholder(body, s["bullets"], glyph="\u2022 ")
            elif s.get("takeaway"):
                _fill_placeholder(body, [s["takeaway"]])
        else:
            Presentation2, Inches, Pt, RGBColor, MSO_ANCHOR, PP_ALIGN, MSO_SHAPE, *_ = _px()
            tb = slide.shapes.add_textbox(Inches(0.9), Inches(1.6), Inches(11.5), Inches(4.4))
            tf = tb.text_frame
            tf.word_wrap = True
            _autofit(tf)
            items = s.get("bullets") or [s.get("takeaway") or ""]
            first = True
            for b in items:
                p = tf.paragraphs[0] if first else tf.add_paragraph()
                first = False
                r = p.add_run()
                r.text = "\u2022 " + b
        _add_notes(slide, s.get("notes", ""))
        # drop leftover empty placeholders so no "Click to add text" remains
        for ph in list(slide.placeholders):
            try:
                if ph is not title_ph and ph.has_text_frame and not ph.text_frame.text.strip():
                    el = ph._element
                    el.getparent().remove(el)
            except Exception:
                pass
    prs.core_properties.title = plan.get("title", "")
    prs.save(str(out_path))
    return {"backend": "python-pptx", "mode": "template", "images": 0,
            "template": str(template)}


# --------------------------------------------------------------------------- edits
EDIT_RE = re.compile(
    r"(?:slide|第)\s*(\d+)\s*(?:页)?\s*[:：]?\s*[“\"'「]?(.+?)[”\"'」]?\s*"
    r"(?:->|→|=>|替换为|改成|改为)\s*[“\"'「]?(.+?)[”\"'」]?\s*$", re.I)


def parse_edits(case):
    raw = (case.get("edits") or case.get("edit_instructions") or case.get("revisions")
           or case.get("changes") or [])
    edits = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                find = item.get("find") or item.get("old") or item.get("from")
                repl = item.get("replace") or item.get("new") or item.get("to")
                if find is None or repl is None:
                    continue
                edits.append({"slide": U.safe_int(item.get("slide") or item.get("page"), 0),
                              "find": str(find), "replace": str(repl),
                              "reason": item.get("reason", "")})
            elif isinstance(item, str):
                edits.extend(_parse_edit_text(item))
    elif isinstance(raw, str):
        edits.extend(_parse_edit_text(raw))
    return edits


def _parse_edit_text(text):
    out = []
    for line in text.splitlines():
        line = line.strip().strip("-*").strip()
        if not line:
            continue
        m = EDIT_RE.search(line)
        if m:
            out.append({"slide": int(m.group(1)), "find": m.group(2).strip(),
                        "replace": m.group(3).strip(), "reason": "parsed from text"})
    return out


def apply_edits(prs, edits):
    log = []
    for e in edits:
        idx = int(e.get("slide") or 0) - 1
        if idx < 0 or idx >= len(prs.slides):
            log.append({"slide": e.get("slide"), "find": e.get("find"),
                        "applied": False, "why": "slide out of range"})
            continue
        slide = prs.slides[idx]
        find, repl = e["find"], e["replace"]
        hit, how = False, ""
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                if find not in para.text:
                    continue
                done = False
                for run in para.runs:
                    if find in run.text:
                        run.text = run.text.replace(find, repl)
                        done, how = True, "run"
                        break
                if not done:
                    if para.runs:
                        para.runs[0].text = para.text.replace(find, repl)
                        for run in list(para.runs[1:]):
                            run._r.getparent().remove(run._r)
                        how = "paragraph"
                    else:
                        how = "paragraph-empty"
                hit = True
                break
            if hit:
                break
        log.append({"slide": e.get("slide"), "find": find, "replace": repl,
                    "applied": hit, "method": how or None})
    return log


def edit_via_pptx(starting, edits, out_path):
    Presentation, *_ = _px()
    prs = Presentation(str(starting))
    log = apply_edits(prs, edits)
    prs.save(str(out_path))
    return {"backend": "python-pptx", "mode": "edit", "edit_log": log,
            "started_from": str(starting)}


def edit_via_zip(starting, edits, out_path):
    """Fallback: rewrite <a:t> runs inside slideN.xml with the stdlib only."""
    a_ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    ET.register_namespace("a", a_ns)
    with zipfile.ZipFile(str(starting)) as zin:
        names = zin.namelist()
        data = {n: zin.read(n) for n in names}
    by_slide = {}
    for e in edits:
        by_slide.setdefault(int(e.get("slide") or 0), []).append(e)
    log = []
    for idx, items in by_slide.items():
        part = "ppt/slides/slide%d.xml" % idx
        if part not in data:
            for e in items:
                log.append({"slide": idx, "find": e["find"], "applied": False,
                            "why": "slide part missing"})
            continue
        try:
            root = ET.fromstring(data[part])
        except ET.ParseError as exc:
            for e in items:
                log.append({"slide": idx, "find": e["find"], "applied": False,
                            "why": "parse error %s" % exc})
            continue
        for e in items:
            hit = False
            for t in root.iter("{%s}t" % a_ns):
                if t.text and e["find"] in t.text:
                    t.text = t.text.replace(e["find"], e["replace"])
                    hit = True
            log.append({"slide": idx, "find": e["find"], "replace": e["replace"],
                        "applied": hit, "method": "xml-run" if hit else None})
        data[part] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(str(out_path), "w", zipfile.ZIP_DEFLATED) as zout:
        for n in names:
            zout.writestr(n, data[n])
    return {"backend": "ooxml-stdlib", "mode": "edit", "edit_log": log,
            "started_from": str(starting)}


# --------------------------------------------------------------------------- plan from an existing deck
def _layout_role(title, i, n):
    if i == 0:
        return "title"
    low = (title or "").lower()
    if any(k in low for k in ("thank", "谢谢", "questions", "提问")):
        return "closing"
    if any(k in low for k in ("agenda", "outline", "目录", "大纲")):
        return "agenda"
    return "content"


def plan_from_deck(pptx_path, case, outline):
    """Inspect an existing deck and derive a plan so result.json tells the truth."""
    slides = []
    try:
        if _load_pptx():
            Presentation, *_ = _px()
            prs = Presentation(str(pptx_path))
            for i, sl in enumerate(prs.slides):
                title = ""
                if sl.shapes.title is not None:
                    title = U.norm_space(sl.shapes.title.text)
                paras = []
                for shp in sl.shapes:
                    if shp is sl.shapes.title or not getattr(shp, "has_text_frame", False):
                        continue
                    for p in shp.text_frame.paragraphs:
                        t = U.norm_space(p.text).lstrip("\u2022 ").strip()
                        if t:
                            paras.append(t)
                if not title and paras:
                    title, paras = paras[0], paras[1:]
                notes = ""
                try:
                    notes = U.norm_space(sl.notes_slide.notes_text_frame.text)
                except Exception:
                    pass
                s = {"index": i + 1, "role": _layout_role(title, i, len(prs.slides)),
                     "layout": "title" if i == 0 else ("closing" if _layout_role(title, i, len(prs.slides)) == "closing" else "content"),
                     "title": title, "bullets": paras, "takeaway": "", "notes": notes,
                     "source": "existing deck", "visual": {"kind": "none"}}
                slides.append(s)
            if slides:
                return _finish_deck_plan(slides, case, outline, path=pptx_path)
    except Exception:
        slides = []
    # stdlib fallback: read slide XML in presentation order
    try:
        with zipfile.ZipFile(str(pptx_path)) as z:
            names = set(z.namelist())
            pres = z.read("ppt/presentation.xml").decode("utf-8", "replace")
            rels = z.read("ppt/_rels/presentation.xml.rels").decode("utf-8", "replace")
            rel_map = {}
            for m in re.finditer(r'<Relationship[^>]*>', rels):
                tag = m.group(0)
                rid = re.search(r'Id="([^"]+)"', tag)
                tgt = re.search(r'Target="([^"]+)"', tag)
                if rid and tgt:
                    rel_map[rid.group(1)] = tgt.group(1)
            order = re.findall(r'<p:sldId[^>]*r:id="([^"]+)"', pres)
            for i, rid in enumerate(order):
                tgt = rel_map.get(rid, "")
                part = ("ppt/" + tgt).replace("ppt/../", "") if not tgt.startswith("/") else tgt.lstrip("/")
                if part not in names:
                    continue
                root = ET.fromstring(z.read(part))
                paras = []
                for p in root.iter("{%s}p" % "http://schemas.openxmlformats.org/drawingml/2006/main"):
                    txt = "".join(t.text or "" for t in p.iter("{%s}t" % "http://schemas.openxmlformats.org/drawingml/2006/main"))
                    if txt.strip():
                        paras.append(U.norm_space(txt))
                title = paras[0] if paras else "Slide %d" % (i + 1)
                slides.append({"index": i + 1, "role": _layout_role(title, i, len(order)),
                               "layout": "title" if i == 0 else "content",
                               "title": title, "bullets": paras[1:], "takeaway": "",
                               "notes": "", "source": "existing deck",
                               "visual": {"kind": "none"}})
    except Exception as exc:
        U.log("[build] cannot inspect existing deck: %s" % exc, err=True)
    return _finish_deck_plan(slides, case, outline, path=pptx_path)


def _finish_deck_plan(slides, case, outline, path=None):
    req = U.parse_requirements(case or {})
    plan = {"schema": "academic-deck.plan/1.0",
            "case_id": (case or {}).get("case_id"),
            "generated_at": U.now_iso(), "mode": "edit",
            "language": U.detect_language(" ".join(s["title"] + " " + " ".join(s["bullets"]) for s in slides), req.get("language")),
            "title": slides[0]["title"] if slides else (case or {}).get("title", ""),
            "meta": {"target_slides": len(slides), "achieved_slides": len(slides),
                     "audience": req.get("audience", ""), "duration_min": req.get("duration_min"),
                     "template": str(path) if path else None,
                     "sources": (outline or {}).get("sources", []),
                     "notes_required": False, "bullet_char_limit": None},
            "slides": slides, "warnings": ["Plan was derived from the existing deck for an edit task."]}
    return plan


# --------------------------------------------------------------------------- orchestration
def resolve_asset(value, input_dir):
    if not value:
        return None
    p = Path(str(value))
    if p.is_absolute() and p.is_file():
        return p
    for base in (Path(input_dir), Path.cwd()):
        cand = base / value
        if cand.is_file():
            return cand
    return p if p.is_file() else None


def prepare_case(input_dir):
    case_path = U.find_case_file(input_dir)
    if case_path:
        case = U.read_json(case_path, default={}) or {}
        case.setdefault("case_id", case_path.parent.name)
        if not case.get("output_contract"):
            case["output_contract"] = dict(DEFAULT_CONTRACT)
        return case, case_path
    return {"case_id": Path(input_dir).name or "case", "output_contract": dict(DEFAULT_CONTRACT)}, None


def build_outline(input_dir, case, exclude=()):
    materials = U.discover_materials(input_dir, case, exclude=exclude)
    outlines = []
    for m in materials:
        if not m.get("text"):
            continue
        try:
            # Only force a title when the case names one; otherwise let the document
            # speak for itself (a single md/txt usually carries its own H1).
            o = EO.extract(m["path"], forced_title=m.get("title") or None)
            o["source"] = m["rel"]
            o["source_name"] = m["name"]
            outlines.append(o)
        except Exception as exc:
            U.log("[build] outline failed for %s: %s" % (m.get("rel"), exc), err=True)
    if not outlines:
        return None, materials
    merged = EO.merge(outlines) if len(outlines) > 1 else outlines[0]
    return merged, materials


def write_limitations(backend_info, plan, check, preview, edits_requested):
    lims = []
    if backend_info.get("backend") == "ooxml-stdlib":
        lims.append("Generated with the pure-stdlib OOXML writer: text-first slides with a title, "
                    "bullets, footer and page numbers; no native charts, SmartArt, theme fonts beyond "
                    "the embedded minimal theme, or PowerPoint-authored layouts.")
    if backend_info.get("mode") == "template":
        lims.append("Template mode fills the template's title/body placeholders and keeps its theme; "
                    "it does not redesign the template's master or add decorative graphics.")
    if backend_info.get("mode") == "edit":
        if backend_info.get("backend") == "ooxml-stdlib":
            lims.append("Edits were applied by rewriting text runs in slide XML; run-level formatting "
                        "inside a replaced run is normalised.")
        unmatched = [l for l in backend_info.get("edit_log", []) if not l.get("applied")]
        if unmatched:
            lims.append("%d edit instruction(s) could not be applied (text not found); see change_log.json." % len(unmatched))
    if edits_requested and not backend_info.get("edit_log"):
        lims.append("Edit instructions were not machine-parseable as 'slide N: old -> new'; "
                    "the deck was generated from the material instead.")
    if preview and preview.get("method") == "schematic":
        lims.append("Preview images are schematic drawings from the plan, not a PowerPoint render; "
                    "install LibreOffice for PDF-fidelity previews.")
    elif preview and preview.get("method") == "none":
        lims.append("No visual preview could be rendered (no LibreOffice, no Pillow).")
    if check and check.get("warnings"):
        lims.extend(check["warnings"][:4])
    budget = plan.get("meta", {})
    if budget.get("achieved_slides") and budget.get("target_slides") and \
            budget["achieved_slides"] < budget["target_slides"]:
        lims.append("Requested %s slides, produced %s: the source material has only %s substantive sections." % (
            budget["target_slides"], budget["achieved_slides"],
            len((plan.get("sections") or [])) or plan.get("meta", {}).get("source_sections", "few")))
    for w in plan.get("warnings", [])[:3]:
        lims.append("Plan note: %s" % w)
    return lims


def main(argv=None):
    U.setup_stdout()
    t0 = time.monotonic()
    ap = argparse.ArgumentParser(description="Build an academic .pptx from a playground case.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default="", help="explicit case.json path")
    ap.add_argument("--mode", default="auto", choices=["auto", "generate", "edit"])
    ap.add_argument("--template", default="", help="explicit .pptx template path")
    ap.add_argument("--backend", default=os.environ.get("PPTX_BACKEND", "auto"),
                    choices=["auto", "pptx", "ooxml"])
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--title", default="")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)

    input_dir = Path(a.input)
    out = Path(a.out)
    work = Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    fatal = None
    deck_path = out / "deck.pptx"
    backend_info, plan, outline, evidence, preview, check = {}, {}, {}, {}, None, {}

    try:
        case, case_path = prepare_case(input_dir)
        if a.case:
            case = U.read_json(a.case, default=case) or case
            case_path = Path(a.case)
        if a.title:
            case["title"] = a.title
        req = U.parse_requirements(case)
        template = resolve_asset(a.template, input_dir) if a.template else resolve_asset(req.get("template"), input_dir)
        starting = resolve_asset(req.get("starting_deck"), input_dir)
        edits = parse_edits(case)
        # A template or starting deck is an input to editing, never the paper itself.
        outline, materials = build_outline(input_dir, case,
                                           exclude=[x for x in (template, starting, case_path) if x])
        if outline is None:
            raise RuntimeError("No readable material under %s (looked for md/txt/docx/pdf/pptx)" % input_dir)
        if a.title:
            outline["title"] = a.title
        outline["case_id"] = case.get("case_id")
        U.write_json(out / "outline.json", outline)
        U.write_json(work / "outline.json", outline)

        mode = a.mode
        if mode == "auto":
            mode = "edit" if (starting and edits) else "generate"

        if mode == "edit" and starting:
            plan = plan_from_deck(starting, case, outline)
            U.write_json(out / "deck_plan.json", plan)
            U.write_json(work / "deck_plan.json", plan)
            use_pptx = _load_pptx() and a.backend != "ooxml"
            if use_pptx:
                backend_info = edit_via_pptx(starting, edits, deck_path)
            else:
                backend_info = edit_via_zip(starting, edits, deck_path)
            backend_info["starting_deck"] = str(starting)
        else:
            plan = PD.build_plan(case, outline, mode="generate", template=str(template) if template else None)
            U.write_json(out / "deck_plan.json", plan)
            U.write_json(work / "deck_plan.json", plan)
            evidence = PD.build_evidence_map(plan, case.get("case_id"))
            U.write_json(out / "evidence_map.json", evidence)
            U.write_json(work / "evidence_map.json", evidence)
            if template and _load_pptx() and a.backend != "ooxml":
                try:
                    backend_info = generate_from_template(plan, template, deck_path)
                except Exception as exc:
                    U.log("[build] template fill failed (%s); using designed slides" % exc, err=True)
                    backend_info = generate_designed(plan, deck_path, plan.get("language"))
                    backend_info["template_error"] = str(exc)[:300]
            elif a.backend in ("auto", "pptx") and _load_pptx():
                backend_info = generate_designed(plan, deck_path, plan.get("language"))
            else:
                import ooxml_writer as OW
                res = OW.write_pptx(plan, deck_path)
                backend_info = {"backend": "ooxml-stdlib", "mode": "designed",
                                "slides": res.get("slides"), "bytes": res.get("bytes")}
                backend_info["forced"] = a.backend == "ooxml"

        if not plan.get("slides"):
            raise RuntimeError("Plan contains no slides")

        if not a.no_preview and deck_path.is_file():
            try:
                import render_preview as RP
                preview = RP.render(deck_path, plan, out / "preview")
            except Exception as exc:
                U.log("[build] preview failed: %s" % exc, err=True)
                preview = {"method": "none", "notes": [str(exc)], "files": []}

        backend_info["duration_s"] = round(time.monotonic() - t0, 2)
        backend_info["case_file"] = str(case_path) if case_path else None
        U.write_json(out / "change_log.json", {
            "schema": "academic-deck.change-log/1.0", "generated_at": U.now_iso(),
            "mode": plan.get("mode"), "backend": backend_info.get("backend"),
            "template": backend_info.get("template"),
            "starting_deck": backend_info.get("starting_deck"),
            "edit_log": backend_info.get("edit_log", []),
            "requested_edits": edits if 'edits' in locals() else [],
            "materials": [{"rel": m["rel"], "kind": m["kind"]} for m in materials],
            "warnings": plan.get("warnings", []) + ([backend_info["template_error"]]
                                                    if backend_info.get("template_error") else []),
            "duration_s": backend_info["duration_s"],
        })
        U.write_json(out / "usage.json", {
            "schema": "academic-deck.usage/1.0", "requests": 1,
            "budget": {"requests": 64, "seconds": 900},
            "wall_seconds": backend_info["duration_s"],
            "backend": backend_info.get("backend"),
            "offline": True, "model_calls": 0,
            "note": "Deterministic local pipeline; one local run consumes 1 of the 64-request budget and 0 model calls.",
        })

        # result.json first (contract), then verify it, then refresh verification
        deck_info = {"exists": deck_path.is_file(),
                     "path": "deck.pptx",
                     "bytes": deck_path.stat().st_size if deck_path.is_file() else 0,
                     "sha256": U.sha256_file(deck_path) if deck_path.is_file() else None,
                     "backend": backend_info.get("backend"),
                     "slides": len(plan.get("slides", [])),
                     "title": plan.get("title"),
                     "mode": plan.get("mode")}
        base_ctx = {"case_id": case.get("case_id"), "plan": plan, "evidence": evidence,
                    "outline": outline, "check": {}, "preview": preview,
                    "limitations": [], "deck": deck_info,
                    "outputs": AR.collect_outputs(out), "edit_log": backend_info.get("edit_log", [])}
        result = AR.assemble(case, base_ctx)
        U.write_json(out / "result.json", result)

        check = CD.check_pptx(deck_path, plan, evidence, out / "result.json", case)
        if a.strict and check.get("warnings") and check.get("ok"):
            check["ok"] = False
            check["errors"].append("strict: warnings treated as failures")
        U.write_json(out / "check_report.json", check)

        deck_info["slides"] = check.get("slides", deck_info["slides"])
        lims = write_limitations(backend_info, plan, check, preview,
                                 bool(case.get("edits") or case.get("edit_instructions")))
        ctx = dict(base_ctx, check=check, limitations=lims,
                   outputs=AR.collect_outputs(out), deck=deck_info)
        result = AR.assemble(case, ctx)
        U.write_json(out / "result.json", result)
        (out / "summary.md").write_text(AR.summarize_md(result, plan), encoding="utf-8")

        print(json.dumps({"ok": check.get("ok"), "status": result.get("status"),
                          "slides": check.get("slides"), "backend": backend_info.get("backend"),
                          "mode": plan.get("mode"), "pptx_bytes": deck_info.get("bytes"),
                          "unfilled_contract_fields": result.get("unfilled_contract_fields"),
                          "duration_s": backend_info["duration_s"]}, ensure_ascii=False))
        if not check.get("ok"):
            for e in check.get("errors", []):
                print("[build] check error: %s" % e, file=sys.stderr)
            return 3
        return 0
    except Exception as exc:
        fatal = "%s: %s" % (type(exc).__name__, exc)
        U.log("[build] FATAL %s" % fatal, err=True)
        try:
            case = U.read_json(Path(a.case), default={}) if a.case else (U.read_json(Path(a.input) / "case.json", default={}) or {})
            result = {"schema": "academic-deck.result/1.0", "case_id": case.get("case_id"),
                      "status": "FAILED", "generated_at": U.now_iso(),
                      "outputs": AR.collect_outputs(out), "slides": [],
                      "limitations": [fatal, "No deck was produced; see stderr."],
                      "unfilled_contract_fields": list((case.get("output_contract") or {}).keys()),
                      "verification": {"ok": False, "errors": [fatal]}}
            U.write_json(out / "result.json", result)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
