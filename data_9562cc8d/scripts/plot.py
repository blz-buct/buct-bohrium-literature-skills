#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render the figure chosen by explore_data.py as a pure-SVG vector figure.

The renderer is intentionally self-contained: every glyph is a live ``<text>``
element, every mark is a geometric primitive and every colour is a plain hex
value, so the file stays fully editable in Illustrator, Inkscape, Figma or a
journals' production chain. No bitmap, no embedded font, no matplotlib.

Outputs
-------
``<work>/figure.svg``  the figure
``<work>/figure.json`` an audit manifest: axis mapping, every plotted value,
                       element ids, series palette and statistics, so that
                       ``check_figure.py`` can re-derive the picture from the
                       analysis table and prove it was not tampered with.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import svgfig as S  # noqa: E402

MARKER_SEQ = ["circle", "square", "triangle", "diamond", "triangle_down", "star",
              "plus", "cross"]
TICK = 6.6
AXIS_LABEL = 7.6
PANEL_TITLE = 8.2
TITLE_SIZE = 10.5
SUBTITLE_SIZE = 7.2
NOTE_SIZE = 6.2
CAT_MAX_ROTATE = 26

MM_PER_PT = 25.4 / 72.0
PT_PER_MM = 72.0 / 25.4


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="plot.py",
        description="Render the decided chart as a pure-SVG, fully editable vector figure.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  python scripts/plot.py --case examples/anscombe/case.json --work work
  python scripts/plot.py --case case.json --work work --chart bar --x region --y score
""")
    p.add_argument("--case", "--input", dest="case", default=None,
                   help="case.json (or the dataset itself); defaults to /input/case.json when present")
    p.add_argument("--work", default="work", help="directory holding explore_data.py outputs (default: work)")
    p.add_argument("--out", default=None, help="figure path (default: <work>/figure.svg)")
    p.add_argument("--json", default=None, help="manifest path (default: <work>/figure.json)")
    p.add_argument("--chart", choices=["auto", "scatter", "bar", "box", "line",
                                       "histogram", "heatmap"], default="auto",
                   help="override the chart chosen by explore_data.py")
    p.add_argument("--x", default=None, help="x field override")
    p.add_argument("--y", default=None, help="y field override")
    p.add_argument("--group", default=None, help="group/series field override ('' disables)")
    p.add_argument("--width-mm", type=float, default=None, help="figure width in mm (default 89 or case value)")
    p.add_argument("--height-mm", type=float, default=None, help="figure height in mm (auto when omitted)")
    p.add_argument("--title", default=None, help="override the figure title")
    p.add_argument("--subtitle", default=None, help="override the subtitle")
    p.add_argument("--layout", choices=["auto", "single", "grid"], default="auto",
                   help="small-multiple panels when a group has 2..6 levels (default: auto)")
    p.add_argument("--fit", choices=["auto", "linear", "none"], default="auto",
                   help="OLS trend line for scatter/line (default: auto = on for grouped scatter)")
    p.add_argument("--palette", default=None, help="comma separated hex colours overriding the palette")
    p.add_argument("--lang", choices=["en", "zh"], default=None, help="caption language (default from explore step)")
    p.add_argument("--seed", type=int, default=20240601, help="deterministic jitter seed (unused unless needed)")
    p.add_argument("--quiet", action="store_true", help="suppress the JSON summary on stdout")
    args = p.parse_args(argv)
    if args.width_mm is not None and not (30.0 <= args.width_mm <= 600.0):
        p.error("--width-mm must be between 30 and 600")
    if args.height_mm is not None and not (30.0 <= args.height_mm <= 800.0):
        p.error("--height-mm must be between 30 and 800")
    if args.chart in ("histogram", "heatmap") and args.group:
        p.error(f"--chart {args.chart} does not use a group field")
    return args


# ---------------------------------------------------------------------------
# context loading
# ---------------------------------------------------------------------------

def load_context(args: argparse.Namespace) -> Dict[str, Any]:
    work = Path(args.work).resolve()
    for name in ("profile.json", "cleaning_log.json", "analysis_data.csv"):
        if not (work / name).exists():
            raise C.SkillError(f"{work / name} is missing; run explore_data.py --out {work} first")
    profile = C.read_json(work / "profile.json")
    clean = C.read_json(work / "cleaning_log.json")
    table = C.load_table(work / "analysis_data.csv")
    request = dict(profile.get("figure_request") or {})
    if args.lang:
        profile.setdefault("task", {})["lang"] = args.lang
    case = None
    if args.case:
        case, case_path = C.load_case(args.case)
        if str(case.get("case_id")) != str(profile.get("case_id")):
            raise C.SkillError(
                f"case_id mismatch: case.json says {case.get('case_id')!r} but profile.json "
                f"says {profile.get('case_id')!r}; re-run explore_data.py")
    chart = args.chart if args.chart != "auto" else (
        request.get("chart") if request.get("chart") not in (None, "auto") else
        (profile.get("recommendation") or {}).get("chart") or "scatter")
    if chart not in ("scatter", "bar", "box", "line", "histogram", "heatmap"):
        raise C.SkillError(f"cannot render chart {chart!r}")
    return {"work": work, "profile": profile, "clean": clean, "table": table,
            "request": request, "chart": chart, "case": case, "args": args}


def col_info(profile: Dict[str, Any], name: Optional[str]) -> Dict[str, Any]:
    for c in profile.get("columns") or []:
        if c.get("name") == name:
            return c
    return {"name": name, "label": name, "unit_from_header": None}


def resolve_field(ctx: Dict[str, Any], key: str) -> Optional[str]:
    args = ctx["args"]
    override = getattr(args, key)
    if override is not None:
        return override or None
    fields = (ctx["profile"].get("recommendation") or {}).get("fields") or {}
    if key == "group" and fields.get("group") is None:
        return None
    return fields.get(key)


def field_unit(ctx: Dict[str, Any], field: Optional[str], key: str) -> Optional[str]:
    if not field:
        return None
    req = ctx["request"]
    units = req.get("units") if isinstance(req.get("units"), dict) else {}
    return (req.get(f"{key}_unit") or units.get(key)
            or col_info(ctx["profile"], field).get("unit_from_header"))


def axis_text(ctx: Dict[str, Any], field: Optional[str], key: str) -> Tuple[str, Optional[str]]:
    if not field:
        return ("", None)
    info = col_info(ctx["profile"], field)
    base = str(info.get("label") or field)
    role = str(info.get("role") or "")
    kind = str(info.get("kind") or "")
    if role in ("categorical", "text", "boolean") or kind in ("categorical", "text", "boolean"):
        return base, None
    unit = field_unit(ctx, field, key)
    if unit:
        return f"{base} ({unit})", unit
    return f"{base} (unit not specified)", None


def rows_of(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list(ctx["table"].rows)


def num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def series_name(ctx: Dict[str, Any], gf: Optional[str], row: Dict[str, Any]) -> str:
    if not gf:
        return "all observations"
    return C.format_category(row.get(gf))


def palette(ctx: Dict[str, Any], n: int) -> List[str]:
    colors: List[str] = []
    raw = ctx["args"].palette
    if raw:
        colors = [c.strip() for c in raw.split(",") if c.strip()]
        for c in colors:
            if not (len(c) == 7 and c.startswith("#")):
                raise C.SkillError(f"--palette entries must be #RRGGBB, got {c!r}")
    if not colors:
        colors = list(C.PALETTE)
    if n > len(colors):
        # generate extra distinct hues from an HSV wheel rather than reusing ink
        import colorsys
        extra = n - len(colors)
        for i in range(extra):
            r, g, b = colorsys.hsv_to_rgb((i * 0.618) % 1.0, 0.62, 0.55)
            colors.append(C.rgb_to_hex([r * 255, g * 255, b * 255]))
    return colors[:max(n, 1)]


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def pad_range(lo: float, hi: float, frac: float = 0.06) -> Tuple[float, float]:
    if hi == lo:
        d = 1.0 if lo == 0 else abs(lo) * 0.1
        return lo - d, hi + d
    d = (hi - lo) * frac
    return lo - d, hi + d


def add_group(cv: S.Canvas, ident: str, attrs: Dict[str, Any],
              draw: Callable[[], None]) -> None:
    start = len(cv.items)
    draw()
    inner = cv.items[start:]
    del cv.items[start:]
    a = " ".join(f'{k}="{S.esc(v)}"' for k, v in attrs.items())
    cv.add(f'<g id="{S.esc(ident)}" {a}>' + "".join(inner) + "</g>")


def fmt_val(v: float) -> str:
    if abs(v) >= 1000 or (v and abs(v) < 0.001):
        return f"{v:.3g}"
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def title_block(cv: S.Canvas, ctx: Dict[str, Any], title: str, subtitle: str,
                width: float, y0: float = 20.0) -> float:
    cv.text(14, y0, title, TITLE_SIZE, "start", S.INK, weight="bold", ident="figure-title")
    y = y0 + 11.5
    if subtitle:
        for line in S.wrap_text(subtitle, width - 30, SUBTITLE_SIZE):
            cv.text(14, y, line, SUBTITLE_SIZE, "start", S.MUTED, ident="figure-subtitle")
            y += 9.2
    return y


def note_block(cv: S.Canvas, lines: Sequence[str], width: float, height: float,
               size: float = NOTE_SIZE) -> List[str]:
    y = height - 6.0
    rendered: List[str] = []
    for text in reversed(list(lines)):
        wrapped = S.wrap_text(text, width - 28, size)
        for line in reversed(wrapped):
            cv.text(14, y, line, size, "start", S.MUTED, ident="figure-note")
            rendered.append(line)
            y -= 7.6
        y -= 1.5
    return list(reversed(rendered))


def wrap_count(text: str, width: float, size: float) -> int:
    return max(1, len(S.wrap_text(text, width, size)))


def preview_axes(ctx: Dict[str, Any], chart: str, xf: Optional[str],
                 yf: Optional[str]) -> Dict[str, Any]:
    if chart == "heatmap":
        return {"x": {"label": "variable", "unit": None},
                "y": {"label": "variable", "unit": None}}
    if chart == "histogram":
        xlab, xunit = axis_text(ctx, xf, "x")
        return {"x": {"label": xlab, "unit": xunit},
                "y": {"label": "Count (observations)", "unit": "observations"}}
    xlab, xunit = axis_text(ctx, xf, "x")
    ylab, yunit = axis_text(ctx, yf, "y")
    return {"x": {"label": xlab, "unit": xunit}, "y": {"label": ylab, "unit": yunit}}


def legend_row_count(items: Sequence[Dict[str, Any]], size: float,
                     max_width: float) -> int:
    rows, cur = 1, 0.0
    for it in items:
        w = 12.0 + 4.0 + C.text_width(str(it["label"]), size) + 12.0
        if cur + w > max_width and cur > 0:
            rows += 1
            cur = 0.0
        cur += w
    return rows


def layout_geom(ctx: Dict[str, Any], chart: str, width: float, height: float,
                subtitle: str, xf: Optional[str], yf: Optional[str],
                gf: Optional[str]) -> Dict[str, Any]:
    """Reserve header, legend and footer space before any mark is drawn.

    The geometry is derived from the wrapped caption and note text, so titles,
    the legend, the axis titles and the provenance notes can never collide.
    """
    args = ctx["args"]
    sub_lines = wrap_count(subtitle, width - 30, SUBTITLE_SIZE) if subtitle else 0
    header_bottom = (31.5 + 9.2 * sub_lines + 4.0) if subtitle else 28.0
    axes = preview_axes(ctx, chart, xf, yf)
    pseudo_stats = {"fit": {"estimate": 1}} if (
        chart == "scatter" and args.fit != "none") else {}
    notes = build_notes(ctx, {"axes": axes, "stats": pseudo_stats, "series": []})
    note_lines = sum(wrap_count(t, width - 28, NOTE_SIZE) for t in notes) + 1
    footer = 38.0 + note_lines * 7.6
    if chart == "heatmap":
        top = max(64.0, header_bottom + 16.0)
        bottom = height - footer
        if bottom - top < 90.0:
            raise C.SkillError(
                f"figure is too short for a {chart}: {bottom - top:.0f}pt left between "
                f"title and notes; raise --height-mm")
        return {"plot_top": top, "plot_bottom": bottom, "legend_y": None}

    legend_items: List[Dict[str, Any]] = []
    if chart == "scatter" or (gf and chart in ("bar", "box", "line")):
        legend_items = [{"index": s["index"], "label": s["name"]}
                        for s in series_table(ctx, rows_of(ctx), gf)]
    if legend_items:
        legend_y = header_bottom + 6.0
        rows = legend_row_count(legend_items, TICK, width - 30)
        top = legend_y + 12.0 * rows + 8.0
    else:
        legend_y = None
        top = header_bottom + 14.0
    # a scatter panel carries three header lines (title, equation, r/R2/p)
    panel_grid = False
    if chart == "scatter" and gf:
        k = len({series_name(ctx, gf, r) for r in rows_of(ctx)})
        panel_grid = (2 <= k <= 6) if args.layout == "auto" else (
            args.layout == "grid" and 2 <= k <= 6)
    if panel_grid:
        top += 30.0
    bottom = height - footer
    if bottom - top < 70.0:
        raise C.SkillError(
            f"figure is too short for a {chart}: {bottom - top:.0f}pt left between "
            f"header and notes; raise --height-mm (currently "
            f"{height / PT_PER_MM:.0f}mm)")
    return {"plot_top": top, "plot_bottom": bottom, "legend_y": legend_y}


def draw_category_axis(cv: S.Canvas, rect: Tuple[float, float, float, float],
                       labels: Sequence[str], title: str, grid_top: float,
                       rotate: float = 0.0) -> Dict[str, Any]:
    x0, y0, x1, y1 = rect
    pos = S.category_positions(labels, x0, x1)
    ticks = [(i, lab, pos[i]) for i, lab in enumerate(labels)]
    meta = S.draw_x_axis(cv, x0, x1, y0, y1, ticks, title, AXIS_LABEL, TICK,
                         rotate=rotate, grid=False, grid_top=grid_top, category=True)
    axes = {"kind": "category", "labels": list(labels),
            "positions": [round(p, 4) for p in pos],
            "p0": round(x0, 4), "p1": round(x1, 4),
            "label": title, "unit": None,
            "ticks": [{"value": i, "label": lab, "pos": round(pos[i], 4)}
                      for i, lab in enumerate(labels)]}
    return axes


def numeric_axes(cv: S.Canvas, rect: Tuple[float, float, float, float],
                 xs: S.Scale, ys: S.Scale, xlabel: str, ylabel: str,
                 xunit: Optional[str], yunit: Optional[str],
                 xkind_extra: Optional[Dict[str, Any]] = None,
                 show_x_grid: bool = True, draw_ylabel: bool = True,
                 draw_xlabel: bool = True) -> Dict[str, Any]:
    x0, y0, x1, y1 = rect
    xt = xs.ticks()
    yt = ys.ticks()
    ymeta = S.draw_y_axis(cv, x0, y0, y1, ys, yt, ylabel if draw_ylabel else "",
                          AXIS_LABEL, TICK,
                          grid=True, grid_right=x1)
    xmeta = S.draw_x_axis(cv, x0, x1, y0, y1, xt, xlabel if draw_xlabel else "",
                          AXIS_LABEL, TICK,
                          rotate=0.0, grid=show_x_grid, grid_top=y0, category=False)
    axes = {
        "x": {"kind": xs.kind, "lo": round(xs.lo, 9), "hi": round(xs.hi, 9),
              "p0": round(xs.p0, 4), "p1": round(xs.p1, 4),
              "label": xlabel, "unit": xunit,
              "ticks": [{"value": v, "label": lab, "pos": round(p, 4)} for v, lab, p in xt]},
        "y": {"kind": ys.kind, "lo": round(ys.lo, 9), "hi": round(ys.hi, 9),
              "p0": round(ys.p0, 4), "p1": round(ys.p1, 4),
              "label": ylabel, "unit": yunit,
              "ticks": [{"value": v, "label": lab, "pos": round(p, 4)} for v, lab, p in yt]},
    }
    if xkind_extra:
        axes["x"].update(xkind_extra)
    return axes


def fit_line(points: Sequence[Tuple[float, float]]) -> Dict[str, Any]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    loc = C.ols(xs, ys)
    fit = {k: loc[k] for k in ("slope", "intercept", "r", "r2", "n", "t", "df", "p")}
    fit["x0"] = min(xs)
    fit["x1"] = max(xs)
    fit["label"] = (f"y = {fmt_val(loc['intercept'])} + {fmt_val(loc['slope'])}x"
                    f"; r = {loc['r']:.3f}, R\u00b2 = {loc['r2']:.3f}, p = {C.fmt_p(loc['p'])}")
    return fit


def fit_svg(cv: S.Canvas, fit: Dict[str, Any], xs: S.Scale, ys: S.Scale,
            color: str, ident: str, dash: Optional[str] = None,
            width: float = 1.0) -> List[Tuple[float, float]]:
    x_a = max(fit["x0"], xs.lo)
    x_b = min(fit["x1"], xs.hi)
    y_a = fit["intercept"] + fit["slope"] * x_a
    y_b = fit["intercept"] + fit["slope"] * x_b
    pts = [(xs.map(x_a), ys.map(y_a)), (xs.map(x_b), ys.map(y_b))]
    cv.polyline(pts, color, width, "none", ident)
    return pts


# ---------------------------------------------------------------------------
# figure frame titles / legend placement
# ---------------------------------------------------------------------------

def series_table(ctx: Dict[str, Any], rows: Sequence[Dict[str, Any]],
                 gf: Optional[str]) -> List[Dict[str, Any]]:
    names: List[str] = []
    if gf:
        for r in rows:
            n = series_name(ctx, gf, r)
            if n not in names:
                names.append(n)
    else:
        names = ["all observations"]
    names.sort(key=C.format_category)
    colors = palette(ctx, len(names))
    out = []
    for i, name in enumerate(names):
        n = sum(1 for r in rows if series_name(ctx, gf, r) == name)
        out.append({"index": i, "name": name, "color": colors[i],
                    "marker": MARKER_SEQ[i % len(MARKER_SEQ)], "n": n})
    return out


# ---------------------------------------------------------------------------
# scatter
# ---------------------------------------------------------------------------

def draw_scatter(ctx: Dict[str, Any], cv: S.Canvas, width: float, height: float,
                 xf: str, yf: str, gf: Optional[str],
                 geom: Dict[str, Any]) -> Dict[str, Any]:
    args = ctx["args"]
    rows = rows_of(ctx)
    data: List[Dict[str, Any]] = []
    for r in rows:
        x = num(r.get(xf))
        y = num(r.get(yf))
        if x is None or y is None:
            continue
        data.append({"row": r, "x": x, "y": y, "series": series_name(ctx, gf, r)})
    if len(data) < 2:
        raise C.SkillError(f"scatter needs at least 2 complete (x, y) pairs; got {len(data)}")
    series = series_table(ctx, rows, gf)
    by_name = {s["name"]: s for s in series}
    xlab, xunit = axis_text(ctx, xf, "x")
    ylab, yunit = axis_text(ctx, yf, "y")

    xs_raw = [d["x"] for d in data]
    ys_raw = [d["y"] for d in data]
    x_lo, x_hi = pad_range(min(xs_raw), max(xs_raw))
    y_lo, y_hi = pad_range(min(ys_raw), max(ys_raw))
    scale_x = str(ctx["request"].get("scale_x") or "linear").lower()
    scale_y = str(ctx["request"].get("scale_y") or "linear").lower()
    xkind = "log" if scale_x == "log" else "linear"
    ykind = "log" if scale_y == "log" else "linear"

    do_fit = args.fit == "linear" or (args.fit == "auto" and gf is not None)
    layout = args.layout
    k = len(series)
    if layout == "auto":
        layout = "grid" if (gf and 2 <= k <= 6) else "single"
    if layout == "grid" and (k < 2 or k > 6):
        raise C.SkillError("--layout grid needs a group field with 2..6 levels")

    panels: List[Dict[str, Any]] = []
    points_out: List[Dict[str, Any]] = []
    stats: Dict[str, Any] = {"fit": {}}

    if layout == "grid":
        cols = 2 if k <= 4 else 3
        r_ = int(math.ceil(k / float(cols)))
        margins = (46.0, geom["plot_top"], 14.0, height - geom["plot_bottom"])
        gaps = (18.0, 44.0)
        rects = panel_rects(k, width, height, margins, gaps)
        for si, s in enumerate(series):
            rect = rects[si]
            panel_row, panel_col = divmod(si, cols)
            xs = S.Scale(xkind, x_lo, x_hi, rect[0], rect[2]) if xkind == "linear" else S.Scale("log", min(xs_raw), max(xs_raw), rect[0], rect[2])
            ys = S.Scale(ykind, y_lo, y_hi, rect[3], rect[1]) if ykind == "linear" else S.Scale("log", min(ys_raw), max(ys_raw), rect[3], rect[1])
            members = [d for d in data if d["series"] == s["name"]]
            if not members:
                continue
            cv.text(rect[0], rect[1] - 25.5, f"{s['name']}  (n = {len(members)})",
                    PANEL_TITLE, "start", S.INK, weight="bold")
            axes = numeric_axes(cv, rect, xs, ys, xlab, ylab, xunit, yunit,
                                draw_ylabel=(panel_col == 0),
                                draw_xlabel=(panel_row == r_ - 1))
            fit = fit_line([(d["x"], d["y"]) for d in members]) if do_fit and len(members) >= 3 else None
            if fit:
                fit_svg(cv, fit, xs, ys, s["color"], f"fit-{si}", dash="4 2.4")
                stats["fit"][s["name"]] = {k2: fit[k2] for k2 in
                                           ("slope", "intercept", "r", "r2", "p", "n")}
                cv.text(rect[0], rect[1] - 17.0,
                        f"y = {fmt_val(fit['intercept'])} + {fmt_val(fit['slope'])}x",
                        TICK - 0.2, "start", S.INK, ident=f"fit-label-{si}")
                cv.text(rect[0], rect[1] - 8.8,
                        f"r = {fit['r']:.3f}, R\u00b2 = {fit['r2']:.3f}, p = {C.fmt_p(fit['p'])}",
                        TICK - 0.4, "start", S.MUTED, ident=f"fit-stats-{si}")
            panels.append({"index": si, "series": s["name"], "rect": [round(v, 3) for v in rect],
                           "axes": axes})
            for k2, d in enumerate(members):
                cx = xs.map(d["x"])
                cy = ys.map(d["y"])
                ident = f"pt-{si}-{k2}"
                attrs = {"data-row": d["row"].get("__row_id"), "data-series": s["index"],
                         "data-x": fmt_float(d["x"]), "data-y": fmt_float(d["y"]),
                         "data-cx": round(cx, 3), "data-cy": round(cy, 3)}
                add_group(cv, ident, attrs,
                          lambda d=d, cx=cx, cy=cy, s=s: S.marker(cv, s["marker"], cx, cy, 6.0, s["color"], ident=None))
                points_out.append({"id": ident, "panel": si, "series": s["name"],
                                   "series_index": s["index"], "row_id": d["row"].get("__row_id"),
                                   "x": d["x"], "y": d["y"], "cx": round(cx, 3),
                                   "cy": round(cy, 3)})
    else:
        rect = (52.0, geom["plot_top"], width - 16.0, geom["plot_bottom"])
        xs = S.Scale(xkind, x_lo, x_hi, rect[0], rect[2]) if xkind == "linear" else S.Scale("log", min(xs_raw), max(xs_raw), rect[0], rect[2])
        ys = S.Scale(ykind, y_lo, y_hi, rect[3], rect[1]) if ykind == "linear" else S.Scale("log", min(ys_raw), max(ys_raw), rect[3], rect[1])
        axes = numeric_axes(cv, rect, xs, ys, xlab, ylab, xunit, yunit)
        panels.append({"index": 0, "series": None,
                       "rect": [round(v, 3) for v in rect], "axes": axes})
        for si, s in enumerate(series):
            members = [d for d in data if d["series"] == s["name"]]
            if do_fit and len(members) >= 3 and args.fit != "none":
                fit = fit_line([(d["x"], d["y"]) for d in members])
                fit_svg(cv, fit, xs, ys, s["color"], f"fit-{si}", dash="4 2.4")
                stats["fit"][s["name"]] = {k2: fit[k2] for k2 in
                                           ("slope", "intercept", "r", "r2", "p", "n")}
            for k2, d in enumerate(members):
                cx, cy = xs.map(d["x"]), ys.map(d["y"])
                ident = f"pt-{si}-{k2}"
                attrs = {"data-row": d["row"].get("__row_id"), "data-series": s["index"],
                         "data-x": fmt_float(d["x"]), "data-y": fmt_float(d["y"]),
                         "data-cx": round(cx, 3), "data-cy": round(cy, 3)}
                add_group(cv, ident, attrs,
                          lambda d=d, cx=cx, cy=cy, s=s: S.marker(cv, s["marker"], cx, cy, 6.0, s["color"], ident=None))
                points_out.append({"id": ident, "panel": 0, "series": s["name"],
                                   "series_index": s["index"], "row_id": d["row"].get("__row_id"),
                                   "x": d["x"], "y": d["y"], "cx": round(cx, 3), "cy": round(cy, 3)})

    legend_y = geom.get("legend_y") or 56.0
    legend = S.draw_legend(cv, 14, legend_y,
                           [{"index": s["index"], "label": s["name"], "color": s["color"],
                             "marker": s["marker"]} for s in series],
                           TICK, width - 30, 12.0)
    encodings = [
        {"channel": "x", "field": xf, "label": xlab, "unit": xunit, "scale": xkind},
        {"channel": "y", "field": yf, "label": ylab, "unit": yunit, "scale": ykind},
    ]
    if gf:
        encodings.append({"channel": "series", "field": gf, "unit": field_unit(ctx, gf, "group")})
    return {"panels": panels, "points": points_out, "series": series, "legend": legend,
            "stats": stats, "encodings": encodings,
            "axes": {"x": {"label": xlab, "unit": xunit}, "y": {"label": ylab, "unit": yunit}},
            "title_hint": f"{ylab} versus {xlab}"}


# ---------------------------------------------------------------------------
# bar
# ---------------------------------------------------------------------------

def draw_bar(ctx: Dict[str, Any], cv: S.Canvas, width: float, height: float,
             xf: str, yf: str, gf: Optional[str],
             geom: Dict[str, Any]) -> Dict[str, Any]:
    rows = rows_of(ctx)
    cats: List[str] = []
    for r in rows:
        c = C.format_category(r.get(xf))
        if c not in cats:
            cats.append(c)
    if not cats:
        raise C.SkillError(f"no categories in {xf!r}")
    if len(cats) > 14:
        raise C.SkillError(f"{len(cats)} categories would be unreadable; choose a field with "
                           "fewer levels or use --chart box")
    series = series_table(ctx, rows, gf) if gf else [{"index": 0, "name": "",
                                                      "color": palette(ctx, 1)[0],
                                                      "marker": "square", "n": len(rows)}]
    xlab, xunit = axis_text(ctx, xf, "x")
    ylab, yunit = axis_text(ctx, yf, "y")
    groups: Dict[Tuple[str, str], List[float]] = {}
    for r in rows:
        yv = num(r.get(yf))
        if yv is None:
            continue
        groups.setdefault((C.format_category(r.get(xf)), series_name(ctx, gf, r)), []).append(yv)
    if not groups:
        raise C.SkillError(f"no numeric values in {yf!r}")
    agg: List[Dict[str, Any]] = []
    y_max = 0.0
    for (cat, sname), vals in groups.items():
        err = C.error_bar(vals, "ci95")
        agg.append({"category": cat, "series": sname, "mean": err["center"],
                    "ci95": err["ci95"], "sd": err["sd"], "n": len(vals)})
        y_max = max(y_max, err["center"] + err["ci95"])
    if any(a["mean"] < 0 for a in agg):
        raise C.SkillError("bar charts encode magnitude from a zero baseline; the data contain "
                           "negative means, which would be misread. Use --chart box or line.")
    top = y_max * 1.12 if y_max > 0 else 1.0
    bottom = 0.0
    rect = (52.0, geom["plot_top"], width - 16.0, geom["plot_bottom"])
    yscale = S.Scale("linear", bottom, top, rect[3], rect[1])
    axes = {"x": {}, "y": {}}
    axes["y"] = S.draw_y_axis(cv, rect[0], rect[1], rect[3], yscale, yscale.ticks(),
                              ylab, AXIS_LABEL, TICK, grid=True, grid_right=rect[2])
    axes["y"].update({"kind": "linear", "lo": bottom, "hi": top,
                      "p0": rect[3], "p1": rect[1]})
    pos = S.category_positions(cats, rect[0], rect[2])
    axes["x"] = S.draw_x_axis(cv, rect[0], rect[2], rect[1], rect[3],
                              [(i, c, pos[i]) for i, c in enumerate(cats)], xlab,
                              AXIS_LABEL, TICK, rotate=0.0, grid=False,
                              grid_top=rect[1], category=True)
    axes["x"].update({"kind": "category", "labels": cats,
                      "positions": [round(p, 4) for p in pos],
                      "p0": round(rect[0], 3), "p1": round(rect[2], 3),
                      "label": xlab, "unit": xunit})
    axes["y"].update({"label": ylab, "unit": yunit})
    k = len(series)
    band = (rect[2] - rect[0]) / len(cats) * 0.78
    bw = band / k
    out_bars: List[Dict[str, Any]] = []
    for ci, cat in enumerate(cats):
        for si, s in enumerate(series):
            rec = next((a for a in agg if a["category"] == cat and a["series"] == s["name"]), None)
            if rec is None:
                continue
            cx = pos[ci] - band / 2 + bw * (si + 0.5)
            y0 = yscale.map(rec["mean"])
            y1 = yscale.map(bottom)
            ident = f"bar-{si}-{ci}"
            attrs = {"data-row": "", "data-category": cat, "data-series": s["index"],
                     "data-value": fmt_float(rec["mean"]), "data-ci95": fmt_float(rec["ci95"]),
                     "data-n": rec["n"], "data-cx": round(cx, 3), "data-cy": round(y0, 3)}
            errtop = yscale.map(min(top, rec["mean"] + rec["ci95"]))
            errbot = yscale.map(max(bottom, rec["mean"] - rec["ci95"]))
            add_group(cv, ident, attrs, lambda: (
                cv.rect(cx - bw / 2 + 0.5, y0, bw - 1.0, max(0.0, y1 - y0),
                        s["color"], "none", 0.0),
                cv.line(cx, errtop, cx, errbot, S.INK, 0.8),
                cv.line(cx - 3.2, errtop, cx + 3.2, errtop, S.INK, 0.8),
                cv.line(cx - 3.2, errbot, cx + 3.2, errbot, S.INK, 0.8)))
            out_bars.append({"id": ident, "category": cat, "series": s["name"],
                             "series_index": s["index"], "value": rec["mean"],
                             "ci95": rec["ci95"], "n": rec["n"],
                             "cx": round(cx, 3), "cy": round(y0, 3)})
            if band * k > 22:
                cv.text(cx, y0 - 3.0, fmt_val(rec["mean"]), TICK - 0.4, "middle", S.INK)
    legend = S.draw_legend(cv, 14, geom.get("legend_y") or 56,
                           [{"index": s["index"], "label": s["name"],
                             "color": s["color"], "marker": "square"}
                            for s in series], TICK, width - 30, 12.0) if gf else None
    stats = {"groups": [{"category": a["category"], "series": a["series"] or None,
                         "n": a["n"], "mean": a["mean"], "ci95": a["ci95"],
                         "sd": a["sd"]} for a in agg]}
    encodings = [
        {"channel": "x", "field": xf, "label": xlab, "unit": xunit, "type": "categorical"},
        {"channel": "y", "field": yf, "label": ylab, "unit": yunit, "aggregate": "mean",
         "error": "95% CI (t, df=n-1)"},
    ]
    if gf:
        encodings.append({"channel": "series", "field": gf})
    return {"panels": [{"index": 0, "rect": [round(v, 3) for v in rect], "axes": axes}],
            "bars": out_bars, "series": series, "legend": legend, "stats": stats,
            "encodings": encodings,
            "axes": {"x": {"label": xlab, "unit": xunit}, "y": {"label": ylab, "unit": yunit}},
            "title_hint": f"Mean {ylab} by {xlab}"}


def panel_rects(n: int, width: float, height: float,
                margins: Tuple[float, float, float, float],
                gaps: Tuple[float, float]) -> List[Tuple[float, float, float, float]]:
    left, top, right, bottom = margins
    if n <= 1:
        return [(left, top, width - right, height - bottom)]
    cols = 2 if n <= 4 else 3
    rows = int(math.ceil(n / float(cols)))
    gx, gy = gaps
    avail_w = width - left - right - gx * (cols - 1)
    avail_h = height - top - bottom - gy * (rows - 1)
    pw = avail_w / cols
    ph = avail_h / rows
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        x0 = left + c * (pw + gx)
        y0 = top + r * (ph + gy)
        out.append((x0, y0, x0 + pw, y0 + ph))
    return out


# ---------------------------------------------------------------------------
# box
# ---------------------------------------------------------------------------

def draw_box(ctx: Dict[str, Any], cv: S.Canvas, width: float, height: float,
             xf: str, yf: str, gf: Optional[str],
             geom: Dict[str, Any]) -> Dict[str, Any]:
    rows = rows_of(ctx)
    cats: List[str] = []
    for r in rows:
        c = C.format_category(r.get(xf))
        if c not in cats:
            cats.append(c)
    series = series_table(ctx, rows, gf) if gf else [{"index": 0, "name": "",
                                                      "color": palette(ctx, 1)[0],
                                                      "marker": "square", "n": len(rows)}]
    data: Dict[Tuple[str, str], List[float]] = {}
    for r in rows:
        yv = num(r.get(yf))
        if yv is None:
            continue
        data.setdefault((series_name(ctx, gf, r), C.format_category(r.get(xf))), []).append(yv)
    if not data:
        raise C.SkillError(f"no numeric values in {yf!r}")
    n_boxes = sum(1 for c in cats for s in series if (s["name"], c) in data)
    if n_boxes > 14:
        raise C.SkillError(f"{n_boxes} boxes would be unreadable; reduce categories or drop --group")
    allv = []
    for vals in data.values():
        fn = C.five_number(vals)
        allv.extend([fn["whisker_lo"], fn["whisker_hi"]])
    lo, hi = pad_range(min(allv), max(allv), 0.08)
    rect = (52.0, geom["plot_top"], width - 16.0, geom["plot_bottom"])
    yscale = S.Scale("linear", lo, hi, rect[3], rect[1])
    xlab, xunit = axis_text(ctx, xf, "x")
    ylab, yunit = axis_text(ctx, yf, "y")
    ymeta = S.draw_y_axis(cv, rect[0], rect[1], rect[3], yscale, yscale.ticks(),
                          ylab, AXIS_LABEL, TICK, grid=True, grid_right=rect[2])
    centers = S.category_positions(cats, rect[0], rect[2], 0.10)
    S.draw_x_axis(cv, rect[0], rect[2], rect[1], rect[3],
                  [(i, c, centers[i]) for i, c in enumerate(cats)], xlab, AXIS_LABEL,
                  TICK, rotate=0.0, grid=False, grid_top=rect[1], category=True)
    axes = {"x": {"kind": "category", "labels": cats,
                  "positions": [round(c, 4) for c in centers], "p0": rect[0], "p1": rect[2],
                  "label": xlab, "unit": xunit,
                  "ticks": [{"value": i, "label": c, "pos": round(centers[i], 4)}
                            for i, c in enumerate(cats)]},
            "y": {"kind": "linear", "lo": lo, "hi": hi, "p0": rect[3], "p1": rect[1],
                  "label": ylab, "unit": yunit,
                  "ticks": [{"value": t["value"], "label": t["label"],
                             "pos": round(float(t["pos"]), 4)}
                            for t in ymeta["ticks"]]}}
    k = len(series)
    band = (rect[2] - rect[0]) / max(1, len(cats)) * 0.8
    bw = band / k
    out_boxes = []
    for ci, cat in enumerate(cats):
        for si, s in enumerate(series):
            vals = data.get((s["name"], cat))
            if not vals:
                continue
            fn = C.five_number(vals)
            cx = centers[ci] - band / 2 + bw * (si + 0.5)
            ident = f"box-{ci}-{si}"
            attrs = {"data-category": cat, "data-series": s["name"],
                     "data-n": len(vals), "data-median": fmt_float(fn["median"]),
                     "data-q1": fmt_float(fn["q1"]), "data-q3": fmt_float(fn["q3"]),
                     "data-whisker-lo": fmt_float(fn["whisker_lo"]),
                     "data-whisker-hi": fmt_float(fn["whisker_hi"]),
                     "data-outliers": len(fn["outliers"]),
                     "data-cx": round(cx, 3), "data-cy": round(yscale.map(fn["median"]), 3)}

            def paint(fn=fn, cx=cx, bw=bw, s=s) -> None:
                q1y, medy, q3y = yscale.map(fn["q1"]), yscale.map(fn["median"]), yscale.map(fn["q3"])
                wly, why = yscale.map(fn["whisker_lo"]), yscale.map(fn["whisker_hi"])
                cv.rect(cx - bw / 2, q3y, bw, max(1.0, q1y - q3y), s["color"], S.INK, 0.6)
                cv.line(cx - bw / 2, medy, cx + bw / 2, medy, S.WHITE, 1.4)
                cv.line(cx, why, cx, q3y, S.INK, 0.8)
                cv.line(cx, q1y, cx, wly, S.INK, 0.8)
                cv.line(cx - bw * 0.24, why, cx + bw * 0.24, why, S.INK, 0.8)
                cv.line(cx - bw * 0.24, wly, cx + bw * 0.24, wly, S.INK, 0.8)
                for ov in fn["outliers"]:
                    cv.circle(cx, yscale.map(ov), 1.4, S.WHITE, S.INK, 0.7)
            add_group(cv, ident, attrs, paint)
            cv.text(cx, rect[3] + 4.2, f"n={len(vals)}", TICK - 0.8, "middle", S.MUTED,
                    ident=f"box-n-{ci}-{si}")
            out_boxes.append({"id": ident, "category": cat, "series": s["name"],
                             "series_index": s["index"], "cx": round(cx, 3),
                             "cy": round(yscale.map(fn["median"]), 3),
                             "n": len(vals), "median": fn["median"], "q1": fn["q1"],
                             "q3": fn["q3"], "whisker_lo": fn["whisker_lo"],
                             "whisker_hi": fn["whisker_hi"], "outliers": fn["outliers"]})
    legend = None
    if gf:
        legend = S.draw_legend(cv, 14, geom.get("legend_y") or 56,
                               [{"index": s["index"], "label": s["name"],
                                 "color": s["color"], "marker": "square"}
                                for s in series], TICK, width - 30, 12.0)
    stats = {"boxes": [{"category": b["category"], "series": b["series"], "n": b["n"],
                        "q1": b["q1"], "median": b["median"], "q3": b["q3"],
                        "whisker_lo": b["whisker_lo"], "whisker_hi": b["whisker_hi"],
                        "n_outliers": len(b["outliers"])} for b in out_boxes]}
    encodings = [
        {"channel": "x", "field": xf, "label": xlab, "unit": xunit, "type": "categorical"},
        {"channel": "y", "field": yf, "label": ylab, "unit": yunit, "type": "quantitative"},
    ]
    if gf:
        encodings.append({"channel": "series", "field": gf})
    return {"panels": [{"index": 0, "rect": [round(v, 3) for v in rect], "axes": axes}],
            "boxes": out_boxes, "series": series, "legend": legend, "stats": stats,
            "encodings": encodings,
            "axes": {"x": {"label": xlab, "unit": xunit}, "y": {"label": ylab, "unit": yunit}},
            "title_hint": f"Distribution of {ylab} by {xlab}"}



# ---------------------------------------------------------------------------
# line
# ---------------------------------------------------------------------------

def _date_ticks(lo: float, hi: float, target: int = 4) -> List[Tuple[float, str, float]]:
    from datetime import date
    d0 = date.fromordinal(int(math.floor(lo)))
    d1 = date.fromordinal(int(math.ceil(hi)))
    span = max(1, (d1 - d0).days)
    vals = C.nice_ticks(d0.toordinal(), d1.toordinal(), target + 1)
    out = []
    for v in vals:
        try:
            dd = date.fromordinal(int(round(v)))
        except ValueError:
            continue
        if dd < d0 or dd > d1:
            continue
        label = dd.strftime("%Y-%m-%d") if span > 400 else dd.strftime("%m-%d")
        out.append((float(v), label, 0.0))
    return out


def draw_line(ctx: Dict[str, Any], cv: S.Canvas, width: float, height: float,
              xf: str, yf: str, gf: Optional[str],
              geom: Dict[str, Any]) -> Dict[str, Any]:
    rows = rows_of(ctx)
    is_date = col_info(ctx["profile"], xf).get("kind") == "date"
    data = []
    for r in rows:
        yv = num(r.get(yf))
        xv = r.get(xf)
        if yv is None:
            continue
        if is_date:
            try:
                xnum = float(dt.date.fromisoformat(str(xv)[:10]).toordinal())
            except Exception:
                continue
        else:
            xnum = num(xv)
            if xnum is None:
                continue
        data.append({"row": r, "x": xnum, "y": yv, "series": series_name(ctx, gf, r)})
    if len(data) < 2:
        raise C.SkillError(f"line needs at least 2 complete ({xf}, {yf}) pairs")
    series = series_table(ctx, rows, gf)
    xlab, xunit = axis_text(ctx, xf, "x")
    ylab, yunit = axis_text(ctx, yf, "y")
    x_lo, x_hi = pad_range(min(d["x"] for d in data), max(d["x"] for d in data), 0.03)
    y_lo, y_hi = pad_range(min(d["y"] for d in data), max(d["y"] for d in data), 0.1)
    rect = (52.0, geom["plot_top"], width - 16.0, geom["plot_bottom"])
    xs = S.Scale("linear", x_lo, x_hi, rect[0], rect[2])
    ys = S.Scale("linear", y_lo, y_hi, rect[3], rect[1])
    xt = _date_ticks(x_lo, x_hi) if is_date else xs.ticks()
    if is_date:
        xt = [(v, lab, xs.map(v)) for v, lab, _ in xt]
    yt = ys.ticks()
    S.draw_y_axis(cv, rect[0], rect[1], rect[3], ys, yt, ylab, AXIS_LABEL, TICK,
                  grid=True, grid_right=rect[2])
    S.draw_x_axis(cv, rect[0], rect[2], rect[1], rect[3], xt, xlab, AXIS_LABEL,
                  TICK, rotate=30.0 if is_date else 0.0, grid=True,
                  grid_top=rect[1], category=False)
    axes = {"x": {"kind": "date" if is_date else "linear", "lo": x_lo, "hi": x_hi,
                  "p0": rect[0], "p1": rect[2], "label": xlab, "unit": xunit,
                  "ticks": [{"value": v, "label": lab, "pos": round(p, 4)} for v, lab, p in xt]},
            "y": {"kind": "linear", "lo": y_lo, "hi": y_hi, "p0": rect[3], "p1": rect[1],
                  "label": ylab, "unit": yunit,
                  "ticks": [{"value": t[0], "label": t[1], "pos": round(t[2], 4)} for t in yt]}}
    points_out: List[Dict[str, Any]] = []
    stats = {"fit": {}}
    do_fit = ctx["args"].fit in ("linear", "auto") and gf is not None
    for si, s in enumerate(series):
        members = sorted([d for d in data if d["series"] == s["name"]], key=lambda d: d["x"])
        if not members:
            continue
        pts = [(xs.map(d["x"]), ys.map(d["y"])) for d in members]
        cv.polyline(pts, s["color"], 1.3, "none", f"line-{si}", linejoin="round")
        if do_fit and len(members) >= 3:
            fit = fit_line([(d["x"], d["y"]) for d in members])
            fit_svg(cv, fit, xs, ys, s["color"], f"fit-{si}", dash="3.5 2.2", width=0.9)
            stats["fit"][s["name"]] = {k2: fit[k2] for k2 in
                                       ("slope", "intercept", "r", "r2", "p", "n")}
        for k2, d in enumerate(members):
            cx, cy = xs.map(d["x"]), ys.map(d["y"])
            ident = f"pt-{si}-{k2}"
            attrs = {"data-row": d["row"].get("__row_id"), "data-series": s["index"],
                     "data-x": fmt_float(d["x"]), "data-y": fmt_float(d["y"]),
                     "data-cx": round(cx, 3), "data-cy": round(cy, 3)}
            add_group(cv, ident, attrs,
                      lambda cx=cx, cy=cy, s=s: S.marker(cv, s["marker"], cx, cy, 5.0, s["color"]))
            points_out.append({"id": ident, "panel": 0, "series": s["name"],
                               "series_index": s["index"], "row_id": d["row"].get("__row_id"),
                               "x": d["x"], "y": d["y"], "cx": round(cx, 3), "cy": round(cy, 3)})
    legend = S.draw_legend(cv, 14, geom.get("legend_y") or 56,
                           [{"index": s["index"], "label": s["name"],
                             "color": s["color"], "marker": s["marker"]}
                            for s in series], TICK, width - 30, 12.0) if gf else None
    encodings = [{"channel": "x", "field": xf, "label": xlab, "unit": xunit,
                  "type": "temporal" if is_date else "quantitative"},
                 {"channel": "y", "field": yf, "label": ylab, "unit": yunit,
                  "type": "quantitative"}]
    if gf:
        encodings.append({"channel": "series", "field": gf})
    return {"panels": [{"index": 0, "rect": [round(v, 3) for v in rect], "axes": axes}],
            "points": points_out, "series": series, "legend": legend, "stats": stats,
            "encodings": encodings,
            "axes": {"x": {"label": xlab, "unit": xunit}, "y": {"label": ylab, "unit": yunit}},
            "title_hint": f"{ylab} over {xlab}"}


# ---------------------------------------------------------------------------
# histogram
# ---------------------------------------------------------------------------

def bin_edges(vals: Sequence[float], n_bins: Optional[int]) -> List[float]:
    lo, hi = min(vals), max(vals)
    n = len(vals)
    if n_bins:
        k = max(1, int(n_bins))
    else:
        q1 = C.quantile(sorted(vals), 0.25)
        q3 = C.quantile(sorted(vals), 0.75)
        iqr = q3 - q1
        if iqr > 0 and hi > lo:
            h = 2.0 * iqr / (n ** (1.0 / 3.0))
            k = int(math.ceil((hi - lo) / h)) if h > 0 else 8
        else:
            k = int(math.ceil(math.log2(max(2, n)) + 1))
        k = max(3, min(30, k))
    span = hi - lo
    if span == 0:
        return [lo - 0.5, lo + 0.5]
    edges = [lo + span * i / k for i in range(k + 1)]
    edges[-1] = hi
    return edges


def draw_hist(ctx: Dict[str, Any], cv: S.Canvas, width: float, height: float,
              xf: str, yf: Optional[str],
              geom: Dict[str, Any]) -> Dict[str, Any]:
    field = xf
    vals = [v for v in (num(r.get(field)) for r in rows_of(ctx)) if v is not None]
    if len(vals) < 3:
        raise C.SkillError(f"histogram needs at least 3 numeric values in {field!r}")
    edges = bin_edges(vals, ctx["request"].get("bins"))
    counts = [0] * (len(edges) - 1)
    for v in vals:
        for i in range(len(edges) - 1):
            if edges[i] <= v <= edges[i + 1] and (i == len(edges) - 2 or v < edges[i + 1]):
                counts[i] += 1
                break
    xlab, xunit = axis_text(ctx, field, "x")
    ylab = "Count (observations)"
    top = max(counts) * 1.18 if max(counts) else 1.0
    rect = (52.0, geom["plot_top"], width - 16.0, geom["plot_bottom"])
    xs = S.Scale("linear", edges[0], edges[-1], rect[0], rect[2])
    ys = S.Scale("linear", 0.0, top, rect[3], rect[1])
    st = ys.ticks()
    S.draw_y_axis(cv, rect[0], rect[1], rect[3], ys, st, ylab, AXIS_LABEL, TICK,
                  grid=True, grid_right=rect[2])
    xt = xs.ticks()
    S.draw_x_axis(cv, rect[0], rect[2], rect[1], rect[3], xt, xlab, AXIS_LABEL,
                  TICK, rotate=0.0, grid=True, grid_top=rect[1], category=False)
    axes = {"x": {"kind": "linear", "lo": edges[0], "hi": edges[-1], "p0": rect[0],
                  "p1": rect[2], "label": xlab, "unit": xunit,
                  "ticks": [{"value": v, "label": lab, "pos": round(p, 4)} for v, lab, p in xt]},
            "y": {"kind": "linear", "lo": 0.0, "hi": top, "p0": rect[3], "p1": rect[1],
                  "label": ylab, "unit": "observations",
                  "ticks": [{"value": t[0], "label": t[1], "pos": round(t[2], 4)} for t in st]}}
    bins = []
    for i, c in enumerate(counts):
        x0, x1 = xs.map(edges[i]), xs.map(edges[i + 1])
        y0 = ys.map(c)
        ident = f"bin-{i}"
        attrs = {"data-lo": fmt_float(edges[i]), "data-hi": fmt_float(edges[i + 1]),
                 "data-count": c}
        add_group(cv, ident, attrs,
                  lambda x0=x0, x1=x1, y0=y0: cv.rect(x0 + 0.4, y0, max(0.6, x1 - x0 - 0.8),
                                                       rect[3] - y0, "#56B4E9", S.INK, 0.5))
        bins.append({"id": ident, "lo": edges[i], "hi": edges[i + 1], "count": c,
                     "x0": round(x0, 3), "x1": round(x1, 3), "y0": round(y0, 3)})
    mean_v = C.mean(vals)
    med_v = C.quantile(sorted(vals), 0.5)
    for name, value in (("mean", mean_v), ("median", med_v)):
        px = xs.map(value)
        cv.line(px, rect[1], px, rect[3], S.INK, 0.9, dash="4 2.2", ident=f"stat-{name}")
        anchor = "start" if value <= (edges[0] + edges[-1]) / 2 else "end"
        dx = 2.0 if anchor == "start" else -2.0
        cv.text(px + dx, rect[1] + 9, f"{name} {fmt_val(value)}", TICK - 0.4, anchor,
                S.INK, ident=f"stat-label-{name}")
    n_out = 0
    stats = {"n": len(vals), "bins": len(counts), "mean": mean_v, "median": med_v,
             "sd": C.sd(vals), "min": edges[0], "max": edges[-1],
             "counts": counts, "edges": edges}
    encodings = [{"channel": "x", "field": field, "label": xlab, "unit": xunit,
                  "type": "quantitative", "bins": len(counts),
                  "binning": "Freedman-Diaconis (Sturges when IQR = 0)"},
                 {"channel": "y", "field": "count", "label": ylab, "unit": "observations",
                  "type": "quantitative"}]
    return {"panels": [{"index": 0, "rect": [round(v, 3) for v in rect], "axes": axes}],
            "bins": bins, "series": [], "legend": None, "stats": stats,
            "encodings": encodings,
            "axes": {"x": {"label": xlab, "unit": xunit},
                     "y": {"label": ylab, "unit": "observations"}},
            "title_hint": f"Distribution of {xlab}"}


# ---------------------------------------------------------------------------
# heatmap (correlation matrix)
# ---------------------------------------------------------------------------

def draw_heatmap(ctx: Dict[str, Any], cv: S.Canvas, width: float, height: float,
                 xf: Optional[str], yf: Optional[str], gf: Optional[str],
                 geom: Dict[str, Any]) -> Dict[str, Any]:
    fields = list(((ctx["profile"].get("recommendation") or {}).get("fields") or {}).get("fields") or [])
    if not fields:
        fields = [c["name"] for c in ctx["profile"]["columns"] if c["role"] == "numeric"][:8]
    if len(fields) < 2:
        raise C.SkillError("heatmap needs at least two numeric fields")
    fields = fields[:8]
    rows = rows_of(ctx)
    matrix: List[List[Optional[float]]] = []
    ns: List[List[int]] = []
    for a in fields:
        ra = []
        na = []
        for b in fields:
            pairs = [(num(r.get(a)), num(r.get(b))) for r in rows]
            pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
            if len(pairs) >= 3:
                ra.append(round(C.pearson([p[0] for p in pairs], [p[1] for p in pairs]), 6))
            else:
                ra.append(None)
            na.append(len(pairs))
        matrix.append(ra)
        ns.append(na)
    k = len(fields)
    labels = [col_info(ctx["profile"], f).get("label") or f for f in fields]
    label_w = max((C.text_width(str(l), TICK) for l in labels), default=0.0)
    x0 = min(max(46.0, 14.0 + label_w + 8.0), width * 0.30)
    top = float(geom.get("plot_top") or 64.0)
    bottom = float(geom.get("plot_bottom") or (height - 60.0))
    cell = min((width - x0 - 52.0) / k, (bottom - top - 34.0) / k)
    cell = max(8.0, cell)
    grid_w = cell * k
    cbar_x = x0 + grid_w + 26.0
    axes = {"x": {"kind": "category", "labels": labels, "p0": x0, "p1": x0 + grid_w,
                  "label": "variable", "unit": None,
                  "positions": [round(x0 + cell * (i + 0.5), 3) for i in range(k)]},
            "y": {"kind": "category", "labels": labels, "p0": top, "p1": top + cell * k,
                  "label": "variable", "unit": None,
                  "positions": [round(top + cell * (i + 0.5), 3) for i in range(k)]}}
    cells = []
    for r in range(k):
        for c in range(k):
            v = matrix[r][c]
            fill = C.diverging_color(v if v is not None else 0.0, -1.0, 1.0)
            ident = f"cell-{r}-{c}"
            attrs = {"data-row": "", "data-col": "", "data-value": "" if v is None else fmt_float(v),
                     "data-fill": fill, "data-n": ns[r][c]}
            add_group(cv, ident, attrs,
                      lambda r=r, c=c, v=v, fill=fill: cv.rect(
                          x0 + c * cell + 0.4, top + r * cell + 0.4, cell - 0.8, cell - 0.8,
                          fill, S.WHITE, 0.6))
            if v is not None:
                cv.text(x0 + c * cell + cell / 2, top + r * cell + cell / 2 + 1.8,
                        f"{v:.2f}", min(6.4, cell * 0.26), "middle", S.INK,
                        ident=f"cell-label-{r}-{c}")
            cells.append({"id": ident, "row": r, "col": c, "value": v, "fill": fill,
                          "n": ns[r][c]})
    for i, lab in enumerate(labels):
        cv.text(x0 - 4, top + i * cell + cell / 2 + 1.8, lab, TICK, "end", S.INK,
                ident=f"row-label-{i}")
        cv.text(x0 + i * cell + cell / 2, top + grid_w * 0 + k * cell + 12,
                lab, TICK, "end", S.INK, rotate=-42, ident=f"col-label-{i}")
    cv.text(x0 + grid_w / 2, top - 8, "Pearson correlation coefficient (r)", AXIS_LABEL,
            "middle", S.INK, ident="heatmap-subtitle")
    ticks = [-1.0, -0.5, 0.0, 0.5, 1.0]
    S.draw_colorbar(cv, cbar_x, top, 11.0, grid_w, -1.0, 1.0, ticks, "r", TICK)
    stats = {"fields": fields, "matrix": matrix, "n_pairwise": ns,
             "min_pair_n": min(min(x) for x in ns)}
    encodings = [{"channel": "row", "field": "variable", "type": "categorical"},
                 {"channel": "column", "field": "variable", "type": "categorical"},
                 {"channel": "color", "field": "pearson_r", "domain": [-1, 1],
                  "type": "quantitative", "unit": "dimensionless"}]
    return {"panels": [{"index": 0,
                        "rect": [round(x0, 3), round(top, 3), round(x0 + grid_w, 3),
                                 round(top + cell * k, 3)], "axes": axes}],
            "cells": cells, "series": [], "legend": None, "stats": stats,
            "encodings": encodings,
            "axes": {"x": {"label": "variable", "unit": None},
                     "y": {"label": "variable", "unit": None}},
            "title_hint": "Correlation structure of the measured variables"}


# ---------------------------------------------------------------------------
# manifest / caption
# ---------------------------------------------------------------------------

def fmt_float(v: float) -> str:
    return repr(float(v)) if not float(v).is_integer() else str(int(v))


def caption_for(ctx: Dict[str, Any], content: Dict[str, Any], lang: str) -> str:
    axes = content["axes"]
    chart = ctx["chart"]
    n = len(rows_of(ctx))
    xl = axes.get("x", {}).get("label") or ""
    yl = axes.get("y", {}).get("label") or ""
    units = []
    if axes.get("x", {}).get("unit"):
        units.append(f"x: {axes['x']['unit']}")
    if axes.get("y", {}).get("unit"):
        units.append(f"y: {axes['y']['unit']}")
    if lang == "zh":
        base = {
            "scatter": f"{yl} 与 {xl} 的关联（每个点代表一条观测记录）",
            "bar": f"各 {xl} 类别下 {yl} 的均值与 95% 置信区间",
            "box": f"按 {xl} 分组的 {yl} 分布（箱体：四分位距，须：1.5×IQR）",
            "line": f"{yl} 随 {xl} 的变化（点表示实际观测）",
            "histogram": f"{xl} 的频数分布",
            "heatmap": "变量间 Pearson 相关系数矩阵",
        }[chart]
        return f"图 1. {base}。n = {n}；" + ("；".join(units) if units else "单位未在输入中给出。")
    base = {
        "scatter": f"association between {yl.lower()} and {xl.lower()} (one mark per observation)",
        "bar": f"mean {yl.lower()} by {xl.lower()} with 95% confidence intervals",
        "box": f"distribution of {yl.lower()} by {xl.lower()} (box: IQR; whiskers: 1.5\u00d7IQR)",
        "line": f"{yl.lower()} over {xl.lower()} (marks are actual observations)",
        "histogram": f"frequency distribution of {xl.lower()}",
        "heatmap": "Pearson correlation matrix of the measured variables",
    }[chart]
    tail = ("; " + "; ".join(units)) if units else "; units are not stated in the input and are labelled as such."
    return f"Figure 1. {base[0].upper() + base[1:]}. n = {n}{tail}"


def build_notes(ctx: Dict[str, Any], content: Dict[str, Any]) -> List[str]:
    profile = ctx["profile"]
    inp = profile.get("input") or {}
    chart = ctx["chart"]
    notes = []
    notes.append(
        f"Source: {inp.get('data_path')} (n = {inp.get('n_rows')} rows, "
        f"{inp.get('n_cols')} columns; sha256 {str(inp.get('data_sha256'))[:16]}...); "
        f"{profile['analysis']['n_rows_used']} rows used after cleaning "
        f"(duplicates {profile['analysis']['n_dropped_duplicates']}, "
        f"missing {profile['analysis']['n_dropped_missing']}, "
        f"outliers {profile['analysis']['n_dropped_outliers']}).")
    for w in (profile.get("warnings") or [])[:2]:
        notes.append(f"Caution: {w}.")
    units = content["axes"]
    if not (units.get("x", {}).get("unit") and units.get("y", {}).get("unit")):
        notes.append("Units: at least one axis unit is not stated in the input, so the axis "
                     "label says 'unit not specified' instead of inventing one.")
    if chart == "scatter" and content.get("stats", {}).get("fit"):
        notes.append("Trend lines: ordinary least squares per series; p is the two-sided "
                     "Student-t test of slope = 0; R\u00b2 is the coefficient of determination.")
    if chart == "bar":
        notes.append("Bars: mean; error bars: 95% confidence interval of the mean "
                     "(t distribution, df = n-1); n is printed under each bar.")
    if chart == "heatmap":
        notes.append("Cells: Pearson r computed pairwise; cell shading is the RdBu diverging "
                     "scale clipped to [-1, 1].")
    notes.append("Vector figure: text is live <text>, colours are hex fills, no raster image "
                 "or embedded font.")
    return notes


def main(argv: Optional[Sequence[str]] = None) -> int:
    C.setup_stdout()
    args = parse_args(argv)
    ctx = load_context(args)
    work = ctx["work"]
    out = Path(args.out).resolve() if args.out else work / "figure.svg"
    manifest_path = Path(args.json).resolve() if args.json else work / "figure.json"
    if out.suffix.lower() != ".svg":
        raise C.SkillError(f"--out must end in .svg, got {out.name}")
    if manifest_path.suffix.lower() != ".json":
        raise C.SkillError(f"--json must end in .json")
    width_mm = args.width_mm or float(ctx["request"].get("width_mm") or 89.0)
    if width_mm < 30:
        raise C.SkillError(f"width {width_mm} mm is too small to be legible")
    width_pt = width_mm * PT_PER_MM

    chart = ctx["chart"]
    if chart in ("scatter", "bar", "box", "line", "histogram"):
        fields = ctx["profile"].get("recommendation", {}).get("fields") or {}
        xf = resolve_field(ctx, "x") or fields.get("x")
        yf = resolve_field(ctx, "y") or fields.get("y")
        gf = resolve_field(ctx, "group")
        if chart == "histogram":
            if not xf:
                raise C.SkillError("histogram needs a numeric field; pass --x")
        elif not xf or not yf:
            raise C.SkillError(f"chart {chart} needs x and y fields; pass --x/--y")
        if ctx["table"].has(xf) is False or (yf is not None and ctx["table"].has(yf) is False):
            raise C.SkillError(f"field not found in analysis table: {xf!r}/{yf!r}")
        if gf and not ctx["table"].has(gf):
            raise C.SkillError(f"group field {gf!r} not found in analysis table")
    else:
        xf = yf = gf = None

    if chart == "histogram":
        default_h = 96.0
    elif chart == "heatmap":
        fields = list(((ctx["profile"].get("recommendation") or {}).get("fields") or {}).get("fields") or [])
        default_h = 44.0 + 26.0 * max(2, len(fields)) + 44.0
    elif chart in ("bar", "box"):
        default_h = 92.0
    else:
        default_h = 104.0
        if chart == "scatter" and gf:
            levels: List[str] = []
            for r in rows_of(ctx):
                lv = C.format_category(r.get(gf))
                if lv not in levels:
                    levels.append(lv)
            if args.layout == "auto" and 2 <= len(levels) <= 6:
                default_h = 132.0
    height_mm = args.height_mm or float(ctx["request"].get("height_mm") or default_h)
    height_pt = height_mm * PT_PER_MM

    lang = (ctx["profile"].get("task") or {}).get("lang") or "en"
    title = args.title or ctx["request"].get("title") or ""
    subtitle = args.subtitle or ctx["request"].get("subtitle") or ""
    if not subtitle:
        subtitle = caption_for(ctx, {"axes": preview_axes(ctx, chart, xf, yf)}, lang)
    subtitle = subtitle if len(subtitle) <= 240 else subtitle[:237] + "..."
    geom = None
    height_grown = False
    for _ in range(21):
        try:
            geom = layout_geom(ctx, chart, width_pt, height_pt, subtitle, xf, yf, gf)
            break
        except C.SkillError as exc:
            if "too short" not in str(exc):
                raise
            # the note block and the header may need more room than the default;
            # grow the canvas instead of shrinking the data region into illegibility
            height_mm += 8.0
            height_pt = height_mm * PT_PER_MM
            height_grown = True
    if geom is None:
        raise C.SkillError("could not fit the figure even at 3x the requested height")

    cv = S.Canvas(width_pt, height_pt, width_mm, height_mm, title=title or "Figure")
    if chart == "scatter":
        content = draw_scatter(ctx, cv, width_pt, height_pt, xf, yf, gf, geom)
    elif chart == "bar":
        content = draw_bar(ctx, cv, width_pt, height_pt, xf, yf, gf, geom)
    elif chart == "box":
        content = draw_box(ctx, cv, width_pt, height_pt, xf, yf, gf, geom)
    elif chart == "line":
        content = draw_line(ctx, cv, width_pt, height_pt, xf, yf, gf, geom)
    elif chart == "histogram":
        content = draw_hist(ctx, cv, width_pt, height_pt, xf, yf, geom)
    elif chart == "heatmap":
        content = draw_heatmap(ctx, cv, width_pt, height_pt, xf, yf, gf, geom)
    else:  # pragma: no cover
        raise C.SkillError(f"unsupported chart {chart!r}")

    if not title:
        title = content.get("title_hint") or "Figure"
        cv.title = title
    title_block(cv, ctx, title, subtitle, width_pt)
    notes = build_notes(ctx, content)
    if height_grown:
        notes.insert(0, f"Canvas height grown to {height_mm:.0f} mm so the axis labels "
                         f"and the note block stay legible at {width_mm:.0f} mm width.")
    note_block(cv, notes, width_pt, height_pt)
    cv.desc = " ".join(notes)
    cv.save(out)

    manifest = {
        "skill": {"name": C.SKILL_NAME, "version": C.VERSION, "generated_by": "plot.py",
                  "generated_at": C.iso_now()},
        "case_id": ctx["profile"].get("case_id"),
        "chart": chart,
        "title": title,
        "subtitle": subtitle,
        "caption": caption_for(ctx, content, lang),
        "lang": lang,
        "width_mm": round(width_mm, 3),
        "height_mm": round(height_mm, 3),
        "width_pt": round(width_pt, 3),
        "height_pt": round(height_pt, 3),
        "svg": {"path": C.rel_posix(out, work), "sha256": C.sha256_file(out),
                "bytes": out.stat().st_size},
        "source": {
            "case_path": (ctx["profile"].get("input") or {}).get("case_path"),
            "data_path": (ctx["profile"].get("input") or {}).get("data_path"),
            "data_sha256": (ctx["profile"].get("input") or {}).get("data_sha256"),
            "analysis_data": "analysis_data.csv",
            "analysis_data_sha256": C.sha256_file(work / "analysis_data.csv"),
            "n_rows_used": ctx["profile"]["analysis"]["n_rows_used"],
            "row_ids": ctx["profile"]["analysis"]["row_ids"],
        },
        "encodings": content["encodings"],
        "axes": content["axes"],
        "panels": content["panels"],
        "series": content.get("series") or [],
        "legend": content.get("legend"),
        "points": content.get("points") or [],
        "bars": content.get("bars") or [],
        "boxes": content.get("boxes") or [],
        "bins": content.get("bins") or [],
        "cells": content.get("cells") or [],
        "stats": content.get("stats") or {},
        "units_unspecified": [k for k in ("x", "y")
                              if not (content["axes"].get(k) or {}).get("unit")],
        "notes": notes,
        "checks": {
            "text_is_live": True,
            "raster_embedded": False,
            "palette": [s["color"] for s in (content.get("series") or [])],
        },
    }
    C.write_json(manifest_path, manifest)
    if not args.quiet:
        summary = {
            "ok": True, "chart": chart, "figure": str(out), "manifest": str(manifest_path),
            "width_mm": round(width_mm, 2), "height_mm": round(height_mm, 2),
            "n_points": len(manifest["points"]),
            "n_bars": len(manifest["bars"]), "n_boxes": len(manifest["boxes"]),
            "n_bins": len(manifest["bins"]), "n_cells": len(manifest["cells"]),
            "sha256": manifest["svg"]["sha256"],
            "units_unspecified": manifest["units_unspecified"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except C.SkillError as exc:
        print(f"[plot] error: {exc}", file=sys.stderr)
        sys.exit(3)
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[plot] unexpected failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(3)
