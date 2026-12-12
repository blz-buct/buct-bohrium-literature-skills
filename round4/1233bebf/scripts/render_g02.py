"""render_g02.py — 把 layout.json 画成 PNG（+SVG），实现箭头重绘。

用法:
  python render_g02.py --layout /app/work/layout.json --out-dir /app/output

输出:
  figure.png   2x 超采样后降采样的清晰位图
  figure.svg   矢量版（评审可无限放大核对箭头方向）
"""
import argparse, json, math, os, sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gkcore as gk

S = 2  # 超采样倍数
INK = (26, 26, 26)
FILL = (255, 255, 255)
LABEL_BG = (255, 255, 255)
EDGE = (55, 55, 55)
FONT_SIZE = 20
LABEL_SIZE = 15
LINE_H = 26


def _font(size):
    return gk.find_font(size)


def _arrow_head(draw, pts, scale, kind):
    if len(pts) < 2:
        return
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy) or 1.0
    ux, uy = dx / L, dy / L
    length, half = 14 * scale, 6 * scale
    tip = (x1, y1)
    left = (x1 - ux * length - uy * half, y1 - uy * length + ux * half)
    right = (x1 - ux * length + uy * half, y1 - uy * length - ux * half)
    if kind in ("arrow", "bidirectional", "dashed"):
        draw.polygon([tip, left, right], fill=EDGE)
    if kind == "t_end":
        bx, by = x1 - ux * 1.5 * scale, y1 - uy * 1.5 * scale
        draw.line([(bx - uy * 11 * scale, by + ux * 11 * scale),
                   (bx + uy * 11 * scale, by - ux * 11 * scale)], fill=EDGE, width=3 * scale)
    if kind == "bidirectional" and len(pts) >= 2:
        sx, sy = pts[0]
        ux2, uy2 = -ux, -uy
        tip2 = (sx, sy)
        left2 = (sx - ux2 * length - uy2 * half, sy - uy2 * length + ux2 * half)
        right2 = (sx - ux2 * length + uy2 * half, sy - uy2 * length - ux2 * half)
        draw.polygon([tip2, left2, right2], fill=EDGE)


def _draw_dashed(draw, p0, p1, scale, dash=12, gap=8, width=2):
    (x0, y0), (x1, y1) = p0, p1
    L = math.hypot(x1 - x0, y1 - y0)
    if L <= 0:
        return
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    d, g = dash * scale, gap * scale
    t = 0.0
    while t < L:
        a = (x0 + ux * t, y0 + uy * t)
        b = (x0 + ux * min(t + d, L), y0 + uy * min(t + d, L))
        draw.line([a, b], fill=EDGE, width=width * scale)
        t += d + g


def render(layout, out_dir):
    W = int(layout["canvas"]["width"])
    H = int(layout["canvas"]["height"])
    img = Image.new("RGB", (W * S, H * S), FILL)
    draw = ImageDraw.Draw(img)
    font = _font(FONT_SIZE * S)
    lfont = _font(LABEL_SIZE * S)

    # 先画边，再画节点（节点盖住线头）
    for e in layout["edges"]:
        pts = [(x * S, y * S) for x, y in e["points"]]
        for i in range(len(pts) - 1):
            if e["dashed"]:
                _draw_dashed(draw, pts[i], pts[i + 1], S)
            else:
                draw.line([pts[i], pts[i + 1]], fill=EDGE, width=2 * S)
        _arrow_head(draw, pts, S, e["kind"])
        if e.get("label"):
            mx = (pts[0][0] + pts[-1][0]) / 2
            my = (pts[0][1] + pts[-1][1]) / 2 - 22 * S
            bb = draw.textbbox((0, 0), e["label"], font=lfont)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            draw.rectangle([mx - tw / 2 - 4 * S, my - th / 2 - 2 * S, mx + tw / 2 + 4 * S, my + th / 2 + 4 * S], fill=LABEL_BG)
            draw.text((mx - tw / 2, my - th / 2), e["label"], font=lfont, fill=(90, 90, 90))

    for n in layout["nodes"]:
        x, y, w, h = n["x"] * S, n["y"] * S, n["w"] * S, n["h"] * S
        draw.rounded_rectangle([x, y, x + w, y + h], radius=10 * S, fill=FILL, outline=INK, width=2 * S)
        lines = n.get("lines") or [n["label"]]
        total = len(lines) * LINE_H * S
        ty = y + (h - total) / 2
        for line in lines:
            tw = draw.textlength(line, font=font)
            bb = draw.textbbox((0, 0), line, font=font)
            th = bb[3] - bb[1]
            tx = x + (w - tw) / 2
            draw.text((tx, ty + (LINE_H * S - th) / 2 - bb[1]), line, font=font, fill=INK)
            ty += LINE_H * S

    img = img.resize((W, H), Image.LANCZOS)
    png = os.path.join(out_dir, "figure.png")
    img.save(png)
    svg = os.path.join(out_dir, "figure.svg")
    write_svg(layout, svg, W, H)
    return png, svg


def write_svg(layout, path, W, H):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
             '<rect width="100%" height="100%" fill="#ffffff"/>',
             '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#373737"/></marker>',
             '<marker id="tee" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 6 1 L 6 9" stroke="#373737" stroke-width="3"/></marker></defs>']
    for e in layout["edges"]:
        pts = e["points"]
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        dash = ' stroke-dasharray="8 6"' if e["dashed"] else ""
        marker = ""
        if e["kind"] == "arrow":
            marker = ' marker-end="url(#arrow)"'
        elif e["kind"] == "t_end":
            marker = ' marker-end="url(#tee)"'
        elif e["kind"] == "bidirectional":
            marker = ' marker-end="url(#arrow)" marker-start="url(#arrow)"'
        parts.append(f'<path d="{d}" fill="none" stroke="#373737" stroke-width="2"{dash}{marker}/>')
        if e.get("label"):
            mx = (pts[0][0] + pts[-1][0]) / 2
            my = (pts[0][1] + pts[-1][1]) / 2 - 22
            parts.append(f'<text x="{mx:.1f}" y="{my:.1f}" font-size="13" fill="#5a5a5a" text-anchor="middle" font-family="sans-serif">{_esc(e["label"])}</text>')
    for n in layout["nodes"]:
        parts.append(f'<rect x="{n["x"]:.1f}" y="{n["y"]:.1f}" width="{n["w"]:.1f}" height="{n["h"]:.1f}" rx="10" fill="#ffffff" stroke="#1a1a1a" stroke-width="2"/>')
        lines = n.get("lines") or [n["label"]]
        total = len(lines) * 26
        ty = n["y"] + (n["h"] - total) / 2 + 19
        for line in lines:
            parts.append(f'<text x="{n["x"] + n["w"] / 2:.1f}" y="{ty:.1f}" font-size="18" fill="#1a1a1a" text-anchor="middle" font-family="sans-serif">{_esc(line)}</text>')
            ty += 26
    parts.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", required=True)
    ap.add_argument("--out-dir", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    with open(args.layout, "r", encoding="utf-8") as f:
        layout = json.load(f)
    png, svg = render(layout, args.out_dir)
    print(f"render -> {png} {svg}")


if __name__ == "__main__":
    main()
