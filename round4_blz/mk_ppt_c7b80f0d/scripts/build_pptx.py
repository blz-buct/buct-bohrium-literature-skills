#!/usr/bin/env python3
"""Build an editable .pptx from a validated outline JSON.

Two modes:
- No --template: a clean 16:9 deck is drawn (claim title, kicker,
  bullets, figure placeholder or embedded image, table, source footer,
  slide number). Every element stays a native, editable shape.
- --template deck.pptx: the template's master/theme/layouts are kept.
  Existing slides are removed (unless --keep-template-slides) and each
  outline slide is placed on the best-matching layout by placeholder
  type, so unit/conference branding, footers and colours survive.

Layout discipline (never silently shrink below the floor):
title >= 24pt, body >= 18pt, caption/footer >= 10.5pt. Overflow risk is
estimated per text box and reported in build_report.json; fix the
outline (split/shorten), do not shrink the font.

Also writes evidence_map.csv and, with --preview-svg, a text SVG
contact sheet (safe to keep in a text-only submission package).

Requires python-pptx (pip install python-pptx).
"""
import argparse, csv, json, math, sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.oxml.ns import qn
except ImportError:
    print("ERROR python-pptx missing: pip install python-pptx")
    sys.exit(2)

INK = RGBColor(0x1A, 0x2B, 0x3C)
ACCENT = RGBColor(0x0B, 0x6E, 0x6E)
MUTED = RGBColor(0x5A, 0x6B, 0x7A)
LIGHT = RGBColor(0xEE, 0xF3, 0xF5)
BODY_FLOOR, TITLE_FLOOR = 18, 24


def bullets_of(slide):
    out = []
    for b in slide.get("bullets", []):
        if isinstance(b, dict):
            out.append((b.get("text", ""), int(b.get("level", 0))))
        else:
            out.append((str(b), 0))
    return out


def est_lines(text, width_in, size_pt):
    """Rough line estimate: CJK char ~1em wide, latin ~0.52em."""
    if not text:
        return 1
    w = sum(1.0 if ord(c) > 0x2E7F else 0.52 for c in text)
    chars_per_line = max(8, width_in * 72 / size_pt)
    return max(1, math.ceil(w / chars_per_line))


def overflow_risk(texts, width_in, height_in, size_pt, line_spacing=1.12):
    lines = sum(est_lines(t, width_in, size_pt) for t in texts)
    need = lines * size_pt * line_spacing / 72 + 0.12 * max(0, len(texts) - 1)
    return round(need / height_in, 2) if height_in else 9.9


def set_text(tf, text, size, bold=False, color=INK, align=PP_ALIGN.LEFT):
    tf.word_wrap = True
    tf.text = ""
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run(); run.text = text
    run.font.size = Pt(size); run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = "Calibri"
    ea = run.font._rPr.find(qn('a:ea'))
    if ea is None:
        ea = run.font._rPr.makeelement(qn('a:ea'), {})
        run.font._rPr.append(ea)
    ea.set('typeface', 'Microsoft YaHei')
    return tf


def add_box(slide, x, y, w, h, text, size, **kw):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    set_text(box.text_frame, text, size, **kw)
    return box


def add_bullets(slide, x, y, w, h, bullets, size=20):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame; tf.word_wrap = True
    for i, (text, level) in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = min(level, 2)
        p.space_after = Pt(10)
        p.line_spacing = 1.12
        run = p.add_run()
        run.text = ("•  " if level == 0 else "–  ") + text
        run.font.size = Pt(max(BODY_FLOOR, size - 2 * level))
        run.font.color.rgb = INK
        run.font.name = "Calibri"
    return box


def footer_text(slide, outline):
    refs = []
    for e in slide.get("evidence", []):
        r = e.get("source_ref") or e.get("locator") or ""
        if r and r not in refs:
            refs.append(r)
    return ("Source: " + "; ".join(refs)) if refs else ""


def draw_figure(slide, fig, x, y, w, h):
    img = fig.get("image_path")
    if img and Path(img).exists():
        slide.shapes.add_picture(img, Inches(x), Inches(y),
                                 width=Inches(w), height=Inches(h))
        return "embedded"
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                   Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid(); shape.fill.fore_color.rgb = LIGHT
    shape.line.color.rgb = ACCENT; shape.line.width = Pt(1.5)
    shape.line.dash_style = 5  # dash: placeholder, not data
    label = fig.get("ref", "Figure")
    set_text(shape.text_frame,
             f"[ {label} — insert original figure here ]\n"
             f"{fig.get('placeholder_text', 'Replace with the paper figure; keep axis labels, units and legend unchanged.')}",
             16, color=MUTED, align=PP_ALIGN.CENTER)
    shape.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    return "placeholder"


def draw_table(slide, tab, x, y, w, h):
    headers, rows = tab.get("headers", []), tab.get("rows", [])
    nrows, ncols = len(rows) + 1, max(len(headers), 1)
    gf = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y),
                                Inches(w), Inches(min(h, 0.42 * nrows)))
    table = gf.table
    for j, head in enumerate(headers):
        cell = table.cell(0, j)
        cell.fill.solid(); cell.fill.fore_color.rgb = ACCENT
        set_text(cell.text_frame, str(head), 16, bold=True,
                 color=RGBColor(0xFF, 0xFF, 0xFF), align=PP_ALIGN.CENTER)
    for i, row in enumerate(rows, 1):
        for j, val in enumerate(row):
            cell = table.cell(i, j)
            if i % 2 == 0:
                cell.fill.solid(); cell.fill.fore_color.rgb = LIGHT
            set_text(cell.text_frame, str(val), 16,
                     align=PP_ALIGN.CENTER if j else PP_ALIGN.LEFT)


def build_blank(outline, out_path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    report = []
    for idx, s in enumerate(outline["slides"], 1):
        slide = prs.slides.add_slide(blank)
        kind = s.get("kind", "claim")
        title = s.get("claim_title", "")
        risks = {}
        if kind == "title":
            bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(2.0),
                                         prs.slide_width, Inches(0.09))
            bar.fill.solid(); bar.fill.fore_color.rgb = ACCENT
            bar.line.fill.background()
            add_box(slide, 0.9, 2.25, 11.5, 1.8, title, 36, bold=True)
            if s.get("subtitle") or outline.get("subtitle"):
                add_box(slide, 0.9, 4.1, 11.5, 0.8,
                        s.get("subtitle") or outline["subtitle"], 20, color=MUTED)
            if s.get("bullets"):
                add_bullets(slide, 0.9, 5.0, 11.5, 1.6, bullets_of(s), 18)
        else:
            if s.get("kicker"):
                add_box(slide, 0.6, 0.28, 9.5, 0.4, s["kicker"].upper(),
                        13, bold=True, color=ACCENT)
            tsize = 30 if len(title) <= 60 else 26
            add_box(slide, 0.6, 0.62, 12.1, 1.15, title, max(TITLE_FLOOR, tsize),
                    bold=True)
            risks["title"] = overflow_risk([title], 12.1, 1.15, tsize)
            bullets = bullets_of(s)
            fig, tab = s.get("figure"), s.get("table")
            if fig and bullets:
                add_bullets(slide, 0.6, 1.95, 5.6, 4.6, bullets)
                risks["bullets"] = overflow_risk([t for t, _ in bullets], 5.6, 4.6, 20)
                mode = draw_figure(slide, fig, 6.6, 1.95, 6.1, 4.1)
                if fig.get("caption"):
                    add_box(slide, 6.6, 6.12, 6.1, 0.7, fig["caption"], 12, color=MUTED)
                risks["figure"] = mode
            elif fig:
                mode = draw_figure(slide, fig, 1.6, 1.9, 10.1, 4.2)
                if fig.get("caption"):
                    add_box(slide, 1.6, 6.18, 10.1, 0.7, fig["caption"], 12, color=MUTED)
                risks["figure"] = mode
            elif tab:
                if bullets:
                    add_bullets(slide, 0.6, 1.9, 12.1, 1.3, bullets)
                draw_table(slide, tab, 0.9, 3.25 if bullets else 2.0, 11.5, 3.4)
                if tab.get("caption"):
                    add_box(slide, 0.9, 6.35, 11.5, 0.5, tab["caption"], 12, color=MUTED)
            else:
                add_bullets(slide, 0.7, 2.0, 11.9, 4.7, bullets, 22)
                risks["bullets"] = overflow_risk([t for t, _ in bullets], 11.9, 4.7, 22)
            foot = footer_text(s, outline)
            if foot:
                add_box(slide, 0.6, 7.02, 10.5, 0.35, foot, 10.5, color=MUTED)
            add_box(slide, 12.35, 7.02, 0.4, 0.35, str(idx), 11,
                    color=MUTED, align=PP_ALIGN.RIGHT)
        if s.get("notes"):
            slide.notes_slide.placeholders[1].text = s["notes"]
        report.append({"slide": idx, "id": s.get("id"), "kind": kind,
                       "title": title, "overflow_risk": risks})
    prs.save(out_path)
    return report


def pick_layout(prs, slide):
    """Best layout by placeholder types: title+body > title > blank."""
    best, best_score = prs.slide_layouts[-1], -1
    want_body = bool(slide.get("bullets"))
    for layout in prs.slide_layouts:
        types = [ph.placeholder_format.type for ph in layout.placeholders]
        has_title = any(t in (1, 3) for t in types)   # TITLE / CENTER_TITLE
        has_body = any(t in (2, 7, 8) for t in types)  # BODY / OBJECT
        score = (2 if has_title else 0) + (2 if has_body == want_body else 0)
        if score > best_score:
            best, best_score = layout, score
    return best


def build_from_template(outline, template, out_path, keep):
    prs = Presentation(template)
    if not keep:
        while len(prs.slides._sldIdLst):
            rId = prs.slides._sldIdLst[0].rId
            prs.part.drop_rel(rId)
            del prs.slides._sldIdLst[0]
    report = []
    for idx, s in enumerate(outline["slides"], 1):
        layout = pick_layout(prs, s)
        slide = prs.slides.add_slide(layout)
        title_ph = body_ph = None
        for ph in slide.placeholders:
            t = ph.placeholder_format.type
            if t in (1, 3) and title_ph is None:
                title_ph = ph
            elif t in (2, 7, 8) and body_ph is None:
                body_ph = ph
        if title_ph is not None:
            title_ph.text = s.get("claim_title", "")
        else:
            add_box(slide, 0.6, 0.4, 12.0, 1.0, s.get("claim_title", ""), 28, bold=True)
        bullets = bullets_of(s)
        if body_ph is not None and bullets:
            tf = body_ph.text_frame; tf.word_wrap = True; tf.text = ""
            for i, (text, level) in enumerate(bullets):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.level = min(level, 2); p.text = text
                for run in p.runs:
                    if run.font.size is None or run.font.size.pt < BODY_FLOOR:
                        run.font.size = Pt(20 if level == 0 else BODY_FLOOR)
        elif bullets:
            add_bullets(slide, 0.7, 1.8, 7.5, 4.8, bullets)
        fig = s.get("figure")
        if fig:
            draw_figure(slide, fig, 8.4, 1.8, 4.3, 3.6)
            if fig.get("caption"):
                add_box(slide, 8.4, 5.5, 4.3, 0.8, fig["caption"], 12, color=MUTED)
        if s.get("table"):
            draw_table(slide, s["table"], 0.9, 4.6, 11.5, 2.4)
        foot = footer_text(s, outline)
        if foot:
            add_box(slide, 0.6, prs.slide_height.inches - 0.48, 10.5, 0.35,
                    foot, 10.5, color=MUTED)
        if s.get("notes"):
            slide.notes_slide.placeholders[1].text = s["notes"]
        report.append({"slide": idx, "id": s.get("id"),
                       "kind": s.get("kind", "claim"),
                       "layout": layout.name,
                       "title": s.get("claim_title", "")})
    prs.save(out_path)
    return report


def write_evidence_map(outline, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["slide_id", "slide_title", "source_ref", "locator",
                    "quote_or_value", "figure_or_table"])
        for s in outline["slides"]:
            ref = (s.get("figure") or {}).get("ref") or \
                  (s.get("table") or {}).get("ref") or ""
            for e in s.get("evidence", []):
                w.writerow([s.get("id"), s.get("claim_title"),
                            e.get("source_ref", ""), e.get("locator", ""),
                            e.get("quote", ""), ref])


def write_preview_svg(outline, path):
    """Text SVG contact sheet: one schematic thumbnail per slide."""
    cols, tw, th, pad = 3, 400, 225, 16
    rows = math.ceil(len(outline["slides"]) / cols)
    W, H = cols * (tw + pad) + pad, rows * (th + pad) + pad
    def esc(t):
        return (str(t).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;"))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}">',
             f'<rect width="{W}" height="{H}" fill="#dfe7ec"/>']
    for i, s in enumerate(outline["slides"]):
        x = pad + (i % cols) * (tw + pad); y = pad + (i // cols) * (th + pad)
        parts.append(f'<rect x="{x}" y="{y}" width="{tw}" height="{th}" fill="white"/>')
        parts.append(f'<text x="{x+14}" y="{y+24}" font-size="11" fill="#0b6e6e">'
                     f'{i+1}. {esc(s.get("kicker") or s.get("kind",""))}</text>')
        title = s.get("claim_title", "")
        for j in range(0, min(len(title), 84), 42):
            parts.append(f'<text x="{x+14}" y="{y+48+18*(j//42)}" font-size="15" '
                         f'font-weight="bold" fill="#1a2b3c">{esc(title[j:j+42])}</text>')
        by = y + 96
        for text, level in bullets_of(s)[:6]:
            parts.append(f'<text x="{x+14+16*level}" y="{by}" font-size="12" '
                         f'fill="#1a2b3c">• {esc(text[:52])}</text>')
            by += 18
        if s.get("figure"):
            parts.append(f'<rect x="{x+tw-150}" y="{y+92}" width="136" height="96" '
                         f'fill="#eef3f5" stroke="#0b6e6e" stroke-dasharray="5 4"/>'
                         f'<text x="{x+tw-140}" y="{y+145}" font-size="12" '
                         f'fill="#5a6b7a">{esc(s["figure"].get("ref","Figure"))}</text>')
        foot = footer_text(s, outline)
        if foot:
            parts.append(f'<text x="{x+14}" y="{y+th-10}" font-size="10" '
                         f'fill="#5a6b7a">{esc(foot[:70])}</text>')
    parts.append("</svg>")
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outline", required=True)
    ap.add_argument("--out", required=True, help="output .pptx path")
    ap.add_argument("--template", help="template/starting .pptx to adapt")
    ap.add_argument("--keep-template-slides", action="store_true")
    ap.add_argument("--evidence-map")
    ap.add_argument("--preview-svg")
    ap.add_argument("--report")
    a = ap.parse_args()
    outline = json.loads(Path(a.outline).read_text(encoding="utf-8"))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    if a.template:
        report = build_from_template(outline, a.template, a.out,
                                     a.keep_template_slides)
        mode = f"template:{Path(a.template).name}"
    else:
        report = build_blank(outline, a.out)
        mode = "blank-16:9"
    if a.evidence_map:
        write_evidence_map(outline, a.evidence_map)
    if a.preview_svg:
        write_preview_svg(outline, a.preview_svg)
    risky = [r for r in report
             if isinstance(r.get("overflow_risk", {}).get("bullets"), (int, float))
             and r["overflow_risk"]["bullets"] > 1.0]
    doc = {"mode": mode, "slides": len(report), "output": a.out,
           "overflow_risk_slides": [r["id"] for r in risky],
           "per_slide": report}
    if a.report:
        Path(a.report).write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    print(f"OK built {a.out} slides={len(report)} mode={mode} "
          f"overflow_risk={[r['id'] for r in risky]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
