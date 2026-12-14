"""Shared helpers: colours, CSS, XML I/O, cascade resolver, input discovery, JSON utils.

Pure stdlib (+ optional numpy elsewhere).  Never imports cv2 / cairosvg.
"""
import csv
import glob
import hashlib
import io
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import OrderedDict

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
VERSION = "1.0"


# ----------------------------------------------------------------------------- xml
def ln(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def is_el(e):
    return isinstance(e.tag, str)


def attr_ln(k):
    return k.rsplit("}", 1)[-1]


class SvgError(Exception):
    pass


def _register_ns(data):
    try:
        for _ev, (p, u) in ET.iterparse(io.BytesIO(data), events=("start-ns",)):
            try:
                ET.register_namespace(p, u)
            except ValueError:
                pass
    except Exception:
        pass
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)


def parse_svg_bytes(data):
    _register_ns(data)
    try:
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
        parser.feed(data)
        root = parser.close()
    except ET.ParseError as ex:
        raise SvgError("XML parse error: %s" % ex)
    if ln(root.tag) != "svg":
        raise SvgError("root element is <%s>, not <svg>" % ln(root.tag))
    return root


def load_svg(path):
    with open(path, "rb") as f:
        data = f.read()
    return parse_svg_bytes(data)


def svg_to_string(root):
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def save_svg(root, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    s = svg_to_string(root)
    ET.fromstring(s.split("\n", 1)[1].encode("utf-8"))  # must re-parse
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def ns_prefix(root):
    """'{ns}' prefix to use when creating new elements."""
    return "{%s}" % SVG_NS if root.tag.startswith("{") else ""


def mk(root, tag, attrib=None, text=None):
    e = ET.Element(ns_prefix(root) + tag, dict(attrib or {}))
    if text is not None:
        e.text = text
    return e


def walk(e):
    for x in e.iter():
        if isinstance(x.tag, str):
            yield x


def parent_map(root):
    return {c: p for p in root.iter() for c in p}


def href_of(e):
    return e.get("{%s}href" % XLINK_NS) or e.get("href")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def get_defs(root):
    for c in root:
        if is_el(c) and ln(c.tag) == "defs":
            return c
    d = mk(root, "defs")
    root.insert(0, d)
    return d


# ----------------------------------------------------------------------------- colours
_NAMED = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
    "yellow": "#ffff00", "orange": "#ffa500", "purple": "#800080", "gray": "#808080", "grey": "#808080",
    "silver": "#c0c0c0", "maroon": "#800000", "navy": "#000080", "teal": "#008080", "lime": "#00ff00",
    "aqua": "#00ffff", "cyan": "#00ffff", "magenta": "#ff00ff", "fuchsia": "#ff00ff", "olive": "#808000",
    "pink": "#ffc0cb", "brown": "#a52a2a", "gold": "#ffd700", "crimson": "#dc143c", "coral": "#ff7f50",
    "salmon": "#fa8072", "tomato": "#ff6347", "steelblue": "#4682b4", "skyblue": "#87ceeb",
    "royalblue": "#4169e1", "darkblue": "#00008b", "darkgreen": "#006400", "darkred": "#8b0000",
    "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9",
    "dimgray": "#696969", "dimgrey": "#696969", "whitesmoke": "#f5f5f5", "gainsboro": "#dcdcdc",
    "lightblue": "#add8e6", "lightgreen": "#90ee90", "indigo": "#4b0082", "violet": "#ee82ee",
    "turquoise": "#40e0d0", "tan": "#d2b48c", "beige": "#f5f5dc", "ivory": "#fffff0", "khaki": "#f0e68c",
    "orchid": "#da70d6", "plum": "#dda0dd", "slategray": "#708090", "slategrey": "#708090",
    "lightyellow": "#ffffe0", "aliceblue": "#f0f8ff", "azure": "#f0ffff", "mintcream": "#f5fffa",
    "darkorange": "#ff8c00", "firebrick": "#b22222", "seagreen": "#2e8b57", "forestgreen": "#228b22",
    "cornflowerblue": "#6495ed", "dodgerblue": "#1e90ff", "deepskyblue": "#00bfff", "midnightblue": "#191970",
}
_SPECIAL = {"none", "transparent", "inherit", "currentcolor", "context-fill", "context-stroke",
            "initial", "unset", "revert", "auto"}


def _named(name):
    if name in _NAMED:
        return _NAMED[name]
    try:  # optional full CSS4 table
        from matplotlib.colors import CSS4_COLORS
        return CSS4_COLORS.get(name)
    except Exception:
        return None


def _num_pct(tok):
    tok = tok.strip()
    if tok.endswith("%"):
        return float(tok[:-1]) * 255.0 / 100.0
    return float(tok)


def parse_color(s):
    """-> (r,g,b,a) with r,g,b in 0..255 ints and a in 0..1, or None if not a plain colour."""
    if s is None:
        return None
    s = str(s).strip().lower()
    if not s or s in _SPECIAL or s.startswith(("url(", "var(")):
        return None
    try:
        if s.startswith("#"):
            h = s[1:]
            if len(h) in (3, 4):
                h = "".join(c * 2 for c in h)
            if len(h) == 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
            if len(h) == 8:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16) / 255.0)
            return None
        m = re.match(r"^rgba?\(([^)]*)\)$", s)
        if m:
            parts = [p for p in re.split(r"[\s,/]+", m.group(1).strip()) if p]
            if len(parts) < 3:
                return None
            r, g, b = [max(0, min(255, int(round(_num_pct(p))))) for p in parts[:3]]
            a = 1.0
            if len(parts) > 3:
                a = float(parts[3][:-1]) / 100 if parts[3].endswith("%") else float(parts[3])
            return (r, g, b, a)
        m = re.match(r"^hsla?\(([^)]*)\)$", s)
        if m:
            parts = [p for p in re.split(r"[\s,/]+", m.group(1).strip()) if p]
            h = float(parts[0].replace("deg", "")) % 360
            sat = float(parts[1].rstrip("%")) / 100
            lig = float(parts[2].rstrip("%")) / 100
            r, g, b = hsl_to_rgb(h, sat, lig)
            a = float(parts[3]) if len(parts) > 3 else 1.0
            return (r, g, b, a)
        n = _named(s)
        if n:
            return parse_color(n)
    except (ValueError, IndexError):
        return None
    return None


def hsl_to_rgb(h, s, l):
    c = (1 - abs(2 * l - 1)) * s
    x = c * (1 - abs((h / 60.0) % 2 - 1))
    m = l - c / 2
    r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h // 60) % 6]
    return tuple(int(round((v + m) * 255)) for v in (r, g, b))


def rgb_to_hsl(r, g, b):
    r, g, b = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (1 - abs(2 * l - 1)) if 0 < l < 1 else 0.0
    if mx == r:
        h = ((g - b) / d) % 6
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return h * 60.0, s, l


def norm_hex(s):
    """Any colour string -> '#rrggbb' (alpha dropped) or None."""
    c = parse_color(s)
    if c is None:
        return None
    return "#%02x%02x%02x" % c[:3]


def hex_rgb(h):
    c = parse_color(h)
    return c[:3] if c else (0, 0, 0)


def rgb_to_lab(r, g, b):
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    R, G, B = lin(r), lin(g), lin(b)
    X = (0.4124564 * R + 0.3575761 * G + 0.1804375 * B) / 0.95047
    Y = 0.2126729 * R + 0.7151522 * G + 0.0721750 * B
    Z = (0.0193339 * R + 0.1191920 * G + 0.9503041 * B) / 1.08883

    def f(t):
        return t ** (1 / 3.0) if t > 0.008856 else 7.787 * t + 16 / 116.0
    fx, fy, fz = f(X), f(Y), f(Z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def lab_of(h):
    return rgb_to_lab(*hex_rgb(h))


def delta_e(h1, h2):
    a, b = lab_of(h1), lab_of(h2)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def lightness(h):
    return lab_of(h)[0]


def chroma(h):
    L, a, b = lab_of(h)
    return math.sqrt(a * a + b * b)


def is_neutral(h):
    """Neutral (white/black/grey incl. cool greys) gate, Lab chroma + lightness based."""
    r, g, b = hex_rgb(h)
    L, a, bb = rgb_to_lab(r, g, b)
    C = math.sqrt(a * a + bb * bb)
    _, s, _ = rgb_to_hsl(r, g, b)
    if L > 97.5 or L < 16:
        return True
    if L > 85 and s >= 0.5:
        return False
    if L < 75 and C < 18.0 and s < 0.5:
        return True
    return C < 13.0


def hue_of(h):
    return rgb_to_hsl(*hex_rgb(h))[0]


def hue_dist(h1, h2):
    d = abs(hue_of(h1) - hue_of(h2)) % 360
    return min(d, 360 - d)


def luminance(h):
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = hex_rgb(h)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(h1, h2):
    a, b = luminance(h1), luminance(h2)
    if a < b:
        a, b = b, a
    return (a + 0.05) / (b + 0.05)


def mix(h1, h2, t):
    a, b = hex_rgb(h1), hex_rgb(h2)
    return "#%02x%02x%02x" % tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def color_value_kind(v):
    """'none' | 'color' | 'url' | 'current' | 'special' | 'other'"""
    if v is None:
        return "other"
    s = str(v).strip().lower()
    if s == "none":
        return "none"
    if s == "currentcolor":
        return "current"
    if s.startswith("url("):
        return "url"
    if s in _SPECIAL or s.startswith("var("):
        return "special"
    if parse_color(s) is not None:
        return "color"
    return "other"


def url_id(v):
    m = re.search(r"url\(\s*['\"]?#([^'\")\s]+)['\"]?\s*\)", str(v))
    return m.group(1) if m else None


# ----------------------------------------------------------------------------- css
def split_top(s, sep=";"):
    out, buf, q, depth = [], [], None, 0
    for ch in s:
        if q:
            buf.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "\"'":
            q = ch
            buf.append(ch)
        elif ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == sep and depth == 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        out.append("".join(buf))
    return out


def parse_decls(s):
    """'a:b;c:d !important' -> OrderedDict prop -> (value, important)"""
    od = OrderedDict()
    for part in split_top(s or "", ";"):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        k, v = k.strip().lower(), v.strip()
        imp = False
        m = re.search(r"\s*!\s*important\s*$", v, re.I)
        if m:
            imp, v = True, v[:m.start()].strip()
        if k:
            od[k] = (v, imp)
    return od


def fmt_decls(od):
    return ";".join("%s:%s%s" % (k, v, " !important" if imp else "") for k, (v, imp) in od.items())


class Rule:
    def __init__(self, selector, decls, order):
        self.selector = selector.strip()
        self.decls = decls
        self.order = order
        self.parsed = parse_selector(self.selector)  # None if unsupported
        self.spec = specificity(self.parsed) if self.parsed else (0, 0, 0)


def parse_stylesheet(text):
    """-> (rules: [Rule], kept: str)  kept = at-rules we do not interpret (verbatim)."""
    text = re.sub(r"/\*.*?\*/", "", text or "", flags=re.S)
    text = text.replace("<![CDATA[", "").replace("]]>", "")
    rules, kept, i, n, order = [], [], 0, len(text), 0
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        j_brace = text.find("{", i)
        j_semi = text.find(";", i)
        if text[i] == "@" and j_semi != -1 and (j_brace == -1 or j_semi < j_brace):
            kept.append(text[i:j_semi + 1])
            i = j_semi + 1
            continue
        if j_brace == -1:
            break
        prelude = text[i:j_brace].strip()
        depth, k, q = 1, j_brace + 1, None
        while k < n and depth:
            ch = text[k]
            if q:
                if ch == q:
                    q = None
            elif ch in "\"'":
                q = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            k += 1
        body = text[j_brace + 1:k - 1]
        if prelude.startswith("@"):
            kept.append(text[i:k])
        else:
            decls = parse_decls(body)
            for sel in split_top(prelude, ","):
                if sel.strip():
                    rules.append(Rule(sel, decls, order))
                    order += 1
        i = k
    return rules, "\n".join(kept)


_SEL_TOK = re.compile(r"\s*([>+~])\s*|\s+")


def parse_selector(sel):
    """-> list of (combinator, compound) or None when unsupported."""
    sel = sel.strip()
    if not sel or "(" in sel or ":" in sel:
        return None
    parts, pos, comb = [], 0, " "
    for m in _SEL_TOK.finditer(sel):
        seg = sel[pos:m.start()]
        if seg:
            parts.append((comb, seg))
        g = m.group(1)
        comb = g if g else " "
        pos = m.end()
    if sel[pos:]:
        parts.append((comb, sel[pos:]))
    out = []
    for c, seg in parts:
        if c in "+~":
            return None
        comp = {"tag": None, "id": None, "classes": [], "attrs": []}
        rest = seg
        m = re.match(r"^(\*|[A-Za-z][\w:-]*)", rest)
        if m:
            comp["tag"] = None if m.group(1) == "*" else m.group(1)
            rest = rest[m.end():]
        while rest:
            m = re.match(r"^#([\w-]+)", rest)
            if m:
                comp["id"] = m.group(1)
                rest = rest[m.end():]
                continue
            m = re.match(r"^\.([\w-]+)", rest)
            if m:
                comp["classes"].append(m.group(1))
                rest = rest[m.end():]
                continue
            m = re.match(r"^\[\s*([\w:-]+)\s*(?:=\s*[\"']?([^\"'\]]*)[\"']?)?\s*\]", rest)
            if m:
                comp["attrs"].append((m.group(1), m.group(2)))
                rest = rest[m.end():]
                continue
            return None
        out.append((c, comp))
    return out or None


def specificity(parsed):
    a = sum(1 for _, c in parsed if c["id"])
    b = sum(len(c["classes"]) + len(c["attrs"]) for _, c in parsed)
    c_ = sum(1 for _, c in parsed if c["tag"])
    return (a, b, c_)


def _match_compound(e, comp):
    if comp["tag"] and ln(e.tag) != comp["tag"]:
        return False
    if comp["id"] and e.get("id") != comp["id"]:
        return False
    if comp["classes"]:
        have = (e.get("class") or "").split()
        if any(c not in have for c in comp["classes"]):
            return False
    for k, v in comp["attrs"]:
        if k not in e.attrib or (v is not None and e.get(k) != v):
            return False
    return True


PRES_PROPS = {
    "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray",
    "stroke-opacity", "fill-opacity", "opacity", "color", "stop-color", "stop-opacity", "flood-color",
    "lighting-color", "font-family", "font-size", "font-weight", "font-style", "letter-spacing",
    "text-anchor", "dominant-baseline", "baseline-shift", "marker-start", "marker-mid", "marker-end",
    "display", "visibility", "text-decoration", "font", "stroke-miterlimit", "stroke-dashoffset",
}
INHERITED = {
    "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray",
    "stroke-opacity", "fill-opacity", "color", "font-family", "font-size", "font-weight", "font-style",
    "letter-spacing", "text-anchor", "marker-start", "marker-mid", "marker-end", "visibility",
    "stroke-miterlimit", "stroke-dashoffset", "text-decoration",
}


class Cascade:
    """Resolves CSS cascade (presentation attr < <style> rules < inline style) + inheritance."""

    def __init__(self, root):
        self.root = root
        self.parents = parent_map(root)
        self.idmap = {e.get("id"): e for e in walk(root) if e.get("id")}
        self.rules, self.kept = [], ""
        self.style_els = [e for e in walk(root) if ln(e.tag) == "style"]
        order = 0
        for s in self.style_els:
            t = s.get("type")
            if t and "css" not in t:
                continue
            rs, kept = parse_stylesheet("".join(s.itertext()))
            for r in rs:
                r.order = order
                order += 1
            self.rules.extend(rs)
            self.kept += kept
        self._cache = {}

    def invalidate(self):
        self._cache = {}

    def _matches(self, e, parsed):
        if not _match_compound(e, parsed[-1][1]):
            return False
        return self._match_up(e, parsed, len(parsed) - 1)

    def _match_up(self, e, parsed, idx):
        if idx == 0:
            return True
        comb = parsed[idx][0]
        prev = parsed[idx - 1][1]
        p = self.parents.get(e)
        if comb == ">":
            return p is not None and _match_compound(p, prev) and self._match_up(p, parsed, idx - 1)
        while p is not None:
            if _match_compound(p, prev) and self._match_up(p, parsed, idx - 1):
                return True
            p = self.parents.get(p)
        return False

    def matched_rules(self, e):
        return [r for r in self.rules if r.parsed and self._matches(e, r.parsed)]

    def decls(self, e):
        """prop -> (value, important, source) for the declaration that wins on this element."""
        key = id(e)
        if key in self._cache:
            return self._cache[key]
        cand = {}  # prop -> (rankkey, value, imp, source)

        def offer(prop, val, imp, layer, spec, order, source):
            rk = (1 if imp else 0, layer, spec, order)
            if prop not in cand or rk >= cand[prop][0]:
                cand[prop] = (rk, val, imp, source)
        for k, v in e.attrib.items():
            if k in PRES_PROPS:
                offer(k, v.strip(), False, 0, (0, 0, 0), 0, "attr")
        for r in sorted(self.matched_rules(e), key=lambda r: (r.spec, r.order)):
            for p, (v, imp) in r.decls.items():
                offer(p, v, imp, 1, r.spec, r.order, "css")
        for p, (v, imp) in parse_decls(e.get("style")).items():
            offer(p, v, imp, 2, (0, 0, 0), 0, "inline")
        out = {p: (c[1], c[2], c[3]) for p, c in cand.items()}
        self._cache[key] = out
        return out

    def declared(self, e, prop):
        d = self.decls(e).get(prop)
        return d[0] if d else None

    def computed(self, e, prop, default=None):
        cur = e
        while cur is not None:
            v = self.declared(cur, prop)
            if v is not None and v.lower() != "inherit":
                return v
            if prop not in INHERITED and v is None:
                return default
            cur = self.parents.get(cur)
        return default

    def computed_color(self, e, prop, default=None):
        """fill/stroke resolved to '#rrggbb' | 'none' | 'url:<id>' | None."""
        v = self.computed(e, prop)
        if v is None:
            return default
        k = color_value_kind(v)
        if k == "color":
            return norm_hex(v)
        if k == "current":
            c = self.computed(e, "color")
            return norm_hex(c) if c and color_value_kind(c) == "color" else "#000000"
        if k == "url":
            return "url:" + (url_id(v) or "")
        if k == "none":
            return "none"
        if k == "special" and str(v).strip().lower() == "transparent":
            return "none"
        return "special"

    def ancestors(self, e):
        p = self.parents.get(e)
        while p is not None:
            yield p
            p = self.parents.get(p)


def get_local(e, prop):
    """Inline style first, then presentation attribute (no cascade)."""
    st = parse_decls(e.get("style"))
    if prop in st:
        return st[prop][0]
    return e.get(prop)


def set_prop(e, prop, value, both=True):
    """Write to inline style (wins cascade) and, if `both`, to the presentation attribute too."""
    value = str(value)
    st = parse_decls(e.get("style"))
    st[prop] = (value, False)
    e.set("style", fmt_decls(st))
    if both and prop in PRES_PROPS:
        e.set(prop, value)


def del_prop(e, prop):
    st = parse_decls(e.get("style"))
    if prop in st:
        del st[prop]
        if st:
            e.set("style", fmt_decls(st))
        else:
            e.attrib.pop("style", None)
    e.attrib.pop(prop, None)


# ----------------------------------------------------------------------------- text
TEXT_CONTAINERS = ("tspan", "textPath", "a")


def text_runs(el):
    """Ordered (node, 'text'|'tail') runs that make up the visible string of a <text>-like element."""
    runs = []

    def rec(n):
        if n.text is not None and (n is el or n.tag not in (ET.Comment,)):
            runs.append((n, "text"))
        for c in list(n):
            if is_el(c) and ln(c.tag) in TEXT_CONTAINERS:
                rec(c)
            if c.tail is not None:
                runs.append((c, "tail"))
    rec(el)
    return runs


def run_get(r):
    n, k = r
    return (n.text if k == "text" else n.tail) or ""


def run_set(r, v):
    n, k = r
    if k == "text":
        n.text = v
    else:
        n.tail = v


def text_of(el):
    return re.sub(r"\s+", " ", "".join(run_get(r) for r in text_runs(el))).strip()


def text_elements(root):
    return [e for e in walk(root) if ln(e.tag) == "text"]


def all_texts(root):
    return [t for t in (text_of(e) for e in text_elements(root)) if t]


# ----------------------------------------------------------------------------- json / io
def clean_json(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {str(k): clean_json(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [clean_json(v) for v in o]
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        try:
            return clean_json(o.item())
        except Exception:
            return str(o)
    return o


def jdump(obj, path=None, indent=2):
    s = json.dumps(clean_json(obj), ensure_ascii=False, indent=indent, allow_nan=False, sort_keys=False)
    if path:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(s + "\n")
    return s


def read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8-sig", "utf-16", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", "replace")


def read_json(path):
    """Lenient JSON: BOM, // and /* */ comments, trailing commas."""
    s = read_text(path)
    try:
        return json.loads(s)
    except Exception:
        s2 = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
        s2 = re.sub(r"(^|[^:\"'])//[^\n]*", r"\1", s2)
        s2 = re.sub(r",\s*([}\]])", r"\1", s2)
        return json.loads(s2)


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def log(*a):
    print(*a, flush=True)


def log_json(title, obj, limit=6000):
    s = json.dumps(clean_json(obj), ensure_ascii=False, indent=1, allow_nan=False)
    if len(s) > limit:
        s = s[:limit] + "\n... [truncated %d chars; full report in reports/]" % (len(s) - limit)
    print("== %s ==\n%s" % (title, s), flush=True)


def table(rows, headers):
    """Compact aligned text table."""
    rows = [[str(c) for c in r] for r in rows]
    w = [max(len(str(h)), *(len(r[i]) for r in rows)) if rows else len(str(h)) for i, h in enumerate(headers)]
    line = lambda r: "  ".join(str(c).ljust(w[i]) for i, c in enumerate(r))
    return "\n".join([line(headers)] + [line(r) for r in rows])


# ----------------------------------------------------------------------------- discovery
def _walk_json_strings(o, out):
    if isinstance(o, dict):
        for k, v in o.items():
            _walk_json_strings(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk_json_strings(v, out)
    elif isinstance(o, str):
        out.append(o)


def default_roots(input_dir=None, case_path=None):
    roots = []
    explicit = [r for r in [input_dir, os.path.dirname(case_path) if case_path else None] if r and os.path.isdir(r)]
    if explicit:
        cands = explicit
    else:
        cands = [r for r in ["/input", "/app/input", os.getcwd(), "/app/work"] if r and os.path.isdir(r)]
    for r in cands:
        ap = os.path.abspath(r)
        if ap not in roots:
            roots.append(ap)
    expanded = []
    for r in roots:
        for sub in ("", "inputs", os.path.join("inputs", "series"), "series", "assets", os.path.join("inputs", "assets")):
            p = os.path.join(r, sub) if sub else r
            if os.path.isdir(p) and os.path.abspath(p) not in expanded:
                expanded.append(os.path.abspath(p))
    return expanded


def find_case_json(input_dir=None, explicit=None):
    cands = [explicit] if explicit else []
    if input_dir:
        cands.append(os.path.join(input_dir, "case.json"))
    cands += ["/input/case.json", "case.json"]
    for c in cands:
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return None


def _resolve(name, roots):
    if os.path.isabs(name) and os.path.isfile(name):
        return name
    for r in roots:
        p = os.path.join(r, name)
        if os.path.isfile(p):
            return os.path.abspath(p)
    base = os.path.basename(name)
    for r in roots:
        p = os.path.join(r, base)
        if os.path.isfile(p):
            return os.path.abspath(p)
    return None


def discover_inputs(input_dir=None, case_path=None, out_dir=None):
    """Locate series SVGs, style.json, assets_map.json, terms.csv, asset SVGs, task.md.
    Resolves typed case.json input fields first, excludes output_contract paths, then falls back to heuristics."""
    case_path = find_case_json(input_dir, case_path)
    case = {}
    if case_path:
        try:
            case = read_json(case_path)
        except Exception as ex:
            log("WARN case.json unreadable: %s" % ex)
    roots = default_roots(input_dir, case_path)
    found = {"case_path": case_path, "case": case if isinstance(case, dict) else {}, "roots": roots,
             "series": [], "assets": [], "style": None, "assets_map": None, "terms": None, "task_md": None,
             "notes": []}

    # Exclude explicit absolute or out_dir output paths declared under output_contract
    contract_strings = []
    if isinstance(case, dict):
        for ck in ("output_contract", "contract", "deliverables", "expected_outputs"):
            if ck in case:
                _walk_json_strings(case[ck], contract_strings)
    contract_excluded = set()
    out_abs = os.path.abspath(out_dir) if out_dir else None
    for cs in contract_strings:
        s = cs.strip()
        if not s:
            continue
        if os.path.isabs(s):
            contract_excluded.add(os.path.abspath(s))
        elif out_abs:
            contract_excluded.add(os.path.abspath(os.path.join(out_abs, s)))

    # 1. Typed case.json input fields first
    typed_series, typed_assets = [], []

    def _collect_typed(obj):
        if not isinstance(obj, dict):
            return
        for k, v in obj.items():
            lk = str(k).lower()
            if lk in ("output_contract", "contract", "deliverables", "expected_outputs"):
                continue
            vals = []
            _walk_json_strings(v, vals)
            resolved = [_resolve(s.strip(), roots) for s in vals if re.search(r"\.(svg|json|csv)$", s.strip(), re.I) and len(s) < 300]
            resolved = [p for p in resolved if p and p not in contract_excluded]
            if lk in ("style", "style_file", "style_json", "theme", "theme_file", "reference_style"):
                for p in resolved:
                    if p.lower().endswith(".json") and not found["style"]:
                        found["style"] = p
            elif lk in ("terms", "terms_file", "terms_csv", "vocab", "vocabulary", "glossary", "terminology"):
                for p in resolved:
                    if p.lower().endswith(".csv") and not found["terms"]:
                        found["terms"] = p
            elif lk in ("assets_map", "asset_map", "asset_mapping", "assets_map_file"):
                for p in resolved:
                    if p.lower().endswith(".json") and not found["assets_map"]:
                        found["assets_map"] = p
            elif lk in ("series", "figures", "series_files", "replacement", "replacements", "added", "added_figures", "new_figure", "new_figures"):
                for p in resolved:
                    if p.lower().endswith(".svg") and p not in typed_series:
                        typed_series.append(p)
            elif lk in ("assets", "icons", "asset_files", "icon_files", "materials"):
                for p in resolved:
                    if p.lower().endswith(".svg") and p not in typed_assets:
                        typed_assets.append(p)
            elif isinstance(v, dict):
                _collect_typed(v)

    if isinstance(case, dict):
        _collect_typed(case)

    # 2. Untyped strings in case.json (excluding contract keys)
    strings = []
    if isinstance(case, dict):
        for k, v in case.items():
            if str(k).lower() in ("output_contract", "contract", "deliverables", "expected_outputs"):
                continue
            _walk_json_strings(v, strings)
    listed = []
    for s in strings:
        if re.search(r"\.(svg|json|csv)$", s.strip(), re.I) and len(s) < 300:
            p = _resolve(s.strip(), roots)
            if p and p not in contract_excluded:
                listed.append(p)
    pool = list(dict.fromkeys(listed))
    out_abs = os.path.abspath(out_dir) if out_dir else None
    for r in roots:  # glob fallback
        for pat in ("*.svg", "*.json", "*.csv"):
            for p in glob.glob(os.path.join(r, pat)):
                ap = os.path.abspath(p)
                if out_abs and ap.startswith(out_abs + os.sep):
                    continue
                if ap in contract_excluded:
                    continue
                if ap not in pool:
                    pool.append(ap)
    for t in ("task.md", "README.md"):
        for r in roots:
            if os.path.isfile(os.path.join(r, t)):
                found["task_md"] = os.path.join(r, t)
                break
        if found["task_md"]:
            break
    svgs = [p for p in pool if p.lower().endswith(".svg")]
    for p in pool:
        b = os.path.basename(p).lower()
        if b in ("case.json", "result.json", "input_manifest.json"):
            continue
        if b == "terms.csv" or (b.endswith(".csv") and any(w in b for w in ("term", "vocab", "gloss"))):
            found["terms"] = found["terms"] or p
        elif b.endswith(".json") and ("style" in b or "theme" in b) and "config" not in b:
            found["style"] = found["style"] or p
        elif b.endswith(".json") and ("asset" in b or "icon" in b) and "style" not in b and "resolved" not in b:
            found["assets_map"] = found["assets_map"] or p
    # series vs asset svgs
    asset_stems = set()
    if found["assets_map"]:
        try:
            s2 = []
            _walk_json_strings(read_json(found["assets_map"]), s2)
            for s in s2:
                asset_stems.add(os.path.splitext(os.path.basename(s.strip()))[0].lower())
        except Exception:
            pass
    ser = list(typed_series)
    ast = list(typed_assets)
    assigned = set(ser) | set(ast)
    has_series_named = any(re.match(r"^series[_-]", os.path.basename(p), re.I) for p in svgs)
    for p in svgs:
        if p in assigned:
            continue
        stem = os.path.splitext(os.path.basename(p))[0].lower()
        parent_dir = os.path.basename(os.path.dirname(p)).lower()
        if re.match(r"^series[_-]", stem):
            ser.append(p)
        elif stem in asset_stems or parent_dir in ("assets", "asset", "icons", "icon"):
            ast.append(p)
        elif has_series_named and not re.match(r"^(fig|figure|panel|diagram|chart|new[_-]|replace|replacement)", stem):
            ast.append(p)
        else:
            ser.append(p)
    ser = sorted(dict.fromkeys(ser), key=lambda p: natural_key(os.path.basename(p)))
    found["series"] = ser
    found["assets"] = sorted(dict.fromkeys(ast), key=lambda p: natural_key(os.path.basename(p)))
    if not ser:
        found["notes"].append("no series SVG found under roots %s" % roots)
    return found
