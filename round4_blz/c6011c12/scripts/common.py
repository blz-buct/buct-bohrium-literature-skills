"""Shared helpers for the figure-series style-unification skill.

Standard library only (Python >= 3.8).  Contains:
  * JSON / filesystem helpers
  * colour parsing, CIE76 delta-E, palette matching, gray detection
  * SVG parsing / serialisation with namespace preservation
  * presentation-property get/set that respects both attributes and style=""
  * panel-label detection and renumbering
  * content fingerprint used for tamper detection

The module deliberately keeps SVG editing at the presentation layer: geometry
attributes and text content are never rewritten by these helpers.
"""

import hashlib
import json
import math
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

# ---------------------------------------------------------------------------
# Tiny utility layer
# ---------------------------------------------------------------------------


def eprint(*args, **kwargs):
    print(*args, file=sys.stderr, **kwargs)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        if default is None:
            raise
        return default


def write_json(path, obj, indent=2):
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    text = json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=False)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    os.replace(tmp, path)


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def write_text(path, text):
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def ensure_dir(path):
    if path:
        os.makedirs(path, exist_ok=True)


def sha256_file(path, chunk=65536):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fmt_num(value, digits=2):
    """Format a number without trailing zeros (18.0 -> '18', 1.20 -> '1.2')."""
    if value is None:
        return ""
    s = ("%." + str(digits) + "f") % float(value)
    s = s.rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def relpath(path, base):
    try:
        return os.path.relpath(path, base).replace(os.sep, "/")
    except ValueError:
        return path.replace(os.sep, "/")


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------

# Common CSS/SVG named colours (the ones figure tooling actually emits).
NAMED_COLORS = {
    "aliceblue": "#f0f8ff", "antiquewhite": "#faebd7", "aqua": "#00ffff",
    "aquamarine": "#7fffd4", "azure": "#f0ffff", "beige": "#f5f5dc",
    "bisque": "#ffe4c4", "black": "#000000", "blanchedalmond": "#ffebcd",
    "blue": "#0000ff", "blueviolet": "#8a2be2", "brown": "#a52a2a",
    "burlywood": "#deb887", "cadetblue": "#5f9ea0", "chartreuse": "#7fff00",
    "chocolate": "#d2691e", "coral": "#ff7f50", "cornflowerblue": "#6495ed",
    "cornsilk": "#fff8dc", "crimson": "#dc143c", "cyan": "#00ffff",
    "darkblue": "#00008b", "darkcyan": "#008b8b", "darkgoldenrod": "#b8860b",
    "darkgray": "#a9a9a9", "darkgreen": "#006400", "darkgrey": "#a9a9a9",
    "darkkhaki": "#bdb76b", "darkmagenta": "#8b008b",
    "darkolivegreen": "#556b2f", "darkorange": "#ff8c00",
    "darkorchid": "#9932cc", "darkred": "#8b0000", "darksalmon": "#e9967a",
    "darkseagreen": "#8fbc8f", "darkslateblue": "#483d8b",
    "darkslategray": "#2f4f4f", "darkslategrey": "#2f4f4f",
    "darkturquoise": "#00ced1", "darkviolet": "#9400d3",
    "deeppink": "#ff1493", "deepskyblue": "#00bfff", "dimgray": "#696969",
    "dimgrey": "#696969", "dodgerblue": "#1e90ff", "firebrick": "#b22222",
    "floralwhite": "#fffaf0", "forestgreen": "#228b22", "fuchsia": "#ff00ff",
    "gainsboro": "#dcdcdc", "ghostwhite": "#f8f8ff", "gold": "#ffd700",
    "goldenrod": "#daa520", "gray": "#808080", "green": "#008000",
    "greenyellow": "#adff2f", "grey": "#808080", "honeydew": "#f0fff0",
    "hotpink": "#ff69b4", "indianred": "#cd5c5c", "indigo": "#4b0082",
    "ivory": "#fffff0", "khaki": "#f0e68c", "lavender": "#e6e6fa",
    "lavenderblush": "#fff0f5", "lawngreen": "#7cfc00",
    "lemonchiffon": "#fffacd", "lightblue": "#add8e6",
    "lightcoral": "#f08080", "lightcyan": "#e0ffff",
    "lightgoldenrodyellow": "#fafad2", "lightgray": "#d3d3d3",
    "lightgreen": "#90ee90", "lightgrey": "#d3d3d3",
    "lightpink": "#ffb6c1", "lightsalmon": "#ffa07a",
    "lightseagreen": "#20b2aa", "lightskyblue": "#87cefa",
    "lightslategray": "#778899", "lightslategrey": "#778899",
    "lightsteelblue": "#b0c4de", "lightyellow": "#ffffe0", "lime": "#00ff00",
    "limegreen": "#32cd32", "linen": "#faf0e6", "magenta": "#ff00ff",
    "maroon": "#800000", "mediumaquamarine": "#66cdaa",
    "mediumblue": "#0000cd", "mediumorchid": "#ba55d3",
    "mediumpurple": "#9370db", "mediumseagreen": "#3cb371",
    "mediumslateblue": "#7b68ee", "mediumspringgreen": "#00fa9a",
    "mediumturquoise": "#48d1cc", "mediumvioletred": "#c71585",
    "midnightblue": "#191970", "mintcream": "#f5fffa", "mistyrose": "#ffe4e1",
    "moccasin": "#ffe4b5", "navajowhite": "#ffdead", "navy": "#000080",
    "oldlace": "#fdf5e6", "olive": "#808000", "olivedrab": "#6b8e23",
    "orange": "#ffa500", "orangered": "#ff4500", "orchid": "#da70d6",
    "palegoldenrod": "#eee8aa", "palegreen": "#98fb98",
    "paleturquoise": "#afeeee", "palevioletred": "#db7093",
    "papayawhip": "#ffefd5", "peachpuff": "#ffdab9", "peru": "#cd853f",
    "pink": "#ffc0cb", "plum": "#dda0dd", "powderblue": "#b0e0e6",
    "purple": "#800080", "rebeccapurple": "#663399", "red": "#ff0000",
    "rosybrown": "#bc8f8f", "royalblue": "#4169e1", "saddlebrown": "#8b4513",
    "salmon": "#fa8072", "sandybrown": "#f4a460", "seagreen": "#2e8b57",
    "seashell": "#fff5ee", "sienna": "#a0522d", "silver": "#c0c0c0",
    "skyblue": "#87ceeb", "slateblue": "#6a5acd", "slategray": "#708090",
    "slategrey": "#708090", "snow": "#fffafa", "springgreen": "#00ff7f",
    "steelblue": "#4682b4", "tan": "#d2b48c", "teal": "#008080",
    "thistle": "#d8bfd8", "tomato": "#ff6347", "turquoise": "#40e0d0",
    "violet": "#ee82ee", "wheat": "#f5deb3", "white": "#ffffff",
    "whitesmoke": "#f5f5f5", "yellow": "#ffff00", "yellowgreen": "#9acd32",
}

_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3,8})$")
_RGB_RE = re.compile(r"^rgba?\(([^)]*)\)$")


def parse_color(value):
    """Parse an SVG/CSS colour into (r, g, b, a); return None if not a colour.

    Accepts #rgb, #rgba, #rrggbb, #rrggbbaa, rgb()/rgba() with int or %
    channels, and common CSS names.  Returns None for none/transparent/
    currentColor/inherit/url(...)/unknown.
    """
    if value is None:
        return None
    v = str(value).strip().lower()
    if not v or v in ("none", "transparent", "currentcolor", "inherit",
                      "initial", "unset", "context-fill", "context-stroke"):
        return None
    if v.startswith("url("):
        return None
    if v in NAMED_COLORS:
        v = NAMED_COLORS[v]
    m = _HEX_RE.match(v)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h) + "ff"
        elif len(h) == 4:
            h = "".join(c * 2 for c in h)
        elif len(h) == 6:
            h += "ff"
        elif len(h) != 8:
            return None
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16),
                int(h[6:8], 16) / 255.0)
    m = _RGB_RE.match(v)
    if m:
        parts = re.split(r"[\s,/\t]+", m.group(1).strip())
        nums = []
        for part in parts:
            if not part:
                continue
            if part.endswith("%"):
                nums.append(float(part[:-1]) * 2.55)
            else:
                nums.append(float(part))
        if len(nums) < 3:
            return None
        r, g, b = (max(0, min(255, int(round(x)))) for x in nums[:3])
        a = 1.0
        if len(nums) >= 4:
            a = nums[3] / 100.0 if parts[-1].endswith("%") else nums[3]
            a = max(0.0, min(1.0, a))
        return (r, g, b, a)
    return None


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def normalize_hex(value, with_alpha=False):
    c = parse_color(value)
    if c is None:
        return None
    if with_alpha:
        return "#%02x%02x%02x%02x" % (
            int(c[0]), int(c[1]), int(c[2]), int(round(c[3] * 255)))
    return rgb_to_hex(c)


def hex_to_rgb(value):
    h = normalize_hex(value)
    if h is None:
        return None
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))


def _srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_to_lab(rgb):
    r, g, b = rgb[0], rgb[1], rgb[2]
    rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
    x = rl * 0.4124564 + gl * 0.3575761 + bl * 0.1804375
    y = rl * 0.2126729 + gl * 0.7151522 + bl * 0.0721750
    z = rl * 0.0193339 + gl * 0.1191920 + bl * 0.9503041
    x, y, z = x / 0.95047, y / 1.0, z / 1.08883

    def f(t):
        return t ** (1.0 / 3.0) if t > 216.0 / 24389.0 else (
            7.787 * t + 16.0 / 116.0)

    fx, fy, fz = f(x), f(y), f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def delta_e(rgb1, rgb2):
    """CIE76 delta-E between two RGB triples (0 = identical)."""
    if rgb1 is None or rgb2 is None:
        return 999.0
    a = rgb_to_lab(rgb1)
    b = rgb_to_lab(rgb2)
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def delta_e_hex(h1, h2):
    return delta_e(hex_to_rgb(h1), hex_to_rgb(h2))


def color_chroma(rgb):
    return max(rgb[0], rgb[1], rgb[2]) - min(rgb[0], rgb[1], rgb[2])


def is_gray(rgb, chroma_threshold=14):
    """True when a colour is (nearly) neutral; such colours snap by lightness."""
    return color_chroma(rgb) <= chroma_threshold


def relative_luminance(rgb):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])


def contrast_ratio(rgb1, rgb2):
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def nearest_color(rgb, candidates):
    """Return (name, hex, delta_e) for the closest candidate.

    candidates: list of (name, hex) pairs.
    """
    best = (None, None, 1e9)
    for name, value in candidates:
        hexv = normalize_hex(value)
        if hexv is None:
            continue
        de = delta_e(rgb, hex_to_rgb(hexv))
        if de < best[2]:
            best = (name, hexv, de)
    return best


def color_role_table(spec):
    """Flatten a style_spec into [(role_name, hex)] candidates.

    Includes categorical palette names, role_colors, grays and background;
    explicit color_map targets are also valid output colours.
    """
    out = []
    for entry in spec.get("palette") or []:
        if isinstance(entry, dict):
            name = entry.get("name") or "color"
            value = entry.get("hex") or entry.get("value")
        else:
            name, value = "color", entry
        hexv = normalize_hex(value)
        if hexv:
            out.append((name, hexv))
    for group in ("role_colors", "grays"):
        table = spec.get(group) or {}
        if isinstance(table, dict):
            for name, value in table.items():
                hexv = normalize_hex(value)
                if hexv:
                    out.append((name, hexv))
    bg = normalize_hex(spec.get("background"))
    if bg:
        out.append(("background", bg))
    for value in (spec.get("color_map") or {}).values():
        hexv = normalize_hex(value)
        if hexv:
            out.append(("mapped", hexv))
    for value in spec.get("extra_colors") or []:
        hexv = normalize_hex(value)
        if hexv:
            out.append(("extra", hexv))
    # de-duplicate while preserving order
    seen = set()
    uniq = []
    for name, value in out:
        if value not in seen:
            seen.add(value)
            uniq.append((name, value))
    return uniq


def allowed_colors(spec):
    """Set of lowercase hex colours the audit accepts (plus black/white)."""
    allowed = set(v for _, v in color_role_table(spec))
    return allowed


# ---------------------------------------------------------------------------
# CSS style="" handling
# ---------------------------------------------------------------------------

_STYLE_SPLIT_RE = re.compile(r";(?=(?:[^\"']|\"[^\"]*\"|'[^']*')*$)")


def split_style(style):
    """Return an ordered list of (property, value) pairs from style="..."."""
    if not style:
        return []
    items = []
    for part in _STYLE_SPLIT_RE.split(style):
        part = part.strip()
        if not part or ":" not in part:
            continue
        prop, value = part.split(":", 1)
        items.append((prop.strip().lower(), value.strip()))
    return items


def join_style(items):
    return "; ".join("%s:%s" % (k, v) for k, v in items)


def style_get(style, prop):
    for k, v in split_style(style):
        if k == prop:
            return v
    return None


def style_set(style, prop, value):
    items = split_style(style)
    found = False
    out = []
    for k, v in items:
        if k == prop:
            if not found:
                out.append((k, value))
                found = True
        else:
            out.append((k, v))
    if not found:
        out.append((prop, value))
    return join_style(out)


def style_remove(style, props):
    keep = [(k, v) for k, v in split_style(style) if k not in props]
    return join_style(keep)


def get_prop(el, prop):
    """Return (value, channel) with CSS style taking precedence over attribute."""
    style = el.get("style")
    if style:
        v = style_get(style, prop)
        if v is not None:
            return v, "style"
    v = el.get(prop)
    if v is not None:
        return v, "attr"
    return None, None


def set_prop(el, prop, value, channel=None):
    """Set a presentation property through the channel it already uses."""
    if channel is None:
        _, channel = get_prop(el, prop)
    if channel == "style":
        el.set("style", style_set(el.get("style") or "", prop, value))
    else:
        el.set(prop, value)


def remove_prop(el, prop):
    if el.get(prop) is not None:
        del el.attrib[prop]
    if el.get("style"):
        el.set("style", style_remove(el.get("style"), {prop}))


# ---------------------------------------------------------------------------
# SVG parsing / writing
# ---------------------------------------------------------------------------

_XMLNS_RE = re.compile(r'xmlns:([A-Za-z_][\w.\-]*)\s*=\s*["\']([^"\']+)["\']')
_DEFAULT_XMLNS_RE = re.compile(r'xmlns\s*=\s*["\']([^"\']+)["\']')

_TAG_PREFIX = {
    SVG_NS: "",
    XLINK_NS: "xlink",
    "http://www.w3.org/XML/1998/namespace": "xml",
    "http://www.inkscape.org/namespaces/inkscape": "inkscape",
    "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd": "sodipodi",
}


def _register_namespaces(source_text):
    for prefix, uri in _XMLNS_RE.findall(source_text):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:
            pass
    m = _DEFAULT_XMLNS_RE.search(source_text)
    if m:
        uri = m.group(1)
        try:
            ET.register_namespace("", uri)
        except ValueError:
            pass
        _TAG_PREFIX.setdefault(uri, "")


def parse_svg(path):
    """Parse an SVG file, preserving comments. Registers its namespaces."""
    source = read_text(path)
    if len(source) > 20 * 1024 * 1024:
        raise ValueError("SVG is implausibly large (>20 MB): %s" % path)
    _register_namespaces(source)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(path, parser=parser)
    return tree


def parse_svg_text(text):
    """Parse SVG markup already in memory (comments preserved)."""
    if len(text) > 20 * 1024 * 1024:
        raise ValueError("SVG is implausibly large (>20 MB)")
    _register_namespaces(text)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    return ET.ElementTree(ET.fromstring(text, parser=parser))


def local_name(tag):
    if not isinstance(tag, str):
        return "#comment"
    if tag.startswith("{"):
        return tag.split("}", 1)[1]
    return tag


def namespace_of(tag):
    if isinstance(tag, str) and tag.startswith("{"):
        return tag[1:].split("}", 1)[0]
    return ""


def iter_elements(root):
    """Document-order iteration including comments."""
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(list(node)))


def iter_leaf_elements(root):
    for el in iter_elements(root):
        yield el


def element_text(el):
    if not isinstance(el.tag, str):
        return el.text or ""
    return "".join(el.itertext())


def svg_canvas(root):
    """Return {'width','height','viewBox','width_attr','height_attr'}."""
    width = root.get("width")
    height = root.get("height")
    viewbox = root.get("viewBox") or root.get("viewbox")
    w = parse_length(width)[0] if width else None
    h = parse_length(height)[0] if height else None
    values = None
    if viewbox:
        nums = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?",
                          viewbox)
        if len(nums) == 4:
            values = [float(x) for x in nums]
    if w is None and values:
        w = values[2]
    if h is None and values:
        h = values[3]
    return {"width": w, "height": h, "viewBox": viewbox, "viewBox_values": values}


def svg_to_text(tree):
    root = tree.getroot()
    uri = namespace_of(root.tag)
    if uri:
        try:
            ET.register_namespace("", uri)
        except ValueError:
            pass
    data = ET.tostring(root, encoding="utf-8", xml_declaration=False)
    text = data.decode("utf-8")
    if not text.startswith("<?xml"):
        text = '<?xml version="1.0" encoding="UTF-8"?>\n' + text
    if not text.endswith("\n"):
        text += "\n"
    return text


def serialize_svg(tree, out_path):
    text = svg_to_text(tree)
    write_text(out_path, text)


def walk_tree(root, inherited=None):
    """Yield (element, effective_props) in document order.

    Effective properties: fill, stroke, color, font-family, font-size,
    stroke-width.  Presentation attributes and style="" are both honoured.
    CSS <style> rules are NOT cascaded here (reported as a limitation).
    """
    base = {
        "fill": "#000000",
        "stroke": "none",
        "color": "#000000",
        "font-family": None,
        "font-size": None,
        "stroke-width": None,
    }
    if inherited:
        base.update(inherited)

    def visit(el, eff):
        new = dict(eff)
        for prop in ("fill", "stroke", "color", "font-family", "font-size",
                     "stroke-width"):
            value, _ = get_prop(el, prop)
            if value is not None:
                new[prop] = value
        yield el, new
        for child in list(el):
            for item in visit(child, new):
                yield item

    for item in visit(root, base):
        yield item


def resolve_current_color(eff):
    """Resolve fill/stroke 'currentColor' against the effective color."""
    out = dict(eff)
    if (out.get("fill") or "").lower() == "currentcolor":
        out["fill"] = out.get("color") or "#000000"
    if (out.get("stroke") or "").lower() == "currentcolor":
        out["stroke"] = out.get("color") or "#000000"
    return out


# ---------------------------------------------------------------------------
# Presentation-property sets
# ---------------------------------------------------------------------------

COLOR_PROPS = ("fill", "stroke", "stop-color", "flood-color",
               "lighting-color", "color")
LENGTH_PROPS = ("font-size", "stroke-width")
PRESENTATION_PROPS = set(COLOR_PROPS) | set(LENGTH_PROPS) | {
    "font-family", "font-family", "style", "fill-opacity", "stroke-opacity",
    "stop-opacity", "opacity", "font-weight", "font-style",
}


# ---------------------------------------------------------------------------
# Lengths
# ---------------------------------------------------------------------------

_LEN_RE = re.compile(
    r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([a-zA-Z%]*)\s*$")
_UNIT_TO_PX = {
    "": 1.0, "px": 1.0, "pt": 96.0 / 72.0, "pc": 16.0,
    "mm": 96.0 / 25.4, "cm": 96.0 / 2.54, "in": 96.0,
    "em": 16.0, "rem": 16.0, "ex": 8.0,
}


def parse_length(value):
    """Return (pixels, unit) or (None, None). Percentages return None."""
    if value is None:
        return (None, None)
    m = _LEN_RE.match(str(value))
    if not m:
        return (None, None)
    num = float(m.group(1))
    unit = m.group(2).lower()
    factor = _UNIT_TO_PX.get(unit)
    if factor is None:
        return (None, unit)
    return (num * factor, unit)


def set_length_px(el, prop, px, channel=None):
    set_prop(el, prop, fmt_num(px, 3), channel)


# ---------------------------------------------------------------------------
# Panel labels
# ---------------------------------------------------------------------------

_PANEL_RE = re.compile(
    r"^[\s\(\[\{（【]*(?:panel\s*)?([A-Za-z])[\s\)\]\}）】\.:：]?$", re.I)


def is_panel_element(el):
    if not isinstance(el.tag, str):
        return False
    if local_name(el.tag) not in ("text", "tspan", "g"):
        return False
    marker = el.get("data-panel")
    if marker is not None and str(marker).lower() not in ("false", "0", "no"):
        return True
    role = (el.get("data-role") or "").lower()
    if role in ("panel-label", "panel_label", "panel"):
        return True
    cls = (el.get("class") or "").lower().split()
    return any(c in ("panel-label", "panel_label", "panel") for c in cls)


def panel_letter(el):
    text = element_text(el).strip()
    m = _PANEL_RE.match(text)
    return m.group(1) if m else None


def replace_panel_letter(el, new_letter):
    """Replace the single panel letter, preserving brackets/prefix.

    Returns the old letter or None when the element is not a panel label.
    """
    changed = [None]

    def repl(m):
        old = m.group(1)
        if changed[0] is None:
            changed[0] = old
        return m.group(0)[:m.start(1) - m.start(0)] + new_letter + \
            m.group(0)[m.end(1) - m.start(0):]

    for node in el.iter():
        if not isinstance(node.tag, str):
            continue
        if node.text and _PANEL_RE.match(node.text.strip()):
            node.text = _PANEL_RE.sub(repl, node.text)
            return changed[0]
        if node.tail and _PANEL_RE.match(node.tail.strip()):
            # tail belongs to the parent's flow; do not touch it here
            continue
    return changed[0]


# ---------------------------------------------------------------------------
# Content fidelity: compare everything except presentation properties
# ---------------------------------------------------------------------------

def _attrs_for_fidelity(el):
    """Non-presentation attributes, with presentation bits stripped from style."""
    out = {}
    for key, value in el.attrib.items():
        lname = local_name(key)
        if lname in PRESENTATION_PROPS:
            continue
        out[key] = value
    style = el.get("style")
    if style:
        remainder = style_remove(style, PRESENTATION_PROPS)
        if remainder:
            # Normalise formatting but keep declaration order and values.
            out["style#residual"] = ";".join(
                "%s:%s" % (k, v) for k, v in split_style(remainder))
    return out


def canonical_fidelity(root):
    """Canonical, hashable representation of scientific/content-bearing SVG.

    Excludes only presentation properties and the text of <style> blocks.
    Panel-label text is normalised to '#' because renumbering is allowed.
    """
    records = []

    def visit(el, inside_panel):
        if not isinstance(el.tag, str):
            records.append(["#comment", [], el.text or ""])
            return
        tag = local_name(el.tag)
        attrs = _attrs_for_fidelity(el)
        this_panel = inside_panel or is_panel_element(el)
        if tag == "style":
            text = None
        elif this_panel:
            text = "#panel"
        else:
            text = element_text(el)
        records.append([tag, sorted(attrs.items()), text])
        for child in list(el):
            visit(child, this_panel)

    visit(root, False)
    return records


def fidelity_fingerprint(root):
    return sha256_text(json.dumps(canonical_fidelity(root),
                                  ensure_ascii=False, sort_keys=True))


def compare_fidelity(root_a, root_b, max_diffs=40, label="figure"):
    """Compare two SVG trees at the content level. Returns list of diff strings."""
    a = canonical_fidelity(root_a)
    b = canonical_fidelity(root_b)
    diffs = []
    if len(a) != len(b):
        diffs.append("%s: element count changed %d -> %d"
                     % (label, len(a), len(b)))
    for index in range(min(len(a), len(b))):
        ra, rb = a[index], b[index]
        if ra[0] != rb[0]:
            diffs.append("%s: element #%d tag %r -> %r"
                         % (label, index, ra[0], rb[0]))
            continue
        if ra[1] != rb[1]:
            da = dict(ra[1])
            db = dict(rb[1])
            keys = sorted(set(da) | set(db))
            for key in keys:
                if da.get(key) != db.get(key):
                    diffs.append(
                        "%s: element #%d<%s> attribute %s changed %r -> %r"
                        % (label, index, ra[0], local_name(key),
                           da.get(key), db.get(key)))
                    if len(diffs) >= max_diffs:
                        return diffs
        if ra[2] != rb[2]:
            # panel labels may legitimately change letter
            if ra[2] == "#panel" and rb[2] == "#panel":
                pass
            else:
                diffs.append("%s: element #%d<%s> text changed %r -> %r"
                             % (label, index, ra[0], ra[2], rb[2]))
        if len(diffs) >= max_diffs:
            return diffs
    return diffs


# ---------------------------------------------------------------------------
# CSS <style> blocks
# ---------------------------------------------------------------------------

_COLOR_TOKEN_RE = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|\b[a-zA-Z]{3,22}\b")
_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def _color_tokens(value):
    tokens = []
    for m in _COLOR_TOKEN_RE.finditer(value):
        tok = m.group(0)
        low = tok.lower()
        if low.startswith("url"):
            continue
        if low.startswith("#") or low.startswith("rgb"):
            tokens.append((m.start(), m.end(), tok))
        elif low in NAMED_COLORS:
            tokens.append((m.start(), m.end(), tok))
    return tokens


def rewrite_css(css, color_mapper, font_family=None, size_snap=None,
                stroke_snap=None):
    """Rewrite colour/font/size/stroke declarations inside a <style> block.

    color_mapper: callable (r,g,b,a) -> (new_rgb, method, delta) or None.
    size_snap / stroke_snap: callable (px) -> (snapped_px, delta) or None.
    Returns (new_css, changes).
    """
    changes = []

    def rewrite_decl_value(prop, value):
        important = ""
        m = re.search(r"\s*!important\s*$", value, re.I)
        if m:
            important = " !important"
            value = value[:m.start()]
        if prop in COLOR_PROPS:
            out = []
            last = 0
            for start, end, tok in _color_tokens(value):
                out.append(value[last:start])
                parsed = parse_color(tok)
                if parsed is None:
                    out.append(tok)
                else:
                    mapped = color_mapper(parsed[:3], parsed[3])
                    if mapped is None:
                        out.append(tok)
                    else:
                        new_hex, method, de = mapped
                        out.append(new_hex)
                        changes.append({"prop": prop, "from": tok,
                                        "to": new_hex, "method": method,
                                        "delta_e": round(de, 2)})
                last = end
            out.append(value[last:])
            return "".join(out) + important
        if prop == "font-family" and font_family:
            if value.strip() != font_family:
                changes.append({"prop": prop, "from": value.strip(),
                                "to": font_family, "method": "spec"})
            return font_family + important
        if prop == "font-size" and size_snap:
            px, _unit = parse_length(value)
            if px is not None:
                snapped, de = size_snap(px)
                changes.append({"prop": prop, "from": value.strip(),
                                "to": fmt_num(snapped, 3),
                                "method": "snap", "delta": round(de, 3)})
                return fmt_num(snapped, 3) + important
        if prop == "stroke-width" and stroke_snap:
            px, _unit = parse_length(value)
            if px is not None:
                snapped, de = stroke_snap(px)
                changes.append({"prop": prop, "from": value.strip(),
                                "to": fmt_num(snapped, 3),
                                "method": "snap", "delta": round(de, 3)})
                return fmt_num(snapped, 3) + important
        return value + important

    def repl_rule(match):
        selector, body = match.group(1), match.group(2)
        parts = []
        for decl in body.split(";"):
            if ":" not in decl:
                parts.append(decl)
                continue
            prop, value = decl.split(":", 1)
            p = prop.strip().lower()
            v = value.strip()
            if not v:
                parts.append(decl)
                continue
            new_value = rewrite_decl_value(p, v)
            parts.append("%s:%s" % (prop.rstrip(), new_value))
        return selector + "{" + ";".join(parts) + "}"

    new_css = _RULE_RE.sub(repl_rule, css)
    return new_css, changes


def css_color_tokens(css):
    """Yield (property, token) for every colour token in a stylesheet."""
    for match in _RULE_RE.finditer(css):
        body = match.group(2)
        for decl in body.split(";"):
            if ":" not in decl:
                continue
            prop, value = decl.split(":", 1)
            p = prop.strip().lower()
            if p not in COLOR_PROPS:
                continue
            for _s, _e, tok in _color_tokens(value):
                if parse_color(tok) is not None:
                    yield (p, tok)


def css_font_families(css):
    for match in _RULE_RE.finditer(css):
        for decl in match.group(2).split(";"):
            if ":" not in decl:
                continue
            prop, value = decl.split(":", 1)
            if prop.strip().lower() == "font-family":
                yield value.strip()


def css_sizes(css):
    for match in _RULE_RE.finditer(css):
        for decl in match.group(2).split(";"):
            if ":" not in decl:
                continue
            prop, value = decl.split(":", 1)
            p = prop.strip().lower()
            if p in LENGTH_PROPS:
                px, _u = parse_length(value)
                if px is not None:
                    yield (p, px)


# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------

_CJK_RE = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]")


def has_cjk(text):
    return bool(_CJK_RE.search(text or ""))


def font_family_base(value):
    """First family in a CSS font stack, lower-case, unquoted."""
    if not value:
        return ""
    first = value.split(",")[0].strip()
    return first.strip("\"'").lower()


def font_family_stack(value):
    return [p.strip().strip("\"'") for p in (value or "").split(",") if p.strip()]


def ensure_cjk_fallback(family, cjk_text_present, fallbacks=None):
    """Append CJK-capable fallbacks when the series contains CJK labels."""
    fallbacks = fallbacks or ["Noto Sans CJK SC", "Source Han Sans SC",
                              "Microsoft YaHei", "SimSun", "sans-serif"]
    if not cjk_text_present:
        return family
    stack = font_family_stack(family)
    lower = [s.lower() for s in stack]
    if any("cjk" in s or "yahei" in s or "simsun" in s or "song" in s
           or "hei" in s or "pingfang" in s for s in lower):
        return family
    for item in fallbacks:
        if item.lower() not in lower:
            stack.append(item)
    return ", ".join(stack)


# ---------------------------------------------------------------------------
# Small reporting helpers
# ---------------------------------------------------------------------------


def severity_rank(sev):
    return {"ERROR": 0, "FAIL": 0, "WARN": 1, "INFO": 2}.get(sev, 3)


def truncate_list(items, limit=50):
    items = list(items)
    if len(items) <= limit:
        return items, 0
    return items[:limit], len(items) - limit
