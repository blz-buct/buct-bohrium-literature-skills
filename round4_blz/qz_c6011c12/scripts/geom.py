"""Geometry: transforms, path flattening, bounding boxes (numpy only)."""
import math
import re

import numpy as np

from common import ln, is_el, href_of, Cascade, get_local

IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_NUM = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_UNIT = {"px": 1.0, "pt": 4.0 / 3.0, "pc": 16.0, "mm": 3.7795, "cm": 37.795, "in": 96.0, "em": 16.0, "": 1.0}


def num(s, default=0.0):
    if s is None:
        return default
    if isinstance(s, (int, float)):
        return float(s)
    m = re.match(r"^\s*([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)\s*([a-z%]*)", str(s))
    if not m:
        return default
    u = m.group(2)
    if u == "%":
        return float(m.group(1))
    return float(m.group(1)) * _UNIT.get(u, 1.0)


def numbers(s):
    return [float(x) for x in _NUM.findall(s or "")]


def mat_mul(a, b):
    """a after b: point' = a * (b * p)"""
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1],
            a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
            a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def parse_transform(s):
    m = IDENT
    if not s:
        return m
    for name, args in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", s):
        a = numbers(args)
        t = IDENT
        name = name.lower()
        if name == "matrix" and len(a) >= 6:
            t = tuple(a[:6])
        elif name == "translate":
            t = (1, 0, 0, 1, a[0] if a else 0, a[1] if len(a) > 1 else 0)
        elif name == "scale":
            sx = a[0] if a else 1
            t = (sx, 0, 0, a[1] if len(a) > 1 else sx, 0, 0)
        elif name == "rotate" and a:
            r = math.radians(a[0])
            c, s_ = math.cos(r), math.sin(r)
            t = (c, s_, -s_, c, 0, 0)
            if len(a) >= 3:
                t = mat_mul(mat_mul((1, 0, 0, 1, a[1], a[2]), t), (1, 0, 0, 1, -a[1], -a[2]))
        elif name == "skewx" and a:
            t = (1, 0, math.tan(math.radians(a[0])), 1, 0, 0)
        elif name == "skewy" and a:
            t = (1, math.tan(math.radians(a[0])), 0, 1, 0, 0)
        m = mat_mul(m, t)
    return m


def apply_pts(m, pts):
    pts = np.asarray(pts, dtype=float).reshape(-1, 2)
    if len(pts) == 0:
        return pts
    return np.stack([m[0] * pts[:, 0] + m[2] * pts[:, 1] + m[4], m[1] * pts[:, 0] + m[3] * pts[:, 1] + m[5]], axis=1)


def mat_scale(m):
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))


def viewbox(root):
    vb = numbers(root.get("viewBox"))
    if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
        return tuple(vb)
    w = num(root.get("width"), 0)
    h = num(root.get("height"), 0)
    if w > 0 and h > 0:
        return (0.0, 0.0, w, h)
    return (0.0, 0.0, 800.0, 600.0)


# ------------------------------------------------------------------ path
def _arc_pts(x1, y1, rx, ry, phi, fa, fs, x2, y2, n=24):
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2):
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    ph = math.radians(phi)
    c, s = math.cos(ph), math.sin(ph)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = c * dx + s * dy, -s * dx + c * dy
    lam = (x1p ** 2) / (rx ** 2) + (y1p ** 2) / (ry ** 2)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num_ = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0.0, num_ / den)) if den else 0.0
    if fa == fs:
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = c * cxp - s * cyp + (x1 + x2) / 2, s * cxp + c * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    th1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dth > 0:
        dth -= 2 * math.pi
    elif fs and dth < 0:
        dth += 2 * math.pi
    pts = []
    for i in range(1, n + 1):
        t = th1 + dth * i / n
        px, py = rx * math.cos(t), ry * math.sin(t)
        pts.append((c * px - s * py + cx, s * px + c * py + cy))
    return pts


def _bez(p0, p1, p2, p3, n=16):
    t = np.linspace(0, 1, n + 1)[1:, None]
    p0, p1, p2, p3 = map(np.array, (p0, p1, p2, p3))
    return list((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3)


def _qbez(p0, p1, p2, n=12):
    t = np.linspace(0, 1, n + 1)[1:, None]
    p0, p1, p2 = map(np.array, (p0, p1, p2))
    return list((1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2)


def parse_path(d):
    """-> list of (Nx2 ndarray, closed) subpaths (curves flattened)."""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", d or "")
    subs, cur, closed = [], [], False
    i, cmd = 0, None
    x = y = sx = sy = 0.0
    last_c2 = last_q = None

    def flush(cl):
        nonlocal cur
        if len(cur) >= 1:
            subs.append((np.array(cur, dtype=float), cl))
        cur = []

    def nums(k):
        nonlocal i
        vals = []
        for _ in range(k):
            if i >= len(toks) or toks[i].isalpha():
                return None
            vals.append(float(toks[i]))
            i += 1
        return vals
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    flush(True)
                x, y = sx, sy
                cur = [(x, y)]
                continue
        elif cmd is None:
            break
        rel = cmd.islower()
        C = cmd.upper()
        if C == "M":
            v = nums(2)
            if v is None:
                break
            if len(cur) > 1:
                flush(False)
            else:
                cur = []
            x, y = (x + v[0], y + v[1]) if rel else (v[0], v[1])
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"
            last_c2 = last_q = None
        elif C == "L":
            v = nums(2)
            if v is None:
                break
            x, y = (x + v[0], y + v[1]) if rel else (v[0], v[1])
            cur.append((x, y))
            last_c2 = last_q = None
        elif C == "H":
            v = nums(1)
            if v is None:
                break
            x = x + v[0] if rel else v[0]
            cur.append((x, y))
            last_c2 = last_q = None
        elif C == "V":
            v = nums(1)
            if v is None:
                break
            y = y + v[0] if rel else v[0]
            cur.append((x, y))
            last_c2 = last_q = None
        elif C == "C":
            v = nums(6)
            if v is None:
                break
            if rel:
                v = [v[0] + x, v[1] + y, v[2] + x, v[3] + y, v[4] + x, v[5] + y]
            cur += [tuple(p) for p in _bez((x, y), v[0:2], v[2:4], v[4:6])]
            last_c2 = (v[2], v[3])
            last_q = None
            x, y = v[4], v[5]
        elif C == "S":
            v = nums(4)
            if v is None:
                break
            if rel:
                v = [v[0] + x, v[1] + y, v[2] + x, v[3] + y]
            c1 = (2 * x - last_c2[0], 2 * y - last_c2[1]) if last_c2 else (x, y)
            cur += [tuple(p) for p in _bez((x, y), c1, v[0:2], v[2:4])]
            last_c2 = (v[0], v[1])
            last_q = None
            x, y = v[2], v[3]
        elif C == "Q":
            v = nums(4)
            if v is None:
                break
            if rel:
                v = [v[0] + x, v[1] + y, v[2] + x, v[3] + y]
            cur += [tuple(p) for p in _qbez((x, y), v[0:2], v[2:4])]
            last_q = (v[0], v[1])
            last_c2 = None
            x, y = v[2], v[3]
        elif C == "T":
            v = nums(2)
            if v is None:
                break
            if rel:
                v = [v[0] + x, v[1] + y]
            q = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
            cur += [tuple(p) for p in _qbez((x, y), q, v[0:2])]
            last_q = q
            last_c2 = None
            x, y = v[0], v[1]
        elif C == "A":
            # Arc parameters: rx ry x-axis-rotation large-arc-flag sweep-flag x y
            # Flags may be compact single chars attached to following numbers, e.g. '0150' -> 0, 1, 50
            r3 = nums(3)
            if r3 is None:
                break
            flags = []
            while len(flags) < 2 and i < len(toks) and not toks[i].isalpha():
                tok = toks[i]
                if tok and tok[0] in "01":
                    flags.append(int(tok[0]))
                    rem = tok[1:]
                    if rem:
                        toks[i] = rem
                    else:
                        i += 1
                else:
                    break
            if len(flags) < 2:
                break
            xy = nums(2)
            if xy is None:
                break
            ex, ey = (x + xy[0], y + xy[1]) if rel else (xy[0], xy[1])
            cur += _arc_pts(x, y, r3[0], r3[1], r3[2], flags[0] != 0, flags[1] != 0, ex, ey)
            x, y = ex, ey
            last_c2 = last_q = None
        else:
            i += 1
    if cur:
        flush(False)
    return [(p, c) for p, c in subs if len(p) >= 2]


def rounded_rect_pts(x, y, w, h, rx, ry, n=8):
    rx, ry = min(rx, w / 2), min(ry, h / 2)
    if rx <= 0 or ry <= 0:
        return np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], float)
    pts = []
    for cx, cy, a0 in ((x + w - rx, y + ry, -90), (x + w - rx, y + h - ry, 0), (x + rx, y + h - ry, 90),
                       (x + rx, y + ry, 180)):
        for k in range(n + 1):
            a = math.radians(a0 + 90.0 * k / n)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    return np.array(pts, float)


def ellipse_pts(cx, cy, rx, ry, n=48):
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.stack([cx + rx * np.cos(t), cy + ry * np.sin(t)], axis=1)


def shape_points(e):
    """Local-coordinate polylines for basic shapes: list of (pts, closed)."""
    t = ln(e.tag)
    g = lambda k, d=0.0: num(e.get(k), d)
    if t == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height")
        rx, ry = e.get("rx"), e.get("ry")
        rxv = num(rx, 0) if rx is not None else (num(ry, 0) if ry is not None else 0.0)
        ryv = num(ry, 0) if ry is not None else rxv
        if w <= 0 or h <= 0:
            return []
        return [(rounded_rect_pts(x, y, w, h, rxv, ryv), True)]
    if t == "circle":
        r = g("r")
        return [(ellipse_pts(g("cx"), g("cy"), r, r), True)] if r > 0 else []
    if t == "ellipse":
        rx, ry = g("rx"), g("ry")
        return [(ellipse_pts(g("cx"), g("cy"), rx, ry), True)] if rx > 0 and ry > 0 else []
    if t == "line":
        return [(np.array([(g("x1"), g("y1")), (g("x2"), g("y2"))], float), False)]
    if t in ("polyline", "polygon"):
        a = numbers(e.get("points"))
        if len(a) >= 4:
            pts = np.array(a[:len(a) // 2 * 2], float).reshape(-1, 2)
            return [(pts, t == "polygon")]
        return []
    if t == "path":
        return parse_path(e.get("d"))
    return []


def font_size_of(e, casc, default=16.0):
    v = casc.declared(e, "font-size")
    parent = casc.parents.get(e)
    if v is None or v.strip().lower() == "inherit":
        return font_size_of(parent, casc, default) if parent is not None else default
    v = v.strip().lower()
    if v.endswith("%") or v.endswith("em"):
        base = font_size_of(parent, casc, default) if parent is not None else default
        f = float(num(v, 100.0))
        return base * (f / 100.0 if v.endswith("%") else f / _UNIT["em"])
    return num(v, default)


def text_bbox(e, casc, m=IDENT):
    """Approximate text bbox from x/y, font-size, character count and anchor (multi-line <tspan> aware)."""
    from common import text_of
    fs = font_size_of(e, casc)
    xs = numbers(e.get("x"))
    ys = numbers(e.get("y"))
    x = xs[0] if xs else 0.0
    y = ys[0] if ys else 0.0
    anchor = casc.computed(e, "text-anchor") or "start"

    def _w(txt, sz):
        return sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in txt) * sz

    # Check if <text> is laid out as explicit multi-line <tspan> children (e.g. balanced wrap)
    child_tspans = [c for c in e if is_el(c) and ln(c.tag) == "tspan"]
    has_multiline = (
        len(child_tspans) >= 2
        and not (e.text or "").strip()
        and all(not (c.tail or "").strip() for c in child_tspans)
        and any(c.get("dy") or c.get("y") for c in child_tspans[1:])
    )
    if has_multiline:
        pts = []
        cur_y = y
        for ts in child_tspans:
            tfs = font_size_of(ts, casc, fs)
            txs, tys = numbers(ts.get("x")), numbers(ts.get("y"))
            px = txs[0] if txs else x
            if tys:
                cur_y = tys[0]
            elif ts.get("dy"):
                dy_s = ts.get("dy").strip().lower()
                if dy_s.endswith("em"):
                    cur_y += num(dy_s[:-2], 0.0) * tfs
                else:
                    cur_y += num(dy_s, 0.0)
            tw = _w(text_of(ts), tfs)
            x0 = px - (tw / 2 if anchor == "middle" else (tw if anchor == "end" else 0.0))
            pts += [(x0, cur_y - tfs * 0.8), (x0 + tw, cur_y + tfs * 0.25)]
        p = apply_pts(m, pts)
        return float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())

    s = text_of(e)
    w = _w(s, fs)
    x0 = x - (w / 2 if anchor == "middle" else (w if anchor == "end" else 0.0))
    pts = [(x0, y - fs * 0.8), (x0 + w, y + fs * 0.25)]
    for ts in e.iter():
        if is_el(ts) and ln(ts.tag) == "tspan" and ts is not e:
            tx, ty = numbers(ts.get("x")), numbers(ts.get("y"))
            if tx or ty:
                tw = _w(text_of(ts), font_size_of(ts, casc, fs))
                px = tx[0] if tx else x
                py = ty[0] if ty else y
                off = tw / 2 if anchor == "middle" else (tw if anchor == "end" else 0)
                pts += [(px - off, py - fs * 0.8), (px - off + tw, py + fs * 0.25)]
    p = apply_pts(m, pts)
    return float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())


def own_matrix(e):
    return parse_transform(e.get("transform"))


def ctm(e, casc):
    """Cumulative transform from root to e (including e's own)."""
    chain = [e] + list(casc.ancestors(e))
    m = IDENT
    for n in reversed(chain):
        if is_el(n):
            m = mat_mul(m, own_matrix(n))
    return m


def parent_ctm(e, casc):
    p = casc.parents.get(e)
    return ctm(p, casc) if p is not None else IDENT


SKIP_BBOX = {"defs", "style", "title", "desc", "metadata", "clipPath", "mask", "marker", "symbol",
             "linearGradient", "radialGradient", "pattern", "filter"}


def elem_bbox(e, casc, m=None, depth=0):
    """Global bbox (x0,y0,x1,y1) of an element subtree, or None.  m = transform of e's *parent*."""
    if m is None:
        m = parent_ctm(e, casc)
    t = ln(e.tag)
    if t in SKIP_BBOX or depth > 40:
        return None
    mm = mat_mul(m, own_matrix(e))
    boxes = []
    if t == "text":
        boxes.append(text_bbox(e, casc, mm))
    elif t in ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path"):
        for pts, _ in shape_points(e):
            p = apply_pts(mm, pts)
            if len(p):
                boxes.append((p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()))
    elif t == "image":
        x, y, w, h = [num(e.get(k)) for k in ("x", "y", "width", "height")]
        p = apply_pts(mm, [(x, y), (x + w, y + h)])
        boxes.append((p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()))
    elif t == "use":
        ref = casc.idmap.get((href_of(e) or "").lstrip("#"))
        if ref is not None:
            m2 = mat_mul(mm, (1, 0, 0, 1, num(e.get("x")), num(e.get("y"))))
            if ln(ref.tag) == "symbol":
                vb = numbers(ref.get("viewBox"))
                w, h = num(e.get("width"), 0), num(e.get("height"), 0)
                if len(vb) == 4 and w > 0 and h > 0:
                    s = min(w / vb[2], h / vb[3])
                    m2 = mat_mul(m2, (s, 0, 0, s, -vb[0] * s + (w - vb[2] * s) / 2, -vb[1] * s + (h - vb[3] * s) / 2))
                for c in ref:
                    if is_el(c):
                        b = elem_bbox(c, casc, m2, depth + 1)
                        if b:
                            boxes.append(b)
            else:
                b = elem_bbox(ref, casc, m2, depth + 1)
                if b:
                    boxes.append(b)
    elif t in ("g", "svg", "a", "switch"):
        for c in e:
            if is_el(c):
                b = elem_bbox(c, casc, mm if t != "svg" or e is not casc.root else m, depth + 1)
                if b:
                    boxes.append(b)
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def bbox_union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def contains(outer, inner, tol=1.0):
    return (outer[0] - tol <= inner[0] and outer[1] - tol <= inner[1]
            and outer[2] + tol >= inner[2] and outer[3] + tol >= inner[3])


def area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def center(b):
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
