#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A tiny, dependency-free SVG figure kit.

Coordinates are PostScript points (1 pt = 1/72 inch), origin at the top-left,
so the ``font-size`` and ``stroke-width`` attributes in the output mean points
in the exported file. The root ``width``/``height`` are given in millimetres and
``viewBox`` matches the point grid, so physical size and typographic size stay
consistent in Illustrator / Inkscape / a journal production system.

Only real ``<text>`` elements are emitted for labels - no glyph outlines - and
no raster data is ever written.
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

FONT_STACK = ("Helvetica Neue, Helvetica, Arial, Noto Sans, Noto Sans CJK SC, "
              "Source Han Sans SC, Microsoft YaHei, SimHei, sans-serif")
INK = "#1A1A1A"
MUTED = "#5A5A5A"
GRID = "#E4E4E4"
AXIS = "#3C3C3C"
WHITE = "#FFFFFF"


def esc(s: Any) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def fmt(v: float, nd: int = 3) -> str:
    s = f"{float(v):.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "", "-") else s


class Canvas:
    def __init__(self, width_pt: float, height_pt: float, width_mm: float,
                 height_mm: Optional[float] = None, title: str = "", desc: str = ""):
        self.w = round(float(width_pt), 2)
        self.h = round(float(height_pt), 2)
        self.width_mm = float(width_mm)
        self.height_mm = float(height_mm if height_mm is not None
                              else self.h * 25.4 / 72.0)
        self.title = title
        self.desc = desc
        self.items: List[str] = []
        self.defs: List[str] = []
        self.meta: Dict[str, Any] = {}

    # -- primitives --------------------------------------------------------
    def add(self, svg: str) -> None:
        self.items.append(svg)

    def text(self, x: float, y: float, s: Any, size: float = 8.0,
             anchor: str = "start", fill: str = INK, weight: str = "normal",
             rotate: Optional[float] = None, baseline: str = "auto",
             ident: Optional[str] = None, italic: bool = False) -> None:
        attrs = [
            f'x="{fmt(x, 2)}"', f'y="{fmt(y, 2)}"',
            f'font-size="{fmt(size, 2)}"', f'font-family="{FONT_STACK}"',
            f'text-anchor="{anchor}"', f'fill="{fill}"',
        ]
        if weight != "normal":
            attrs.append(f'font-weight="{weight}"')
        if italic:
            attrs.append('font-style="italic"')
        if baseline != "auto":
            attrs.append(f'dominant-baseline="{baseline}"')
        if ident:
            attrs.append(f'id="{esc(ident)}"')
        if rotate:
            attrs.append(f'transform="rotate({fmt(rotate, 2)} {fmt(x, 2)} {fmt(y, 2)})"')
        self.add(f"<text {' '.join(attrs)}>{esc(s)}</text>")

    def line(self, x1: float, y1: float, x2: float, y2: float, stroke: str = AXIS,
             width: float = 0.6, dash: Optional[str] = None, ident: Optional[str] = None,
             linecap: str = "butt") -> None:
        extra = ""
        if dash:
            extra += f' stroke-dasharray="{dash}"'
        if ident:
            extra += f' id="{esc(ident)}"'
        if linecap != "butt":
            extra += f' stroke-linecap="{linecap}"'
        self.add(f'<line x1="{fmt(x1, 2)}" y1="{fmt(y1, 2)}" x2="{fmt(x2, 2)}" '
                 f'y2="{fmt(y2, 2)}" stroke="{stroke}" stroke-width="{fmt(width, 2)}"{extra}/>')

    def rect(self, x: float, y: float, w: float, h: float, fill: str = "none",
             stroke: str = "none", stroke_width: float = 0.5,
             ident: Optional[str] = None, extra: str = "") -> None:
        ident_attr = f' id="{esc(ident)}"' if ident else ""
        self.add(f'<rect x="{fmt(x, 2)}" y="{fmt(y, 2)}" width="{fmt(w, 2)}" '
                 f'height="{fmt(h, 2)}" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{fmt(stroke_width, 2)}"{ident_attr}{extra}/>')

    def circle(self, cx: float, cy: float, r: float, fill: str = "none",
               stroke: str = "none", stroke_width: float = 0.4,
               ident: Optional[str] = None, opacity: Optional[float] = None) -> None:
        ident_attr = f' id="{esc(ident)}"' if ident else ""
        op = f' fill-opacity="{fmt(opacity, 2)}"' if opacity is not None else ""
        self.add(f'<circle cx="{fmt(cx, 2)}" cy="{fmt(cy, 2)}" r="{fmt(r, 2)}" '
                 f'fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{fmt(stroke_width, 2)}"{op}{ident_attr}/>')

    def polyline(self, pts: Sequence[Tuple[float, float]], stroke: str,
                 width: float = 1.0, fill: str = "none",
                 ident: Optional[str] = None, dash: Optional[str] = None,
                 linejoin: str = "round") -> None:
        p = " ".join(f"{fmt(x, 2)},{fmt(y, 2)}" for x, y in pts)
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        ident_attr = f' id="{esc(ident)}"' if ident else ""
        self.add(f'<polyline points="{p}" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{fmt(width, 2)}" stroke-linejoin="{linejoin}"'
                 f'{extra}{ident_attr}/>')

    def polygon(self, pts: Sequence[Tuple[float, float]], fill: str,
                stroke: str = "none", width: float = 0.4,
                ident: Optional[str] = None) -> None:
        p = " ".join(f"{fmt(x, 2)},{fmt(y, 2)}" for x, y in pts)
        ident_attr = f' id="{esc(ident)}"' if ident else ""
        self.add(f'<polygon points="{p}" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{fmt(width, 2)}"{ident_attr}/>')

    def path(self, d: str, stroke: str = INK, width: float = 0.8,
             fill: str = "none", ident: Optional[str] = None) -> None:
        ident_attr = f' id="{esc(ident)}"' if ident else ""
        self.add(f'<path d="{d}" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{fmt(width, 2)}" stroke-linecap="round"{ident_attr}/>')

    # -- document ----------------------------------------------------------
    def save(self, path: os.PathLike | str) -> None:
        p = Path(path)
        C.ensure_dir(p.parent)
        head = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" '
            f'width="{fmt(self.width_mm, 3)}mm" height="{fmt(self.height_mm, 3)}mm" '
            f'viewBox="0 0 {fmt(self.w, 2)} {fmt(self.h, 2)}" '
            f'preserveAspectRatio="xMinYMin meet">',
            f'<title>{esc(self.title)}</title>',
            f'<desc>{esc(self.desc)}</desc>',
        ]
        if self.defs:
            head.append("<defs>" + "".join(self.defs) + "</defs>")
        body = "\n".join(head + self.items + ["</svg>"]) + "\n"
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(body, encoding="utf-8", newline="\n")
        os.replace(tmp, p)


# ---------------------------------------------------------------------------
# scales, axes, ticks
# ---------------------------------------------------------------------------

class Scale:
    """Map data values onto a pixel interval (ascending, y handled by caller)."""

    def __init__(self, kind: str, lo: float, hi: float, p0: float, p1: float):
        if kind not in ("linear", "log"):
            raise C.SkillError(f"unknown scale {kind!r}")
        if kind == "log" and (lo <= 0 or hi <= 0):
            raise C.SkillError("log scale requires strictly positive data")
        if hi == lo:
            pad = 1.0 if lo == 0 else abs(lo) * 0.05
            lo, hi = lo - pad, hi + pad
        self.kind = kind
        self.lo, self.hi = float(lo), float(hi)
        self.p0, self.p1 = float(p0), float(p1)

    def _t(self, v: float) -> float:
        if self.kind == "log":
            return (math.log10(v) - math.log10(self.lo)) / (
                math.log10(self.hi) - math.log10(self.lo))
        return (v - self.lo) / (self.hi - self.lo)

    def map(self, v: float) -> float:
        return self.p0 + self._t(v) * (self.p1 - self.p0)

    def ticks(self, target: int = 5) -> List[Tuple[float, str, float]]:
        if self.kind == "log":
            lo_exp = math.floor(math.log10(self.lo))
            hi_exp = math.ceil(math.log10(self.hi))
            vals = [10.0 ** e for e in range(lo_exp, hi_exp + 1)
                    if 10.0 ** e >= self.lo * 0.999 and 10.0 ** e <= self.hi * 1.001]
            if len(vals) < 2:
                vals = [self.lo, self.hi]
            return [(v, _log_label(v), self.map(v)) for v in vals]
        vals = C.nice_ticks(self.lo, self.hi, target)
        # keep only ticks that lie inside the domain
        inside = [v for v in vals if self.lo - 1e-9 <= v <= self.hi + 1e-9]
        if len(inside) < 2:
            inside = [self.lo, self.hi]
        step = (inside[1] - inside[0]) if len(inside) > 1 else 1.0
        dec = C.decimals_for_step(step)
        return [(v, C.format_number(v, dec), self.map(v)) for v in inside]


def _log_label(v: float) -> str:
    if v >= 1000 or v < 0.01:
        e = int(round(math.log10(v)))
        return f"1e{e}"
    return C.format_number(v)


def category_positions(labels: Sequence[str], p0: float, p1: float,
                       pad_frac: float = 0.06) -> List[float]:
    n = len(labels)
    if n == 0:
        return []
    span = p1 - p0
    inner0 = p0 + span * pad_frac
    inner1 = p1 - span * pad_frac
    if n == 1:
        return [(inner0 + inner1) / 2]
    band = (inner1 - inner0) / n
    return [inner0 + band * (i + 0.5) for i in range(n)]


def label_extent(labels: Sequence[str], size: float, rotate: float = 0.0) -> Tuple[float, float]:
    w = max((C.text_width(s, size) for s in labels), default=0.0)
    h = size * 1.25
    if rotate:
        rad = math.radians(abs(rotate))
        return w * math.cos(rad) + h * math.sin(rad), w * math.sin(rad) + h * math.cos(rad)
    return w, h


def draw_y_axis(cv: Canvas, x: float, top: float, bottom: float, scale: Scale,
                ticks: Sequence[Tuple[float, str, float]], label: str,
                size: float = 8.0, tick_size: float = 7.0,
                grid: bool = True, grid_right: float = 0.0,
                show_zero: bool = False) -> Dict[str, Any]:
    cv.line(x, top, x, bottom, AXIS, 0.7)
    for v, lab, py in ticks:
        cv.line(x - 2.2, py, x, py, AXIS, 0.7)
        cv.text(x - 4.0, py + tick_size * 0.35, lab, tick_size, "end", MUTED,
                ident=f"ytick-{_slug(lab)}")
        if grid and grid_right > x:
            cv.line(x, py, grid_right, py, GRID, 0.5)
    # y title, rotated, centred
    mid = (top + bottom) / 2
    if label:
        cv.text(x - 32, mid, label, size, "middle", INK, rotate=-90,
                ident="y-axis-label")
    return {"label": label, "x": x, "top": top, "bottom": bottom,
            "ticks": [{"value": v, "label": lab, "pos": py} for v, lab, py in ticks]}


def draw_x_axis(cv: Canvas, left: float, right: float, top: float, bottom: float,
                ticks: Sequence[Tuple[float, str, float]], label: str,
                size: float = 8.0, tick_size: float = 7.0, rotate: float = 0.0,
                grid: bool = True, grid_top: Optional[float] = None,
                category: bool = False) -> Dict[str, Any]:
    cv.line(left, bottom, right, bottom, AXIS, 0.7)
    for v, lab, px in ticks:
        cv.line(px, bottom, px, bottom + 2.2, AXIS, 0.7)
        if rotate:
            cv.text(px, bottom + 4.5, lab, tick_size, "end", MUTED, rotate=rotate,
                    ident=f"xtick-{_slug(lab)}")
        else:
            cv.text(px, bottom + 4.5 + tick_size * 0.9, lab, tick_size, "middle", MUTED,
                    ident=f"xtick-{_slug(lab)}")
        if grid and not category and grid_top is not None:
            cv.line(px, grid_top, px, bottom, GRID, 0.5)
    if label:
        cv.text((left + right) / 2, bottom + 4.5 + (tick_size * (1.0 if not rotate else 2.2))
                + tick_size * 1.2 + size * 0.9, label, size, "middle", INK,
                ident="x-axis-label")
    return {"label": label, "left": left, "right": right, "bottom": bottom,
            "ticks": [{"value": v, "label": lab, "pos": px} for v, lab, px in ticks],
            "rotate": rotate}


def _slug(s: str) -> str:
    out = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in str(s))
    return out[:40] or "label"


# ---------------------------------------------------------------------------
# markers, legend, colour bar, text wrapping
# ---------------------------------------------------------------------------

def marker(cv: Canvas, kind: str, x: float, y: float, size: float, color: str,
           ident: Optional[str] = None, stroke: str = WHITE,
           stroke_width: float = 0.35) -> None:
    s = size / 2.0
    if kind == "circle":
        cv.circle(x, y, s, color, stroke, stroke_width, ident)
    elif kind == "square":
        cv.rect(x - s, y - s, 2 * s, 2 * s, color, stroke, stroke_width, ident)
    elif kind == "triangle":
        cv.polygon([(x, y - s * 1.05), (x - s, y + s * 0.85),
                    (x + s, y + s * 0.85)], color, stroke, stroke_width, ident)
    elif kind == "triangle_down":
        cv.polygon([(x, y + s * 1.05), (x - s, y - s * 0.85),
                    (x + s, y - s * 0.85)], color, stroke, stroke_width, ident)
    elif kind == "diamond":
        cv.polygon([(x, y - s * 1.1), (x + s, y), (x, y + s * 1.1),
                    (x - s, y)], color, stroke, stroke_width, ident)
    elif kind == "star":
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = s * 1.25 if i % 2 == 0 else s * 0.55
            pts.append((x + math.cos(ang) * rad, y + math.sin(ang) * rad))
        cv.polygon(pts, color, stroke, stroke_width, ident)
    elif kind == "cross":
        cv.path(f"M {fmt(x - s, 2)} {fmt(y - s, 2)} L {fmt(x + s, 2)} {fmt(y + s, 2)} "
                f"M {fmt(x - s, 2)} {fmt(y + s, 2)} L {fmt(x + s, 2)} {fmt(y - s, 2)}",
                color, 1.1, "none", ident)
    elif kind == "plus":
        cv.path(f"M {fmt(x - s, 2)} {fmt(y, 2)} L {fmt(x + s, 2)} {fmt(y, 2)} "
                f"M {fmt(x, 2)} {fmt(y - s, 2)} L {fmt(x, 2)} {fmt(y + s, 2)}",
                color, 1.1, "none", ident)
    else:
        raise C.SkillError(f"unknown marker {kind!r}")


def draw_legend(cv: Canvas, x: float, y: float, items: Sequence[Dict[str, Any]],
                size: float = 7.0, max_width: float = 200.0,
                line_height: float = 12.0) -> Dict[str, Any]:
    """Horizontal legend with wrapping. Returns placement info for the checker."""
    swatch = 12.0
    gap = 12.0
    cur_x, cur_y = x, y
    placed = []
    row_height = line_height
    for it in items:
        label = str(it["label"])
        w = swatch + 4 + C.text_width(label, size) + gap
        if cur_x + w > x + max_width and cur_x > x:
            cur_x = x
            cur_y += row_height
        color = it.get("color", INK)
        cv.line(cur_x, cur_y - size * 0.32, cur_x + swatch, cur_y - size * 0.32,
                color, 1.2)
        marker(cv, it.get("marker", "circle"), cur_x + swatch / 2, cur_y - size * 0.32,
               4.6, color, ident=f"legend-swatch-{it['index']}")
        cv.text(cur_x + swatch + 4, cur_y, label, size, "start", INK,
                ident=f"legend-label-{it['index']}")
        placed.append({"index": it["index"], "label": label, "color": color,
                       "marker": it.get("marker", "circle"),
                       "x": cur_x, "y": cur_y, "width": w,
                       "swatch_id": f"legend-swatch-{it['index']}",
                       "label_id": f"legend-label-{it['index']}"})
        cur_x += w
    return {"x": x, "y": y, "max_width": max_width, "items": placed,
            "height": cur_y - y + row_height, "rows": int((cur_y - y) / row_height) + 1}


def draw_colorbar(cv: Canvas, x: float, top: float, w: float, h: float,
                  vmin: float, vmax: float, ticks: Sequence[float],
                  label: str, size: float = 7.0) -> Dict[str, Any]:
    steps = 64
    for i in range(steps):
        v0 = vmax - (vmax - vmin) * i / steps
        v1 = vmax - (vmax - vmin) * (i + 1) / steps
        y0 = top + h * i / steps
        cv.rect(x, y0, w, h / steps + 0.3, C.diverging_color((v0 + v1) / 2, vmin, vmax),
                "none", 0)
    cv.rect(x, top, w, h, "none", AXIS, 0.5)
    for t in ticks:
        ty = top + h * (1 - (t - vmin) / (vmax - vmin)) if vmax > vmin else top + h
        cv.line(x + w, ty, x + w + 2.0, ty, AXIS, 0.6)
        cv.text(x + w + 3.5, ty + size * 0.35, C.format_number(t, 1), size, "start", MUTED)
    cv.text(x + w + 22, top + h / 2, label, size, "middle", INK, rotate=-90,
            ident="colorbar-label")
    return {"x": x, "w": w, "top": top, "height": h, "vmin": vmin, "vmax": vmax,
            "ticks": list(ticks), "label": label}


def wrap_text(s: str, max_width: float, size: float) -> List[str]:
    """Greedy wrap that also breaks between CJK characters."""
    tokens: List[str] = []
    buf = ""
    for ch in s:
        if 0x4E00 <= ord(ch) <= 0x9FFF or 0x3000 <= ord(ch) <= 0x30FF:
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        elif ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        else:
            buf += ch
    if buf:
        tokens.append(buf)
    lines: List[str] = []
    cur = ""
    for tok in tokens:
        candidate = cur + tok
        if C.text_width(candidate, size) > max_width and cur.strip():
            lines.append(cur.rstrip())
            cur = "" if tok == " " else tok
        else:
            cur = candidate
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [""]
