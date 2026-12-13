"""Style tokens: extract, validate and prompt from a figure style specification.

Subcommands
-----------
extract  Pull colours / fonts / sizes / stroke widths / canvas out of one or
         more reference SVGs (or load a hand-written style-brief.json) and
         write a normalised style-spec JSON.
validate Check the spec has the fields the pipeline needs, and that palette,
         fonts, tiers and canvas are internally consistent.
prompt   Print the verbatim STYLE BLOCK that is pasted into every image
         generation prompt.

Usage:
    python style_tokens.py extract --reference /input/reference \
        --out /app/work/style_spec.json [--brief style-brief.json] [--name X]
    python style_tokens.py validate --spec /app/work/style_spec.json [--strict]
    python style_tokens.py prompt --spec /app/work/style_spec.json
"""

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SCHEMA_VERSION = "1.0"


# ---------------------------------------------------------------------------
# Spec normalisation (single canonical shape used by every script)
# ---------------------------------------------------------------------------

def _as_float(value, default=None):
    if value is None:
        return default
    px, _unit = common.parse_length(value)
    if px is None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
    return px


def _tier_list(raw, digits=2):
    values = []
    if isinstance(raw, dict):
        raw = raw.get("tiers") or raw.get("values") or []
    for item in raw or []:
        if isinstance(item, dict):
            item = item.get("px") or item.get("value")
        value = _as_float(item)
        if value is not None and value > 0:
            values.append(round(value, digits))
    out = []
    for value in sorted(values):
        if not out or abs(value - out[-1]) > 10 ** (-digits):
            out.append(value)
    return out


def normalize_style_spec(raw):
    """Return the canonical style-spec dict (aliases tolerated)."""
    raw = dict(raw or {})
    spec = {
        "schema_version": SCHEMA_VERSION,
        "name": raw.get("name") or raw.get("style_name") or "figure-series",
        "source": raw.get("source") or {"mode": "manual", "derived_from": []},
        "canvas": {},
        "background": None,
        "palette": [],
        "role_colors": {},
        "font": {"family": "", "fallback": [], "roles": {}},
        "font_sizes": [],
        "font_size_roles": {},
        "stroke_widths": [],
        "stroke_width_roles": {},
        "panel_labels": {"enabled": True, "style": "lowercase",
                         "position": "top-left"},
        "margins": {},
        "tolerance": float(raw.get("tolerance", 6.0)),
        "color_map": {},
        "extra_colors": [],
        "notes": list(raw.get("notes") or []),
    }

    canvas = dict(raw.get("canvas") or {})
    for key in ("width", "height"):
        value = _as_float(canvas.get(key) or raw.get(key))
        if value:
            canvas[key] = value
    if canvas.get("width") and canvas.get("height"):
        canvas.setdefault("viewBox", "0 0 %s %s" % (
            common.fmt_num(canvas["width"]), common.fmt_num(canvas["height"])))
    spec["canvas"] = canvas

    background = raw.get("background") or canvas.get("background")
    spec["background"] = common.normalize_hex(background) if background else None
    canvas["background"] = spec["background"]

    palette = raw.get("palette")
    if isinstance(palette, dict):
        palette = palette.get("colors") or palette.get("palette")
    out_palette = []
    for item in palette or []:
        if isinstance(item, dict):
            hexv = common.normalize_hex(
                item.get("hex") or item.get("value") or item.get("color"))
            name = item.get("name")
            roles = item.get("roles") or []
        elif isinstance(item, str):
            hexv = common.normalize_hex(item)
            name = None
            roles = []
        else:
            continue
        if hexv:
            entry = {"name": name or color_label(hexv), "hex": hexv,
                     "roles": list(roles)}
            out_palette.append(entry)
    spec["palette"] = out_palette

    role_colors = raw.get("role_colors") or {}
    if isinstance(role_colors, dict):
        spec["role_colors"] = {
            str(k): common.normalize_hex(v) for k, v in role_colors.items()
            if common.normalize_hex(v)}
    for key, value in (raw.get("grays") or {}).items():
        spec["role_colors"].setdefault("gray-%s" % key,
                                       common.normalize_hex(value))

    font = raw.get("font")
    if isinstance(font, str):
        font = {"family": font}
    elif not isinstance(font, dict):
        font = {}
    family = raw.get("font_family") or font.get("family") or ""
    stack = common.font_family_stack(family)
    fallback = font.get("fallback") or raw.get("font_fallback") or \
        stack[1:]
    spec["font"] = {
        "family": family.strip(),
        "fallback": [str(x) for x in fallback if str(x).strip()],
        "roles": font.get("roles") or raw.get("font_roles") or {},
    }

    spec["font_sizes"] = _tier_list(
        raw.get("font_sizes") or raw.get("font_sizes_px") or
        (raw.get("typography") or {}).get("sizes"))
    spec["stroke_widths"] = _tier_list(
        raw.get("stroke_widths") or raw.get("stroke_widths_px") or
        (raw.get("strokes") or {}).get("widths"))
    spec["font_size_roles"] = _role_map(
        raw.get("font_size_roles") or raw.get("type_roles") or
        (raw.get("typography") or {}).get("roles"))
    spec["stroke_width_roles"] = _role_map(
        raw.get("stroke_width_roles") or
        (raw.get("strokes") or {}).get("roles"))

    labels = raw.get("panel_labels")
    if isinstance(labels, str):
        labels = {"style": labels}
    if isinstance(labels, dict):
        spec["panel_labels"].update(labels)
    spec["panel_labels"]["enabled"] = bool(
        spec["panel_labels"].get("enabled", True))

    spec["margins"] = {k: _as_float(v) for k, v in (raw.get("margins") or {}).items()
                       if _as_float(v) is not None}

    color_map = {}
    for key, value in (raw.get("color_map") or {}).items():
        old = common.normalize_hex(key)
        new = common.normalize_hex(value)
        if old and new:
            color_map[old] = new
    spec["color_map"] = color_map
    spec["extra_colors"] = [common.normalize_hex(x)
                            for x in (raw.get("extra_colors") or [])
                            if common.normalize_hex(x)]
    return spec


def _role_map(raw):
    out = {}
    for key, value in (raw or {}).items():
        px = _as_float(value)
        if px:
            out[str(key)] = round(px, 2)
    return out


def font_family(spec):
    font = spec.get("font")
    if isinstance(font, dict):
        return font.get("family") or ""
    return (font or spec.get("font_family") or "").strip()


def font_stack(spec, cjk_text_present=False):
    family = font_family(spec)
    if not family:
        return ""
    return common.ensure_cjk_fallback(family, cjk_text_present)


def palette_pairs(spec):
    return [(entry.get("name") or entry["hex"], entry["hex"])
            for entry in spec.get("palette") or [] if entry.get("hex")]


# ---------------------------------------------------------------------------
# Colour naming
# ---------------------------------------------------------------------------

_HUE_NAMES = [
    (15, "red"), (40, "orange"), (65, "amber"), (85, "yellow"),
    (150, "green"), (175, "teal"), (195, "cyan"), (240, "blue"),
    (260, "indigo"), (290, "violet"), (330, "magenta"), (360, "pink"),
]


def color_label(hexv):
    """Human-readable colour name: nearest CSS name, else hue descriptor."""
    rgb = common.hex_to_rgb(hexv)
    if rgb is None:
        return hexv
    best_name, _best_hex, best_de = common.nearest_color(
        rgb, list(common.NAMED_COLORS.items()))
    if best_de <= 2.5 and best_name:
        return best_name
    r, g, b = rgb
    chroma = common.color_chroma(rgb)
    if chroma <= 14:
        light = common.relative_luminance(rgb)
        if light > 0.75:
            return "light gray"
        if light < 0.15:
            return "black"
        return "gray"
    mx, mn = max(rgb), min(rgb)
    if mx == mn:
        hue = 0.0
    elif mx == r:
        hue = (60 * ((g - b) / (mx - mn))) % 360
    elif mx == g:
        hue = 60 * ((b - r) / (mx - mn)) + 120
    else:
        hue = 60 * ((r - g) / (mx - mn)) + 240
    for limit, name in _HUE_NAMES:
        if hue <= limit:
            return name
    return "red"


def _unique_names(entries):
    seen = {}
    for entry in entries:
        base = entry.get("name") or color_label(entry["hex"])
        count = seen.get(base, 0)
        seen[base] = count + 1
        entry["name"] = base if count == 0 else "%s-%d" % (base, count + 1)
    return entries


# ---------------------------------------------------------------------------
# Extraction from reference SVGs
# ---------------------------------------------------------------------------

def _reference_files(reference):
    if os.path.isdir(reference):
        files = []
        for root, dirs, names in os.walk(reference):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(names):
                if name.lower().endswith(".svg"):
                    files.append(os.path.join(root, name))
        return files
    if os.path.isfile(reference):
        return [reference]
    return []


class Counts(object):
    def __init__(self):
        self.colors = {}
        self.fonts = {}
        self.font_stacks = set()
        self.sizes = {}
        self.widths = {}
        self.canvases = []
        self.cjk = False
        self.files = []

    def add_color(self, value, prop):
        parsed = common.parse_color(value)
        if parsed is None:
            return
        hexv = common.rgb_to_hex(parsed)
        if parsed[3] <= 0.01:
            return
        slot = self.colors.setdefault(hexv, {"fill": 0, "stroke": 0,
                                             "stop-color": 0, "total": 0})
        slot[prop] = slot.get(prop, 0) + 1
        slot["total"] += 1


def _collect_svg(path, counts):
    tree = common.parse_svg(path)
    root = tree.getroot()
    counts.files.append(path)
    canvas = common.svg_canvas(root)
    if canvas.get("width") and canvas.get("height"):
        counts.canvases.append((canvas["width"], canvas["height"]))
    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        text = common.element_text(el) if common.local_name(el.tag) == "text" else ""
        if text and common.has_cjk(text):
            counts.cjk = True
        for prop in common.COLOR_PROPS:
            value, _channel = common.get_prop(el, prop)
            if value is not None:
                counts.add_color(value, prop)
        family, _c = common.get_prop(el, "font-family")
        if family:
            base = common.font_family_base(family)
            if base:
                counts.fonts[base] = counts.fonts.get(base, 0) + 1
                counts.font_stacks.add(family.strip())
        size, _c = common.get_prop(el, "font-size")
        if size:
            px, _u = common.parse_length(size)
            if px:
                counts.sizes[round(px, 2)] = counts.sizes.get(round(px, 2), 0) + 1
        width, _c = common.get_prop(el, "stroke-width")
        if width:
            px, _u = common.parse_length(width)
            if px and px > 0:
                counts.widths[round(px, 2)] = counts.widths.get(
                    round(px, 2), 0) + 1
        if common.local_name(el.tag) == "style" and (el.text or "").strip():
            css = el.text
            for prop, token in common.css_color_tokens(css):
                counts.add_color(token, prop)
            for family in common.css_font_families(css):
                base = common.font_family_base(family)
                if base:
                    counts.fonts[base] = counts.fonts.get(base, 0) + 1
                    counts.font_stacks.add(family.strip())
            for prop, px in common.css_sizes(css):
                bucket = counts.sizes if prop == "font-size" else counts.widths
                bucket[round(px, 2)] = bucket.get(round(px, 2), 0) + 1


def build_from_references(reference, name=None, max_colors=12):
    files = _reference_files(reference)
    if not files:
        raise SystemExit("ERROR: no .svg files found at %r" % reference)
    counts = Counts()
    for path in files:
        _collect_svg(path, counts)

    entries = []
    for hexv, role_counts in sorted(
            counts.colors.items(), key=lambda kv: (-kv[1]["total"], kv[0])):
        entries.append({
            "hex": hexv,
            "name": color_label(hexv),
            "roles": [r for r in ("fill", "stroke", "stop-color")
                      if role_counts.get(r)],
            "count": role_counts["total"],
        })

    background = None
    for entry in entries:
        rgb = common.hex_to_rgb(entry["hex"])
        if rgb and common.relative_luminance(rgb) >= 0.86 and \
                common.color_chroma(rgb) <= 12:
            background = entry["hex"]
            break
    palette = [e for e in entries if e["hex"] != background]
    notes = []
    if len(palette) > max_colors:
        notes.append("reference uses %d distinct colours; kept the %d most "
                     "frequent. Review the palette before applying."
                     % (len(palette), max_colors))
        palette = palette[:max_colors]
    _unique_names(palette)

    families = sorted(counts.fonts.items(), key=lambda kv: (-kv[1], kv[0]))
    family = families[0][0] if families else ""
    fallback = []
    if counts.cjk:
        family = common.ensure_cjk_fallback(family, True)
        fallback = common.font_family_stack(family)[1:]
    elif len(families) > 1:
        notes.append("reference uses several font families (%s); picked the "
                     "most frequent." % ", ".join(f for f, _ in families[:4]))
    if counts.font_stacks:
        notes.append("font stacks seen: %s" % "; ".join(
            sorted(counts.font_stacks)[:6]))

    sizes = _tier_list(sorted(counts.sizes))
    widths = _tier_list(sorted(counts.widths))
    if not sizes:
        sizes = [12, 14, 16, 20]
        notes.append("no font-size values found in the reference; default "
                     "tiers inserted - review them.")
    if not widths:
        widths = [1, 1.5, 2]
        notes.append("no stroke-width values found in the reference; default "
                     "tiers inserted - review them.")

    canvases = counts.canvases
    canvas = {}
    if canvases:
        from collections import Counter
        most = Counter(canvases).most_common(1)[0][0]
        canvas = {"width": most[0], "height": most[1],
                  "viewBox": "0 0 %s %s" % (common.fmt_num(most[0]),
                                            common.fmt_num(most[1]))}
        if len(set(canvases)) > 1:
            notes.append("reference canvases differ (%s); locked to the most "
                         "common %sx%s - confirm this is intended."
                         % (", ".join("%sx%s" % (common.fmt_num(w),
                                                 common.fmt_num(h))
                                      for w, h in sorted(set(canvases))),
                            common.fmt_num(most[0]), common.fmt_num(most[1])))

    # Heuristic role assignment: largest tier is title, smallest is tick.
    size_roles = {}
    if len(sizes) >= 2:
        size_roles = {"title": sizes[-1], "tick": sizes[0],
                      "annotation": sizes[min(1, len(sizes) - 1)]}
    width_roles = {}
    if len(widths) >= 2:
        width_roles = {"data": widths[-1], "axis": widths[0]}

    return normalize_style_spec({
        "name": name or ("reference-%s" % os.path.basename(
            os.path.abspath(reference)).replace(".svg", "")),
        "source": {"mode": "extracted",
                   "derived_from": [os.path.abspath(p) for p in files],
                   "method": "svg-frequency"},
        "canvas": canvas,
        "background": background,
        "palette": palette,
        "font": {"family": family, "fallback": fallback},
        "font_sizes": sizes,
        "font_size_roles": size_roles,
        "stroke_widths": widths,
        "stroke_width_roles": width_roles,
        "notes": notes,
    })


def deep_merge(base, override):
    """Merge override into base; lists replace, dicts merge one level."""
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            merged = dict(out[key])
            merged.update(value)
            out[key] = merged
        else:
            out[key] = value
    return out


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_spec(spec, strict=False):
    errors = []
    warnings = []
    notes = []

    name = spec.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name is empty")

    palette = spec.get("palette") or []
    if not palette:
        errors.append("palette is empty: at least one ink colour is required")
    seen = {}
    for entry in palette:
        hexv = entry.get("hex")
        if not hexv or common.parse_color(hexv) is None:
            errors.append("palette entry has invalid hex: %r" % (entry,))
            continue
        if hexv in seen:
            errors.append("duplicate palette colour %s" % hexv)
        seen[hexv] = entry
    if len(palette) > 16:
        warnings.append("palette has %d colours; more than 16 is hard to keep "
                        "consistent" % len(palette))
    for i, a in enumerate(palette):
        for b in palette[i + 1:]:
            if not a.get("hex") or not b.get("hex"):
                continue
            de = common.delta_e_hex(a["hex"], b["hex"])
            if de < 4.0:
                warnings.append("palette colours %s and %s are nearly "
                                "identical (deltaE=%.2f)"
                                % (a["hex"], b["hex"], de))
                break

    background = spec.get("background")
    if background and common.parse_color(background) is None:
        errors.append("background is not a valid colour: %r" % background)
    if background and background in seen:
        warnings.append("background %s also appears in the palette; text or "
                        "fills on it may lose contrast" % background)

    family = font_family(spec)
    if not family:
        errors.append("font.family is empty")
    elif family.strip().lower() in ("sans-serif", "serif", "monospace",
                                    "system-ui", "cursive", "fantasy"):
        warnings.append("font.family is a generic CSS family (%s); choose a "
                        "concrete font or guarantee the fallback" % family)

    sizes = spec.get("font_sizes") or []
    if not sizes:
        errors.append("font_sizes is empty")
    if len(sizes) > 12:
        warnings.append("%d font-size tiers is a lot; 4-7 is easier to keep "
                        "consistent" % len(sizes))
    for size in sizes:
        if not isinstance(size, (int, float)) or size <= 0 or size > 300:
            errors.append("invalid font size %r" % (size,))
    if sizes != sorted(sizes):
        errors.append("font_sizes must be sorted ascending")

    widths = spec.get("stroke_widths") or []
    if not widths:
        errors.append("stroke_widths is empty")
    for width in widths:
        if not isinstance(width, (int, float)) or width <= 0 or width > 60:
            errors.append("invalid stroke width %r" % (width,))
    if widths != sorted(widths):
        errors.append("stroke_widths must be sorted ascending")

    canvas = spec.get("canvas") or {}
    cw, ch = canvas.get("width"), canvas.get("height")
    if not cw or not ch:
        errors.append("canvas.width/height are required: a series needs one "
                      "locked canvas")
    else:
        if cw <= 0 or ch <= 0:
            errors.append("canvas dimensions must be positive")
        if cw < 160 or ch < 120:
            warnings.append("canvas %sx%s is small; labels may be unreadable"
                            % (common.fmt_num(cw), common.fmt_num(ch)))
        aspect = cw / float(ch) if ch else 0
        if aspect > 4 or aspect < 0.25:
            warnings.append("canvas aspect ratio %.2f is extreme" % aspect)
        if canvas.get("viewBox"):
            nums = common.svg_canvas(_DummyRoot(canvas)).get("viewBox_values")
            if nums and (abs(nums[2] - cw) > 0.5 or abs(nums[3] - ch) > 0.5):
                warnings.append("viewBox %r does not match canvas %sx%s"
                                % (canvas["viewBox"], common.fmt_num(cw),
                                   common.fmt_num(ch)))

    tolerance = spec.get("tolerance", 6.0)
    try:
        tolerance = float(tolerance)
    except (TypeError, ValueError):
        errors.append("tolerance is not numeric")
        tolerance = 0
    if tolerance < 0 or tolerance > 40:
        warnings.append("tolerance %.1f is outside the useful 0-40 range"
                        % tolerance)

    labels = spec.get("panel_labels") or {}
    if labels.get("enabled"):
        if labels.get("style") not in ("lowercase", "uppercase", "numeric",
                                       "roman") and labels.get("style"):
            warnings.append("unknown panel-label style %r; apply_style only "
                            "renumbers alphabetic labels" % labels.get("style"))

    if not spec.get("source"):
        warnings.append("spec.source is missing; provenance will be unclear")
    if not spec.get("font_size_roles"):
        notes.append("font_size_roles is empty: apply_style will snap every "
                     "size to the nearest tier instead of remapping roles")
    if not spec.get("stroke_width_roles"):
        notes.append("stroke_width_roles is empty: strokes snap to the "
                     "nearest tier")

    if strict:
        errors.extend("strict: " + w for w in warnings)
        warnings = []

    return {
        "status": "FAIL" if errors else "PASS",
        "spec_name": name,
        "errors": errors,
        "warnings": warnings,
        "notes": notes,
        "stats": {
            "palette": len(palette),
            "font_sizes": len(sizes),
            "stroke_widths": len(widths),
            "canvas": "%sx%s" % (common.fmt_num(cw), common.fmt_num(ch)),
            "font": family,
            "tolerance": tolerance,
        },
    }


class _DummyRoot(object):
    """Minimal object so svg_canvas() can parse a hand-written viewBox."""

    def __init__(self, canvas):
        self._canvas = canvas

    def get(self, key, default=None):
        if key in ("width", "height"):
            return self._canvas.get(key)
        if key in ("viewBox", "viewbox"):
            return self._canvas.get("viewBox")
        return default


# ---------------------------------------------------------------------------
# Prompt rendering
# ---------------------------------------------------------------------------

def render_style_block(spec):
    canvas = spec.get("canvas") or {}
    labels = spec.get("panel_labels") or {}
    lines = []
    lines.append("----- BEGIN STYLE BLOCK -----")
    lines.append("STYLE BLOCK (paste verbatim into every image prompt)")
    lines.append("Canvas: %s x %s px; viewBox %s."
                 % (common.fmt_num(canvas.get("width")),
                    common.fmt_num(canvas.get("height")),
                    canvas.get("viewBox") or "0 0 %s %s" % (
                        common.fmt_num(canvas.get("width")),
                        common.fmt_num(canvas.get("height")))))
    if spec.get("background"):
        lines.append("Background: %s (flat, no gradient)."
                     % spec["background"])
    pairs = palette_pairs(spec)
    if pairs:
        lines.append("Palette (use ONLY these colours): %s."
                     % "; ".join("%s %s" % (h, n) for n, h in pairs))
    if spec.get("role_colors"):
        lines.append("Role colours: %s."
                     % "; ".join("%s=%s" % (k, v)
                                 for k, v in sorted(spec["role_colors"].items())))
    family = font_family(spec)
    if family:
        stack = font_stack(spec)
        lines.append("Font: %s." % family)
        if stack and stack != family:
            lines.append("Font fallback stack: %s." % stack)
    sizes = spec.get("font_sizes") or []
    if sizes:
        lines.append("Font sizes (px, use only these tiers): %s."
                     % ", ".join(common.fmt_num(s) for s in sizes))
    roles = spec.get("font_size_roles") or {}
    if roles:
        lines.append("Type roles: %s."
                     % ", ".join("%s=%spx" % (k, common.fmt_num(v))
                                 for k, v in sorted(roles.items())))
    widths = spec.get("stroke_widths") or []
    if widths:
        lines.append("Stroke widths (px, use only these tiers): %s."
                     % ", ".join(common.fmt_num(w) for w in widths))
    wroles = spec.get("stroke_width_roles") or {}
    if wroles:
        lines.append("Stroke roles: %s."
                     % ", ".join("%s=%spx" % (k, common.fmt_num(v))
                                 for k, v in sorted(wroles.items())))
    if labels.get("enabled", True):
        lines.append("Panel labels: %s letters (a, b, c, ...), %s, one per "
                     "panel, %s."
                     % (labels.get("style", "lowercase"),
                        labels.get("position", "top-left"),
                        "same size/colour in every panel"))
    lines.append("Rules:")
    lines.append("- identical canvas, margins, axes and panel grid across "
                 "the whole series;")
    lines.append("- no colours outside the palette; no gradients, shadows, "
                 "glow or 3D effects;")
    lines.append("- keep every numeric value, axis label, legend entry and "
                 "node/edge count exactly;")
    lines.append("- flat vector line art, consistent icon shapes and line "
                 "weights; no photo textures;")
    lines.append("- no lorem ipsum and no invented data.")
    lines.append("----- END STYLE BLOCK -----")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _load_spec(path):
    raw = common.read_json(path)
    if not isinstance(raw, dict):
        raise SystemExit("ERROR: style spec must be a JSON object: %s" % path)
    return normalize_style_spec(raw)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Extract / validate / render a figure-series style spec.")
    sub = parser.add_subparsers(dest="command")

    p_ext = sub.add_parser("extract", help="extract spec from reference SVG(s)")
    p_ext.add_argument("--reference", default=None,
                       help="reference SVG file or a directory of SVGs")
    p_ext.add_argument("--brief", default=None,
                       help="style-brief.json (used alone or merged over refs)")
    p_ext.add_argument("--out", default="style_spec.json")
    p_ext.add_argument("--name", default=None)
    p_ext.add_argument("--max-colors", type=int, default=12)

    p_val = sub.add_parser("validate", help="validate a style spec")
    p_val.add_argument("--spec", required=True)
    p_val.add_argument("--strict", action="store_true")

    p_prm = sub.add_parser("prompt", help="print the verbatim STYLE BLOCK")
    p_prm.add_argument("--spec", required=True)
    p_prm.add_argument("--out", default=None)

    args = parser.parse_args(argv)
    if args.command == "extract":
        spec = None
        if args.reference:
            spec = build_from_references(args.reference, args.name,
                                         args.max_colors)
        if args.brief:
            brief = common.read_json(args.brief)
            if not isinstance(brief, dict):
                raise SystemExit("ERROR: style brief must be a JSON object")
            if spec is None:
                merged = dict(brief)
                merged.setdefault("name", args.name or os.path.splitext(
                    os.path.basename(args.brief))[0])
                merged["source"] = {
                    "mode": "style-brief",
                    "derived_from": [os.path.abspath(args.brief)],
                    "method": "style-brief",
                }
                spec = normalize_style_spec(merged)
            else:
                merged = deep_merge(spec, brief)
                merged["source"] = {
                    "mode": "merged",
                    "derived_from": spec["source"].get("derived_from", []) +
                    [os.path.abspath(args.brief)],
                    "method": "reference+style-brief",
                }
                merged["name"] = args.name or spec["name"]
                spec = normalize_style_spec(merged)
        if spec is None:
            parser.error("extract needs --reference and/or --brief")
        if args.name:
            spec["name"] = args.name
        common.write_json(args.out, spec)
        report = validate_spec(spec)
        print("extracted style spec %r: %d palette colour(s), %s font, "
              "sizes %s, widths %s -> %s"
              % (spec["name"], len(spec["palette"]),
                 font_family(spec) or "(none)",
                 spec["font_sizes"], spec["stroke_widths"], args.out))
        print("validation: %s (%d error(s), %d warning(s))"
              % (report["status"], len(report["errors"]),
                 len(report["warnings"])))
        for warning in report["warnings"]:
            print("  WARN: %s" % warning)
        return 0 if report["status"] == "PASS" else 1

    if args.command == "validate":
        spec = _load_spec(args.spec)
        report = validate_spec(spec, strict=args.strict)
        print("style spec %r: %s" % (spec.get("name"), report["status"]))
        for error in report["errors"]:
            print("  ERROR: %s" % error)
        for warning in report["warnings"]:
            print("  WARN: %s" % warning)
        for note in report["notes"]:
            print("  note: %s" % note)
        return 0 if report["status"] == "PASS" else 1

    if args.command == "prompt":
        spec = _load_spec(args.spec)
        block = render_style_block(spec)
        if args.out:
            common.write_text(args.out, block + "\n")
            print("wrote %s" % args.out)
        else:
            print(block)
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
