"""render - real export of the deck (soffice -> PDF -> PNG per slide) and the checks that need real pixels.

Checks (nothing is estimated here, everything is read back from the rendered PDF / pixels):
  PAGE_COUNT      pdf pages == slides
  GLYPH_BLANK     the PDF text layer has the words but no ink where they should be (missing CJK / symbol fonts)
  OVERFLOW        the rendered words of a text box end below / right of the box (text outgrew its placeholder)
  BLANK_SLIDE     almost no ink although the slide has content
  PICTURE_MISSING pictures in the pptx but no image in the rendered page
  FONT_SUBSTITUTED requested theme font not among the fonts embedded in the PDF (listed, not an error: it explains layout drift)
No renderer -> ok=false with the reason: no preview is ever faked.
"""
from __future__ import annotations

import glob
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nlib  # noqa: E402

SOFFICE_CANDIDATES = ["soffice", "libreoffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice", os.path.expanduser("~/Applications/LibreOffice.app/Contents/MacOS/soffice"),
                      "/usr/lib/libreoffice/program/soffice", "/opt/libreoffice/program/soffice", "/usr/bin/soffice", "/snap/bin/libreoffice"]


def find_soffice():
    """PSLIDE_SOFFICE=/path/to/soffice overrides the search; PSLIDE_SOFFICE=none disables rendering (used to test the no-renderer path)"""
    ov = os.environ.get("PSLIDE_SOFFICE")
    if ov:
        return None if ov.lower() == "none" else (ov if os.path.exists(ov) else None)
    for c in SOFFICE_CANDIDATES:
        p = shutil.which(c) if os.sep not in c else (c if os.path.exists(c) else None)
        if p:
            return p
    for g in glob.glob("/opt/libreoffice*/program/soffice"):
        return g
    return None


def export_pdf(pptx, outdir, timeout=170):
    """returns {ok, pdf, seconds, error, tool}"""
    exe = find_soffice()
    if not exe:
        return {"ok": False, "error": "no LibreOffice/soffice found on this machine (looked in PATH and the usual install paths)", "tool": None}
    os.makedirs(outdir, exist_ok=True)
    pdf = os.path.join(outdir, Path(pptx).stem + ".pdf")
    t0 = time.time()
    try:
        # A fresh output directory prevents an earlier successful export masking a conversion error.
        with tempfile.TemporaryDirectory(prefix="pslide_lo_", dir=outdir) as tmp:
            profile_uri = (Path(tmp).resolve() / "profile").as_uri()
            cmd = [exe, "--headless", "--norestore", "--nolockcheck", "-env:UserInstallation=" + profile_uri,
                   "--convert-to", "pdf", "--outdir", os.path.abspath(tmp), os.path.abspath(pptx)]
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
            converted = Path(tmp) / Path(pdf).name
            if r.returncode or not converted.is_file() or converted.stat().st_size < 500:
                return {"ok": False, "error": "soffice conversion failed (exit %d): %s" % (r.returncode, (r.stderr or r.stdout or "")[-300:]), "tool": exe}
            os.replace(converted, pdf)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "soffice timed out after %ds" % timeout, "tool": exe}
    except OSError as e:
        return {"ok": False, "error": "soffice export failed: %s" % e, "tool": exe}
    ver = ""
    try:
        ver = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()[:60]
    except Exception:
        pass
    return {"ok": True, "pdf": pdf, "seconds": round(time.time() - t0, 1), "tool": exe, "version": ver}


def _mu():
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except Exception:
        try:
            import fitz  # type: ignore
            return fitz
        except Exception:
            return None


def _norm_font(n):
    n = re.sub(r"^[A-Z]{6}\+", "", n or "")
    n = re.sub(r"[-_,](Regular|Bold|Italic|Oblique|Roman|Medium|Light|BoldItalic|MT|PS)\b", "", n, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", n.lower())


def check(pptx, pdf, outdir, dpi=80):
    """-> report dict (see module doc); also writes outdir/preview/slide-NN.png"""
    from pptx import Presentation
    mu = _mu()
    rep = {"ok": True, "pages": 0, "slides": [], "issues": [], "fonts_rendered": [], "fonts_requested": [], "unverified_boxes": 0}
    if mu is None:
        rep.update(ok=False, error="pymupdf missing: cannot read the rendered PDF")
        return rep
    prs = Presentation(pptx)
    doc = mu.open(pdf)
    rep["pages"] = len(doc)
    n = len(prs.slides)

    def add(level, code, slide, msg, **kw):
        d = {"level": level, "code": code, "slide": slide, "msg": msg}
        d.update(kw)
        rep["issues"].append(d)
    if len(doc) != n:
        add("error", "PAGE_COUNT", None, "pptx has %d slides but the PDF has %d pages" % (n, len(doc)))
    pv = os.path.join(outdir, "preview")
    os.makedirs(pv, exist_ok=True)
    rendered_fonts = set()
    for i in range(min(n, len(doc))):
        page = doc[i]
        sl = prs.slides[i]
        sid = i + 1
        scale = page.rect.width / (prs.slide_width / 12700.0)
        pix = page.get_pixmap(matrix=mu.Matrix(dpi / 72.0, dpi / 72.0), alpha=False)
        png = os.path.join(pv, "slide-%02d.png" % sid)
        pix.save(png)
        try:
            import numpy as np
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].astype(int)
        except Exception:
            arr = None
        for f in page.get_fonts():
            rendered_fonts.add(f[3])
        try:  # keep words that spill past the page edge: that is exactly what an overflow check must see
            words = page.get_text("words", flags=mu.TEXTFLAGS_WORDS & ~mu.TEXT_MEDIABOX_CLIP)
        except Exception:
            words = page.get_text("words")
        k = dpi / 72.0
        ink_frac = None
        if arr is not None:
            ink_frac = float((arr.min(axis=2) < 235).mean())
        # glyph blanks: words in the text layer with no contrast at their position
        blank, tested, sample = 0, 0, []
        if arr is not None:
            for w in words[:500]:
                x0, y0, x1, y1 = [int(round(v * k)) for v in w[:4]]
                x0, y0 = max(x0, 0), max(y0, 0)
                x1, y1 = min(max(x1, x0 + 1), pix.width), min(max(y1, y0 + 1), pix.height)
                reg = arr[y0:y1, x0:x1]
                if reg.size == 0 or (y1 - y0) < 4:
                    continue
                tested += 1
                if int(reg.max() - reg.min()) < 28:
                    blank += 1
                    if len(sample) < 4:
                        sample.append(w[4])
        if tested >= 3 and blank / tested >= 0.25:
            add("error", "GLYPH_BLANK", sid, "%d of %d words have no visible glyphs (missing font for e.g. %s)" % (blank, tested, ", ".join(sample)), words=sample)
        # blank slide
        has_content = any(sh.has_text_frame and sh.text_frame.text.strip() for sh in sl.shapes) or any(sh.shape_type == 13 for sh in sl.shapes)
        if ink_frac is not None and ink_frac < 0.004 and has_content:
            add("error", "BLANK_SLIDE", sid, "slide has content but the rendered page is blank")
        # pictures
        npics = sum(1 for sh in sl.shapes if sh.shape_type == 13)
        try:
            nimg = len(page.get_image_info())
        except Exception:
            nimg = npics
        if npics and nimg < npics:
            add("error", "PICTURE_MISSING", sid, "%d pictures in the slide, %d images in the rendered page" % (npics, nimg))
        # overflow per text box
        order = sorted(words, key=lambda w: (round(w[1] / 6), w[0]))
        for sh in sl.shapes:
            if not sh.has_text_frame or sh.shape_type == 13:
                continue
            text = sh.text_frame.text.strip()
            if not text or sh.left is None:
                continue
            toks = text.split()
            if len(toks) < 2 and len(text) < 6:
                continue
            L, T, W, H = [v / 12700.0 * scale for v in (sh.left, sh.top, sh.width, sh.height)]
            pool = [w for w in order if w[0] >= L - 6 and w[2] <= L + W + 40 and w[3] >= T - 6 and w[1] <= T + H + 400]
            matched, ptr = [], 0
            cjk = bool(nlib.CJK_RE.search(text))
            if cjk:
                chars = re.sub(r"\s+", "", text)
                buf = ""
                for w in pool:
                    if re.sub(r"\s+", "", w[4]) and re.sub(r"\s+", "", w[4]) in chars[len(buf):len(buf) + len(w[4]) + 8]:
                        matched.append(w)
                        buf += re.sub(r"\s+", "", w[4])
                total = len(chars)
                ok_match = len(buf) >= 0.7 * total
            else:
                nm = 0
                for w in pool:
                    for j in range(0, 4):  # tolerate a token the renderer split or hyphenated differently
                        if ptr + j < len(toks) and w[4] == toks[ptr + j]:
                            matched.append(w)
                            ptr += j + 1
                            nm += 1
                            break
                ok_match = nm >= max(2, 0.6 * len(toks))
            if not ok_match or not matched:
                rep["unverified_boxes"] += 1
                continue
            bottom = max(w[3] for w in matched)
            right = max(w[2] for w in matched)
            if bottom > T + H + 2.0:
                add("error", "OVERFLOW", sid, "text of '%s' runs %.0fpt below its box (%s...)" % (sh.name, bottom - (T + H), text[:40].replace("\n", " ")), shape=sh.name, over_pt=round(bottom - (T + H), 1))
            if right > L + W + 3.0:
                add("warn", "OVERFLOW_X", sid, "text of '%s' sticks out %.0fpt to the right" % (sh.name, right - (L + W)), shape=sh.name)
            if bottom > page.rect.height - 1 or right > page.rect.width - 1:
                add("error", "OFF_PAGE", sid, "text of '%s' leaves the page" % sh.name, shape=sh.name)
        rep["slides"].append({"n": sid, "png": png, "ink": None if ink_frac is None else round(ink_frac, 4), "words": len(words), "images": nimg})
    current_previews = {Path(record["png"]).name for record in rep["slides"]}
    for old_preview in Path(pv).glob("slide-*.png"):
        if old_preview.name not in current_previews and re.fullmatch(r"slide-[0-9]{2,}\.png", old_preview.name) and old_preview.is_file():
            old_preview.unlink(missing_ok=True)
    rep["fonts_rendered"] = sorted({re.sub(r"^[A-Z]{6}\+", "", f) for f in rendered_fonts})
    req = set()
    try:
        from template import analyze
        th = analyze(pptx)["theme"].get("fonts", {})
        for kind in ("major", "minor"):
            for key in ("latin", "ea"):
                v = (th.get(kind) or {}).get(key)
                if v:
                    req.add(v)
    except Exception:
        pass
    rep["fonts_requested"] = sorted(req)
    rnorm = {_norm_font(f) for f in rep["fonts_rendered"]}
    for f in sorted(req):
        nf = _norm_font(f)
        if nf and not any(nf in r or r in nf for r in rnorm if r):
            add("info", "FONT_SUBSTITUTED", None, "theme font '%s' is not among the fonts embedded in the PDF (rendered with: %s)" % (f, ", ".join(rep["fonts_rendered"][:5])))
    rep["errors"] = sum(1 for x in rep["issues"] if x["level"] == "error")
    doc.close()
    rep["warnings"] = sum(1 for x in rep["issues"] if x["level"] == "warn")
    return rep
