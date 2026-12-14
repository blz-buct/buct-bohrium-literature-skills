"""Geometry/semantics based role classification of SVG leaf elements."""
import re
from collections import Counter

from common import ln, is_el, walk, get_local, text_of, color_value_kind
from geom import (shape_points, elem_bbox, viewbox, area, contains, font_size_of, apply_pts, ctm)

SKIP = {"style", "title", "desc", "metadata", "clipPath", "mask", "pattern", "linearGradient",
        "radialGradient", "filter", "script"}
SHAPES = {"rect", "circle", "ellipse", "polygon", "polyline", "path", "line"}
ROLES = ("bg", "panel", "node", "badge", "connector", "arrowhead", "text", "marker", "asset",
         "placeholder", "other")
HINTS = [
    (re.compile(r"(^|[-_ ])(arrow|edge|link|connector|flow|conn)s?($|[-_ 0-9])", re.I), "connector", SHAPES),
    (re.compile(r"(^|[-_ ])(bg|background|canvas|backdrop)($|[-_ 0-9])", re.I), "bg", {"rect"}),
    (re.compile(r"(^|[-_ ])(badge|marker-num|step-num|number)($|[-_ 0-9])", re.I), "badge", SHAPES),
    (re.compile(r"(^|[-_ ])(node|box|stage|card|step|block|process|phase)s?($|[-_ 0-9])", re.I), "node",
     {"rect", "circle", "ellipse", "polygon", "path"}),
]


def buckets(role):
    return {
        "bg": ("bg", "line"), "panel": ("bg", "line"), "node": ("node_fill", "node_stroke"),
        "badge": ("node_fill", "node_stroke"), "connector": ("line", "line"), "arrowhead": ("line", "line"),
        "marker": ("line", "line"), "text": ("text", "text"), "asset": ("asset_fill", "asset_stroke"),
        "placeholder": ("asset_fill", "asset_stroke"), "other": ("other", "other"),
    }.get(role, ("other", "other"))


class Leaf:
    def __init__(self, el, role, bbox=None, group=None):
        self.el, self.role, self.bbox, self.group = el, role, bbox, group
        self.tag = ln(el.tag)
        self.level = None  # text: title/label/caption
        self.fs = None

    @property
    def id(self):
        return self.el.get("id") or ""

    label = ""


def is_instance(e):
    return e.get("data-asset-instance") is not None


def is_placeholder(e):
    t = ln(e.tag)
    if t not in ("g", "use", "rect", "circle"):
        return False
    if e.get("data-asset") is not None and not is_instance(e):
        return True
    if e.get("data-placeholder") is not None:
        return True
    if t == "g" and e.get("data-asset") is None and e.get("data-stage") is None:
        s = " ".join([e.get("id") or "", e.get("class") or ""])
        if re.search(r"(^|[-_ ])(placeholder|icon|slot|pictogram)($|[-_ 0-9])", s, re.I):
            return True
    return False


def hint_role(e, casc, t):
    toks = [e.get("id") or "", e.get("class") or ""]
    p = casc.parents.get(e)
    if p is not None and ln(p.tag) == "g":
        toks += [p.get("class") or ""]
    s = " ".join(toks).strip()
    if not s:
        return None
    for rx, role, tags in HINTS:
        if t in tags and rx.search(s):
            return role
    return None


class Scan:
    def __init__(self):
        self.leaves, self.placeholders, self.instances, self.canvas = [], [], [], None

    def by_role(self, *roles):
        return [l for l in self.leaves if l.role in roles]


def _closed_like(e, casc):
    t = ln(e.tag)
    if t in ("rect", "circle", "ellipse", "polygon"):
        return True
    if t == "line":
        return False
    fill = casc.computed_color(e, "fill", "#000000")
    if t == "path":
        subs = shape_points(e)
        if subs and subs[-1][1]:
            return True
        return fill != "none"
    if t == "polyline":
        return fill != "none"
    return False


def scan(root, casc, overrides=None):
    overrides = overrides or {}
    sc = Scan()
    sc.canvas = viewbox(root)
    idx = {e: i for i, e in enumerate(walk(root))}
    sc.index = idx

    def add_leaf(e, role, group=None):
        bb = elem_bbox(e, casc)
        l = Leaf(e, role, bb, group)
        l.label = e.get("id") or "%s@%d" % (ln(e.tag), idx.get(e, -1))
        sc.leaves.append(l)
        return l

    def rec(e, state):
        t = ln(e.tag)
        if t in SKIP:
            return
        group = state.get("group")
        if t == "defs":
            for c in e:
                if not is_el(c):
                    continue
                ct = ln(c.tag)
                if ct == "marker":
                    for d in walk(c):
                        if ln(d.tag) in SHAPES:
                            add_leaf(d, "marker")
                elif ct == "symbol" and c.get("data-asset") is not None:
                    for d in walk(c):
                        if ln(d.tag) in SHAPES or ln(d.tag) == "text":
                            add_leaf(d, "asset", c)
            return
        if t in ("marker", "symbol"):
            return
        if is_instance(e):
            sc.instances.append(e)
            state = dict(state, group=e, role="asset")
        elif group is None and is_placeholder(e):
            sc.placeholders.append(e)
            state = dict(state, group=e, role="placeholder")
        if t in SHAPES or t == "text":
            if state.get("role"):
                add_leaf(e, state["role"], state.get("group"))
            elif t == "text":
                l = add_leaf(e, "text")
                l.fs = font_size_of(e, casc)
            else:
                ov = overrides.get(e.get("id")) or overrides.get("@%d" % idx.get(e, -1))
                l = add_leaf(e, ov or "shape")
                l._explicit = bool(ov)
        for c in e:
            if is_el(c):
                rec(c, state)
    rec(root, {})
    # shapes -> roles
    cw, ch = sc.canvas[2], sc.canvas[3]
    shapes = [l for l in sc.leaves if l.role == "shape"]
    for l in shapes:
        e = l.el
        if getattr(l, "_explicit", False):
            continue
        t = l.tag
        bb = l.bbox
        if bb is None:
            l.role = "other"
            continue
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        hr = hint_role(e, casc, t)
        closed = _closed_like(e, casc)
        if t == "line" or (t in ("polyline", "path") and not closed):
            l.role = "connector"
        elif e.get("marker-end") or e.get("marker-start") or get_local(e, "marker-end"):
            l.role = "connector"
        elif hr:
            l.role = hr
        elif w >= 0.9 * cw and h >= 0.9 * ch:
            l.role = "bg"
        elif min(w, h) <= 2.5 and max(w, h) >= 12:
            l.role = "connector"
        elif max(w, h) <= 16 or w * h < 220:
            npts = 0
            for pts, _ in shape_points(e):
                npts = max(npts, len(pts))
            l.role = "arrowhead" if (t == "polygon" and npts == 3) or (t == "path" and npts <= 4) else "badge"
        else:
            l.role = "node"
    nodes = [l for l in sc.leaves if l.role in ("node", "bg", "panel", "badge", "connector", "arrowhead", "text")]
    for l in sc.leaves:
        if l.role == "node" and l.bbox and area(l.bbox) >= 0.12 * cw * ch and not getattr(l, "_explicit", False):
            inner = [o for o in nodes if o is not l and o.bbox and o.role in ("node", "badge", "text")
                     and contains(l.bbox, o.bbox, 1.0)]
            if len(inner) >= 3 and sum(1 for o in inner if o.role == "node") >= 2:
                l.role = "panel"
    # text levels
    texts = [l for l in sc.leaves if l.role == "text" and text_of(l.el)]
    sizes = [round(l.fs, 1) for l in texts]
    if sizes:
        cnt = Counter(sizes)
        top = max(cnt.values())
        label = min(s for s, c in cnt.items() if c == top)
        for l in texts:
            toks = (l.el.get("id") or "") + " " + (l.el.get("class") or "")
            if re.search(r"title|heading|headline", toks, re.I) or l.fs >= 1.25 * label:
                l.level = "title"
            elif re.search(r"caption|footnote|note|legend", toks, re.I) or l.fs <= 0.85 * label:
                l.level = "caption"
            else:
                l.level = "label"
        sc.label_size = label
    return sc


def logical_nodes(sc):
    """Logical node list: node/badge shapes + one per placeholder + one per unique replace-mode slot."""
    out = [l.el for l in sc.leaves if l.role in ("node", "badge")]
    out += list(sc.placeholders)
    seen_slots = set()
    for i in sc.instances:
        if i.get("data-asset-mode") == "replace":
            slot = i.get("data-slot-id") or i.get("data-asset-target") or i.get("id")
            if slot not in seen_slots:
                seen_slots.add(slot)
                out.append(i)
    return out


def edges(sc):
    return [l.el for l in sc.leaves if l.role == "connector"]
