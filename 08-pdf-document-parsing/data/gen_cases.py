# -*- coding: utf-8 -*-
"""Build the synthetic 2-column case used by buct-20261126-01/02/03.

Ground truth is fixed here so the extractor can be scored against it:
6 sections, one 4-row x 3-col table whose last 2 rows continue onto the next
page, 2 numbered display equations, 1 figure area with no text layer (must be
reported as missing, never guessed).
"""
import sys
import pathlib
import fitz

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "samples" / "case01.pdf"

W, H = 595.0, 842.0          # A4
M = 56.0                     # margin
GUT = 14.0                   # gutter
COLW = (W - 2 * M - GUT) / 2.0
LEFT, RIGHT = M, M + COLW + GUT


def text_at(page, x, y, s, size=9.5, bold=False):
    page.insert_text((x, y), s, fontsize=size, fontname="hebo" if bold else "helv")


def wrap(s, width_pt, size):
    """Crude wrap by character count for helvetica at this size."""
    per = max(10, int(width_pt / (size * 0.50)))
    words, lines, cur = s.split(), [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if len(cand) <= per:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def para(page, x, y, s, width=COLW, size=9.5, leading=11.6):
    for ln in wrap(s, width, size):
        text_at(page, x, y, ln, size)
        y += leading
    return y


ABSTRACT = ("We describe a compact pipeline that turns two-column materials papers into "
            "structured, checkable records. Each emitted item carries the page and block it "
            "came from, so a reader can go back to the source without guessing.")
INTRO1 = ("Materials characterisation produces more spectra than a human can read. The usual "
          "workaround is to read a subset carefully and trust the rest. That workaround fails "
          "when the subset is chosen by whoever is most available rather than by what the data "
          "actually needs.")
INTRO2 = ("This paper reports a parsing pipeline built around one rule: every conclusion must "
          "point back to a page and a block. We evaluate the pipeline on a small corpus of "
          "two-column papers with cross-page tables, numbered equations and scanned pages.")
METH1 = ("The pipeline reads the page content stream, recovers glyph runs with their device "
         "positions, and groups runs into lines by baseline. Lines are assigned to columns by "
         "projecting their horizontal extents onto the page and looking for an uncovered gutter.")
METH2 = ("Blocks are emitted in column-major order so that a left-column paragraph is never "
         "spliced with a right-column one. Ruling lines are recovered from the graphics state "
         "and grouped into table regions; rows and columns are read from the grid when the grid "
         "is complete and reported as missing when it is not.")
RES1 = ("On the development corpus the pipeline recovered every numbered section heading and "
        "every table row. Two limitations showed up and are reported rather than hidden: figure "
        "captions that sit inside a column are sometimes merged with the preceding paragraph, "
        "and equations built from nested superscripts lose their spatial nesting when a page "
        "uses a font without a usable ToUnicode map.")
CONC = ("A parser that emits page and block identifiers for every item is only slightly harder "
        "to build than one that emits text alone, and it is far easier to audit. We suggest that "
        "structured extraction claims should be treated as unverified until each item can be "
        "located in the source.")

TABLE = [
    ["Case", "Columns", "Items"],
    ["P-01", "2", "184"],
    ["P-02", "2", "209"],
    ["P-03", "1", "97"],
    ["P-04", "2", "231"],
    ["P-05", "2", "166"],
]


def draw_rule(page, x0, y, x1):
    page.draw_line(fitz.Point(x0, y), fitz.Point(x1, y), color=(0, 0, 0), width=0.6)


def draw_table(page, x, y, rows, header=None, cols=3):
    """Draw a ruled 3-column table starting at (x, y); returns bottom y."""
    colx = [x, x + 150, x + 225, x + 300]
    lead = 13.0
    top = y
    bottom = y + lead * (len(rows) + (1 if header else 0))
    for i in range(len(rows) + (1 if header else 0) + 1):
        draw_rule(page, colx[0], top + i * lead, colx[-1])
    for cx in colx:
        page.draw_line(fitz.Point(cx, bottom), fitz.Point(cx, top), color=(0, 0, 0), width=0.6)
    yy = top + lead - 3.5
    if header:
        for j, cell in enumerate(header):
            text_at(page, colx[j] + 4, yy, cell, 8.5, bold=True)
        yy += lead
    for row in rows:
        for j, cell in enumerate(row):
            text_at(page, colx[j] + 4, yy, cell, 8.5)
        yy += lead
    return bottom, colx


def build():
    doc = fitz.open()
    p1 = doc.new_page(width=W, height=H)
    text_at(p1, M, 92, "A page-and-block contract for two-column paper parsing", 15, bold=True)
    text_at(p1, M, 110, "Case Study Group, Materials Informatics Lab", 9.5)
    y = 134
    text_at(p1, M, y, "Abstract", 10.5, bold=True)
    y = para(p1, M, y + 14, ABSTRACT)
    text_at(p1, LEFT, y + 16, "1  Introduction", 10.5, bold=True)
    yl = para(p1, LEFT, y + 30, INTRO1)
    yl = para(p1, LEFT, yl + 4, INTRO2)
    yr = para(p1, RIGHT, y + 30, "Every emitted item in this study carries a page number and a "
                                "block identifier of the form p07-b012. The identifier is stable "
                                "across runs because blocks are numbered per page in reading order.")

    p2 = doc.new_page(width=W, height=H)
    text_at(p2, LEFT, 78, "2  Methods", 10.5, bold=True)
    yl = para(p2, LEFT, 92, METH1)
    yl = para(p2, LEFT, yl + 4, METH2)
    yr = para(p2, RIGHT, 92, "Column assignment uses an uncovered-gutter test rather than a fixed "
                             "midline, so a paper with unequal columns is handled without a "
                             "special case. The test is reported as a page-level property.")
    text_at(p2, RIGHT, yr + 18, "Table 1. Development corpus, one row per case.", 8.5)
    bottom, _ = draw_table(p2, RIGHT, yr + 26, TABLE[1:3], header=TABLE[0])
    yl = para(p2, LEFT, max(yl, bottom) + 16,
              "Rounding is applied to reported counts only after comparison, so the comparison "
              "never sees a rounded value.")

    p3 = doc.new_page(width=W, height=H)
    text_at(p3, LEFT, 78, "3  Results", 10.5, bold=True)
    # continuation of the same table: header repeated, columns aligned with p2 table
    bottom, _ = draw_table(p3, RIGHT, 78, TABLE[3:], header=TABLE[0])
    yl = para(p3, LEFT, 92, RES1)
    # equation (1) and (2) in the left column, number right-aligned at the column edge
    text_at(p3, LEFT + 26, 210, "score = correct / total          (1)", 9.5)
    text_at(p3, LEFT + 26, 240, "coverage = located / expected          (2)", 9.5)
    # a figure area with no text layer at all: must be reported as missing
    p3.draw_rect(fitz.Rect(RIGHT, 300, RIGHT + COLW, 430), color=(0, 0, 0), width=0.6)
    p3.draw_circle(fitz.Point(RIGHT + COLW / 2, 365), 40, color=(0, 0, 0), width=0.8)
    text_at(p3, RIGHT, 446, "Figure 1. Example block graph (raster contents, no text layer).", 8.5)

    p4 = doc.new_page(width=W, height=H)
    text_at(p4, LEFT, 78, "4  Conclusion", 10.5, bold=True)
    yl = para(p4, LEFT, 92, CONC)
    text_at(p4, LEFT, yl + 16, "References", 10.5, bold=True)
    refs = [
        "[1] A. Author. Encoding page and block identifiers. J. Parsing, 12:1-9, 2019.",
        "[2] B. Author and C. Author. Reading order in two-column documents. Proc. DocEng, 2020.",
        "[3] D. Author. Rule based table recovery. Int. J. Doc. Anal., 7:33-51, 2021.",
        "[4] E. Author. Scanned page degradation. OCR Review, 3:5-14, 2018.",
        "[5] F. Author and G. Author. Auditing extraction claims. Data Sci. J., 9:77-90, 2022.",
        "[6] H. Author. Block graphs for materials records. Mater. Inform., 2:101-118, 2023.",
    ]
    yy = yl + 32
    for r in refs:
        yy = para(p4, LEFT, yy, r, size=8.5, leading=10.5) + 2
    doc.save(OUT)
    doc.close()
    print("wrote", OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    build()


# ---- gen_case.py ----
# -*- coding: utf-8 -*-
"""Build samples/case02.pdf: a scan-like PDF with NO text layer.

Each page is rendered to a raster at 150 dpi and then placed back into a fresh
PDF, so the result has glyphs only as pixels. A deliberately damaged page (a
black box covering the lower half of column two) simulates a scan defect that
makes content unreadable -- the extractor must report it, never guess it.
"""
import fitz

W, H = 595, 842
M = 56


def source_pages():
    doc = fitz.open()
    for pno in range(1, 4):
        page = doc.new_page(width=W, height=H)
        y = 90
        page.insert_text((M, y), "Preprint - under review - 2026", fontsize=8,
                         color=(0.4, 0.4, 0.4))
        y += 30
        if pno == 1:
            page.insert_text((M, y), "Reading notes on two-column extraction", fontsize=15)
            y += 28
            page.insert_text((M, y), "A. Author, B. Author", fontsize=10)
            y += 34
            page.insert_text((M, y), "Abstract", fontsize=11)
            y += 16
            body = ("Scanned pages carry no text layer, so an extractor that trusts the\n"
                    "text layer returns nothing at all. This fixture is exactly that case.\n"
                    "Every page below is a 150 dpi raster placed back into a PDF.")
            for line in body.split("\n"):
                page.insert_text((M, y), line, fontsize=9.5)
                y += 13
            start = 1
        else:
            start = 3 if pno == 2 else 5
        for n in range(start, min(start + 2, 6)):
            y += 18
            page.insert_text((M, y), "%d. Section %d heading" % (n, n), fontsize=10.5)
            y += 15
            for line in ("The body of this section is only available as pixels.",
                         "Any extraction must declare the gap instead of inventing text."):
                page.insert_text((M, y), line, fontsize=9.5)
                y += 13
        if pno == 3:
            y += 18
            page.insert_text((M, y), "References", fontsize=10.5)
            for i in range(1, 5):
                y += 13
                page.insert_text((M, y), "[%d] Author %d. A scanned reference entry." % (i, i),
                                 fontsize=8.5)
        page.insert_text((M + 460, H - 40), str(pno), fontsize=8.5)
    return doc


def make(out):
    src = source_pages()
    doc = fitz.open()
    for i in range(len(src)):
        pix = src[i].get_pixmap(dpi=110)
        jpg = pix.tobytes("jpeg")
        new = doc.new_page(width=W, height=H)
        new.insert_image(fitz.Rect(0, 0, W, H), stream=jpg)
        if i == 1:
            # scan defect: the lower half of the right column is blacked out
            new.draw_rect(fitz.Rect(W / 2 + 10, H * 0.45, W - 24, H * 0.72),
                          color=(0, 0, 0), fill=(0, 0, 0))
    doc.save(out)
    return out


if __name__ == "__main__":
    print(make("samples/case02.pdf"))


# ---- gen_case.py ----
# -*- coding: utf-8 -*-
"""Fixture for buct-20261126-03: a page pair carrying 12 numbered display
equations plus one equation that is physically unreadable (a filled box).

Everything is drawn with fitz so the file really does have a text layer; the
damaged block is a filled rectangle, exactly the way a bad scan or a redaction
would look.
"""
import sys

import fitz

W, H = 595, 842
M = 64.0


def eq_line(page, y, text, number):
    page.insert_text((M + 40, y), text, fontsize=11)
    page.insert_text((M + 380, y), "(%s)" % number, fontsize=11)


def make(out):
    doc = fitz.open()
    page = doc.new_page(width=W, height=H)
    y = 80
    page.insert_text((M, y), "Symbols and display equations in a machine-learning report",
                     fontsize=14)
    y += 30
    page.insert_text((M, y), "Abstract", fontsize=11)
    y += 16
    page.insert_text((M, y), "This fixture carries twelve numbered display equations.", fontsize=9.5)
    y += 28
    page.insert_text((M, y), "1 Notation", fontsize=12)
    y += 20
    page.insert_text((M, y), "We write the loss as a sum over tokens and the gate as a product.",
                     fontsize=9.5)

    equations = [
        ("L = - sum_i log p(y_i | x_i)", 1),
        ("alpha = exp(- beta t)", 2),
        ("theta = argmin_theta L(theta)", 3),
        ("sigma^2 = (1 / n) sum_i (x_i - mu)^2", 4),
        ("lambda_k = softmax(W_k h_t)", 5),
        ("h_t = tanh(U h_{t-1} + V x_t)", 6),
    ]
    y += 34
    page.insert_text((M, y), "2 Display equations", fontsize=12)
    for text, num in equations:
        y += 30
        eq_line(page, y, text, num)
    y += 34

    page2 = doc.new_page(width=W, height=H)
    y2 = 90
    page2.insert_text((M, y2), "3 Second page", fontsize=12)
    rest = [
        ("p_t = softmax(z_t / tau)", 7),
        ("gamma = (1 - beta)^t", 8),
        ("Delta = sum_j w_j delta_j", 9),
        ("omega_i = 1 / (1 + exp(- kappa s_i))", 10),
        ("R = (1 / N) sum_n r_n", 11),
        ("phi(x) = max(0, W x + b)", 12),
    ]
    for text, num in rest:
        y2 += 30
        eq_line(page2, y2, text, num)
    # equation 13 exists on the page but its glyphs are covered by a filled box
    y2 += 34
    page2.insert_text((M + 40, y2), "psi = sum_k a_k b_k", fontsize=11)
    page2.insert_text((M + 380, y2), "(13)", fontsize=11)
    page2.draw_rect(fitz.Rect(M + 20, y2 - 16, M + 460, y2 + 8), color=(0, 0, 0), fill=(0, 0, 0))
    doc.save(out)
    return out


if __name__ == "__main__":
    print(make(sys.argv[1] if len(sys.argv) > 1 else "samples/case03.pdf"))
