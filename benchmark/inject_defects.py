"""Build D1/D2/D3 damaged variants of a PDF you already own.

Usage:  python3 inject_defects.py <source.pdf> <out_dir> [--pages N]

D1  running head + footer + received-date line on every page
D2  D1 plus three grey watermark lines per page and one opaque box on page 2
D3  rasterise at 150 dpi, drop the text layer, re-insert as JPEG

The point is a reproducible degradation ladder: the same content, three known
defects, so a parser can be judged on whether it stays honest and how much
structure it keeps.  Nothing is downloaded and no third-party file is shipped.
"""
import os
import sys

import fitz

CJK = "china-s"  # PyMuPDF built-in simplified-Chinese font


def _insert(page, x, y, text, size, color=(0.35, 0.35, 0.35), fontname="helv"):
    try:
        page.insert_text((x, y), text, fontsize=size, color=color,
                         fontname=fontname, render_mode=0)
    except Exception:
        # if the built-in CJK font is missing, fall back to an ASCII marker
        page.insert_text((x, y), "running head", fontsize=size, color=color)


def add_furniture(doc):
    for page in doc:
        w, h = page.rect.width, page.rect.height
        _insert(page, 56, 34, "\u5b81\u590f\u5927\u5b66\u5b66\u62a5  \u7b2c 44 \u5377 \u7b2c 6 \u671f",
                8, fontname=CJK)
        _insert(page, 56, h - 26, "\u6536\u7a3f\u65e5\u671f\uff1a2026-01-01   \u8d23\u4efb\u7f16\u8f91\uff1a\u5f20\u4e09",
                7.5, fontname=CJK)
        _insert(page, w - 90, h - 26, "\u00b7 %d \u00b7" % page.number, 8)


def add_watermark_and_box(doc):
    for page in doc:
        w, h = page.rect.width, page.rect.height
        for i in range(3):
            y = h * (0.25 + 0.22 * i)
            try:
                page.insert_text((w * 0.18, y), "\u77e5\u7f51 CNKI \u6c34\u5370", fontsize=26,
                                 color=(0.86, 0.86, 0.86), fontname=CJK, rotate=0)
            except Exception:
                pass
    if len(doc) > 1:
        page = doc[1]
        w, h = page.rect.width, page.rect.height
        page.draw_rect(fitz.Rect(w * 0.08, h * 0.38, w * 0.55, h * 0.58),
                       color=(0.1, 0.1, 0.1), fill=(0.1, 0.1, 0.1))


def rasterise(doc, dpi=150):
    out = fitz.open()
    for page in doc:
        pix = page.get_pixmap(dpi=dpi)
        newpage = out.new_page(width=page.rect.width, height=page.rect.height)
        newpage.insert_image(fitz.Rect(0, 0, page.rect.width, page.rect.height),
                             stream=pix.tobytes("jpeg"))
    return out


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    src, outdir = argv[1], argv[2]
    max_pages = None
    if "--pages" in argv:
        max_pages = int(argv[argv.index("--pages") + 1])
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(src))[0]

    base = fitz.open(src)
    if max_pages:
        base.select(list(range(min(max_pages, len(base)))))

    d1 = fitz.open(src)
    if max_pages:
        d1.select(list(range(min(max_pages, len(d1)))))
    add_furniture(d1)
    d1.save(os.path.join(outdir, stem + "__D1.pdf"))

    d2 = fitz.open(src)
    if max_pages:
        d2.select(list(range(min(max_pages, len(d2)))))
    add_furniture(d2)
    add_watermark_and_box(d2)
    d2.save(os.path.join(outdir, stem + "__D2.pdf"))

    d3 = rasterise(base)
    d3.save(os.path.join(outdir, stem + "__D3.pdf"))

    print("wrote", os.path.join(outdir, stem + "__D{1,2,3}.pdf"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
