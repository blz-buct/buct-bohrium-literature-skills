"""fixfit - repair text that overflowed its box in the REAL render (not in an estimate).

After LibreOffice rendered the deck, render.check() reports OVERFLOW / OFF_PAGE per text shape with the overflow in points.
repair() reads the font size the renderer actually used for that shape (from the PDF spans), computes how much smaller the text
must be to fit, writes explicit run sizes on that shape only (never below min_body / min_title pt), and - on a second round - tightens
paragraph spacing. The caller re-renders and checks again. Every change is returned so it can be recorded; nothing else is touched.
"""
from __future__ import annotations

import re

from pptx import Presentation
from pptx.util import Pt

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _rendered_size(page, box, text):
    """median font size (pt, PDF scale) of the spans whose words belong to `text` and that start inside / below the box"""
    words = set(w.lower() for w in re.findall(r"\w+", text)) or {text.strip().lower()}
    sizes = []
    try:
        d = page.get_text("dict")
    except Exception:
        return None
    for b in d.get("blocks", []):
        for ln in b.get("lines", []):
            for s in ln.get("spans", []):
                t = s.get("text", "").strip()
                if not t:
                    continue
                x0, y0, x1, y1 = s["bbox"]
                cx = (x0 + x1) / 2.0
                if not (box[0] - 6 <= cx <= box[2] + 6 and y0 >= box[1] - 6 and y0 <= box[3] + 500):
                    continue
                toks = set(w.lower() for w in re.findall(r"\w+", t))
                if toks and toks & words:
                    sizes.append(round(s["size"], 2))
    if not sizes:
        return None
    sizes.sort()
    return sizes[len(sizes) // 2]


def _find_shape(slide, name, text_hint=None):
    cands = [sh for sh in slide.shapes if sh.has_text_frame and sh.name == name]
    if len(cands) > 1 and text_hint:
        cands = [sh for sh in cands if sh.text_frame.text.strip()[:30] == text_hint[:30]] or cands
    return cands[0] if cands else None


def _is_title(sh):
    try:
        return sh.is_placeholder and sh.placeholder_format.type is not None and "TITLE" in str(sh.placeholder_format.type)
    except Exception:
        return False


def repair(pptx_path, pdf_path, issues, round_no=1, min_body=10.0, min_title=16.0):
    """issues: render.check() issues (OVERFLOW / OFF_PAGE with slide + shape + over_pt). Edits pptx_path in place. -> list of fixes"""
    import pymupdf
    prs = Presentation(pptx_path)
    doc = pymupdf.open(pdf_path)
    fixes = []
    done = set()
    for it in issues:
        if it.get("code") not in ("OVERFLOW", "OFF_PAGE") or not it.get("slide") or not it.get("shape"):
            continue
        key = (it["slide"], it["shape"])
        if key in done:
            continue
        done.add(key)
        sn = it["slide"]
        if sn > len(prs.slides) or sn > len(doc):
            continue
        slide = prs.slides[sn - 1]
        sh = _find_shape(slide, it["shape"])
        if sh is None or sh.top is None:
            continue
        page = doc[sn - 1]
        scale = page.rect.width / (prs.slide_width / 12700.0)
        L, T, W, H = [v / 12700.0 * scale for v in (sh.left, sh.top, sh.width, sh.height)]
        text = sh.text_frame.text
        s0 = _rendered_size(page, (L, T, L + W, T + H), text)
        if not s0:
            continue
        s0 /= scale
        over = float(it.get("over_pt") or 0.0) / scale
        title = _is_title(sh)
        floor = min_title if title else min_body
        h = H / scale
        avail = max(h - 7.2, h * 0.6)  # body insets
        need = avail + over
        f = max(min(avail / need, 0.97), 0.5) * 0.96 if need > 0 else 0.9
        target = max(round(s0 * f * 2) / 2.0, floor)
        changed = False
        if target < s0 - 0.25:
            for p in sh.text_frame.paragraphs:
                lvl_scale = 1.0 if p.level == 0 else 0.92
                for r in p.runs:
                    cur = r.font.size.pt if r.font.size is not None else s0 * lvl_scale
                    r.font.size = Pt(max(round(cur * target / s0 * 2) / 2.0, floor if p.level == 0 else floor - 1))
                pPr = p._p.find(A + "pPr")
                end = p._p.find(A + "endParaRPr")
                if end is not None:
                    end.set("sz", str(int(round(target * 100))))
            changed = True
        if round_no >= 2 or target <= floor + 0.01:  # spacing is the next thing to give
            for p in sh.text_frame.paragraphs:
                p.space_before = Pt(2)
                p.space_after = Pt(0)
                p.line_spacing = 0.9
            changed = True
        if changed:
            fixes.append({"slide": sn, "shape": it["shape"], "from_pt": round(s0, 1), "to_pt": target, "over_pt": round(over, 1), "round": round_no, "title": title,
                          "spacing_tightened": round_no >= 2 or target <= floor + 0.01, "at_floor": target <= floor + 0.01})
    doc.close()
    if fixes:
        prs.save(pptx_path)
    return fixes
