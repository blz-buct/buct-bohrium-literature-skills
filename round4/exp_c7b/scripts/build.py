"""build - plan -> editable .pptx built INSIDE the template (master, layouts, placeholders, theme fonts/colours).

* every slide comes from a template layout; titles/bullets go into the layout's placeholders (theme fonts and colours are inherited, not overridden)
* text is measured against the placeholder box; if it does not fit the size steps down (never below a floor) and the slide is reported as an overflow risk
* figures are cropped from the PDF page at the caption-matched region; small tables become native tables, large ones a cropped picture
* every slide gets a "Source:" line (figure/table/section + page) and speaker notes (talk track, transition, likely Q&A, evidence)
* footer / slide-number placeholders of the layout are kept; output is deterministic (fixed core properties and zip timestamps)
Needs python-pptx. Cropping needs pymupdf (else a text reference replaces the picture and the slide is reported).
"""
from __future__ import annotations

import copy
import hashlib
import io
import math
import os
import re
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evid  # noqa: E402
import nlib  # noqa: E402
import paper_chart  # noqa: E402
import template as tpl  # noqa: E402

EMU = 914400
PT = 12700
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arial.ttf",
]
_FONT = {"path": None, "tried": False, "cache": {}}


def _font_path():
    if not _FONT["tried"]:
        _FONT["tried"] = True
        for p in FONT_CANDIDATES:
            if os.path.exists(p):
                _FONT["path"] = p
                break
    return _FONT["path"]


def text_width_pt(text, size_pt):
    """width of a Latin/CJK string at size_pt (PIL metrics of a metric-compatible font when available, else an average-width model)"""
    cjk = len(nlib.CJK_RE.findall(text))
    latin = text if not cjk else nlib.CJK_RE.sub("", text)
    w = cjk * size_pt * 1.08
    path = _font_path()
    if path and latin:
        try:
            from PIL import ImageFont
            key = (round(size_pt * 4),)
            f = _FONT["cache"].get(key)
            if f is None:
                f = ImageFont.truetype(path, max(int(size_pt * 4), 4))
                _FONT["cache"][key] = f
            return w + f.getlength(latin) / 4.0 * 1.06
        except Exception:
            pass
    return w + len(latin) * size_pt * 0.53


def wrap_lines(text, width_pt, size_pt):
    """greedy word wrap -> number of lines (CJK breaks anywhere)"""
    if not text.strip():
        return 1
    if width_pt <= 0:
        return math.inf
    toks = re.findall(r"[㐀-鿿豈-﫿]|[^\s㐀-鿿豈-﫿]+|\s+", text)
    lines, cur = 1, 0.0
    for t in toks:
        w = text_width_pt(t, size_pt)
        if t.isspace():
            cur += w
            continue
        if cur + w > width_pt and cur > 0:
            lines += 1
            cur = w
            while cur > width_pt and not nlib.CJK_RE.match(t[:1]):  # a single over-long token
                lines += 1
                cur -= width_pt
        else:
            cur += w
    return lines


def block_height_pt(paras, width_pt, size_pt, bullet_indent_pt=0.0):
    h = 0.0
    for p in paras:
        h += wrap_lines(p, width_pt - bullet_indent_pt, size_pt) * size_pt * 1.2 + size_pt * 0.2
    return h


def fit_size(paras, box_w_emu, box_h_emu, base_pt, floor_pt, bullet_indent_in=0.4):
    """largest size in [floor, base] whose wrapped height fits the box; returns (size, fits)"""
    w = box_w_emu / PT - 0.2 * 72
    h = box_h_emu / PT - 0.1 * 72
    ind = bullet_indent_in * 72
    size = float(base_pt)
    while size >= floor_pt - 1e-6:
        if block_height_pt(paras, w, size, ind) <= h:
            return size, True
        size -= 1.0
    return float(floor_pt), False


# ------------------------------------------------------------------------------------------------ pdf crops
def _pymupdf():
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except Exception:
        try:
            import fitz  # type: ignore
            return fitz
        except Exception:
            return None


def graphics_region(pdf_path, f):
    """extent of the figure from what is really drawn on the page: images + vector paths clustered upward from the caption, plus the words
    (axis labels, panel letters) that sit inside that cluster. Works for raster and vector figures; None when nothing is found."""
    mu = _pymupdf()
    cb = f.get("caption_bbox")
    if mu is None or not cb or not pdf_path or not os.path.exists(pdf_path):
        return None
    try:
        doc = mu.open(pdf_path)
        page = doc[f["page"] - 1]
        pr = page.rect
        items = []
        for im in page.get_image_info():
            items.append(mu.Rect(im["bbox"]))
        for d in page.get_drawings():
            r = d["rect"]
            if (r.width > 1.5 or r.height > 1.5) and r.get_area() < 0.7 * pr.get_area():
                items.append(mu.Rect(r))
        x0, x1 = cb[0] - 25, cb[2] + 25
        cap_y = cb[1]
        cand = [r for r in items if r.y1 <= cap_y + 6 and r.x1 > x0 and r.x0 < x1 and r.height > 1 and r.y0 >= pr.y0]
        seed = [r for r in cand if cap_y - r.y1 <= 70]
        if not seed:
            return None
        cl = mu.Rect(seed[0])
        for r in seed[1:]:
            cl |= r
        changed = True
        while changed:
            changed = False
            for r in cand:
                if r.y1 >= cl.y0 - 18 and r.y0 < cl.y1 and r.x1 > cl.x0 - 30 and r.x0 < cl.x1 + 30 and not cl.contains(r):
                    cl |= r
                    changed = True
        words = page.get_text("words")
        grow = mu.Rect(cl.x0 - 8, cl.y0 - 8, cl.x1 + 8, min(cl.y1 + 8, cap_y - 1))
        for w in words:
            wr = mu.Rect(w[:4])
            if grow.intersects(wr) and wr.y1 < cap_y - 1 and wr.x0 > cl.x0 - 40 and wr.x1 < cl.x1 + 40:
                cl |= wr
        if cl.height < 25 or cl.width < 25:
            return None
        return [max(cl.x0, 0), max(cl.y0, 0), min(cl.x1, pr.x1), min(cl.y1, cap_y - 1)]
    except Exception:
        return None


def figure_region(ev, f, pdf_path=None):
    """region of a figure on its page: from the lowest text/caption/table that sits above it (same columns) down to its own caption.
    The parser's image fragments are not trusted for the extent (they are mis-grouped on some layouts); they only widen it sideways."""
    g = graphics_region(pdf_path, f)
    if g:
        return g
    cb = f.get("caption_bbox")
    page = f["page"]
    if not cb:
        return f.get("bbox")
    top = 30.0
    x0, x1 = cb[0], cb[2]
    for fr in f.get("fragments", []):
        if fr["page"] == page and fr["bbox"][3] <= cb[1] + 4:
            x0, x1 = min(x0, fr["bbox"][0]), max(x1, fr["bbox"][2])
    obst = [u["bbox"] for u in ev["units"] if u["page"] == page and u.get("bbox")]
    for o in ev["figures"] + ev["tables"]:
        if o is not f and o["page"] == page:
            if o.get("caption_bbox"):
                obst.append(o["caption_bbox"])
            if o.get("bbox") and o in ev["tables"]:
                obst.append(o["bbox"])
    for b in obst:
        if b[3] < cb[1] - 4 and b[2] > x0 + 2 and b[0] < x1 - 2:
            top = max(top, b[3] + 2)
    if cb[1] - top < 30:
        return f.get("bbox")
    return [max(x0 - 2, 0), top, x1 + 2, cb[1] - 1]


def crop_png(pdf_path, page_no, bbox, out_png, dpi=200, pad=1.0):
    mu = _pymupdf()
    if mu is None or not pdf_path or not os.path.exists(pdf_path):
        return None
    try:
        doc = mu.open(pdf_path)
        page = doc[page_no - 1]
        r = mu.Rect(bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad) & page.rect
        if r.is_empty or r.width < 8 or r.height < 8:
            return None
        scale = min(dpi / 72.0, 2400.0 / max(r.width, 1))
        pix = page.get_pixmap(matrix=mu.Matrix(scale, scale), clip=r, alpha=False)
        os.makedirs(os.path.dirname(out_png) or ".", exist_ok=True)
        from PIL import Image, ImageChops
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        diff = ImageChops.difference(im, Image.new("RGB", im.size, (255, 255, 255))).convert("L").point(lambda v: 255 if v > 12 else 0)
        bb = diff.getbbox()
        if bb and (bb[2] - bb[0]) > 20 and (bb[3] - bb[1]) > 20:
            m = 8
            im = im.crop((max(bb[0] - m, 0), max(bb[1] - m, 0), min(bb[2] + m, im.width), min(bb[3] + m, im.height)))
        im.save(out_png)
        return {"png": out_png, "w_px": im.width, "h_px": im.height, "bbox": [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]}
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ source line / notes
def anchor_label(ix, a):
    r = ix.resolve(a)
    if not r:
        return None
    pg = r.get("page")
    if a.startswith("fig:"):
        return "Fig. %s, p.%s" % (a[4:], pg)
    if a.startswith("tab:"):
        t = ix.tabs.get(a)
        lab = (t or {}).get("label", a[4:])
        return "Table %s, p.%s" % (lab, pg)
    if a.startswith("p:"):
        return "p.%s" % pg
    if a.startswith("eq:"):
        return "Eq. %s, p.%s" % (a[3:], pg)
    sec = ix.sections.get(r.get("section") or a)
    if a.startswith("sec:"):
        sec = ix.sections.get(a)
    if sec and sec.get("number"):
        return "Sec. %s, p.%s" % (sec["number"], pg)
    if sec and sec["id"] not in ("sec:front",):
        return "%s, p.%s" % (sec["title"][:28], pg)
    return "p.%s" % pg


def source_line(ix, s):
    labs, seen = [], set()
    for a in evid_anchors(s):
        l = anchor_label(ix, a)
        if l and l not in seen:
            seen.add(l)
            labs.append(l)
    # merge "Sec. 3, p.4" + "Sec. 3, p.5"
    return "Source: " + "; ".join(labs[:6]) if labs else ""


def evid_anchors(s):
    import plan as _p
    return _p.slide_anchors(s)


def notes_text(ix, s):
    parts = [s["notes"].strip()]
    if s.get("transition", "").strip():
        parts.append("Transition: " + s["transition"].strip())
    if s.get("qa"):
        qa = []
        for q in s["qa"]:
            ev = ", ".join(filter(None, (anchor_label(ix, a) for a in q["anchors"])))
            qa.append("Q: %s\nA: %s%s" % (q["q"], q["a"], (" [%s]" % ev) if ev else ""))
        parts.append("If asked:\n" + "\n".join(qa))
    sl = source_line(ix, s)
    if sl:
        parts.append("Evidence - " + sl[len("Source: "):])
    return "\n\n".join(p for p in parts if p)


# ------------------------------------------------------------------------------------------------ pptx helpers
def _remove_slides(prs):
    sldIdLst = prs.slides._sldIdLst
    for sldId in list(sldIdLst):
        prs.part.drop_rel(sldId.rId)
        sldIdLst.remove(sldId)


def _ph_type(ph):
    from pptx.enum.shapes import PP_PLACEHOLDER
    try:
        return PP_PLACEHOLDER(ph.placeholder_format.type).name
    except Exception:
        return "OBJECT"


def _set_paragraphs(tf, paras, size_pt=None, bold_first=False, ea_font=None):
    from pptx.util import Pt
    from pptx.enum.text import MSO_AUTO_SIZE
    from lxml import etree
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    for i, text in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = text
        if size_pt:
            r.font.size = Pt(size_pt)
        if ea_font and nlib.CJK_RE.search(text):
            rPr = r._r.get_or_add_rPr()
            ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
            if rPr.find("{%s}ea" % ns) is None:
                e = etree.SubElement(rPr, "{%s}ea" % ns)
                e.set("typeface", ea_font)


def _clear_tf(tf):
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    for r in list(tf.paragraphs[0].runs):
        r._r.getparent().remove(r._r)


def _add_textbox(slide, left, top, width, height, text, size_pt, color_rgb=None, italic=False, name=None, ea_font=None):
    from pptx.util import Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_AUTO_SIZE
    tb = slide.shapes.add_textbox(Emu(left), Emu(top), Emu(width), Emu(height))
    if name:
        tb.name = name
    tf = tb.text_frame
    _set_paragraphs(tf, [text], size_pt, ea_font=ea_font)
    tf.auto_size = MSO_AUTO_SIZE.NONE
    for r in tf.paragraphs[0].runs:
        r.font.italic = italic
        if color_rgb:
            r.font.color.rgb = RGBColor.from_string(color_rgb)
    return tb


def _clone_footer_placeholders(slide, layout, footer_text):
    """keep the template's footer / slide-number rules: copy those placeholders from the layout (geometry inherited)"""
    from pptx.oxml.ns import qn
    for ph in layout.placeholders:
        t = _ph_type(ph)
        if t not in ("FOOTER", "SLIDE_NUMBER"):
            continue
        el = copy.deepcopy(ph._element)
        sp_pr = el.find(qn("p:spPr"))
        if sp_pr is not None:
            for ch in list(sp_pr):
                sp_pr.remove(ch)
        used = [int(x) for x in slide.shapes._spTree.xpath("//p:cNvPr/@id") if str(x).isdigit()]
        el.xpath(".//p:cNvPr")[0].set("id", str(max(used + [1]) + 1))  # a copied placeholder must not reuse the layout's shape id (duplicate ids on one slide)
        slide.shapes._spTree.append(el)
        if t == "FOOTER" and footer_text:
            sh = slide.shapes[-1]
            tf = sh.text_frame
            _clear_tf(tf)
            tf.paragraphs[0].add_run().text = fit_one_line(footer_text, int(ph.width), 12.0)
        elif t == "FOOTER":
            sh = slide.shapes[-1]
            if re.fullmatch(r"\s*(?:<[^<>]{0,20}>|footer|页脚)?\s*", sh.text_frame.text or "", re.I):  # a layout prompt such as "<footer>" is not slide text
                _clear_tf(sh.text_frame)


def _set_geom(shape, l, t, w, h):
    from pptx.util import Emu
    shape.left, shape.top, shape.width, shape.height = Emu(int(l)), Emu(int(t)), Emu(int(w)), Emu(int(h))

def fix_inherited_geometry(slide, layout):
    """some templates (e.g. LibreOffice exports) give a layout's title and body the same placeholder idx; python-pptx and renderers then resolve the
    body's box through the title. Write the layout's own box on the slide whenever the inherited box is not the layout placeholder's box. -> n fixed"""
    lay = {}
    for p in layout.placeholders:
        lay.setdefault(_ph_type(p), []).append(p)
    seen, fixed = {}, 0
    for p in slide.placeholders:
        t = _ph_type(p)
        k = seen.get(t, 0)
        seen[t] = k + 1
        cand = lay.get(t, [])
        if k >= len(cand):
            continue
        lp = cand[k]
        try:
            want = (lp.left, lp.top, lp.width, lp.height)
            have = (p.left, p.top, p.width, p.height)
        except Exception:
            continue
        if None in want or have == want:
            continue
        _set_geom(p, *want)
        fixed += 1
    return fixed



def shorten_to_lines(text, width_pt, size_pt, max_lines):
    """cut at a word boundary (adding '...') until the text wraps to at most max_lines"""
    if wrap_lines(text, width_pt, size_pt) <= max_lines:
        return text
    words = text.split()
    while words and wrap_lines(" ".join(words) + "...", width_pt, size_pt) > max_lines:
        words.pop()
    return " ".join(words).rstrip(",;: ") + "..."


def fit_one_line(text, width_emu, size_pt):
    """shorten at a word boundary so the text fits one line of the box (footers are one-liners)"""
    w = (width_emu / PT - 0.2 * 72) * 0.9
    if text_width_pt(text, size_pt) <= w:
        return text
    words = text.split()
    while words and text_width_pt(" ".join(words) + "…", size_pt) > w:
        words.pop()
    return (" ".join(words) + "…") if words else text[:10]


def _picture_in_box(slide, png, left, top, width, height, name, alt):
    from pptx.util import Emu
    from PIL import Image
    with Image.open(png) as im:
        iw, ih = im.size
    sc = min(width / iw, height / ih)
    w, h = int(iw * sc), int(ih * sc)
    pic = slide.shapes.add_picture(png, Emu(left + (width - w) // 2), Emu(top + (height - h) // 2), Emu(w), Emu(h))
    pic.name = name
    try:
        pic._element.nvPicPr.cNvPr.set("descr", alt[:250])
    except Exception:
        pass
    return pic


def _native_table(slide, rows, left, top, width, height, size_pt, name, ea_font=None):
    from pptx.util import Pt, Emu
    nr, nc = len(rows), max(len(r) for r in rows)
    gs = slide.shapes.add_table(nr, nc, Emu(left), Emu(top), Emu(width), Emu(height))
    gs.name = name
    tbl = gs.table
    for i, row in enumerate(rows):
        for j in range(nc):
            cell = tbl.cell(i, j)
            txt = str(row[j]) if j < len(row) and row[j] is not None else ""
            cell.text = txt
            for p in cell.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(size_pt)
                    if i == 0:
                        r.font.bold = True
    return gs


def save_deck(prs, path):
    """Publish the complete presentation once, with deterministic timestamps."""
    with io.BytesIO() as raw:
        prs.save(raw)
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(path) or ".", suffix=".pptx.tmp", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            with zipfile.ZipFile(raw) as zin, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
                for name in sorted(zin.namelist(), key=lambda n: (n != "[Content_Types].xml", n)):
                    entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    entry.external_attr = 0o600 << 16
                    zout.writestr(entry, zin.read(name))
            # On Windows an indexer may briefly hold a newly closed Office file.
            for attempt in range(6):
                try:
                    os.replace(tmp_path, path)
                    break
                except PermissionError:
                    if os.name != "nt" or attempt == 5:
                        raise
                    time.sleep(0.1 * (attempt + 1))
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)


def pick_ea_font(env, theme):
    f = (theme.get("fonts", {}).get("minor", {}) or {}).get("ea") or (theme.get("fonts", {}).get("minor", {}) or {}).get("Hans")
    if f:
        return f, "theme"
    for cand in ((env or {}).get("cjk_fonts") or []):
        return cand, "probe"
    return None, None


# ------------------------------------------------------------------------------------------------ main
def build_deck(plan, ev, pdf_path, template_path, out_path, env=None, crops_dir=None, footer_text=None):
    from pptx import Presentation
    from pptx.util import Emu, Pt
    import plan as planlib
    ix = evid.Index(ev)
    crops_dir = crops_dir or os.path.join(os.path.dirname(out_path), "crops")
    prs = Presentation(template_path)
    tmap = tpl.analyze(template_path)
    if len(prs.slides):
        _remove_slides(prs)
    zh = (plan.get("meta", {}).get("language") or ev.get("language")) == "zh"
    ea_font, ea_src = (pick_ea_font(env, tmap["theme"]) if zh else (None, None))
    report = {"template": os.path.basename(template_path), "aspect": tmap["aspect"], "slides": [], "fallbacks": [], "template_notes": tmap["notes"], "ea_font": ea_font, "ea_font_source": ea_src,
              "theme_fonts": tmap["theme"].get("fonts"), "layout_use": {}}
    sw, sh = tmap["slide_w"], tmap["slide_h"]
    meta = plan.get("meta", {})
    ftxt = footer_text if footer_text is not None else meta.get("footer") or (meta.get("title") or ev.get("title") or "")[:60]
    gray = "595959"
    for idx, s in enumerate(planlib.order_slides(plan["slides"]), 1):
        role = s["role"]
        want = s.get("layout") or "auto"
        has_fig, has_tab = bool(s.get("figure")), bool(s.get("table"))
        if want in ("auto", ""):
            want = "title" if role == "title" else ("section" if role == "section" else ("two" if (has_fig or has_tab) and s["bullets"] else ("title_only" if has_fig or has_tab else "content")))
        entry = tmap["roles"].get(want) or tmap["roles"].get("content")
        if want not in tmap["roles"]:
            report["fallbacks"].append("slide %s: layout '%s' missing in template, used '%s'" % (s["id"], want, entry["name"] if entry else "?"))
        if not entry:
            raise RuntimeError("template has no usable layout")
        layout = tpl.layout_obj(prs, entry)
        sl = prs.slides.add_slide(layout)
        n_geo = fix_inherited_geometry(sl, layout)
        rec = {"id": s["id"], "n": idx, "role": role, "layout": layout.name, "adjust": [], "overflow_risk": [], "notes_chars": 0, "pictures": [], "tables": [], "fallbacks": []}
        report["layout_use"][layout.name] = report["layout_use"].get(layout.name, 0) + 1
        if n_geo:
            report.setdefault("template_notes_geo", 0)
            report["template_notes_geo"] += n_geo
        phs = list(sl.placeholders)
        title_ph = next((p for p in phs if _ph_type(p) in ("TITLE", "CENTER_TITLE")), None)
        sub_ph = next((p for p in phs if _ph_type(p) == "SUBTITLE"), None)
        bodies = sorted([p for p in phs if _ph_type(p) in ("BODY", "OBJECT") and p is not title_ph and p is not sub_ph], key=lambda p: (p.left or 0, p.top or 0))
        pics_ph = [p for p in phs if _ph_type(p) == "PICTURE"]
        base_title = next((i["font_pt"] for L in tmap["layouts"] if L["name"] == layout.name for i in L["placeholders"] if i["type"] in ("TITLE", "CENTER_TITLE")), 32.0)
        # title
        title_text = s["title"] or meta.get("title") or ev.get("title") or ""
        if role == "title":
            title_text = meta.get("title") or ev.get("title") or s["title"]
        if title_ph is not None:
            size, ok = fit_size([title_text], title_ph.width, title_ph.height, base_title, max(20.0, base_title * 0.6), 0.0)
            _clear_tf(title_ph.text_frame)
            _set_paragraphs(title_ph.text_frame, [title_text], size if size < base_title else None, ea_font=ea_font)
            if size < base_title:
                rec["adjust"].append("title %.0f->%.0fpt" % (base_title, size))
            if not ok:
                rec["overflow_risk"].append("title does not fit at %.0fpt" % size)
        else:
            rec["fallbacks"].append("layout has no title placeholder")
        bullets = [b["text"] for b in s["bullets"] if b["text"]]
        free_box = None
        if role not in ("title", "section") and (has_fig or has_tab) and not bodies and not pics_ph:
            cl = next((L for L in tmap["layouts"] if L["kind"] == "content"), None)
            bph = next((p_ for p_ in (cl or {}).get("placeholders", []) if p_["type"] in ("BODY", "OBJECT")), None)
            free_box = list(bph["geom"]) if bph and bph.get("geom") else [int(0.6 * EMU), int(1.6 * EMU), sw - int(1.2 * EMU), sh - int(2.6 * EMU)]
            if bullets:
                rec["fallbacks"].append("layout '%s' has no text area: %d bullet(s) are not shown on the slide (claim is in the title and notes)" % (layout.name, len(bullets)))
                report["fallbacks"].append("slide %s: layout without text area, bullets not shown" % s["id"])
        src = source_line(ix, s) if role not in ("title", "section") else ""
        src_h = int(0.3 * EMU) if src else 0
        if role in ("title", "section") and sub_ph is None and bodies:
            sub_ph = bodies.pop(0)
        if role in ("title", "section") and sub_ph is not None:
            sub = [x for x in ([meta.get("subtitle", "")] if role == "title" and meta.get("subtitle") else []) + bullets if x]
            base = next((i["font_pt"] for L in tmap["layouts"] if L["name"] == layout.name for i in L["placeholders"] if i["type"] == "SUBTITLE"), 24.0)
            size, ok = fit_size(sub or [""], sub_ph.width, sub_ph.height, base, max(14.0, base * 0.6), 0.0)
            _clear_tf(sub_ph.text_frame)
            _set_paragraphs(sub_ph.text_frame, sub or [""], size if size < base else None, ea_font=ea_font)
            if not ok:
                rec["overflow_risk"].append("subtitle does not fit")
        elif bodies or pics_ph or free_box:
            text_ph = bodies[0] if bodies else None
            media_box = None
            if has_fig or has_tab:
                if len(bodies) >= 2:
                    box_ph = bodies[1]
                    media_box = [box_ph.left, box_ph.top, box_ph.width, box_ph.height]
                    box_ph._element.getparent().remove(box_ph._element)
                elif pics_ph:
                    box_ph = pics_ph[0]
                    media_box = [box_ph.left, box_ph.top, box_ph.width, box_ph.height]
                    box_ph._element.getparent().remove(box_ph._element)
                elif text_ph is not None and not bullets:
                    media_box = [text_ph.left, text_ph.top, text_ph.width, text_ph.height]
                    text_ph._element.getparent().remove(text_ph._element)
                    text_ph = None
                elif text_ph is not None:  # no media area in this layout: split the content area, say so
                    L0, T0, W0, H0 = text_ph.left, text_ph.top, text_ph.width, text_ph.height
                    gap = int(0.15 * EMU)
                    tw = int((W0 - gap) * 0.46)
                    _set_geom(text_ph, L0, T0, tw, H0)
                    media_box = [L0 + tw + gap, T0, W0 - tw - gap, H0]
                    rec["fallbacks"].append("layout has no second area: content placeholder resized on the slide")
                    report["fallbacks"].append("slide %s: placeholder geometry changed (no two-content layout)" % s["id"])
                elif text_ph is None and free_box:
                    media_box = free_box
            if text_ph is not None:
                base = next((i["font_pt"] for L in tmap["layouts"] if L["name"] == layout.name for i in L["placeholders"] if i["type"] in ("BODY", "OBJECT")), 28.0)
                tw_, th_ = text_ph.width, text_ph.height - src_h
                size, ok = fit_size(bullets or [""], tw_, th_, base, max(14.0, base * 0.6))
                _clear_tf(text_ph.text_frame)
                _set_paragraphs(text_ph.text_frame, bullets or [""], size if size < base else None, ea_font=ea_font)
                if src_h:
                    _set_geom(text_ph, text_ph.left, text_ph.top, text_ph.width, text_ph.height - src_h)
                if size < base:
                    rec["adjust"].append("body %.0f->%.0fpt" % (base, size))
                if not ok:
                    rec["overflow_risk"].append("body text does not fit at %.0fpt (%d bullets)" % (size, len(bullets)))
            if media_box:
                L1, T1, W1, H1 = media_box
                if not text_ph and src_h:
                    H1 -= src_h
                cap_h = int(0.55 * EMU)
                item = s.get("figure") or s.get("table")
                a = item["anchor"]
                r = ix.resolve(a)
                label = ("Fig. %s" if a.startswith("fig") else "Table %s") % a.split(":")[1] if r else a
                capline = ""
                if r:
                    first = nlib.split_sentences(re.sub(r"^\s*(?:fig(?:ure)?\.?|table)\s*[\w.]+\s*[.:|\u2014-]?\s*", "", r["text"].split("\n")[0], flags=re.I))[:1]
                    capline = "%s (p.%s). %s" % (label, r["page"], (first[0] if first else "")[:150])
                placed = False
                if a.startswith("fig:") and r:
                    f = ix.figs[a]
                    bb = figure_region(ev, f, pdf_path)
                    c = crop_png(pdf_path, f["page"], bb, os.path.join(crops_dir, a.replace(":", "-") + ".png")) if bb else None
                    if c:
                        _picture_in_box(sl, c["png"], L1, T1, W1, H1 - cap_h, "Figure " + a, "%s from the paper, p.%s: %s" % (label, f["page"], f["caption"][:160]))
                        rec["pictures"].append({"anchor": a, "bbox": c["bbox"], "px": [c["w_px"], c["h_px"]], "region": f.get("bbox_source") or "guessed-above-caption"})
                        placed = True
                elif a.startswith("tab:") and r:
                    t = ix.tabs[a]
                    rows = t.get("rows")
                    ncols = max(len(x) for x in rows) if rows else 0
                    short = bool(rows) and all(len(str(c or "")) <= 38 for x in rows for c in x)
                    mode = (item.get("mode") or "auto")
                    bb = t.get("bbox")
                    aspect = ((bb[3] - bb[1]) / max(bb[2] - bb[0], 1)) if bb else 9
                    if mode == "chart":
                        try:
                            series = paper_chart.source_series(t, item.get("measure"))
                        except ValueError as err:
                            mode = "auto"
                            report["fallbacks"].append("slide %s: requested chart: %s" % (s["id"], err))
                        else:
                            paper_chart.add_chart(sl, series, (L1, T1, W1, H1 - cap_h))
                            placed = True
                    if not placed and rows and (mode == "native" or (mode == "auto" and short and ncols <= 6)):
                        keep = rows if len(rows) <= 9 else rows[:9]  # header + 8 rows: a slide shows an excerpt, the paper keeps the full table
                        size = 14.0
                        while size > 10 and (len(keep) * size * 1.9) > (H1 - cap_h) / PT:
                            size -= 1
                        _native_table(sl, keep, L1, T1, W1, min(H1 - cap_h, int(len(keep) * size * 1.9 * PT)), size, "Table " + a, ea_font)
                        rec["tables"].append({"anchor": a, "mode": "native", "rows": len(keep), "of_rows": len(rows), "cols": ncols})
                        if len(keep) < len(rows):
                            capline += " - first %d of %d rows shown, full table in the paper" % (len(keep) - 1, len(rows) - 1)
                            rec["fallbacks"].append("%s shows %d of %d rows (excerpt)" % (label, len(keep) - 1, len(rows) - 1))
                            report["fallbacks"].append("slide %s: %s shows only the first %d of %d rows (excerpt, cell text verbatim)" % (s["id"], label, len(keep) - 1, len(rows) - 1))
                        placed = True
                    elif not placed and bb and aspect <= 1.3:
                        c = crop_png(pdf_path, t["page"], bb, os.path.join(crops_dir, a.replace(":", "-") + ".png"))
                        if c:
                            _picture_in_box(sl, c["png"], L1, T1, W1, H1 - cap_h, "Table " + a, "%s from the paper, p.%s: %s" % (label, t["page"], (t["caption"] or "")[:160]))
                            rec["tables"].append({"anchor": a, "mode": "image", "bbox": c["bbox"]})
                            placed = True
                    if not placed:
                        report["fallbacks"].append("slide %s: %s is too large or too wide to be legible on a slide (%s rows x %s cols): shown as a text reference" % (s["id"], label, t.get("n_rows"), ncols))
                if not placed:
                    miss = "%s could not be extracted from the PDF%s" % (label, "" if _pymupdf() else " (pymupdf missing)")
                    rec["fallbacks"].append(miss)
                    report["fallbacks"].append("slide %s: %s; the slide shows a text reference" % (s["id"], miss))
                    _add_textbox(sl, L1, T1, W1, H1 - cap_h, "See %s of the paper (p.%s)." % (label, r["page"] if r else "?"), 18, gray, name="Figure reference", ea_font=ea_font)
                if capline:
                    capline = shorten_to_lines(capline, W1 / PT - 14.4, 11.0, 2)
                    _add_textbox(sl, L1, T1 + H1 - cap_h, W1, cap_h, capline, 11, gray, italic=True, name="Caption " + a, ea_font=ea_font)
            if src and text_ph is not None:
                _add_textbox(sl, text_ph.left, text_ph.top + text_ph.height, text_ph.width, src_h, fit_one_line(src, text_ph.width, 10.0), 10, gray, name="Source line", ea_font=ea_font)
            elif src and media_box:
                _add_textbox(sl, L1, T1 + H1, W1, src_h, fit_one_line(src, W1, 10.0), 10, gray, name="Source line", ea_font=ea_font)
        # notes / footer
        nt = notes_text(ix, s)
        sl.notes_slide.notes_text_frame.text = nt
        rec["notes_chars"] = len(nt)
        if role != "title":
            _clone_footer_placeholders(sl, layout, ftxt)
        rec["source"] = src
        report["slides"].append(rec)
    cp = prs.core_properties
    import datetime
    cp.title = (meta.get("title") or ev.get("title") or "")[:200]
    cp.author = ""
    cp.last_modified_by = ""
    cp.created = cp.modified = datetime.datetime(2026, 1, 1)
    cp.revision = 1
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    save_deck(prs, out_path)
    with open(out_path, "rb") as fh:
        report["sha256"] = hashlib.sha256(fh.read()).hexdigest()
    report["n_slides"] = len(report["slides"])
    return report
