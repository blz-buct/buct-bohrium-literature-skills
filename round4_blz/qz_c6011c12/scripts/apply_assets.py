#!/usr/bin/env python3
"""Inline vector assets (sample_tube.svg ...) into the series according to assets_map.json.

* assets_map is parsed tolerantly (flat {stage:file}, {assets:{..}}, mappings:[{target,asset,count}], asset->stages ...)
* every asset gets a unique id/class prefix, its <style> is flattened, then it is
  - registered once per figure as <symbol viewBox data-asset> in <defs> (reusable definition), and
  - expanded inline as <g data-asset data-asset-instance id transform> (never <image>, never external href)
* writes an expected-vs-actual binding table.
Usage: apply_assets.py --input-dir /input --out-dir /app/output [--assets-map assets_map.json]
"""
import argparse
import copy
import os
import re
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import roles as R_
from geom import (num, numbers, viewbox, elem_bbox, parent_ctm, ctm, mat_mul, apply_pts, area, center, contains,
                  bbox_union, IDENT)
from unify_svg import flatten_css

ASSET_KEYS = ("asset", "assets", "icon", "icons", "svg", "file", "src", "symbol", "material", "graphic", "use", "asset_file", "icon_id", "asset_id")
TARGET_KEYS = ("target", "targets", "stage", "stages", "node", "nodes", "label", "object", "name", "id", "to", "slot", "step", "element", "placeholder", "where", "stage_id", "stage_name", "location")
COUNT_KEYS = ("count", "copies", "quantity", "qty", "n", "num", "repeat", "instances", "times", "number", "expected_count")
FIG_KEYS = ("figure", "fig", "series", "figure_id", "figure_name", "image_name", "scope", "page", "panel_file")


def norm(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(s).lower())


def stem_of(s):
    s = str(s).strip()
    s = re.sub(r"^(asset|icon|symbol)s?://", "", s, flags=re.I).lstrip("#")
    s = os.path.splitext(os.path.basename(s))[0]
    return re.sub(r"^(sym_|symbol_|asset_)", "", s, flags=re.I)


# ------------------------------------------------------------------ assets map
def parse_assets_map(raw, known_stems, series_stems=()):
    known = {norm(s): s for s in known_stems}

    def as_asset(v):
        if not isinstance(v, str):
            return None
        st = stem_of(v)
        if norm(st) in known:
            return known[norm(st)]
        for nk, orig in known.items():
            if nk and (nk in norm(st) or norm(st) in nk) and len(norm(st)) >= 4:
                return orig
        if v.strip().lower().endswith(".svg") and os.path.basename(v).lower().replace(".svg", "") not in [x.lower() for x in series_stems]:
            return st
        return None

    out = []
    seen = set()

    def _parse_count(v):
        if isinstance(v, bool) or v is None:
            return None
        if isinstance(v, (int, float)) and v >= 0:
            return int(v)
        if isinstance(v, str) and v.strip().isdigit():
            return int(v.strip())
        return None

    def add(target, asset, count=None, figure=None, extra=None):
        a = as_asset(asset)
        if a is None:
            return
        cnt = _parse_count(count)
        tl = target if isinstance(target, list) else [target]
        for t in tl:
            if t is not None and not isinstance(t, (str, int, float)):
                continue
            key = (None if t is None else str(t), a, figure)
            if key in seen:
                continue
            seen.add(key)
            out.append({"target": None if t is None else str(t), "asset": a,
                        "count": cnt,
                        "figure": figure})

    def first(d, keys):
        for k in keys:
            if k in d:
                return k, d[k]
        return None, None

    def walk_(o, ctx):
        if isinstance(o, dict):
            ak, av = first(o, ASSET_KEYS)
            if ak is not None and (isinstance(av, str) and as_asset(av)):
                tk, tv = first(o, [k for k in TARGET_KEYS if k != "id"] + ["id"])
                _, cv = first(o, COUNT_KEYS)
                _, fv = first(o, FIG_KEYS)
                target = tv if tk else ctx.get("target")
                add(target, av, cv, fv if isinstance(fv, str) else ctx.get("figure"))
                return
            if ctx.get("asset") and any(k in o for k in TARGET_KEYS):
                _, tv = first(o, TARGET_KEYS)
                _, cv = first(o, COUNT_KEYS)
                _, fv = first(o, FIG_KEYS)
                add(tv, ctx["asset"], cv, fv if isinstance(fv, str) else ctx.get("figure"))
                return
            for k, v in o.items():
                ka = as_asset(k) if not str(k).lower() in ("assets", "icons", "mappings", "mapping", "bindings") else None
                if ka and isinstance(v, (str, list)):
                    for t in (v if isinstance(v, list) else [v]):
                        if isinstance(t, str):
                            add(t, ka, None, ctx.get("figure"))
                elif ka and isinstance(v, (int, float)) and not isinstance(v, bool):
                    add(None, ka, v, ctx.get("figure"))
                elif ka and isinstance(v, dict):
                    walk_(v, dict(ctx, asset=ka))
                elif isinstance(v, str) and as_asset(v) and str(k).lower() not in ("assets", "icons"):
                    if str(k).lower() in ("count",):
                        continue
                    add(k, v, None, ctx.get("figure"))
                elif isinstance(v, list) and v and all(isinstance(x, str) and as_asset(x) for x in v) and str(k).lower() not in ("assets", "icons", "files"):
                    for x in v:
                        add(k, x, None, ctx.get("figure"))
                elif isinstance(v, (dict, list)):
                    c2 = dict(ctx)
                    if norm(stem_of(k)) in [norm(s) for s in series_stems] or str(k).lower().endswith(".svg"):
                        c2["figure"] = stem_of(k)
                    elif str(k).lower() not in ("assets", "mappings", "mapping", "bindings", "stage_assets", "stage_map", "map", "series"):
                        c2["target"] = k
                    walk_(v, c2)
        elif isinstance(o, list):
            for it in o:
                if isinstance(it, str) and ctx.get("target") is not None:
                    add(ctx["target"], it, None, ctx.get("figure"))
                else:
                    walk_(it, ctx)
    if isinstance(raw, dict) and isinstance(raw.get("bindings"), list):
        walk_(raw["bindings"], {})
    else:
        walk_(raw, {})
    return out


# ------------------------------------------------------------------ asset loading / prefixing
class Asset:
    def __init__(self, stem, path, root):
        self.stem, self.path, self.root = stem, path, root
        vb = numbers(root.get("viewBox"))
        if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
            self.vb = tuple(vb)
        else:
            w, h = num(root.get("width"), 0), num(root.get("height"), 0)
            if w > 0 and h > 0:
                self.vb = (0.0, 0.0, w, h)
            else:
                c = Cascade(root)
                bb = bbox_union([elem_bbox(ch, c, IDENT) for ch in root if is_el(ch)])
                self.vb = (bb[0], bb[1], max(bb[2] - bb[0], 1), max(bb[3] - bb[1], 1)) if bb else (0.0, 0.0, 100.0, 100.0)
        casc = Cascade(root)
        self.css = flatten_css(root, casc)


def load_assets(paths):
    out, errs = OrderedDict(), []
    for p in paths:
        try:
            root = load_svg(p)
            st = os.path.splitext(os.path.basename(p))[0]
            out[st] = Asset(st, p, root)
        except Exception as ex:
            errs.append("%s: %s" % (os.path.basename(p), ex))
    return out, errs


_ROOT_STYLE_PROPS = (
    "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-dasharray", "stroke-dashoffset", "stroke-miterlimit",
    "stroke-opacity", "fill-opacity", "opacity", "color",
)


def _asset_descendant_ids(asset):
    ids = set()
    for c in asset.root:
        if not is_el(c) or ln(c.tag) in ("title", "desc", "metadata", "style", "script"):
            continue
        for e in walk(c):
            if e.get("id"):
                ids.add(e.get("id"))
    return ids


def _choose_unique_prefix(fc, asset, base_id):
    child_ids = _asset_descendant_ids(asset)
    cand = base_id
    k = 1
    while cand in fc.used_ids or any((cand + "__" + cid) in fc.used_ids for cid in child_ids):
        k += 1
        cand = "%s_%d" % (base_id, k)
    fc.used_ids.add(cand)
    for cid in child_ids:
        fc.used_ids.add(cand + "__" + cid)
    return cand


def prefixed_children(asset, prefix):
    """Deep-copied children of the asset root with ids/classes/url()/href prefixed,
    preserving root <svg> presentation properties and flattened inline style on an inner <g>."""
    kids = []
    for c in asset.root:
        if not is_el(c) and c.tag not in (ET.Comment,):
            continue
        if is_el(c) and ln(c.tag) in ("title", "desc", "metadata", "style", "script"):
            continue
        if not is_el(c):
            continue
        kids.append(copy.deepcopy(c))
    ids = set()
    for k in kids:
        for e in walk(k):
            if e.get("id"):
                ids.add(e.get("id"))

    def fix_url(v):
        return re.sub(r"url\(\s*(['\"]?)#([^'\")\s]+)\1\s*\)", lambda m: "url(#%s%s)" % (prefix, m.group(2)) if m.group(2) in ids else m.group(0), v)
    for k in kids:
        for e in walk(k):
            if e.get("id"):
                e.set("id", prefix + e.get("id"))
            if e.get("class"):
                e.set("class", " ".join(prefix + c for c in e.get("class").split()))
            for key in list(e.attrib):
                v = e.get(key)
                if key in ("href", "{%s}href" % XLINK_NS) and v.startswith("#") and v[1:] in ids:
                    e.set(key, "#" + prefix + v[1:])
                elif "url(" in v:
                    e.set(key, fix_url(v))
            e.attrib.pop("{http://www.inkscape.org/namespaces/inkscape}label", None)
    root_decls = OrderedDict()
    for prop in _ROOT_STYLE_PROPS:
        v = asset.root.get(prop)
        if v is not None:
            root_decls[prop] = (fix_url(v) if "url(" in v else v, False)
    for prop, (v, imp) in parse_decls(asset.root.get("style")).items():
        if prop in _ROOT_STYLE_PROPS or prop.startswith("--"):
            root_decls[prop] = (fix_url(v) if "url(" in v else v, imp)
    if root_decls:
        wrap = mk(asset.root, "g")
        for prop, (v, _imp) in root_decls.items():
            if prop in _ROOT_STYLE_PROPS:
                wrap.set(prop, v)
        wrap.set("style", fmt_decls(root_decls))
        for k in kids:
            wrap.append(k)
        return [wrap]
    return kids


def mat_inv(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    if abs(det) < 1e-12:
        return IDENT
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    return (ia, ib, ic, id_, -(ia * e + ic * f), -(ib * e + id_ * f))


# ------------------------------------------------------------------ target resolution
DATA_KEYS = ("data-stage", "data-target", "data-id", "data-name", "data-label", "data-slot", "data-node", "data-asset-slot", "id")


class FigCtx:
    def __init__(self, f):
        self.f = f
        self.root = f["root"]
        self.casc = Cascade(self.root)
        self.sc = R_.scan(self.root, self.casc, f.get("overrides"))
        self.texts = [l for l in self.sc.leaves if l.tag == "text" and l.role == "text" and text_of(l.el)]
        self.nodes = [l for l in self.sc.leaves if l.role == "node" and l.bbox]
        self.used_ids = {e.get("id") for e in walk(self.root) if e.get("id")}
        self.occupied_boxes = [
            b for b in (elem_bbox(i, self.casc) for i in self.sc.instances) if b is not None
        ]

    def uid(self, base):
        i, cand = 1, base
        while cand in self.used_ids:
            i += 1
            cand = "%s_%d" % (base, i)
        self.used_ids.add(cand)
        return cand

    def axis(self):
        if len(self.nodes) < 2:
            return "LR"
        xs = [center(n.bbox)[0] for n in self.nodes]
        ys = [center(n.bbox)[1] for n in self.nodes]
        return "LR" if (max(xs) - min(xs)) >= (max(ys) - min(ys)) else "TB"

    def node_for_text(self, tl):
        cx, cy = center(tl.bbox)
        best = None
        for n in self.nodes:
            b = n.bbox
            if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]:
                a = area(b)
                if best is None or a < best[0]:
                    best = (a, n)
        return best[1] if best else None


def resolve_target(fc, target):
    """-> dict(kind, node(Leaf|None), placeholder(el|None), box(global bbox), label) or None"""
    t = norm(target)
    if not t:
        return None
    # 1. placeholders / elements by id & data-* (prefer real nodes/placeholders before existing instances)
    for e in walk(fc.root):
        if e is fc.root or e.get("data-asset-instance"):
            continue
        for k in DATA_KEYS:
            v = e.get(k)
            if v and norm(v) == t and ln(e.tag) in ("g", "rect", "circle", "ellipse", "polygon", "path", "use"):
                if e in fc.sc.placeholders:
                    return {"kind": "placeholder", "placeholder": e, "node": None, "box": elem_bbox(e, fc.casc), "label": v, "slot_id": e.get("id") or v}
                lv = [l for l in fc.sc.leaves if l.el is e or e in list(fc.casc.ancestors(l.el))]
                nodes = [l for l in lv if l.role == "node" and l.bbox]
                if nodes:
                    n = max(nodes, key=lambda l: area(l.bbox))
                    return {"kind": "node", "node": n, "placeholder": None, "box": n.bbox, "label": v, "slot_id": n.el.get("id") or v}
    # 2. text labels
    cands = [tl for tl in fc.texts if norm(text_of(tl.el)) == t]
    if not cands:
        cands = [tl for tl in fc.texts if t in norm(text_of(tl.el)) and len(t) >= 3]
    if cands:
        tl = cands[0]
        n = fc.node_for_text(tl)
        if n is not None:
            return {"kind": "node", "node": n, "placeholder": None, "box": n.bbox, "label": text_of(tl.el), "slot_id": n.el.get("id") or text_of(tl.el)}
        return {"kind": "text", "node": None, "placeholder": None, "box": tl.bbox, "label": text_of(tl.el), "text": tl, "slot_id": tl.el.get("id") or text_of(tl.el)}
    # 3. ordinal (stage 2 / step3 / 2)
    m = re.fullmatch(r"(?:stage|step|phase|node|box|s|n)?0*(\d+)", t)
    if m and fc.nodes:
        order = sorted(fc.nodes, key=lambda l: center(l.bbox)[0 if fc.axis() == "LR" else 1])
        k = int(m.group(1)) - 1
        if 0 <= k < len(order):
            return {"kind": "node", "node": order[k], "placeholder": None, "box": order[k].bbox, "label": "ordinal %d" % (k + 1), "slot_id": order[k].el.get("id") or ("ordinal_%d" % (k + 1))}
    # 4. fallback: previously replaced instance carrying original target/slot
    for e in walk(fc.root):
        if e.get("data-asset-instance") and (norm(e.get("data-asset-target") or "") == t or norm(e.get("data-slot-id") or "") == t):
            return {"kind": "instance", "placeholder": None, "node": None, "box": elem_bbox(e, fc.casc),
                    "label": e.get("data-asset-target"), "slot_id": e.get("data-slot-id") or e.get("data-asset-target"), "instance_el": e}
    return None


def placeholder_inside(fc, node_bbox):
    for p in fc.sc.placeholders:
        pb = elem_bbox(p, fc.casc)
        if pb and contains(node_bbox, pb, 2.0):
            return p
    return None


def _boxes_overlap(a, b, pad=1.0):
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def free_slot(fc, tgt, n):
    """Pick an icon box (global coords) inside / next to the node avoiding all text,
    previously occupied icon boxes, and viewport edges. -> (box, note)"""
    nb = tgt["box"]
    vb = fc.sc.canvas
    all_tbs = [tl.bbox for tl in fc.texts if tl.bbox]
    occ = list(getattr(fc, "occupied_boxes", []))
    gap = 4.0

    def _free_of_occ(box):
        return not any(_boxes_overlap(box, ob, 0.5) for ob in occ)

    def _free_of_txt(box):
        return not any(_boxes_overlap(box, tb, 1.0) for tb in all_tbs)

    if tgt["kind"] == "text":
        tb = nb
        size = max(20.0, (tb[3] - tb[1]) * 1.8)
        cx = (tb[0] + tb[2]) / 2
        total = size * n
        for x0 in (cx - total / 2, cx + total / 2 + gap, cx - total * 1.5 - gap):
            cand = (x0, tb[1] - size - 4, x0 + total, tb[1] - 4)
            if _free_of_occ(cand):
                return cand, "above text (no enclosing node)"
        return (cx - total / 2, tb[1] - size - 4, cx + total / 2, tb[1] - 4), "above text (no enclosing node)"

    w, h = nb[2] - nb[0], nb[3] - nb[1]
    p = 0.08 * min(w, h)
    tbs = [b for b in all_tbs if nb[0] <= center(b)[0] <= nb[2] and nb[1] <= center(b)[1] <= nb[3]]
    if tbs:
        t0, t1 = min(b[1] for b in tbs), max(b[3] for b in tbs)
        top = (nb[1] + p, t0 - p)
        bot = (t1 + p, nb[3] - p)
        bands = [top, bot] if (top[1] - top[0]) >= (bot[1] - bot[0]) else [bot, top]
    else:
        bands = [(nb[1] + p, nb[3] - p)]

    x_min, x_max = nb[0] + p, nb[2] - p
    cx = (nb[0] + nb[2]) / 2.0

    # Try placing inside node across candidate bands and non-overlapping x slots (including modest scale reduction if needed)
    for band in bands:
        bh = band[1] - band[0]
        if bh < 14.0:
            continue
        base_sz = min(bh, (x_max - x_min - (n - 1) * gap) / max(n, 1), 56.0)
        if base_sz < 14.0:
            continue
        # Collect occupied boxes intersecting this band
        band_occ = [ob for ob in occ if ob[3] > band[0] and ob[1] < band[1] and ob[2] > nb[0] and ob[0] < nb[2]]
        sz_trials = [base_sz]
        if band_occ and base_sz * 0.72 >= 14.0:
            sz_trials.append(max(14.0, base_sz * 0.72))
            sz_trials.append(max(14.0, base_sz * 0.55))
        for sz in sz_trials:
            total = n * sz + (n - 1) * gap
            y0 = band[0] + (bh - sz) / 2.0
            x_cands = [cx - total / 2.0]
            for ob in sorted(band_occ, key=lambda b: b[0]):
                x_cands.append(ob[2] + gap)
                x_cands.append(ob[0] - gap - total)
            x_cands += [x_min, x_max - total]
            for x0 in x_cands:
                if x0 < x_min - 0.5 or x0 + total > x_max + 0.5:
                    continue
                cand = (x0, y0, x0 + total, y0 + sz)
                if _free_of_occ(cand) and _free_of_txt(cand):
                    return cand, "inside node"

    # Outside fallback: test candidate slots (above, below, right, left + shifted) avoiding text, occupied boxes & viewBox
    size = max(18.0, min(w / max(n, 1), 36.0))
    total = n * size + (n - 1) * gap
    cy = (nb[1] + nb[3]) / 2.0
    base_cands = [
        ((cx - total / 2, nb[1] - size - 4, cx + total / 2, nb[1] - 4), "above node"),
        ((cx - total / 2, nb[3] + 4, cx + total / 2, nb[3] + 4 + size), "below node"),
        ((nb[2] + 4, cy - size / 2, nb[2] + 4 + total, cy + size / 2), "right of node"),
        ((nb[0] - 4 - total, cy - size / 2, nb[0] - 4, cy + size / 2), "left of node"),
    ]
    cands = []
    for box, where in base_cands:
        cands.append((box, where))
        cands.append(((box[0] + total + gap, box[1], box[2] + total + gap, box[3]), where + " offset+"))
        cands.append(((box[0] - total - gap, box[1], box[2] - total - gap, box[3]), where + " offset-"))
    for box, where in cands:
        in_vb = (box[0] >= vb[0] and box[1] >= vb[1] and box[2] <= vb[0] + vb[2] and box[3] <= vb[1] + vb[3])
        if in_vb and _free_of_txt(box) and _free_of_occ(box):
            return box, "outside node (%s)" % where
    # Final fallback clamped to viewBox, nudged past any overlapping occupied box
    y1 = nb[1] - 4
    y0 = max(vb[1] + 2, y1 - size)
    x0 = max(vb[0] + 2, min(cx - total / 2, vb[0] + vb[2] - total - 2))
    cand = (x0, y0, x0 + total, y0 + max(12.0, y1 - y0))
    for ob in occ:
        if _boxes_overlap(cand, ob, 0.5):
            nx0 = ob[2] + gap
            if nx0 + total <= vb[0] + vb[2] - 2:
                cand = (nx0, cand[1], nx0 + total, cand[3])
    return cand, "outside node (clamped to viewBox)"


def _local_placeholder_box(el):
    """Return local (x0, y0, x1, y1) of a placeholder element before its own transform."""
    tag = ln(el.tag)
    if tag == "rect":
        x, y = num(el.get("x"), 0.0), num(el.get("y"), 0.0)
        w, h = num(el.get("width"), 0.0), num(el.get("height"), 0.0)
        if w > 0 and h > 0:
            return (x, y, x + w, y + h)
    elif tag == "circle":
        cx, cy, r = num(el.get("cx"), 0.0), num(el.get("cy"), 0.0), num(el.get("r"), 0.0)
        if r > 0:
            return (cx - r, cy - r, cx + r, cy + r)
    elif tag == "ellipse":
        cx, cy = num(el.get("cx"), 0.0), num(el.get("cy"), 0.0)
        rx, ry = num(el.get("rx"), 0.0), num(el.get("ry"), 0.0)
        if rx > 0 and ry > 0:
            return (cx - rx, cy - ry, cx + rx, cy + ry)
    return None


def make_instance(fc, asset, stem, box_global, parent, idx_in_parent, base_id, mode, target_label, index_k, count_n, replace_el=None, slot_id=None):
    """Create <g data-asset-instance> in `parent` coordinates; return element."""
    extra_tf = ""
    local_box = _local_placeholder_box(replace_el) if (replace_el is not None and replace_el.get("transform")) else None
    if local_box is not None:
        bx0, by0, bx1, by1 = local_box
        extra_tf = (replace_el.get("transform") or "").strip() + " "
    else:
        M = ctm(parent, fc.casc) if parent is not fc.root else own_root_matrix(fc)
        inv = mat_inv(M)
        corners = [
            (box_global[0], box_global[1]), (box_global[2], box_global[1]),
            (box_global[2], box_global[3]), (box_global[0], box_global[3]),
        ]
        p = apply_pts(inv, corners)
        bx0, by0 = float(min(p[:, 0])), float(min(p[:, 1]))
        bx1, by1 = float(max(p[:, 0])), float(max(p[:, 1]))
    vx, vy, vw, vh = asset.vb
    cell_w = max((bx1 - bx0) / max(count_n, 1), 1e-3)
    bw, bh = cell_w, max(by1 - by0, 1e-3)
    s = min(bw / max(vw, 1e-3), bh / max(vh, 1e-3))
    cx0 = bx0 + index_k * cell_w
    tx = cx0 + (bw - vw * s) / 2 - vx * s
    ty = by0 + (bh - vh * s) / 2 - vy * s
    iid = _choose_unique_prefix(fc, asset, base_id)
    tf = "%stranslate(%s %s) scale(%s)" % (extra_tf, ("%.4g" % tx), ("%.4g" % ty), ("%.5g" % s))
    attrs = OrderedDict([
        ("id", iid), ("data-asset", stem), ("data-asset-instance", "1"), ("data-asset-mode", mode),
        ("data-asset-target", str(target_label)), ("data-slot-id", str(slot_id or target_label)),
        ("data-scale", "%.4g" % s), ("transform", tf),
    ])
    g = mk(fc.root, "g", attrs)
    for k in prefixed_children(asset, iid + "__"):
        g.append(k)
    return g, {"id": iid, "bbox": [round(v, 2) for v in (bx0 + index_k * cell_w, by0, bx0 + index_k * cell_w + bw, by1)], "scale": round(s, 4)}


def own_root_matrix(fc):
    return IDENT


def ensure_symbol(fc, asset, stem):
    defs = get_defs(fc.root)
    base_sid = "sym_%s" % re.sub(r"[^A-Za-z0-9_-]", "_", stem)
    for c in defs:
        if is_el(c) and ln(c.tag) == "symbol" and c.get("data-asset") == stem:
            return c.get("id")
    sid = _choose_unique_prefix(fc, asset, base_sid)
    vx, vy, vw, vh = asset.vb
    sym = mk(fc.root, "symbol", OrderedDict([("id", sid), ("viewBox", "%g %g %g %g" % (vx, vy, vw, vh)),
                                             ("preserveAspectRatio", "xMidYMid meet"), ("data-asset", stem)]))
    for k in prefixed_children(asset, sid + "__"):
        sym.append(k)
    defs.append(sym)
    return sid


def run(figs, assets, bindings, overrides=None):
    """figs: [dict(name, root)]; assets: OrderedDict stem->Asset; bindings from parse_assets_map.
    Mutates fig roots.  Returns report."""
    rep = {"bindings": [], "expected_vs_actual": [], "warnings": [], "symbols": {}, "unknown_assets": []}
    ctxs = []
    for f in figs:
        f["overrides"] = overrides
        ctxs.append(FigCtx(f))
    stems = {norm(s): s for s in assets}
    # implicit bindings from placeholders carrying data-asset
    explicit_keys = {(b["target"], b["asset"]) for b in bindings}
    bl = list(bindings)
    for fc in ctxs:
        for p in fc.sc.placeholders:
            a = p.get("data-asset")
            if a and norm(a) in stems and (p.get("id"), stems[norm(a)]) not in explicit_keys:
                bl.append({"target": p.get("id") or None, "asset": stems[norm(a)], "count": 1,
                           "figure": fc.f["name"], "implicit": True, "_ph": p})
    for b in bl:
        a = b["asset"]
        if a not in assets and norm(a) in stems:
            a = stems[norm(a)]
        if a not in assets:
            rep["unknown_assets"].append(a)
            rep["bindings"].append({"target": b["target"], "asset": a, "expected": b["count"] or 1, "actual": 0,
                                    "status": "FAIL asset file not found", "figure": b.get("figure")})
            continue
        want_figs = [fc for fc in ctxs if not b.get("figure") or norm(stem_of(b["figure"])) == norm(stem_of(fc.f["name"]))]
        if b.get("implicit") and b.get("_ph") is not None:
            if not any(b["_ph"] in list(walk(fc.root)) for fc in want_figs):
                continue
        exp_n = b["count"] if b["count"] is not None else 1
        resolved_any = False
        total_actual = 0
        for fc in want_figs:
            tgt = None
            if b.get("_ph") is not None and b["_ph"] in list(walk(fc.root)):
                p = b["_ph"]
                tgt = {"kind": "placeholder", "placeholder": p, "node": None, "box": elem_bbox(p, fc.casc), "label": p.get("id") or "placeholder"}
            elif b["target"] is not None:
                tgt = resolve_target(fc, b["target"])
            else:
                phs = [p for p in fc.sc.placeholders if norm(p.get("data-asset") or "") == norm(a)]
                if phs:
                    tgt = {"kind": "placeholder", "placeholder": phs[0], "node": None, "box": elem_bbox(phs[0], fc.casc), "label": phs[0].get("id") or "placeholder"}
            if tgt is None or tgt.get("box") is None:
                continue
            resolved_any = True
            key = "%s|%s" % (b["target"], a)
            existing = [i for i in fc.root.iter() if is_el(i) and i.get("data-asset-instance") and i.get("data-asset") == a
                        and (i.get("data-asset-target") == str(tgt["label"]) or i.get("data-slot-id") == str(tgt.get("slot_id") or tgt["label"]))]
            actual_here = len(existing)
            slot_id = tgt.get("slot_id") or tgt["label"]
            if actual_here != exp_n:
                sym = ensure_symbol(fc, assets[a], a)
                rep["symbols"].setdefault(fc.f["name"], {})[a] = sym
                pm = parent_map(fc.root)
                # Reconcile count change (shrink or grow) by rebuilding this asset's instances in its slot
                if actual_here > 0:
                    eb = bbox_union([elem_bbox(i, fc.casc) for i in existing]) or tgt["box"]
                    parent = pm.get(existing[0])
                    parent = parent if parent is not None else fc.root
                    pos = list(parent).index(existing[0])
                    mode = existing[0].get("data-asset-mode") or "add"
                    for old_el in existing:
                        op = pm.get(old_el)
                        if op is not None:
                            op.remove(old_el)
                    pos = min(pos, len(list(parent)))
                    box, note = eb, "reconciled %d->%d" % (actual_here, exp_n)
                    ph = None
                else:
                    ph = tgt.get("placeholder")
                    if ph is None and tgt["kind"] == "node":
                        ph = placeholder_inside(fc, tgt["box"])
                    if ph is not None:
                        mode = "replace"
                        box = elem_bbox(ph, fc.casc)
                        parent = fc.casc.parents.get(ph)
                        parent = parent if parent is not None else fc.root
                        pos = list(parent).index(ph)
                        note = "replaced placeholder %s" % (ph.get("id") or ln(ph.tag))
                    elif tgt["kind"] == "instance":
                        mode = "replace"
                        box = tgt["box"]
                        ie = tgt["instance_el"]
                        parent = pm.get(ie)
                        parent = parent if parent is not None else fc.root
                        pos = list(parent).index(ie) + 1
                        note = "alongside existing instance"
                    else:
                        mode = "add"
                        box, note = free_slot(fc, tgt, exp_n)
                        nodeel = tgt["node"].el if tgt.get("node") is not None else tgt["text"].el
                        _p = fc.casc.parents.get(nodeel)
                        parent = _p if _p is not None else fc.root
                        pos = len(list(parent))
                base = "asset_%s" % re.sub(r"[^A-Za-z0-9_-]", "_", a)
                ids = []
                new_els = []
                for k in range(exp_n):
                    g, info = make_instance(fc, assets[a], a, box, parent, pos, base, mode, tgt["label"], k, exp_n, replace_el=ph, slot_id=slot_id)
                    new_els.append(g)
                    ids.append(info)
                if ph is not None and mode == "replace":
                    parent.remove(ph)
                    if ph in fc.sc.placeholders:
                        fc.sc.placeholders.remove(ph)
                    pos = min(pos, len(list(parent)))
                for j, g in enumerate(new_els):
                    parent.insert(pos + j, g)
                if box is not None and exp_n > 0:
                    fc.occupied_boxes.append(tuple(box))
                actual_here = len(new_els)
                rep["bindings"].append({"figure": fc.f["name"], "target": b["target"], "resolved_label": tgt["label"],
                                        "asset": a, "symbol": "#" + sym, "expected": exp_n, "actual": actual_here,
                                        "mode": mode, "placement": note, "instances": ids, "placements": ids,
                                        "status": "OK" if actual_here == exp_n else "FAIL count mismatch"})
            else:
                sym = ensure_symbol(fc, assets[a], a)
                rep["symbols"].setdefault(fc.f["name"], {})[a] = sym
                ids = [{"id": i.get("id"), "bbox": [round(v, 2) for v in (elem_bbox(i, fc.casc) or (0, 0, 0, 0))]} for i in existing]
                rep["bindings"].append({"figure": fc.f["name"], "target": b["target"], "resolved_label": tgt["label"],
                                        "asset": a, "symbol": "#" + sym, "expected": exp_n, "actual": actual_here, "mode": "existing",
                                        "instances": ids, "placements": ids,
                                        "status": "OK (already present)"})
            total_actual += actual_here
        if not resolved_any:
            rep["bindings"].append({"figure": b.get("figure"), "target": b["target"], "asset": a, "expected": exp_n,
                                    "actual": 0, "status": "FAIL target not found in any figure"})
            rep["warnings"].append("binding target %r for asset %s not found; check node labels / use data-asset placeholders" % (b["target"], a))
    # expected vs actual per asset per figure
    for fc in ctxs:
        inst = Counter(i.get("data-asset") for i in fc.root.iter() if is_el(i) and i.get("data-asset-instance"))
        exp = Counter()
        for r in rep["bindings"]:
            if r.get("figure") == fc.f["name"] and r.get("status", "").startswith(("OK", "FAIL count", "WARN")):
                exp[r["asset"]] += r["expected"]
        for a in sorted(set(inst) | set(exp)):
            rep["expected_vs_actual"].append({"figure": fc.f["name"], "asset": a, "expected": exp.get(a, 0), "actual": inst.get(a, 0),
                                              "ok": exp.get(a, 0) == inst.get(a, 0)})
    rep["ok"] = all(r["ok"] for r in rep["expected_vs_actual"]) and not any(str(b["status"]).startswith("FAIL") for b in rep["bindings"])
    return rep


def print_report(rep):
    log("-- asset bindings (expected vs actual) --")
    rows = [(b.get("figure"), b.get("target"), b.get("asset"), b.get("expected"), b.get("actual"), b.get("mode", ""), b.get("status"), b.get("placement", "")) for b in rep["bindings"]]
    log(table(rows, ["figure", "target", "asset", "exp", "act", "mode", "status", "placement"]) if rows else "(no bindings)")
    for w in rep["warnings"]:
        log("WARN", w)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case")
    ap.add_argument("--series-dir")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--assets-map")
    a = ap.parse_args(argv)
    found = discover_inputs(a.input_dir, a.case, a.out_dir)
    paths = sorted(glob.glob(os.path.join(a.series_dir, "*.svg")), key=natural_key) if a.series_dir else found["series"]
    assets, errs = load_assets(found["assets"])
    amp = a.assets_map or found["assets_map"]
    raw = read_json(amp) if amp and os.path.isfile(amp) else {}
    bindings = parse_assets_map(raw, list(assets), [os.path.splitext(os.path.basename(p))[0] for p in paths])
    figs = []
    for p in paths:
        try:
            figs.append({"name": os.path.basename(p), "root": load_svg(p)})
        except Exception as ex:
            log("SKIP %s: %s" % (p, ex))
    rep = run(figs, assets, bindings)
    for f in figs:
        save_svg(f["root"], os.path.join(a.out_dir, f["name"]))
    print_report(rep)
    jdump(rep, os.path.join(a.out_dir, "reports", "assets_report.json"))
    return 0 if rep["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
