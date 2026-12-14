#!/usr/bin/env python3
"""3-tier fallback SVG->PNG rasterizer + visual diagnostics (zero cv2, optional cairosvg).

Tier 1: External CLI (rsvg-convert / resvg / inkscape) or optional cairosvg if installed.
Tier 2: Pure Python + matplotlib (Agg backend) + numpy DOM renderer.
Tier 3: Pure PIL.Image + ImageDraw 2x supersampled fallback.

Returns real tier used, PNG dimensions, non_bg_ratio, 2px edge non-bg ratio, and top colour histogram.
Usage: render_png.py --svg input.svg --out output.png [--scale 1.5] [--force-tier 1|2|3]
"""
import argparse
import importlib
import math
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, OrderedDict

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
from geom import (
    IDENT, apply_pts, ctm, ellipse_pts, font_size_of, mat_mul, mat_scale,
    num, numbers, own_matrix, parse_path, rounded_rect_pts, viewbox,
)


# ------------------------------------------------------------------ gradient / paint resolution
def _resolve_gradient_color(root, casc, gid):
    """Return representative hex color for a linearGradient/radialGradient id."""
    seen = set()
    cur_id = gid
    while cur_id and cur_id not in seen:
        seen.add(cur_id)
        el = casc.idmap.get(cur_id)
        if el is None:
            break
        stops = []
        for c in el:
            if is_el(c) and ln(c.tag) == "stop":
                sc = get_local(c, "stop-color") or casc.computed(c, "stop-color")
                if sc and color_value_kind(sc) == "color":
                    stops.append(norm_hex(sc))
        if stops:
            return stops[len(stops) // 2]
        href = href_of(el)
        cur_id = href.lstrip("#") if href and href.startswith("#") else None
    return None


def _resolve_paint(root, casc, e, prop, default=None):
    """Resolve fill/stroke -> ((r,g,b,a) floats 0..1) or None."""
    raw = casc.computed(e, prop)
    if raw is None:
        raw = default
    if raw is None:
        return None
    raw_str = str(raw).strip()
    s = raw_str.lower()
    if s in ("none", "transparent"):
        return None
    if s.startswith("url("):
        # Extract fragment from original-case raw string so case-sensitive IDs like #nodeGrad resolve
        gid = url_id(raw_str)
        h = _resolve_gradient_color(root, casc, gid) if gid else None
        if not h:
            return None
        r, g, b, a = parse_color(h)
    elif s == "currentcolor":
        c = casc.computed(e, "color") or "#000000"
        pc = parse_color(c)
        if not pc:
            return None
        r, g, b, a = pc
    else:
        pc = parse_color(s)
        if not pc:
            return None
        r, g, b, a = pc

    op = num(casc.computed(e, "opacity"), 1.0)
    pop = num(casc.computed(e, prop + "-opacity"), 1.0)
    alpha = max(0.0, min(1.0, a * op * pop))
    if alpha <= 0.001:
        return None
    return (r / 255.0, g / 255.0, b / 255.0, alpha)


def _is_hidden(e, casc):
    if (casc.computed(e, "display") or "").strip().lower() == "none":
        return True
    if (casc.computed(e, "visibility") or "").strip().lower() in ("hidden", "collapse"):
        return True
    return False


# ------------------------------------------------------------------ DOM traversal (expands <use>)
_SKIP_CONTAINERS = {"defs", "symbol", "marker", "clipPath", "mask", "pattern", "linearGradient",
                    "radialGradient", "filter", "style", "title", "desc", "metadata", "script"}


def _parse_dash(casc, el, scale):
    """Parse stroke-dasharray & stroke-dashoffset -> (offset, [dash_lens]) or None."""
    raw = casc.computed(el, "stroke-dasharray")
    if not raw or str(raw).strip().lower() in ("none", "", "0"):
        return None
    vals = [max(0.5, float(v) * scale) for v in numbers(str(raw)) if v >= 0]
    if not vals or sum(vals) <= 0:
        return None
    if len(vals) % 2 == 1:
        vals = vals * 2
    off = num(casc.computed(el, "stroke-dashoffset"), 0.0) * scale
    return (off, vals)


def _iter_drawable(root, casc, el, mat, use_stack=frozenset()):
    """Yield (element, CTM) in painter's order, expanding <use> and nested <svg> viewports.
    Tracks <use> cycles separately from ordinary <g> nesting so deep group trees never drop artwork."""
    if not is_el(el):
        return
    tag = ln(el.tag)
    if tag in _SKIP_CONTAINERS or _is_hidden(el, casc):
        return
    m = mat_mul(mat, own_matrix(el))
    if tag == "svg" and el is not root:
        nx = num(el.get("x"), 0.0)
        ny = num(el.get("y"), 0.0)
        m = mat_mul(m, (1.0, 0.0, 0.0, 1.0, nx, ny))
        vb_nums = numbers(el.get("viewBox"))
        if len(vb_nums) == 4 and vb_nums[2] > 0 and vb_nums[3] > 0:
            nw = num(el.get("width"), vb_nums[2])
            nh = num(el.get("height"), vb_nums[3])
            if nw > 0 and nh > 0:
                sc = min(nw / vb_nums[2], nh / vb_nums[3])
                tx = (nw - vb_nums[2] * sc) / 2.0 - vb_nums[0] * sc
                ty = (nh - vb_nums[3] * sc) / 2.0 - vb_nums[1] * sc
                m = mat_mul(m, (sc, 0.0, 0.0, sc, tx, ty))
    if tag == "use":
        href = href_of(el)
        if href and href.startswith("#"):
            ref_id = href[1:]
            if ref_id in use_stack or len(use_stack) > 12:
                return
            ref = casc.idmap.get(ref_id)
            if ref is not None:
                ux, uy = num(el.get("x"), 0.0), num(el.get("y"), 0.0)
                m_use = mat_mul(m, (1.0, 0.0, 0.0, 1.0, ux, uy))
                next_stack = use_stack | {ref_id}
                if ln(ref.tag) == "symbol":
                    svb = viewbox(ref)
                    uw = num(el.get("width"), svb[2])
                    uh = num(el.get("height"), svb[3])
                    if svb[2] > 0 and svb[3] > 0 and uw > 0 and uh > 0:
                        sx, sy = uw / svb[2], uh / svb[3]
                        sc = min(sx, sy)
                        tx = (uw - svb[2] * sc) / 2.0 - svb[0] * sc
                        ty = (uh - svb[3] * sc) / 2.0 - svb[1] * sc
                        m_use = mat_mul(m_use, (sc, 0.0, 0.0, sc, tx, ty))
                    for ch in ref:
                        yield from _iter_drawable(root, casc, ch, m_use, next_stack)
                else:
                    yield from _iter_drawable(root, casc, ref, m_use, next_stack)
        return
    if tag in ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text"):
        yield (el, m)
        return
    for ch in el:
        yield from _iter_drawable(root, casc, ch, m, use_stack)


def _extract_subpaths(el, m):
    """Return list of (Nx2 ndarray in global coords, closed: bool) for a shape element."""
    tag = ln(el.tag)
    if tag == "rect":
        w, h = num(el.get("width"), 0.0), num(el.get("height"), 0.0)
        if w <= 0 or h <= 0:
            return []
        x, y = num(el.get("x"), 0.0), num(el.get("y"), 0.0)
        rx, ry = num(el.get("rx"), 0.0), num(el.get("ry"), 0.0)
        if rx and not ry:
            ry = rx
        elif ry and not rx:
            rx = ry
        pts = rounded_rect_pts(x, y, w, h, rx, ry)
        return [(apply_pts(m, pts), True)]
    if tag == "circle":
        r = num(el.get("r"), 0.0)
        if r <= 0:
            return []
        pts = ellipse_pts(num(el.get("cx"), 0.0), num(el.get("cy"), 0.0), r, r)
        return [(apply_pts(m, pts), True)]
    if tag == "ellipse":
        rx, ry = num(el.get("rx"), 0.0), num(el.get("ry"), 0.0)
        if rx <= 0 or ry <= 0:
            return []
        pts = ellipse_pts(num(el.get("cx"), 0.0), num(el.get("cy"), 0.0), rx, ry)
        return [(apply_pts(m, pts), True)]
    if tag == "line":
        pts = [(num(el.get("x1"), 0.0), num(el.get("y1"), 0.0)),
               (num(el.get("x2"), 0.0), num(el.get("y2"), 0.0))]
        return [(apply_pts(m, pts), False)]
    if tag in ("polyline", "polygon"):
        ns = numbers(el.get("points"))
        if len(ns) < 4:
            return []
        pts = [(ns[i], ns[i + 1]) for i in range(0, len(ns) - 1, 2)]
        return [(apply_pts(m, pts), tag == "polygon")]
    if tag == "path":
        d = el.get("d") or ""
        subs = parse_path(d)
        out = []
        for sp, closed in subs:
            if len(sp) < 2:
                continue
            arr = apply_pts(m, sp)
            out.append((arr, bool(closed)))
        return out
    return []


def _marker_triangle(p_prev, p_end, size):
    dx, dy = p_end[0] - p_prev[0], p_end[1] - p_prev[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return None
    ux, uy = dx / dist, dy / dist
    px, py = -uy, ux
    base_x = p_end[0] - ux * size
    base_y = p_end[1] - uy * size
    hw = size * 0.45
    return np.array([
        [p_end[0], p_end[1]],
        [base_x + px * hw, base_y + py * hw],
        [base_x - px * hw, base_y - py * hw],
    ], dtype=float)


# ------------------------------------------------------------------ Tier 1: CLI / optional cairosvg
def _render_tier1(svg_path, png_path, width, height):
    # 1a. rsvg-convert
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            cmd = [rsvg, "-w", str(width), "-h", str(height), "-o", png_path, svg_path]
            r = subprocess.run(cmd, capture_output=True, timeout=30)
            if r.returncode == 0 and os.path.isfile(png_path) and os.path.getsize(png_path) > 0:
                return "tier1_rsvg_convert"
        except Exception:
            pass
    # 1b. resvg
    resvg = shutil.which("resvg")
    if resvg:
        try:
            cmd = [resvg, "--width", str(width), "--height", str(height), svg_path, png_path]
            r = subprocess.run(cmd, capture_output=True, timeout=30)
            if r.returncode == 0 and os.path.isfile(png_path) and os.path.getsize(png_path) > 0:
                return "tier1_resvg"
        except Exception:
            pass
    # 1c. inkscape
    ink = shutil.which("inkscape")
    if ink:
        try:
            cmd = [ink, svg_path, "--export-type=png", "--export-filename=" + png_path,
                   "--export-width=" + str(width), "--export-height=" + str(height)]
            r = subprocess.run(cmd, capture_output=True, timeout=45)
            if r.returncode == 0 and os.path.isfile(png_path) and os.path.getsize(png_path) > 0:
                return "tier1_inkscape"
        except Exception:
            pass
    # 1d. optional cairosvg (never hard-required)
    try:
        cairosvg = importlib.import_module("cairosvg")
        if cairosvg is not None:
            cairosvg.svg2png(url=svg_path, write_to=png_path, output_width=width, output_height=height)
            if os.path.isfile(png_path) and os.path.getsize(png_path) > 0:
                return "tier1_cairosvg"
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ Tier 2: matplotlib Agg
def _resolve_linear_gradient(root, casc, gid):
    """Return (x1, y1, x2, y2, [(offset, (r,g,b,a)), ...]) in 0..1 coords or None."""
    seen = set()
    cur_id = gid
    el = None
    stops = []
    coords = None
    while cur_id and cur_id not in seen:
        seen.add(cur_id)
        node = casc.idmap.get(cur_id)
        if node is None:
            break
        if el is None:
            el = node
        if ln(node.tag) != "linearGradient":
            return None
        if coords is None:
            def _pct(val, default):
                if val is None:
                    return default
                s = str(val).strip()
                if s.endswith("%"):
                    return float(s[:-1]) / 100.0
                return float(num(s, default))
            coords = (
                _pct(node.get("x1"), 0.0), _pct(node.get("y1"), 0.0),
                _pct(node.get("x2"), 1.0), _pct(node.get("y2"), 0.0),
            )
        if not stops:
            for c in node:
                if is_el(c) and ln(c.tag) == "stop":
                    sc = get_local(c, "stop-color") or casc.computed(c, "stop-color")
                    pc = parse_color(sc) if sc else None
                    if pc:
                        off_raw = str(c.get("offset") or "0").strip()
                        off = float(off_raw[:-1]) / 100.0 if off_raw.endswith("%") else float(num(off_raw, 0.0))
                        sop = num(get_local(c, "stop-opacity") or casc.computed(c, "stop-opacity"), 1.0)
                        stops.append((max(0.0, min(1.0, off)),
                                      (pc[0] / 255.0, pc[1] / 255.0, pc[2] / 255.0, max(0.0, min(1.0, pc[3] * sop)))))
        href = href_of(node)
        cur_id = href.lstrip("#") if href and href.startswith("#") else None
    if not coords or len(stops) < 2:
        return None
    stops.sort(key=lambda x: x[0])
    return coords[0], coords[1], coords[2], coords[3], stops


def _draw_linear_gradient_patch(ax, patch, arr, grad_spec, opacity=1.0):
    """Fill a PathPatch with a clipped smooth linearGradient image."""
    x1, y1, x2, y2, stops = grad_spec
    x0, y0 = float(arr[:, 0].min()), float(arr[:, 1].min())
    xm, ym = float(arr[:, 0].max()), float(arr[:, 1].max())
    if xm - x0 < 1e-3 or ym - y0 < 1e-3:
        return False
    n = 64
    gx, gy = np.meshgrid(np.linspace(0.0, 1.0, n), np.linspace(0.0, 1.0, n))
    dx, dy = x2 - x1, y2 - y1
    denom = dx * dx + dy * dy
    if denom < 1e-9:
        t = np.zeros_like(gx)
    else:
        t = np.clip(((gx - x1) * dx + (gy - y1) * dy) / denom, 0.0, 1.0)
    offs = np.array([s[0] for s in stops], dtype=float)
    cols = np.array([s[1] for s in stops], dtype=float)
    rgba = np.zeros((n, n, 4), dtype=float)
    for ch in range(4):
        rgba[:, :, ch] = np.interp(t, offs, cols[:, ch])
    rgba[:, :, 3] = np.clip(rgba[:, :, 3] * opacity, 0.0, 1.0)
    ax.add_patch(patch)
    im = ax.imshow(rgba, extent=(x0, xm, ym, y0), origin="upper", interpolation="bilinear", aspect="auto")
    im.set_clip_path(patch)
    return True


def _marker_fill_color(root, casc, marker_ref, fallback):
    gid = url_id(str(marker_ref)) if marker_ref else None
    if gid:
        mk_el = casc.idmap.get(gid)
        if mk_el is not None:
            for ch in walk(mk_el):
                if ln(ch.tag) in ("path", "polygon", "circle", "rect"):
                    raw_f = get_local(ch, "fill") or casc.computed(ch, "fill")
                    if raw_f and str(raw_f).strip().lower() not in ("none", "context-stroke", "context-fill"):
                        c = _resolve_paint(root, casc, ch, "fill")
                        if c is not None:
                            return c
    return fallback


def _estimate_run_width(txt, fs):
    w = 0.0
    for ch in txt:
        w += 0.95 if ord(ch) > 0x2E80 else 0.56
    return w * fs


def _collect_text_segments(el, casc):
    """Collect ordered segments: (text, style_el, explicit_x, explicit_y, dx, dy, shift)."""
    segs = []

    def rec(node):
        if node.text:
            ex = numbers(node.get("x"))[0] if node is not el and numbers(node.get("x")) else None
            ey = numbers(node.get("y"))[0] if node is not el and numbers(node.get("y")) else None
            dx = numbers(node.get("dx"))[0] if node is not el and numbers(node.get("dx")) else 0.0
            dy = numbers(node.get("dy"))[0] if node is not el and numbers(node.get("dy")) else 0.0
            shift = (casc.computed(node, "baseline-shift") or "").strip().lower()
            segs.append((node.text, node, ex, ey, dx, dy, shift))
        for ch in node:
            if is_el(ch) and ln(ch.tag) in ("tspan", "textPath", "a"):
                rec(ch)
            if ch.tail:
                shift = (casc.computed(node, "baseline-shift") or "").strip().lower()
                segs.append((ch.tail, node, None, None, 0.0, 0.0, shift))
    rec(el)
    return segs


def _render_text_runs_mpl(ax, root, casc, el, m, pt_per_unit):
    """Render <text> with per-<tspan> x/y/dx/dy, font-size, and sub/super baseline-shift."""
    segs = _collect_text_segments(el, casc)
    if not segs:
        return
    base_x = numbers(el.get("x"))[0] if numbers(el.get("x")) else 0.0
    base_y = numbers(el.get("y"))[0] if numbers(el.get("y")) else 0.0
    parent_fs = font_size_of(el, casc, 14.0)
    anchor = (casc.computed(el, "text-anchor") or "start").strip().lower()
    db = (casc.computed(el, "dominant-baseline") or "").strip().lower()
    va = "center" if db in ("central", "middle") else "baseline"
    sc = mat_scale(m)

    # Group segments into lines (new line whenever explicit x/y or non-zero dy without baseline-shift)
    lines = [[]]
    for seg in segs:
        txt, sel, ex, ey, dx, dy, shift = seg
        if (ex is not None or ey is not None or (abs(dy) > 1e-3 and shift not in ("sub", "super"))) and lines[-1]:
            lines.append([])
        lines[-1].append(seg)

    cur_x, cur_y = base_x, base_y
    for line in lines:
        # Compute starting x/y for this line
        first = line[0]
        if first[2] is not None:
            cur_x = first[2]
        if first[3] is not None:
            cur_y = first[3]
        if abs(first[5]) > 1e-3 and first[6] not in ("sub", "super"):
            cur_y += first[5]
        # Total estimated width of this line for middle/end alignment
        line_w = sum(_estimate_run_width(s[0], font_size_of(s[1], casc, parent_fs)) + s[4] for s in line)
        lx = cur_x
        if anchor == "middle":
            lx -= line_w / 2.0
        elif anchor == "end":
            lx -= line_w
        run_x = lx
        for idx_s, (txt, sel, ex, ey, dx, dy, shift) in enumerate(line):
            if idx_s > 0 and ex is not None:
                run_x = ex
            run_x += dx
            sfs = font_size_of(sel, casc, parent_fs)
            y_off = 0.0
            if shift == "sub":
                y_off = parent_fs * 0.24
            elif shift == "super":
                y_off = -parent_fs * 0.36
            elif idx_s > 0 and abs(dy) > 1e-3:
                cur_y += dy
            fill = _resolve_paint(root, casc, sel, "fill", default="#000000")
            if fill is not None and txt.strip():
                pt = apply_pts(m, [(run_x, cur_y + y_off)])[0]
                fs_pt = max(4.0, sfs * sc * pt_per_unit)
                wt_raw = (casc.computed(sel, "font-weight") or "normal").strip().lower()
                weight = "bold" if wt_raw in ("bold", "700", "800", "900", "600") else "normal"
                st_raw = (casc.computed(sel, "font-style") or "normal").strip().lower()
                style = "italic" if st_raw in ("italic", "oblique") else "normal"
                ax.text(pt[0], pt[1], txt, color=fill, fontsize=fs_pt, ha="left", va=va,
                        fontweight=weight, fontstyle=style, family="DejaVu Sans", clip_on=True)
            run_x += _estimate_run_width(txt, sfs)


def _render_tier2_matplotlib(root, casc, vb, png_path, width, height):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch, Polygon as MplPolygon
    from matplotlib.path import Path as MplPath

    vx, vy, vw, vh = vb
    dpi = 100.0
    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.set_xlim(vx, vx + vw)
    ax.set_ylim(vy + vh, vy)  # invert Y to match SVG coords
    ax.axis("off")

    px_per_unit = width / max(vw, 1.0)
    pt_per_unit = px_per_unit * 72.0 / dpi

    for el, m in _iter_drawable(root, casc, root, IDENT):
        tag = ln(el.tag)
        if tag == "text":
            _render_text_runs_mpl(ax, root, casc, el, m, pt_per_unit)
            continue

        subs = _extract_subpaths(el, m)
        if not subs:
            continue
        default_fill = "none" if tag in ("line", "polyline") else "#000000"
        raw_fill = casc.computed(el, "fill")
        grad_spec = None
        if raw_fill and str(raw_fill).strip().lower().startswith("url("):
            gid = url_id(str(raw_fill).strip())
            if gid:
                grad_spec = _resolve_linear_gradient(root, casc, gid)
        fill = _resolve_paint(root, casc, el, "fill", default=default_fill)
        stroke = _resolve_paint(root, casc, el, "stroke", default="none")
        sw = num(casc.computed(el, "stroke-width"), 1.0) * mat_scale(m) * pt_per_unit
        dash_info = _parse_dash(casc, el, mat_scale(m) * pt_per_unit)
        ls = (dash_info[0], tuple(dash_info[1])) if dash_info else "-"
        fill_op = num(casc.computed(el, "opacity"), 1.0) * num(casc.computed(el, "fill-opacity"), 1.0)

        for arr, closed in subs:
            if len(arr) < 2:
                continue
            codes = [MplPath.MOVETO] + [MplPath.LINETO] * (len(arr) - 1)
            verts = arr
            if closed:
                verts = np.vstack([arr, arr[0:1]])
                codes.append(MplPath.CLOSEPOLY)
            mpath = MplPath(verts, codes)
            if (closed or len(arr) >= 3) and tag != "line":
                if grad_spec is not None and tag == "rect":
                    clip_patch = PathPatch(mpath, facecolor="none", edgecolor="none", lw=0)
                    if not _draw_linear_gradient_patch(ax, clip_patch, arr, grad_spec, opacity=fill_op) and fill is not None:
                        ax.add_patch(PathPatch(mpath, facecolor=fill, edgecolor="none", lw=0))
                elif fill is not None:
                    ax.add_patch(PathPatch(mpath, facecolor=fill, edgecolor="none", lw=0))
            if stroke is not None and sw > 0:
                ax.add_patch(PathPatch(mpath, facecolor="none", edgecolor=stroke, lw=max(0.4, sw),
                                       linestyle=ls, capstyle="round", joinstyle="round"))

            # Draw markers (arrowheads)
            if stroke is not None and len(arr) >= 2:
                msize = max(6.5, num(casc.computed(el, "stroke-width"), 1.5) * mat_scale(m) * 4.5)
                me = casc.computed(el, "marker-end")
                if me and str(me).strip().lower() != "none":
                    tri = _marker_triangle(arr[-2], arr[-1], msize)
                    if tri is not None:
                        mc = _marker_fill_color(root, casc, me, stroke)
                        ax.add_patch(MplPolygon(tri, closed=True, facecolor=mc, edgecolor="none"))
                ms = casc.computed(el, "marker-start")
                if ms and str(ms).strip().lower() != "none":
                    tri = _marker_triangle(arr[1], arr[0], msize)
                    if tri is not None:
                        mc = _marker_fill_color(root, casc, ms, stroke)
                        ax.add_patch(MplPolygon(tri, closed=True, facecolor=mc, edgecolor="none"))

    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    fig.savefig(png_path, dpi=dpi, facecolor="white")
    plt.close(fig)
    return "tier2_matplotlib"


# ------------------------------------------------------------------ Tier 3: PIL 2x supersampled
def _rgba_u8(col):
    return (int(round(col[0] * 255)), int(round(col[1] * 255)),
            int(round(col[2] * 255)), int(round(col[3] * 255)))


def _draw_dashed_polyline(draw, pts, fill, width, dash_info):
    """Draw a dashed polyline on PIL ImageDraw honoring dasharray & dashoffset."""
    off, pattern = dash_info
    plen = sum(pattern)
    if plen <= 0:
        draw.line(pts, fill=fill, width=width, joint="curve")
        return
    dist_acc = off % plen
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        dx, dy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        pos = 0.0
        while pos < seg_len:
            rem_p = dist_acc % plen
            idx = 0
            acc = 0.0
            while idx < len(pattern) and acc + pattern[idx] <= rem_p + 1e-9:
                acc += pattern[idx]
                idx += 1
            if idx >= len(pattern):
                idx = 0
                acc = 0.0
            step = min(seg_len - pos, pattern[idx] - (rem_p - acc))
            if step <= 1e-6:
                step = min(seg_len - pos, 0.5)
            if idx % 2 == 0:
                p0 = (x0 + dx * pos, y0 + dy * pos)
                p1 = (x0 + dx * (pos + step), y0 + dy * (pos + step))
                draw.line([p0, p1], fill=fill, width=width)
            pos += step
            dist_acc += step


def _render_tier3_pil(root, casc, vb, png_path, width, height):
    vx, vy, vw, vh = vb
    ss = 2
    W, H = width * ss, height * ss
    sx = W / max(vw, 1.0)
    sy = H / max(vh, 1.0)
    img = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img, "RGBA")

    def to_px(arr):
        return [((float(p[0]) - vx) * sx, (float(p[1]) - vy) * sy) for p in arr]

    for el, m in _iter_drawable(root, casc, root, IDENT):
        tag = ln(el.tag)
        if tag == "text":
            txt = text_of(el)
            if not txt:
                continue
            pt = apply_pts(m, [(num(el.get("x"), 0.0), num(el.get("y"), 0.0))])[0]
            fill = _resolve_paint(root, casc, el, "fill", default="#000000")
            if fill is None:
                continue
            px = (float(pt[0]) - vx) * sx
            py = (float(pt[1]) - vy) * sy
            fs = max(10, int(round(font_size_of(el, casc, 14.0) * mat_scale(m) * sy)))
            try:
                font = ImageFont.load_default(size=fs)
            except TypeError:
                font = ImageFont.load_default()
            anchor = (casc.computed(el, "text-anchor") or "start").strip().lower()
            bbox = draw.textbbox((0, 0), txt, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            if anchor == "middle":
                px -= tw / 2.0
            elif anchor == "end":
                px -= tw
            py -= th * 0.75
            draw.text((px, py), txt, fill=_rgba_u8(fill), font=font)
            continue

        subs = _extract_subpaths(el, m)
        if not subs:
            continue
        default_fill = "none" if tag in ("line", "polyline") else "#000000"
        fill = _resolve_paint(root, casc, el, "fill", default=default_fill)
        stroke = _resolve_paint(root, casc, el, "stroke", default="none")
        sw = max(1, int(round(num(casc.computed(el, "stroke-width"), 1.0) * mat_scale(m) * (sx + sy) / 2.0)))
        dash_info = _parse_dash(casc, el, mat_scale(m) * (sx + sy) / 2.0)

        for arr, closed in subs:
            pts = to_px(arr)
            if len(pts) < 2:
                continue
            if fill is not None and (closed or len(pts) >= 3) and tag != "line":
                draw.polygon(pts, fill=_rgba_u8(fill))
            if stroke is not None:
                line_pts = pts + [pts[0]] if closed else pts
                if dash_info:
                    _draw_dashed_polyline(draw, line_pts, _rgba_u8(stroke), sw, dash_info)
                else:
                    draw.line(line_pts, fill=_rgba_u8(stroke), width=sw, joint="curve")
                if len(arr) >= 2:
                    msize = max(6.0, num(casc.computed(el, "stroke-width"), 1.5) * mat_scale(m) * 4.5)
                    if casc.computed(el, "marker-end"):
                        tri = _marker_triangle(arr[-2], arr[-1], msize)
                        if tri is not None:
                            draw.polygon(to_px(tri), fill=_rgba_u8(stroke))
                    if casc.computed(el, "marker-start"):
                        tri = _marker_triangle(arr[1], arr[0], msize)
                        if tri is not None:
                            draw.polygon(to_px(tri), fill=_rgba_u8(stroke))

    out = img.resize((width, height), Image.Resampling.LANCZOS).convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    out.save(png_path, format="PNG")
    return "tier3_pil"


# ------------------------------------------------------------------ visual metrics (PIL + numpy)
def analyze_png(png_path):
    """Compute non_bg_ratio, 2px edge ratio, and top colour histogram using PIL + numpy only."""
    with Image.open(png_path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.int16)
    h, w, _ = rgb.shape
    # Estimate background from 4 corners
    corners = np.array([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]])
    bg = np.median(corners, axis=0)
    diff = np.max(np.abs(rgb - bg), axis=2)
    non_bg_mask = diff > 12
    non_bg_ratio = float(non_bg_mask.mean())

    # 2px border mask
    bw = min(2, h, w)
    border = np.zeros((h, w), dtype=bool)
    border[:bw, :] = True
    border[-bw:, :] = True
    border[:, :bw] = True
    border[:, -bw:] = True
    edge_non_bg_ratio = float((non_bg_mask & border).sum() / max(int(border.sum()), 1))

    # Quantized top colours (16-step bins -> hex)
    q = ((rgb // 16) * 16 + 8).clip(0, 255).reshape(-1, 3)
    # Sample at most 50k pixels for speed
    if len(q) > 50000:
        step = max(1, len(q) // 50000)
        q = q[::step]
    packed = (q[:, 0].astype(np.int32) << 16) | (q[:, 1].astype(np.int32) << 8) | q[:, 2].astype(np.int32)
    vals, cnts = np.unique(packed, return_counts=True)
    order = np.argsort(-cnts)[:6]
    total = float(len(packed))
    top_colors = []
    for idx in order:
        v = int(vals[idx])
        hx = "#%02x%02x%02x" % ((v >> 16) & 255, (v >> 8) & 255, v & 255)
        top_colors.append({"hex": hx, "ratio": round(float(cnts[idx]) / total, 4)})

    return OrderedDict([
        ("width", int(w)),
        ("height", int(h)),
        ("bytes", int(os.path.getsize(png_path))),
        ("bg_rgb", [int(bg[0]), int(bg[1]), int(bg[2])]),
        ("non_bg_ratio", round(non_bg_ratio, 4)),
        ("edge_non_bg_ratio", round(edge_non_bg_ratio, 4)),
        ("top_colors", top_colors),
    ])


# ------------------------------------------------------------------ public API
def render_svg_to_png(svg_path, png_path, width=None, scale=1.5, force_tier=None):
    """Render SVG to PNG via 3-tier fallback; return diagnostic dict."""
    root = load_svg(svg_path)
    casc = Cascade(root)
    vb = viewbox(root)
    vw, vh = max(vb[2], 1.0), max(vb[3], 1.0)
    if width:
        w = int(round(width))
        h = max(16, int(round(w * vh / vw)))
    else:
        w = max(64, min(2400, int(round(vw * scale))))
        h = max(64, min(2400, int(round(vh * scale))))

    tier_used = None
    errors = []
    tiers = [int(force_tier)] if force_tier else [1, 2, 3]

    for t in tiers:
        if t == 1:
            tier_used = _render_tier1(svg_path, png_path, w, h)
            if tier_used:
                break
            errors.append("tier1 unavailable")
        elif t == 2:
            try:
                tier_used = _render_tier2_matplotlib(root, casc, vb, png_path, w, h)
                if os.path.isfile(png_path) and os.path.getsize(png_path) > 0:
                    break
            except Exception as ex:
                errors.append("tier2 failed: %s" % ex)
        elif t == 3:
            try:
                tier_used = _render_tier3_pil(root, casc, vb, png_path, w, h)
                if os.path.isfile(png_path) and os.path.getsize(png_path) > 0:
                    break
            except Exception as ex:
                errors.append("tier3 failed: %s" % ex)

    if not tier_used or not os.path.isfile(png_path) or os.path.getsize(png_path) == 0:
        raise RuntimeError("PNG rasterization failed for %s: %s" % (svg_path, "; ".join(errors)))

    metrics = analyze_png(png_path)
    res = OrderedDict([
        ("svg", os.path.basename(svg_path)),
        ("png", png_path),
        ("tier", tier_used),
        ("fallback_notes", errors),
    ])
    res.update(metrics)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--svg", required=True, help="input SVG path")
    ap.add_argument("--out", required=True, help="output PNG path")
    ap.add_argument("--width", type=int)
    ap.add_argument("--scale", type=float, default=1.5)
    ap.add_argument("--force-tier", type=int, choices=[1, 2, 3])
    a = ap.parse_args(argv)
    res = render_svg_to_png(a.svg, a.out, width=a.width, scale=a.scale, force_tier=a.force_tier)
    log("PNG %s -> %s | tier=%s %dx%d non_bg=%.4f edge=%.4f" % (
        res["svg"], res["png"], res["tier"], res["width"], res["height"],
        res["non_bg_ratio"], res["edge_non_bg_ratio"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
