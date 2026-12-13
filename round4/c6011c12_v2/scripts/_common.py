"""Shared helpers: color science + SVG parsing. Stdlib only, Python >= 3.8."""
import hashlib
import math
import os
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000",
    "green": "#008000", "blue": "#0000ff", "yellow": "#ffff00",
    "orange": "#ffa500", "purple": "#800080", "gray": "#808080",
    "grey": "#808080", "silver": "#c0c0c0", "maroon": "#800000",
    "olive": "#808000", "lime": "#00ff00", "aqua": "#00ffff",
    "teal": "#008080", "navy": "#000080", "fuchsia": "#ff00ff",
    "pink": "#ffc0cb", "brown": "#a52a2a", "cyan": "#00ffff",
    "magenta": "#ff00ff", "gold": "#ffd700", "crimson": "#dc143c",
    "coral": "#ff7f50", "salmon": "#fa8072", "khaki": "#f0e68c",
    "indigo": "#4b0082", "violet": "#ee82ee", "turquoise": "#40e0d0",
    "skyblue": "#87ceeb", "steelblue": "#4682b4", "seagreen": "#2e8b57",
    "darkred": "#8b0000", "darkblue": "#00008b", "darkgreen": "#006400",
    "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "dimgray": "#696969",
    "slategray": "#708090", "royalblue": "#4169e1", "tomato": "#ff6347",
    "orchid": "#da70d6", "plum": "#dda0dd", "peru": "#cd853f",
    "chocolate": "#d2691e", "firebrick": "#b22222", "forestgreen": "#228b22",
}

_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGB_RE = re.compile(r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)")


def normalize_color(value):
    """Return lowercase #rrggbb or None for none/transparent/url()/unknown."""
    if value is None:
        return None
    v = str(value).strip().lower()
    if v in ("", "none", "transparent", "currentcolor", "inherit"):
        return None
    if v.startswith("url("):
        return None
    if v in NAMED_COLORS:
        return NAMED_COLORS[v]
    m = _HEX_RE.match(v)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return "#" + h.lower()
    m = _RGB_RE.match(v)
    if m:
        return "#%02x%02x%02x" % tuple(min(255, int(x)) for x in m.groups())
    return None


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_to_lab(r, g, b):
    rl, gl, bl = (_srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b))
    x = rl * 0.4124 + gl * 0.3576 + bl * 0.1805
    y = rl * 0.2126 + gl * 0.7152 + bl * 0.0722
    z = rl * 0.0193 + gl * 0.1192 + bl * 0.9505
    x, y, z = x / 0.95047, y / 1.0, z / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def delta_e(hex1, hex2):
    """CIE76 Delta E between two #rrggbb colors."""
    l1 = rgb_to_lab(*hex_to_rgb(hex1))
    l2 = rgb_to_lab(*hex_to_rgb(hex2))
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(l1, l2)))


def luminance(hexcolor):
    r, g, b = hex_to_rgb(hexcolor)
    return 0.2126 * _srgb_to_linear(r) + 0.7152 * _srgb_to_linear(g) \
        + 0.0722 * _srgb_to_linear(b)


def saturation(hexcolor):
    r, g, b = (c / 255.0 for c in hex_to_rgb(hexcolor))
    mx, mn = max(r, g, b), min(r, g, b)
    if mx == 0:
        return 0.0
    return (mx - mn) / mx


def is_grayish(hexcolor, thresh=0.12):
    return saturation(hexcolor) < thresh


# Vienot/Brettel-style simulation matrices (applied in sRGB space; an
# approximation good enough for pairwise distinguishability screening).
_CVD_MATRICES = {
    "protanopia": ((0.567, 0.433, 0.0), (0.558, 0.442, 0.0), (0.0, 0.242, 0.758)),
    "deuteranopia": ((0.625, 0.375, 0.0), (0.7, 0.3, 0.0), (0.0, 0.3, 0.7)),
    "tritanopia": ((0.95, 0.05, 0.0), (0.0, 0.433, 0.567), (0.0, 0.475, 0.525)),
}


def simulate_cvd(hexcolor, kind):
    r, g, b = hex_to_rgb(hexcolor)
    m = _CVD_MATRICES[kind]
    out = []
    for row in m:
        v = row[0] * r + row[1] * g + row[2] * b
        out.append(max(0, min(255, round(v))))
    return "#%02x%02x%02x" % tuple(out)


def grayscale_hex(hexcolor):
    lum = luminance(hexcolor)
    # back to sRGB gray with the same relative luminance
    v = 12.92 * lum if lum <= 0.0031308 else 1.055 * lum ** (1 / 2.4) - 0.055
    g = max(0, min(255, round(v * 255)))
    return "#%02x%02x%02x" % (g, g, g)


def localname(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_style_attr(style):
    out = {}
    if not style:
        return out
    for part in style.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def style_attr_to_str(d):
    return ";".join("%s:%s" % (k, v) for k, v in d.items())


def get_prop(el, name):
    """Presentation attribute or inline style property (style wins)."""
    style = parse_style_attr(el.get("style"))
    if name in style:
        return style[name]
    return el.get(name)


def set_prop(el, name, value):
    style = parse_style_attr(el.get("style"))
    if name in style:
        style[name] = value
        el.set("style", style_attr_to_str(style))
    else:
        el.set(name, value)


def parse_svg(path):
    tree = ET.parse(path)
    return tree, tree.getroot()


def iter_elements(root):
    for el in root.iter():
        yield el


def svg_dimensions(root):
    """(width, height, viewBox) as strings/floats where parseable."""
    def num(v):
        if v is None:
            return None
        m = re.match(r"^\s*([\d.]+)\s*(px|pt|mm|cm|in|%)?\s*$", str(v))
        if not m:
            return None
        val, unit = float(m.group(1)), m.group(2) or "px"
        factor = {"px": 1.0, "pt": 96 / 72, "mm": 96 / 25.4,
                  "cm": 96 / 2.54, "in": 96.0, "%": None}[unit]
        return None if factor is None else round(val * factor, 2)
    vb = root.get("viewBox")
    vb_vals = None
    if vb:
        try:
            vb_vals = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
        except ValueError:
            vb_vals = None
    return {"width_px": num(root.get("width")),
            "height_px": num(root.get("height")),
            "viewBox": vb_vals}


def collect_texts(root):
    texts = []
    for el in iter_elements(root):
        if localname(el.tag) == "text":
            texts.append("".join(el.itertext()).strip())
    return texts


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def list_files(root_dir, exts=None):
    out = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for name in sorted(filenames):
            if exts and os.path.splitext(name)[1].lower() not in exts:
                continue
            out.append(os.path.join(dirpath, name))
    return out
