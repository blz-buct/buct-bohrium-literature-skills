#!/usr/bin/env python3
"""Recover series data from a curve/bar image and redraw an editable SVG.

Usage: python3 digitize.py <image> <meta.json> <outdir> [--calib calib.json] [--tol N]

Writes <outdir>/data.csv, <outdir>/figure.svg, <outdir>/result.json.
Recovered values are estimates from the image; uncertainties are reported.
"""
import csv
import json
import os
import sys

import numpy as np
from PIL import Image

DARK = 110
TOL = 60


def load_json(path):
    return json.load(open(path, encoding="utf-8-sig"))


def first(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default


def parse_calib_from_meta(meta):
    cal = {}
    for ax in ("x", "y"):
        node = first(meta, ax + "_calib", ax + "_anchors", ax + "_pixels")
        if isinstance(node, dict) and {"p0", "v0", "p1", "v1"} <= set(node):
            cal[ax] = {k: float(node[k]) for k in ("p0", "v0", "p1", "v1")}
    return cal


def axis_values(meta, ax):
    vals = first(meta, ax + "_ticks", ax + "_tick_values", ax + "_tick_labels", ax + "_values")
    if vals is None:
        return None
    out = []
    for v in vals:
        if isinstance(v, (int, float)):
            out.append(float(v))
        else:
            try:
                out.append(float(str(v).replace(",", "")))
            except ValueError:
                return None
    return out


def axis_type(meta, ax):
    t = (first(meta, ax + "_axis", ax + "_scale", ax + "_type", default="linear") or "linear").lower()
    return "log" if "log" in t else ("ratio" if "ratio" in t or "height" in t else "linear")


def detect_frame(arr):
    h, w = arr.shape[:2]
    dark = arr.max(axis=2) < DARK
    rows = dark[:, int(w * 0.1):int(w * 0.9)].sum(axis=1)
    cols = dark[int(h * 0.1):int(h * 0.9), :].sum(axis=0)
    bottom = h // 2 + int(np.argmax(rows[h // 2:]))
    top = int(np.argmax(rows[:h // 2]))
    left = int(np.argmax(cols[:w // 2]))
    right = w // 2 + int(np.argmax(cols[w // 2:]))
    if rows[top] < w * 0.3:
        top = 0
    if cols[right] < h * 0.3:
        right = w - 1
    return dict(left=left, right=right, top=top, bottom=bottom)


def runs(mask):
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    groups = np.split(idx, np.where(np.diff(idx) > 2)[0] + 1)
    return [float(g.mean()) for g in groups if len(g) >= 2]


def detect_ticks(arr, frame):
    dark = arr.max(axis=2) < DARK
    b, l = frame["bottom"], frame["left"]
    band = dark[max(0, b + 2):min(arr.shape[0], b + 10), :]
    x_ticks = runs(band.any(axis=0))
    band2 = dark[:, max(0, l - 10):max(1, l - 2)]
    y_ticks = runs(band2.any(axis=1))
    return x_ticks, y_ticks


def pick_best_ticks(ticks_px, n):
    if len(ticks_px) < n:
        return None
    if len(ticks_px) == n:
        return ticks_px
    best = None
    for i in range(len(ticks_px) - n + 1):
        w = ticks_px[i:i + n]
        d = np.diff(w)
        if len(d) == 0 or np.mean(d) <= 0:
            continue
        cv = float(np.std(d) / np.mean(d))
        if best is None or cv < best[0]:
            best = (cv, w)
    return best[1] if best else None


def calibrate(ticks_px, values, kind):
    if values and len(values) >= 2:
        n = len(values)
        ticks_px = pick_best_ticks(ticks_px, n)
        if ticks_px is None:
            return None
        px = np.array(ticks_px[:n], dtype=float)
        vv = np.array(values[:n], dtype=float)
        if kind == "log":
            a, b = np.polyfit(px, np.log10(vv), 1)
            return dict(kind="log", a=float(a), b=float(b), ok=True)
        a, b = np.polyfit(px, vv, 1)
        return dict(kind="linear", a=float(a), b=float(b), ok=True)
    return None


def value_of(px, cal):
    if cal is None:
        return None
    if cal["kind"] == "log":
        return 10 ** (cal["a"] * px + cal["b"])
    return cal["a"] * px + cal["b"]


def series_colors(meta):
    out = []
    for i, s in enumerate(first(meta, "series", "series_list", "data_series", default=[]) or []):
        name = first(s, "name", "label", "series", default="S%d" % (i + 1))
        color = first(s, "color", "colour", "hex", default="#000000")
        typ = first(s, "type", "chart_type", default="line")
        out.append(dict(name=name, color=color, type=("bar" if "bar" in str(typ).lower() else "line")))
    return out


def hex_rgb(h):
    h = str(h).strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def color_mask(arr, rgb, tol):
    return np.all(np.abs(arr.astype(int) - np.array(rgb)) < tol, axis=2)


def keep_main_components(m):
    ys, xs = np.nonzero(m)
    if len(ys) == 0:
        return m
    coords = set(zip(ys.tolist(), xs.tolist()))
    seen = set()
    comps = []
    for start in coords:
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        comp = []
        while stack:
            y, x = stack.pop()
            comp.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nxt = (y + dy, x + dx)
                    if nxt in coords and nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
        comps.append(comp)
    if not comps:
        return m
    largest = max(len(c) for c in comps)
    keep = []
    for c in comps:
        if len(c) < max(30, int(largest * 0.10)):
            continue
        ys = [y for y, _ in c]
        xs = [x for _, x in c]
        h = max(ys) - min(ys) + 1
        w = max(xs) - min(xs) + 1
        if h <= 4 and 6 <= w <= 90 and len(c) <= 250:
            continue  # legend handle swatch, not data
        keep.append(c)
    if not keep:
        keep = [max(comps, key=len)]
    out = np.zeros_like(m)
    for c in keep:
        for y, x in c:
            out[y, x] = True
    return out


def extract_series(arr, frame, meta, cal_x, cal_y, tol):
    x0, x1 = frame["left"] + 2, frame["right"] - 1
    y0, y1 = frame["top"] + 2, frame["bottom"] - 1
    out = []
    for s in series_colors(meta):
        m = color_mask(arr, hex_rgb(s["color"]), tol)
        m[:y0, :] = False
        m[y1 + 1:, :] = False
        m[:, :x0] = False
        m[:, x1:] = False
        m = keep_main_components(m)
        cols = np.flatnonzero(m.any(axis=0))
        if len(cols) == 0:
            out.append(dict(name=s["name"], color=s["color"], type=s["type"], points=[], note="未在坐标框内找到该颜色像素"))
            continue
        if len(cols) > 800:
            step = max(1, len(cols) // 800)
            cols = cols[::step]
        pts = []
        if s["type"] == "bar":
            groups = np.split(cols, np.where(np.diff(cols) > 3)[0] + 1)
            for g in groups:
                if len(g) < 2:
                    continue
                cx = float(g.mean())
                ys = np.flatnonzero(m[:, int(cx)])
                if len(ys) == 0:
                    continue
                py = float(ys.min())
                xv, yv = value_of(cx, cal_x), value_of(py, cal_y)
                if xv is not None and yv is not None:
                    pts.append((xv, yv))
        else:
            for c in cols:
                ys = np.flatnonzero(m[:, int(c)])
                if len(ys) == 0:
                    continue
                py = float(np.median(ys))
                xv, yv = value_of(float(c), cal_x), value_of(py, cal_y)
                if xv is not None and yv is not None:
                    pts.append((xv, yv))
        pts.sort(key=lambda p: p[0])
        out.append(dict(name=s["name"], color=s["color"], type=s["type"], points=pts))
    return out


def write_csv(path, series):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["series", "x", "y"])
        for s in series:
            for xv, yv in s["points"]:
                w.writerow([s["name"], "%.6g" % xv, "%.6g" % yv])


def redraw(svg_path, series, meta):
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "none"
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    for s in series:
        if not s["points"]:
            continue
        xs = [p[0] for p in s["points"]]
        ys = [p[1] for p in s["points"]]
        if s["type"] == "bar":
            wdt = (max(xs) - min(xs)) / max(1, len(xs)) * 0.8 if len(xs) > 1 else 0.8
            ax.bar(xs, ys, color=s["color"], label=s["name"], width=wdt)
        else:
            ax.plot(xs, ys, color=s["color"], label=s["name"])
    xv = axis_values(meta, "x")
    yv = axis_values(meta, "y")
    if xv:
        ax.set_xticks(xv)
    if yv:
        ax.set_yticks(yv)
    ax.set_yscale("log" if axis_type(meta, "y") == "log" else "linear")
    ax.set_xlabel(first(meta, "x_label", "x_name", default=""))
    ax.set_ylabel(first(meta, "y_label", "y_name", default=""))
    if any(s["points"] for s in series):
        ax.legend(loc="best", fontsize=8)
    fig.savefig(svg_path, format="svg", bbox_inches="tight")
    plt.close(fig)


def read_case_id():
    for p in ("/input/case.json", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "input", "case.json")):
        try:
            if os.path.exists(p):
                d = load_json(p)
                return d.get("case_id") or d.get("id") or "unknown"
        except Exception:
            pass
    return "unknown"


def main():
    args = sys.argv[1:]
    image_path, meta_path, outdir = args[0], args[1], args[2]
    tol = TOL
    calib_extra = {}
    for i, a in enumerate(args):
        if a == "--tol" and i + 1 < len(args):
            tol = int(args[i + 1])
        if a == "--calib" and i + 1 < len(args):
            calib_extra = load_json(args[i + 1])
    os.makedirs(outdir, exist_ok=True)
    meta = load_json(meta_path)
    uncertainties = []
    try:
        img = Image.open(image_path).convert("RGB")
        arr = np.asarray(img)
        frame = detect_frame(arr)
        x_ticks, y_ticks = detect_ticks(arr, frame)
        meta_cal = parse_calib_from_meta(meta)
        cal_x = meta_cal.get("x") or (calib_extra.get("x") if isinstance(calib_extra, dict) else None)
        cal_y = meta_cal.get("y") or (calib_extra.get("y") if isinstance(calib_extra, dict) else None)
        cal_x = calibrate([cal_x["p0"], cal_x["p1"]], [cal_x["v0"], cal_x["v1"]], axis_type(meta, "x")) if cal_x else calibrate(x_ticks, axis_values(meta, "x"), axis_type(meta, "x"))
        y_vals = axis_values(meta, "y")
        cal_y = calibrate([cal_y["p0"], cal_y["p1"]], [cal_y["v0"], cal_y["v1"]], axis_type(meta, "y")) if cal_y else calibrate(list(reversed(y_ticks)), y_vals, axis_type(meta, "y"))
        if cal_x is None:
            uncertainties.append("横轴标定失败：未找到刻度或 meta 刻度值不匹配；x 值不可靠。")
        if cal_y is None:
            uncertainties.append("纵轴标定失败：未找到刻度或 meta 刻度值不匹配；y 值不可靠。")
        series = extract_series(arr, frame, meta, cal_x, cal_y, tol)
        write_csv(os.path.join(outdir, "data.csv"), series)
        redraw(os.path.join(outdir, "figure.svg"), series, meta)
        empty = [s["name"] for s in series if not s["points"]]
        if empty:
            uncertainties.append("以下系列在坐标框内未找到像素：%s" % ", ".join(empty))
        status = "ok" if (cal_x and cal_y and not empty) else "partial"
        result = dict(case_id=read_case_id(), status=status,
                      artifacts=["data.csv", "figure.svg"], uncertainties=uncertainties)
    except Exception as exc:
        result = dict(case_id=read_case_id(), status="failed", artifacts=[], error=repr(exc), uncertainties=uncertainties)
    json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False)[:800])


if __name__ == "__main__":
    sys.exit(main())
