"""Style IR: tolerant style.json parsing, inference of missing fields, colour mapper."""
import copy
import re
import statistics
from collections import Counter, OrderedDict

from common import (norm_hex, parse_color, is_neutral, lightness, hue_dist, color_value_kind, ln, url_id,
                    delta_e, contrast_ratio, text_of, walk, get_local)
from geom import num
import roles as R_

CONN = {"connector", "connectors", "arrow", "arrows", "edge", "edges", "link", "links", "flow", "line", "lines",
        "arrowhead", "connection", "connections"}
TEXTT = {"text", "label", "labels", "font", "foreground", "fg", "ink", "caption", "title", "heading", "subtitle",
         "body", "typography"}
BGT = {"background", "bg", "canvas", "paper", "page"}
NODET = {"node", "nodes", "box", "boxes", "card", "cards", "stage", "stages", "block", "process", "shape",
         "shapes", "container", "rect", "surface", "panel", "badge", "step", "steps"}
STROKET = {"stroke", "border", "outline"}


def tokens_of(path):
    toks = []
    for p in path:
        p = str(p)
        p = re.sub(r"([a-z])([A-Z])", r"\1_\2", p)
        toks += [t.lower() for t in re.split(r"[^A-Za-z0-9]+", p) if t]
    return toks


def color_role(toks):
    T = set(toks)
    if T & CONN:
        return "connector"
    if T & TEXTT:
        return "title" if T & {"title", "heading"} else "text"
    if T & BGT:
        return "background"
    if T & NODET:
        return "node_stroke" if T & STROKET else "node_fill"
    if T & STROKET:
        return "node_stroke"
    if "fill" in T:
        return "node_fill"
    if T & {"accent", "highlight", "emphasis"}:
        return "accent"
    return None


def normalize_family(s):
    if isinstance(s, (list, tuple)):
        s = ", ".join(str(x) for x in s)
    parts = [p.strip().strip("'\"").strip() for p in re.split(r",", str(s)) if p.strip().strip("'\"").strip()]
    out = []
    for p in parts:
        if re.search(r"[\s]", p) and p.lower() not in ("sans-serif", "serif", "monospace"):
            out.append("'%s'" % p)
        else:
            out.append(p)
    return ", ".join(out)


def family_key(s):
    return normalize_family(s).replace("'", "").lower() if s else ""


def _resolve_alias(v, root, depth=0):
    if isinstance(v, str) and depth < 8:
        m = re.fullmatch(r"\{([^{}]+)\}", v.strip())
        if m:
            cur = root
            for k in m.group(1).split("."):
                if isinstance(cur, dict):
                    cur = cur.get(k, cur.get("$" + k))
                else:
                    cur = None
                    break
            if isinstance(cur, dict):
                cur = cur.get("$value", cur.get("value"))
            if cur is not None:
                return _resolve_alias(cur, root, depth + 1)
    return v


def empty_ir():
    return OrderedDict([
        ("version", "1.0"), ("source", None), ("palette", OrderedDict()), ("roles", OrderedDict()),
        ("categorical", []), ("stroke", OrderedDict()), ("typography", OrderedDict()),
        ("shape", OrderedDict()), ("marker", OrderedDict()), ("color_map", OrderedDict()),
        ("role_overrides", OrderedDict()), ("extra", OrderedDict()), ("explicit", []),
        ("inferred_fields", []), ("reference", None), ("terms", []),
    ])


def parse_style(raw, source=None):
    ir = empty_ir()
    ir["source"] = source
    cands = {}
    flat = []

    def handle_colormap(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                v = _resolve_alias(v.get("$value", v.get("value")) if isinstance(v, dict) else v, raw)
                a, b = norm_hex(k), norm_hex(v) if isinstance(v, str) else None
                if a and b:
                    ir["color_map"][a] = b
        elif isinstance(obj, list):
            for it in obj:
                if isinstance(it, dict):
                    a = next((norm_hex(it[k]) for k in ("from", "old", "source", "src") if k in it and isinstance(it[k], str)), None)
                    b = next((norm_hex(it[k]) for k in ("to", "new", "target", "dst") if k in it and isinstance(it[k], str)), None)
                    if a and b:
                        ir["color_map"][a] = b

    def rec(obj, path):
        key = str(path[-1]).lower() if path else ""
        if re.search(r"color_?map|colour_?map|recolor|remap|color_?mapping|replace_?colors", key):
            handle_colormap(obj)
            return
        if re.search(r"role_?overrides?|element_?roles|id_?roles", key) and isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str):
                    ir["role_overrides"][k] = v
            return
        if key in ("reference", "reference_svg", "reference_figure", "canonical", "canonical_figure") and isinstance(obj, str):
            ir["reference"] = obj
            return
        if isinstance(obj, dict):
            if "$value" in obj or ("value" in obj and not any(isinstance(v, (dict, list)) for k, v in obj.items() if k != "value")):
                flat.append((path, _resolve_alias(obj.get("$value", obj.get("value")), raw)))
                return
            for k, v in obj.items():
                if str(k).startswith("$"):
                    continue
                rec(v, path + [k])
        elif isinstance(obj, list):
            if obj and all(isinstance(x, dict) for x in obj):
                for i, it in enumerate(obj):
                    nm = next((it[k] for k in ("name", "role", "id", "key", "label") if isinstance(it.get(k), str)), None)
                    val = next((it[k] for k in ("hex", "value", "color", "colour", "rgb") if k in it), None)
                    if nm is not None and val is not None:
                        flat.append((path + [nm], _resolve_alias(val, raw)))
                    else:
                        rec(it, path + [i])
            elif obj and all(isinstance(x, str) for x in obj) and any(t in ("font", "family", "fonts", "typeface", "fontfamily") for t in tokens_of(path)):
                flat.append((path, ", ".join(obj)))
            else:
                for i, it in enumerate(obj):
                    rec(it, path + [i])
        else:
            flat.append((path, _resolve_alias(obj, raw)))
    rec(raw, [])
    explicit = set()
    palette_list = []
    explicit_cat = []
    for path, val in flat:
        toks = tokens_of([p for p in path if not isinstance(p, int)])
        T = set(toks)
        name = ".".join(str(p) for p in path)
        if isinstance(val, bool) or val is None:
            ir["extra"][name] = val
            continue
        if isinstance(val, str) and color_value_kind(val) == "color" and not re.fullmatch(r"\d+", val.strip()):
            h = norm_hex(val)
            ir["palette"][name] = h
            palette_list.append((name, h))
            if T & {"categorical", "categories", "category"}:
                if h not in explicit_cat:
                    explicit_cat.append(h)
                continue
            r = color_role(toks)
            if r:
                cands.setdefault(r, []).append(h)
            if T & {"primary"}:
                ir["roles"].setdefault("_primary", h)
            continue
        sval = str(val)
        if isinstance(val, str) and (T & {"family", "fontfamily", "typeface", "fonts"} or (T & {"font"} and not T & {"size", "weight", "style"} and not re.fullmatch(r"[\d.]+(px|pt)?", sval.strip()))):
            ir["typography"]["family"] = normalize_family(val)
            explicit.add("typography.family")
            continue
        isnum = isinstance(val, (int, float)) or re.fullmatch(r"\s*[-+]?[\d.]+\s*(px|pt)?\s*", sval or "")
        lvl = "title" if T & {"title", "heading", "headline"} else ("caption" if T & {"caption", "footnote", "note", "small"} else "label")
        if T & {"radius", "rounded", "corner", "corners", "rx", "round", "roundness"} and isnum:
            ir["shape"]["corner_radius"] = num(val)
            explicit.add("shape.corner_radius")
        elif T & {"dash", "dasharray", "dashed"}:
            ir["stroke"]["connector_dash"] = sval
            explicit.add("stroke.connector_dash")
        elif T & {"linecap", "cap", "caps"}:
            ir["stroke"]["linecap"] = sval
            explicit.add("stroke.linecap")
        elif T & {"linejoin", "join", "joins"}:
            ir["stroke"]["linejoin"] = sval
            explicit.add("stroke.linejoin")
        elif "weight" in T and (T & {"font", "title", "label", "caption", "heading", "body", "text"} or "fontweight" in T):
            ir["typography"][lvl + "_weight"] = sval
            explicit.add("typography." + lvl + "_weight")
        elif "weight" in toks and isnum is None and False:
            pass
        elif (T & {"size", "fontsize"}) and (T & {"font", "title", "label", "caption", "subtitle", "heading", "body", "text", "footnote", "note", "base", "fontsize", "headline"}) and isnum:
            k = {"title": "title_size", "caption": "caption_size", "label": "label_size"}[lvl]
            if "subtitle" in T:
                k = "label_size"
            ir["typography"][k] = num(val)
            explicit.add("typography." + k)
        elif ("size" in T or "fontsize" in T) and T & {"font", "typography"} and isnum:
            ir["typography"]["label_size"] = num(val)
            explicit.add("typography.label_size")
        elif T & {"markersize", "arrowsize", "arrowhead"} and isnum:
            ir["marker"]["size"] = num(val)
            explicit.add("marker.size")
        elif (T & {"width", "thickness", "linewidth", "strokewidth"} or ("weight" in T and T & STROKET)) and isnum:
            k = "connector_width" if T & CONN else ("node_width" if T & NODET else "width")
            ir["stroke"][k] = num(val)
            explicit.add("stroke." + k)
        elif "style" in T and "font" in T:
            ir["typography"]["style"] = sval
        else:
            ir["extra"][name] = val
    # roles from candidates (first match wins)
    for r in ("background", "node_fill", "node_stroke", "connector", "text", "title", "accent"):
        if cands.get(r):
            ir["roles"][r] = cands[r][0]
            explicit.add("roles." + r)
    prim = ir["roles"].pop("_primary", None)
    # categorical (preserve explicitly declared category color list without pooling primary/accent roles)
    if explicit_cat:
        ir["categorical"] = explicit_cat
        explicit.add("categorical")
    else:
        chrom = []
        named = [(n, h) for n, h in palette_list if not is_neutral(h)]
        def prio(nh):
            t = set(tokens_of(nh[0].split(".")))
            return 0 if "primary" in t else 1 if "secondary" in t else 2 if "tertiary" in t else 4 if t & {"accent", "highlight"} else 3
        for n, h in sorted(named, key=prio):
            if h not in chrom:
                chrom.append(h)
        ir["categorical"] = chrom
    if prim and "roles.node_fill" not in explicit and not is_neutral(prim):
        ir["roles"]["node_fill"] = prim
    ir["explicit"] = sorted(explicit)
    ir["style_keys"] = list(raw.keys()) if isinstance(raw, dict) else []
    return ir


# --------------------------------------------------------------------------- usage + inference
def leaf_colors(l, casc):
    """-> [(prop, old_hex_or_special, bucket)] for a leaf."""
    fb, sb = R_.buckets(l.role)
    out = []
    for prop, b in (("fill", fb), ("stroke", sb)):
        if l.role == "text" and prop == "stroke":
            continue
        v = casc.computed_color(l.el, prop, "#000000" if prop == "fill" else "none")
        out.append((prop, v, b))
    return out


def collect_usage(figs):
    """figs: [dict(scan, casc, name)] -> (Counter[(old,bucket)], per_fig{name: {bucket: [old...]}}, grad_bucket{(fig,id)})"""
    cnt = Counter()
    per = {}
    for f in figs:
        d = {}
        for l in f["scan"].leaves:
            for prop, old, b in leaf_colors(l, f["casc"]):
                if old and old.startswith("#"):
                    cnt[(old, b)] += 1
                    d.setdefault(b, []).append(old)
        per[f["name"]] = d
    return cnt, per


def _mode(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    c = Counter(vals)
    top = max(c.values())
    return sorted([v for v, n in c.items() if n == top], key=str)[0]


def _median(vals):
    vals = sorted(v for v in vals if v is not None)
    return statistics.median(vals) if vals else None


def complete_roles(ir):
    """Fill derived roles from palette (flags inferred ones)."""
    R = ir["roles"]
    pal = list(dict.fromkeys(ir["palette"].values()))
    neutrals = sorted([h for h in pal if is_neutral(h)], key=lightness)
    inf = ir["inferred_fields"]

    def setr(k, v, why):
        if k not in R:
            R[k] = v
            inf.append("roles.%s(%s)" % (k, why))
    dark = [h for h in neutrals if lightness(h) < 55]
    setr("text", dark[0] if dark else (sorted(pal, key=lightness)[0] if pal and lightness(sorted(pal, key=lightness)[0]) < 45 else "#000000"), "from palette")
    light = [h for h in neutrals if lightness(h) > 88]
    setr("background", light[-1] if light else "#ffffff", "from palette" if light else "default white")
    setr("surface", light[-1] if light else R["background"], "from palette")
    cat = ir["categorical"]
    setr("node_fill", cat[0] if cat else R["surface"], "first chromatic")
    setr("node_stroke", R["text"], "text colour")
    mid = [h for h in neutrals if 35 <= lightness(h) <= 75]
    setr("connector", mid[0] if mid else R["text"], "mid neutral")
    setr("title", R["text"], "text colour")
    setr("text_on_dark", R["background"] if lightness(R["background"]) > 80 else "#ffffff", "light")
    return ir


def infer_ir(ir, figs):
    """Fill gaps (palette/typography/stroke/shape) from series statistics. Mutates & returns ir."""
    inf = ir["inferred_fields"]
    ref = next((f for f in figs if f["name"] == ir.get("reference") or f["name"].rsplit(".", 1)[0] == ir.get("reference")), figs[0] if figs else None)
    # palette
    if not ir["palette"] and ref:
        cnt = {}
        for l in ref["scan"].leaves:
            for prop, old, b in leaf_colors(l, ref["casc"]):
                if old and old.startswith("#"):
                    cnt.setdefault(b, Counter())[old] += 1
        def top(bk, chromatic=None):
            c = cnt.get(bk, Counter())
            items = [(h, n) for h, n in c.most_common() if chromatic is None or (not is_neutral(h)) == chromatic]
            return items[0][0] if items else None
        pick = {"text": top("text"), "background": top("bg"), "node_fill": top("node_fill", True) or top("node_fill"),
                "node_stroke": top("node_stroke"), "connector": top("line")}
        for k, v in pick.items():
            if v:
                ir["roles"][k] = v
                ir["palette"]["inferred." + k] = v
        allc = Counter()
        for b, c in cnt.items():
            for h, n in c.items():
                if not is_neutral(h):
                    allc[h] += n
        ir["categorical"] = [h for h, _ in allc.most_common()]
        for i, h in enumerate(ir["categorical"]):
            ir["palette"]["inferred.cat%d" % i] = h
        inf.append("palette(from reference figure %s)" % ref["name"])
    complete_roles(ir)
    # typography (prefer reference figure when available; fall back to full series only if missing on reference)
    T, S = ir["typography"], ir["stroke"]

    def _collect_typo(fig_list):
        _fam = Counter()
        _sizes = {"title": [], "label": [], "caption": []}
        _weights = {"title": [], "label": [], "caption": []}
        for f in fig_list:
            for l in f["scan"].leaves:
                if l.role == "text" and l.level:
                    fv = f["casc"].computed(l.el, "font-family")
                    if fv:
                        _fam[family_key(fv)] += 1
                    _sizes[l.level].append(round(l.fs, 1))
                    _weights[l.level].append(norm_weight(f["casc"].computed(l.el, "font-weight")))
        return _fam, _sizes, _weights

    ref_list = [ref] if ref is not None else []
    rfam, rsizes, rweights = _collect_typo(ref_list)
    afam, asizes, aweights = _collect_typo(figs)

    def _pick_family(fam_cnt, src_figs):
        if not fam_cnt:
            return None
        top_k = fam_cnt.most_common(1)[0][0]
        for f in src_figs:
            for l in f["scan"].leaves:
                if l.role == "text" and family_key(f["casc"].computed(l.el, "font-family")) == top_k:
                    return normalize_family(f["casc"].computed(l.el, "font-family"))
        return normalize_family(top_k.replace(",", ", "))

    if "family" not in T:
        T["family"] = _pick_family(rfam, ref_list) or _pick_family(afam, figs) or "Arial, Helvetica, sans-serif"
        inf.append("typography.family")
    if "label_size" not in T:
        v = (_median(rsizes["label"]) or _median(rsizes["caption"]) or _median(rsizes["title"])
             or _median(asizes["label"]) or _median(asizes["caption"]) or _median(asizes["title"]) or 12.0)
        T["label_size"] = round(float(v), 1)
        inf.append("typography.label_size")
    if "title_size" not in T:
        v = _median(rsizes["title"]) or _median(asizes["title"])
        T["title_size"] = round(float(v), 1) if v and v > T["label_size"] else round(T["label_size"] * 1.35, 1)
        inf.append("typography.title_size")
    if "caption_size" not in T:
        v = _median(rsizes["caption"]) or _median(asizes["caption"])
        T["caption_size"] = round(float(v), 1) if v and v < T["label_size"] else round(T["label_size"] * 0.8, 1)
        inf.append("typography.caption_size")
    for lv in ("label", "title", "caption"):
        k = lv + "_weight"
        if k not in T:
            T[k] = _mode(rweights[lv]) or _mode(rweights["label"]) or _mode(aweights[lv]) or _mode(aweights["label"]) or "normal"
            inf.append("typography." + k)

    # strokes & shape (prefer reference figure first, then full series fallback)
    def _collect_strokes(fig_list):
        _nw, _cw, _caps, _joins, _radii = [], [], [], [], []
        for f in fig_list:
            for l in f["scan"].leaves:
                if l.role in ("node", "badge", "connector", "arrowhead"):
                    st = f["casc"].computed_color(l.el, "stroke", "none")
                    if st and st != "none":
                        w = num(f["casc"].computed(l.el, "stroke-width"), 1.0)
                        (_cw if l.role in ("connector", "arrowhead") else _nw).append(w)
                        c = f["casc"].computed(l.el, "stroke-linecap")
                        j = f["casc"].computed(l.el, "stroke-linejoin")
                        if c:
                            _caps.append(c)
                        if j:
                            _joins.append(j)
                if l.role == "node" and l.tag == "rect":
                    _radii.append(num(l.el.get("rx"), num(l.el.get("ry"), 0.0)))
        return _nw, _cw, _caps, _joins, _radii

    rnw, rcw, rcaps, rjoins, rradii = _collect_strokes(ref_list)
    anw, acw, acaps, ajoins, aradii = _collect_strokes(figs)
    gw = S.get("width")
    if "node_width" not in S:
        S["node_width"] = gw if gw is not None else (_median(rnw) or _median(rcw) or _median(anw) or _median(acw) or 1.5)
        inf.append("stroke.node_width")
    if "connector_width" not in S:
        S["connector_width"] = gw if gw is not None else (_median(rcw) or _median(acw) or S["node_width"])
        inf.append("stroke.connector_width")
    if "linecap" not in S and (rcaps or acaps):
        S["linecap"] = _mode(rcaps) or _mode(acaps)
        inf.append("stroke.linecap")
    if "linejoin" not in S and (rjoins or ajoins):
        S["linejoin"] = _mode(rjoins) or _mode(ajoins)
        inf.append("stroke.linejoin")
    if "corner_radius" not in ir["shape"]:
        r = _median(rradii)
        if r is None:
            r = _median(aradii)
        ir["shape"]["corner_radius"] = float(r) if r is not None else 0.0
        inf.append("shape.corner_radius")
    return ir


def norm_weight(w):
    if w is None:
        return "normal"
    w = str(w).strip().lower()
    return {"400": "normal", "normal": "normal", "700": "bold", "bold": "bold", "bolder": "bold"}.get(w, w)


def allowed_colors(ir):
    s = set(ir["palette"].values()) | set(ir["roles"].values()) | set(ir["color_map"].values())
    return {h for h in s if isinstance(h, str) and h.startswith("#")}


# --------------------------------------------------------------------------- colour mapper
class ColorMapper:
    def __init__(self, ir, usage, per_fig, prior_table=None, family_tol=28.0):
        self.ir = ir
        self.R = ir["roles"]
        explicit = set(ir.get("explicit") or [])
        stroke_only = {self.R.get("node_stroke"), self.R.get("connector")} - {self.R.get("node_fill"), self.R.get("accent")}
        raw_cat = list(ir.get("categorical") or [])
        # Restrict categorical fills to declared fill palette (exclude stroke-only roles unless explicitly listed as categorical)
        has_explicit_cat = any(k.startswith("categorical") or k.endswith(".categorical") for k in explicit)
        if has_explicit_cat:
            self.cat = raw_cat
        else:
            self.cat = [h for h in raw_cat if h not in stroke_only]
            if not self.cat and self.R.get("node_fill"):
                self.cat = [self.R["node_fill"]]
        self.explicit_node_fill = "roles.node_fill" in explicit
        self.has_explicit_cat = has_explicit_cat or len(self.cat) >= 2
        self.neutrals = sorted([h for h in set(ir["palette"].values()) | {self.R.get("text"), self.R.get("background"), self.R.get("surface"), self.R.get("connector")} if h and is_neutral(h)], key=lightness)
        self.table = OrderedDict()
        self.families = []  # representative hex
        self.tol = family_tol
        self.prior = prior_table or {}
        self.multi = {}
        # multi-category detection: per fig/bucket distinct hue families
        for fig, d in per_fig.items():
            for b, olds in d.items():
                fams = []
                for o in set(olds):
                    if is_neutral(o):
                        continue
                    if not any(hue_dist(o, f) <= self.tol for f in fams):
                        fams.append(o)
                if len(fams) >= 2:
                    self.multi[b] = True
        chrom = Counter()
        for (old, b), n in usage.items():
            if not is_neutral(old):
                chrom[old] += n
        for old, n in sorted(chrom.items(), key=lambda kv: (-kv[1], kv[0])):
            self._family_index(old)
        for (old, b), n in sorted(usage.items(), key=lambda kv: (kv[0][1], -kv[1], kv[0][0])):
            self.map(old, b)

    def _family_index(self, old):
        for i, f in enumerate(self.families):
            if hue_dist(old, f) <= self.tol:
                return i
        self.families.append(old)
        return len(self.families) - 1

    def _family_target(self, old):
        i = self._family_index(old)
        if self.cat:
            return self.cat[i % len(self.cat)], "family#%d" % i
        return self.R["node_fill"], "family(no categorical palette)"

    def _anchor_confirmed(self, old, b, max_de=12.0):
        """Anchor nearby chromatic source colours to an already-confirmed mapping in the same role/color_map."""
        if is_neutral(old) or b in ("bg", "text"):
            return None
        cm = self.ir.get("color_map") or {}
        best = None
        for k, v in cm.items():
            if "|" in k:
                src, kb = k.split("|", 1)
                if kb != b:
                    continue
            else:
                src = k
            if not (isinstance(src, str) and src.startswith("#")) or is_neutral(src):
                continue
            d = delta_e(old, src)
            if d <= max_de and (best is None or d < best[0]):
                best = (d, v, "style.color_map(near %.1f)" % d)
        for (src, kb), v in self.prior.items():
            if kb != b or not (isinstance(src, str) and src.startswith("#")) or is_neutral(src):
                continue
            d = delta_e(old, src)
            if d <= max_de and (best is None or d < best[0]):
                best = (d, v, "prior-config(near %.1f)" % d)
        return (best[1], best[2]) if best else None

    def _decide(self, old, b):
        R = self.R
        cm = self.ir["color_map"]
        if "%s|%s" % (old, b) in cm:
            return cm["%s|%s" % (old, b)], "style.color_map"
        if old in cm:
            return cm[old], "style.color_map"
        if (old, b) in self.prior:
            return self.prior[(old, b)], "prior-config"
        anchored = self._anchor_confirmed(old, b)
        if anchored is not None:
            return anchored
        L = lightness(old)
        if is_neutral(old):
            if b == "text":
                return (R["text"], "neutral dark text") if L < 55 else (R["text_on_dark"], "neutral light text")
            if b == "line":
                return (R["connector"], "neutral line") if L < 85 else (R["text_on_dark"], "light line")
            if b in ("node_stroke", "asset_stroke"):
                return (R["node_stroke"], "neutral stroke") if L < 85 else (R["text_on_dark"], "light stroke")
            if b == "bg":
                return (R["background"], "neutral bg") if L >= 60 else (R["text"], "dark bg")
            if L >= 88:
                return R["surface"], "light neutral fill"
            if L >= 40:
                cands = [h for h in self.neutrals if 35 <= lightness(h) <= 90]
                if cands:
                    t = min(cands, key=lambda h: abs(lightness(h) - L))
                    return t, "mid neutral->nearest palette neutral"
                return (R["surface"] if L >= 70 else R["connector"]), "mid neutral"
            return R["text"], "dark neutral fill"
        if b == "bg":
            return R["background"], "chromatic bg"
        if b == "text":
            return (R["text_on_dark"], "chromatic light text -> role") if L >= 70 else (R["text"], "chromatic text -> role")
        if b == "line" and not self.multi.get("line"):
            return R["connector"], "single-colour connectors -> role"
        if b == "node_fill":
            if self.explicit_node_fill and not self.has_explicit_cat:
                return R["node_fill"], "explicit node_fill role"
            if not self.multi.get("node_fill"):
                return R["node_fill"], "single-colour nodes -> role"
        if b in ("node_stroke", "asset_stroke"):
            if b == "node_stroke" and self.multi.get("node_stroke") and not self.multi.get("node_fill") and self.has_explicit_cat:
                return self._family_target(old)
            return R["node_stroke"], "node stroke role"
        return self._family_target(old)

    def map(self, old, b):
        k = (old, b)
        if k not in self.table:
            self.table[k] = self._decide(old, b)
        return self.table[k][0]

    def reason(self, old, b):
        self.map(old, b)
        return self.table[(old, b)][1]

    def flat_map(self):
        """old -> new for the dominant bucket (first inserted per old colour); full table in `table`."""
        out = OrderedDict()
        for (old, b), (new, why) in self.table.items():
            out.setdefault(old, new)
        return out
