#!/usr/bin/env python3
"""render_preview.py - render a lightweight PDF preview from deck-plan.json.

No external renderer (LibreOffice, PowerPoint, Chromium) is assumed, so this
module draws the planned geometry itself: page rectangles, text blocks, figure
frames, table grids and bar charts.  It is a *preview*, not a pixel-exact
PowerPoint render - the PDF embeds the Adobe-GB1 STSong-Light CID font name
without embedding the font program, so a viewer substitutes its own CJK font.
That trade-off is what keeps the package free of binary assets and makes it
runnable offline with the standard library only.

Usage:
  python render_preview.py --plan deck-plan.json --out deck-preview.pdf
"""

import argparse
import sys
import zlib
from pathlib import Path

from _common import (
    SkillError,
    die,
    log,
    warn,
    load_json,
    now_iso,
    char_em,
    fit_report,
)
import ooxml_pkg as P

EMU_PER_PT = 12700.0
MARGIN_PT = 6.0
FONT_NAME = "STSong-Light"


def pt(emu):
    return float(emu) / EMU_PER_PT


def color(hex_value, fallback=(0.0, 0.0, 0.0)):
    if not hex_value:
        return fallback
    value = str(hex_value).lstrip("#")
    if len(value) != 6:
        return fallback
    try:
        return tuple(int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return fallback


def pdf_string(text):
    """UTF-16BE with BOM, hex encoded - works for CJK with a Type0 CID font."""
    return "<FEFF" + text.encode("utf-16-be", "replace").hex().upper() + ">"


def wrap_text(text, size, width_pt, indent_pt=0.0):
    """Greedy wrap by estimated glyph width; returns list of lines."""
    lines = []
    current = ""
    used = 0.0
    limit = max(width_pt - indent_pt, 20.0)
    for ch in text:
        if ch == "\n":
            lines.append(current)
            current, used = "", 0.0
            continue
        w = char_em(ch) * size
        if used + w > limit and current:
            lines.append(current)
            current, used = ch, w
        else:
            current += ch
            used += w
    if current or not lines:
        lines.append(current)
    return lines


class Page:
    def __init__(self, width_pt, height_pt):
        self.width = width_pt
        self.height = height_pt
        self.ops = []

    def rect(self, x, y, w, h, fill=None, stroke=None, width=0.8):
        parts = []
        if fill:
            parts.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke:
            parts.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG")
            parts.append(f"{width:.2f} w")
            parts.append(f"{x:.2f} {self.height - y - h:.2f} {w:.2f} {h:.2f} re S")
        else:
            parts.append(f"{x:.2f} {self.height - y - h:.2f} {w:.2f} {h:.2f} re f")
        self.ops.append(" ".join(parts))

    def line(self, x1, y1, x2, y2, stroke=(0.6, 0.6, 0.6), width=0.7):
        self.ops.append(
            f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {width:.2f} w "
            f"{x1:.2f} {self.height - y1:.2f} m {x2:.2f} {self.height - y2:.2f} l S"
        )

    def text(self, x, y, text, size=12, fill=(0.0, 0.0, 0.0), align="l", bold=False):
        if not text:
            return
        tx = x
        if align == "c":
            tx = x - estimate_width(text, size) / 2.0
        elif align == "r":
            tx = x - estimate_width(text, size)
        self.ops.append(
            f"BT /F1 {size:.2f} Tf {fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg "
            f"1 0 0 1 {tx:.2f} {self.height - y:.2f} Tm {pdf_string(text)} Tj ET"
        )


def estimate_width(text, size):
    return sum(char_em(ch) for ch in text) * size


def render_text_object(page, obj, font_ladder):
    box = obj["box"]
    x, y, w, h = pt(box["x"]), pt(box["y"]), pt(box["w"]), pt(box["h"])
    left = x + MARGIN_PT
    top = y + MARGIN_PT
    usable = w - 2 * MARGIN_PT
    cursor = top
    for para in obj.get("paragraphs") or []:
        text = para.get("text") or ""
        size = float(para.get("size") or font_ladder.get("body", 18))
        fill = color(para.get("color"))
        indent = float(para.get("indent_pt") or 0.0)
        if para.get("bullet") and text:
            prefix = "• "
            cursor_text = prefix + text
            wrap_indent = indent + size * 1.2
        else:
            prefix = ""
            cursor_text = text
            wrap_indent = indent
        lines = wrap_text(cursor_text, size, usable, indent + (size * 1.2 if prefix else 0))
        line_height = size * 1.28
        if cursor + line_height > y + h + 1.5:
            # draw what fits, then stop; check_deck.py already flagged it
            break
        for index, line in enumerate(lines):
            if cursor + line_height > y + h + 1.5:
                break
            page.text(left + (indent if index else 0), cursor + size * 0.92, line, size=size, fill=fill, align=para.get("align", "l"))
            cursor += line_height
        cursor += float(para.get("space_after_pt", 0) or 0) + (2.0 if prefix else 0.0)


def render_picture(page, obj, font_ladder):
    box = obj["box"]
    x, y, w, h = pt(box["x"]), pt(box["y"]), pt(box["w"]), pt(box["h"])
    page.rect(x, y, w, h, fill=(0.94, 0.96, 0.98), stroke=(0.12, 0.31, 0.47), width=1.0)
    # simple cross to mark an image frame plus the caption
    page.line(x, y, x + w, y + h, stroke=(0.72, 0.80, 0.88), width=0.6)
    page.line(x, y + h, x + w, y, stroke=(0.72, 0.80, 0.88), width=0.6)
    caption = obj.get("caption") or Path(str(obj.get("path") or "figure")).name
    page.text(x + w / 2, y + h / 2 - 4, f"[图] {caption}"[:80], size=10, fill=(0.35, 0.40, 0.44), align="c")


def render_table(page, obj, font_ladder):
    box = obj["box"]
    x, y, w, h = pt(box["x"]), pt(box["y"]), pt(box["w"]), pt(box["h"])
    table = obj.get("data") or obj.get("table") or {}
    header = [str(c) for c in table.get("header") or []]
    rows = [[str(c) for c in row] for row in table.get("rows") or []]
    if not header or not rows:
        return
    col_w = w / max(len(header), 1)
    row_h = h / (len(rows) + 1)
    header_fill = color((table.get("style") or {}).get("header_fill"), (0.12, 0.31, 0.47))
    size = min(float(font_ladder.get("body_small", 15)), max(row_h * 0.45, 8.0))
    for row_index, row in enumerate([header] + rows):
        top = y + row_index * row_h
        if row_index == 0:
            page.rect(x, top, w, row_h, fill=header_fill)
        page.rect(x, top, w, row_h, stroke=(0.75, 0.78, 0.82))
        for col_index, cell in enumerate(row[: len(header)]):
            cell_x = x + col_index * col_w
            page.rect(cell_x, top, col_w, row_h, stroke=(0.75, 0.78, 0.82))
            text = cell if len(cell) <= 48 else cell[:45] + "..."
            fill = (1.0, 1.0, 1.0) if row_index == 0 else (0.1, 0.1, 0.1)
            page.text(cell_x + 3, top + row_h / 2 + size * 0.35, text, size=size, fill=fill)


def render_bars(page, obj, font_ladder):
    box = obj["box"]
    x, y, w, h = pt(box["x"]), pt(box["y"]), pt(box["w"]), pt(box["h"])
    chart = obj.get("data") or obj.get("chart") or {}
    items = chart.get("items") or []
    if not items:
        return
    page.rect(x, y, w, h, stroke=(0.85, 0.87, 0.90), width=0.6)
    values = [float(item.get("value") or 0) for item in items]
    peak = max(values) if values and max(values) > 0 else 1.0
    left = x + 42
    bottom = y + h - 26
    plot_w = max(w - 58, 40)
    plot_h = max(h - 46, 30)
    bar_slot = plot_w / len(items)
    bar_color = color((chart.get("style") or {}).get("color"), (0.18, 0.46, 0.71))
    for tick in (0, 0.5, 1.0):
        gy = bottom - plot_h * tick
        page.line(left, gy, left + plot_w, gy, stroke=(0.9, 0.9, 0.9), width=0.5)
        page.text(left - 4, gy + 3, f"{peak * tick:.0f}", size=7, fill=(0.5, 0.5, 0.5), align="r")
    for index, item in enumerate(items):
        value = float(item.get("value") or 0)
        bar_h = plot_h * (value / peak) if peak else 0
        bx = left + index * bar_slot + bar_slot * 0.18
        bw = bar_slot * 0.64
        page.rect(bx, bottom - bar_h, bw, bar_h, fill=bar_color)
        page.text(bx + bw / 2, bottom + 10, str(item.get("label", "")), size=7.5, fill=(0.25, 0.25, 0.25), align="c")
        page.text(bx + bw / 2, bottom - bar_h - 3, f"{value:g}", size=7, fill=(0.2, 0.2, 0.2), align="c")


def render_geometry(plan):
    slide = plan.get("slide") or {}
    width_pt = pt(slide.get("width_emu") or 12192000)
    height_pt = pt(slide.get("height_emu") or 6858000)
    pages = []
    for plan_page in plan.get("pages") or []:
        page = Page(width_pt, height_pt)
        page.rect(0, 0, width_pt, height_pt, fill=(1.0, 1.0, 1.0))
        for obj in plan_page.get("objects") or []:
            kind = obj.get("kind")
            try:
                if kind == "text":
                    render_text_object(page, obj, plan.get("font_ladder") or {})
                elif kind in ("image", "picture"):
                    render_picture(page, obj, plan.get("font_ladder") or {})
                elif kind == "table":
                    render_table(page, obj, plan.get("font_ladder") or {})
                elif kind == "bars":
                    render_bars(page, obj, plan.get("font_ladder") or {})
                elif kind in ("diagram", "line", "arrow"):
                    render_diagram(page, obj, plan.get("font_ladder") or {})
            except (KeyError, TypeError, ValueError) as exc:
                warn(f"preview: skipped {kind} object on page {plan_page.get('index')}: {exc}")
        footer = f"preview · {plan.get('case_id', '')} · {plan_page.get('index')} / {len(plan.get('pages') or [])}"
        page.text(MARGIN_PT, height_pt - 8, footer, size=6.5, fill=(0.55, 0.55, 0.55))
        pages.append(page)
    return pages, width_pt, height_pt


def render_diagram(page, obj, font_ladder):
    box = obj["box"]
    x, y, w, h = pt(box["x"]), pt(box["y"]), pt(box["w"]), pt(box["h"])
    paths = (obj.get("diagram") or {}).get("paths") or []
    stroke = color((obj.get("diagram") or {}).get("color"), (0.2, 0.2, 0.2))
    for path in paths:
        points = [(x + pt(px), y + pt(py)) for px, py in path]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            page.line(x1, y1, x2, y2, stroke=stroke, width=1.0)
    for label in (obj.get("diagram") or {}).get("labels") or []:
        page.text(x + pt(label.get("x", 0)), y + pt(label.get("y", 0)), str(label.get("text", "")), size=float(label.get("size", 10)), fill=stroke)
    if not paths and not (obj.get("diagram") or {}).get("labels"):
        page.rect(x, y, w, h, fill=(0.96, 0.97, 0.98), stroke=(0.8, 0.8, 0.8))


def build_pdf(pages, width_pt, height_pt):
    objects = []  # list of (id, bytes)
    font_id = 3
    catalog_id = 1
    pages_id = 2
    page_ids = []
    content_ids = []
    next_id = 4

    # reserve objects in order: 1 catalog, 2 pages, 3 type0 font, 4 cidfont
    objects.append((catalog_id, b""))
    objects.append((pages_id, b""))
    objects.append((font_id, b""))
    objects.append((4, b""))

    for page in pages:
        stream = ("\n".join(page.ops)).encode("latin-1", "replace")
        compressed = zlib.compress(stream)
        content_id = next_id
        next_id += 1
        page_id = next_id
        next_id += 1
        content_obj = (
            f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + compressed
            + b"\nendstream"
        )
        objects.append((content_id, content_obj))
        page_obj = (
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {width_pt:.2f} {height_pt:.2f}] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        objects.append((page_id, page_obj))
        page_ids.append((page_id, content_id))

    kids = " ".join(f"{pid} 0 R" for pid, _ in page_ids)
    pages_obj = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} "
        f"/MediaBox [0 0 {width_pt:.2f} {height_pt:.2f}] >>"
    ).encode("ascii")
    catalog_obj = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    font_obj = (
        f"<< /Type /Font /Subtype /Type0 /BaseFont /{FONT_NAME} /Encoding /UniGB-UCS2-H "
        f"/DescendantFonts [4 0 R] >>"
    ).encode("ascii")
    cid_obj = (
        f"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /{FONT_NAME} "
        f"/CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 5 >> "
        f"/DW 1000 >>"
    ).encode("ascii")
    objects[0] = (catalog_id, catalog_obj)
    objects[1] = (pages_id, pages_obj)
    objects[2] = (font_id, font_obj)
    objects[3] = (4, cid_obj)

    objects.sort(key=lambda item: item[0])
    buffer = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for object_id, body in objects:
        offsets[object_id] = len(buffer)
        buffer += f"{object_id} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref = len(buffer)
    max_id = max(offsets) + 1
    buffer += f"xref\n0 {max_id}\n".encode("ascii")
    buffer += b"0000000000 65535 f \n"
    for object_id in range(1, max_id):
        offset = offsets.get(object_id, 0)
        buffer += f"{offset:010d} 00000 n \n".encode("ascii")
    buffer += (
        f"trailer\n<< /Size {max_id} /Root {catalog_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode("ascii")
    return bytes(buffer), page_ids


def validate_pdf(path, expected_pages):
    blob = Path(path).read_bytes()
    problems = []
    if not blob.startswith(b"%PDF-1.4"):
        problems.append("missing PDF header")
    if not blob.rstrip().endswith(b"%%EOF"):
        problems.append("missing %%EOF trailer")
    if b"startxref" not in blob:
        problems.append("missing startxref")
    if blob.count(b"/Type /Page ") + blob.count(b"/Type /Page/") + blob.count(b"/Type /Page\n") < expected_pages:
        # fall back to a tolerant count
        import re

        if len(re.findall(rb"/Type\s*/Page\b", blob)) < expected_pages:
            problems.append(f"expected at least {expected_pages} page objects")
    if b"/Count " + str(expected_pages).encode() not in blob:
        problems.append("page count in /Pages does not match")
    # check every stream inflates
    import re
    import zlib as _zlib

    for match in re.finditer(rb"<< /Length (\d+) /Filter /FlateDecode >>\nstream\n", blob):
        start = match.end()
        length = int(match.group(1))
        try:
            _zlib.decompress(blob[start : start + length])
        except Exception as exc:  # noqa: BLE001
            problems.append(f"content stream does not inflate: {exc}")
            break
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render a standard-library PDF preview from deck-plan.json.")
    parser.add_argument("--plan", default="deck-plan.json", help="deck-plan.json written by build_deck.py")
    parser.add_argument("--out", default="deck-preview.pdf", help="output PDF path")
    parser.add_argument("--summary", default=None, help="optional preview summary JSON path")
    parser.add_argument("--force", action="store_true", help="overwrite an existing PDF")
    args = parser.parse_args(argv)

    plan_path = Path(args.plan)
    if not plan_path.is_file():
        die(f"deck plan not found: {plan_path}")
    plan = load_json(plan_path, required=("pages",), what="deck plan")
    if not plan["pages"]:
        die("deck plan has no pages")
    out = Path(args.out)
    if out.exists() and not args.force:
        die(f"refusing to overwrite {out} (use --force)")
    if out.suffix.lower() != ".pdf":
        die("--out must end in .pdf")

    pages, width_pt, height_pt = render_geometry(plan)
    blob, page_ids = build_pdf(pages, width_pt, height_pt)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)
    problems = validate_pdf(out, len(pages))
    summary = {
        "schema": "playground.ppt.preview/1",
        "case_id": plan.get("case_id"),
        "generated_at": now_iso(),
        "pdf": str(out),
        "bytes": len(blob),
        "pages": len(pages),
        "width_pt": round(width_pt, 2),
        "height_pt": round(height_pt, 2),
        "renderer": "built-in geometry renderer (no external Office/Chromium renderer)",
        "font": f"{FONT_NAME} (Adobe-GB1 CID, not embedded; viewer substitutes)",
        "problems": problems,
    }
    if args.summary:
        from _common import save_json

        save_json(Path(args.summary), summary)
    for problem in problems:
        warn(problem)
    log(f"preview written: {out} ({len(blob)} bytes, {len(pages)} pages)")
    return 1 if problems else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SkillError as exc:
        print("ERROR: " + exc.message, file=sys.stderr)
        sys.exit(exc.code)
