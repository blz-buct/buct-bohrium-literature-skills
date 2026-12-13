"""Apply a locked style spec to a series of SVG figures, deterministically.

Only presentation is touched: colours, font family, font size, stroke width,
and (optionally) panel-label letters.  Geometry (`d`, points, coordinates),
element order/count, comments, and every non-panel text run are preserved.

After rewriting each figure the output is re-parsed and compared with the
source at the content level.  Any difference aborts the whole run and no
output file is written.

Usage:
    python apply_style.py --spec style_spec.json --input /input/figures \
        --output /app/output/figures [--manifest mapping.json] \
        [--case /input/case.json] [--renumber-panels] \
        [--allow-canvas-mismatch] [--dry-run]

Exit codes: 0 success, 1 verification/spec failure, 2 usage.
"""

import argparse
import datetime
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import style_tokens as st  # noqa: E402

COLOR_PROPS = ("fill", "stroke", "stop-color", "flood-color",
               "lighting-color", "color")


class ApplyError(Exception):
    pass


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def snap(value, tiers):
    """Snap to the nearest tier; ties go to the smaller tier."""
    best = None
    for tier in tiers:
        key = (abs(tier - value), tier)
        if best is None or key < best[0]:
            best = (key, tier)
    if best is None:
        return value, 0.0
    return best[1], abs(best[1] - value)


def element_role(el):
    for attr in ("data-role", "data-type", "data-kind", "role"):
        value = (el.get(attr) or "").strip().lower()
        if value:
            for role in ("panel", "title", "axis", "tick", "annotation",
                         "legend", "caption", "label"):
                if value == role or value.startswith(role):
                    return role
    for token in (el.get("class") or "").lower().split():
        for role in ("panel", "title", "axis", "tick", "annotation",
                     "legend", "caption"):
            if token == role or token.startswith(role + "-"):
                return role
    return None


# ---------------------------------------------------------------------------
# Colour mapping
# ---------------------------------------------------------------------------

class ColorMapper(object):
    """Map any source colour to the locked palette (explicit map first)."""

    def __init__(self, spec):
        self.spec = spec
        self.explicit = dict(spec.get("color_map") or {})
        self.background = spec.get("background")
        targets = []
        for name, hexv in st.palette_pairs(spec):
            targets.append((name, hexv))
        for name, hexv in (spec.get("role_colors") or {}).items():
            targets.append((name, hexv))
        for hexv in self.explicit.values():
            targets.append(("mapped", hexv))
        for hexv in spec.get("extra_colors") or []:
            targets.append(("extra", hexv))
        seen = set()
        self.targets = []
        for name, hexv in targets:
            if hexv and hexv not in seen:
                seen.add(hexv)
                self.targets.append((name, hexv))
        self.grays = [(n, h) for n, h in self.targets
                      if common.is_gray(common.hex_to_rgb(h))]
        self.colored = [(n, h) for n, h in self.targets
                        if not common.is_gray(common.hex_to_rgb(h))]
        self.skipped = []
        self.forced = []

    def map_rgb(self, rgb, alpha=1.0):
        hexv = common.rgb_to_hex(rgb)
        if hexv in self.explicit:
            target = self.explicit[hexv]
            return (target, "explicit", common.delta_e_hex(hexv, target))
        if alpha < 0.95:
            self._skip(hexv, "alpha")
            return None
        if self.background and common.relative_luminance(rgb) >= 0.93 \
                and common.color_chroma(rgb) <= 10:
            return (self.background, "background", 0.0)
        if common.is_gray(rgb):
            if not self.grays:
                self._skip(hexv, "gray-no-target")
                return None
            name, target, de = common.nearest_color(rgb, self.grays)
            return (target, "gray-nearest", de)
        if not self.colored:
            self._skip(hexv, "no-coloured-target")
            return None
        name, target, de = common.nearest_color(rgb, self.colored)
        method = "nearest" if de <= 12 else "forced-nearest"
        if method.startswith("forced"):
            self.forced.append({"from": hexv, "to": target,
                                "delta_e": round(de, 2)})
        return (target, method, de)

    def map_value(self, value):
        parsed = common.parse_color(value)
        if parsed is None:
            return None
        return self.map_rgb(parsed[:3], parsed[3])

    def _skip(self, hexv, reason):
        self.skipped.append({"hex": hexv, "reason": reason})


# ---------------------------------------------------------------------------
# Per-element styling
# ---------------------------------------------------------------------------

def _record(changes, prop, old, new, method, de=None):
    key = (prop, str(old), str(new), method)
    entry = changes.setdefault(key, {"count": 0, "delta_e": 0.0})
    entry["count"] += 1
    if de:
        entry["delta_e"] = max(entry["delta_e"], round(de, 2))


def _cjk_present(root):
    for el in common.iter_elements(root):
        if isinstance(el.tag, str) and common.local_name(el.tag) == "text" \
                and common.has_cjk(common.element_text(el)):
            return True
    return False


def _has_any_prop(root, prop):
    for el in common.iter_elements(root):
        value, _channel = common.get_prop(el, prop)
        if value is not None:
            return True
    return False


def style_tree(tree, spec, renumber_panels=False):
    root = tree.getroot()
    mapper = ColorMapper(spec)
    changes = {}
    panel_changes = []
    warnings = []

    family = st.font_stack(spec, _cjk_present(root))
    sizes = spec.get("font_sizes") or []
    size_roles = spec.get("font_size_roles") or {}
    widths = spec.get("stroke_widths") or []
    width_roles = spec.get("stroke_width_roles") or {}

    if not sizes:
        raise ApplyError("style spec has no font_sizes tiers")
    if not widths:
        raise ApplyError("style spec has no stroke_widths tiers")
    default_size = size_roles.get("tick") or sizes[0]

    # A unified root default makes unstyled text inherit the spec.
    if family:
        old, channel = common.get_prop(root, "font-family")
        common.set_prop(root, "font-family", family, channel)
        if old != family:
            _record(changes, "font-family", old or "(inherited)", family,
                    "root-default")
    if not _has_any_prop(root, "font-size"):
        common.set_prop(root, "font-size", common.fmt_num(default_size, 3))
        _record(changes, "font-size", "(none)", common.fmt_num(default_size, 3),
                "root-default")
    if family is None:
        warnings.append("spec font family is empty; font unification skipped")

    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        role = element_role(el)
        is_panel = common.is_panel_element(el)

        for prop in COLOR_PROPS:
            value, channel = common.get_prop(el, prop)
            if value is None:
                continue
            mapped = mapper.map_value(value)
            if mapped is None:
                continue
            target, method, de = mapped
            if common.normalize_hex(value) == target:
                continue
            common.set_prop(el, prop, target, channel)
            _record(changes, prop, value.strip(), target, method, de)

        value, channel = common.get_prop(el, "font-family")
        if value is not None and family and value.strip() != family:
            common.set_prop(el, "font-family", family, channel)
            _record(changes, "font-family", value.strip(), family, "spec")

        value, channel = common.get_prop(el, "font-size")
        if value is not None:
            px, _unit = common.parse_length(value)
            if px is not None:
                if is_panel and spec.get("panel_labels", {}).get("font_size"):
                    target = float(spec["panel_labels"]["font_size"])
                    method = "panel-role"
                    de = abs(target - px)
                elif role and role in size_roles:
                    target = float(size_roles[role])
                    method = "role"
                    de = abs(target - px)
                else:
                    target, de = snap(px, sizes)
                    method = "nearest-tier"
                if abs(target - px) > 1e-6:
                    common.set_prop(el, "font-size",
                                    common.fmt_num(target, 3), channel)
                    _record(changes, "font-size", value.strip(),
                            common.fmt_num(target, 3), method, de)

        value, channel = common.get_prop(el, "stroke-width")
        if value is not None and value.strip().lower() not in ("none", "0"):
            px, _unit = common.parse_length(value)
            if px is not None and px > 0:
                if role and role in width_roles:
                    target = float(width_roles[role])
                    method = "role"
                    de = abs(target - px)
                else:
                    target, de = snap(px, widths)
                    method = "nearest-tier"
                if abs(target - px) > 1e-6:
                    common.set_prop(el, "stroke-width",
                                    common.fmt_num(target, 3), channel)
                    _record(changes, "stroke-width", value.strip(),
                            common.fmt_num(target, 3), method, de)

    # CSS <style> blocks: colours, font stack, sizes, strokes.
    def css_color_mapper(rgb, alpha):
        return mapper.map_rgb(rgb, alpha)

    for el in common.iter_elements(root):
        if not isinstance(el.tag, str) or common.local_name(el.tag) != "style":
            continue
        if not (el.text or "").strip():
            continue
        new_css, css_changes = common.rewrite_css(
            el.text, css_color_mapper, font_family=family or None,
            size_snap=lambda px: snap(px, sizes),
            stroke_snap=lambda px: snap(px, widths))
        for change in css_changes:
            _record(changes, change["prop"], change["from"], change["to"],
                    "css-" + change.get("method", "rewrite"),
                    change.get("delta_e") or change.get("delta"))
        if new_css != el.text:
            el.text = new_css

    if renumber_panels:
        sequence = []
        panels = [el for el in common.iter_elements(root)
                  if isinstance(el.tag, str) and common.is_panel_element(el)
                  and common.panel_letter(el)]
        if len(panels) > 1:
            for index, el in enumerate(panels):
                new_letter = _letter(index)
                old_letter = common.replace_panel_letter(el, new_letter)
                if old_letter and old_letter != new_letter:
                    panel_changes.append({
                        "index": index,
                        "from": old_letter,
                        "to": new_letter,
                    })
                    _record(changes, "panel-label", old_letter, new_letter,
                            "sequence")
        elif panels:
            warnings.append("only one marked panel label; renumbering skipped")
        else:
            warnings.append("--renumber-panels given but no element is marked "
                            "data-panel/class=panel; nothing renumbered")
        sequence = [c["to"] for c in panel_changes]
        if sequence and sequence != sorted(sequence):
            warnings.append("panel sequence is not alphabetical: %s"
                            % "".join(sequence))

    if mapper.skipped:
        warnings.append("%d colour occurrence(s) kept unchanged (alpha or no "
                        "neutral tier): %s"
                        % (len(mapper.skipped),
                           ", ".join(sorted({s["hex"] for s in mapper.skipped})[:8])))
    if mapper.forced:
        warnings.append("%d colour(s) forced to the nearest palette colour "
                        "(deltaE > 12): %s"
                        % (len(mapper.forced),
                           ", ".join("%s->%s" % (f["from"], f["to"])
                                     for f in mapper.forced[:6])))

    aggregated = []
    for (prop, old, new, method), info in sorted(changes.items()):
        aggregated.append({"prop": prop, "from": old, "to": new,
                           "method": method, "count": info["count"],
                           "delta_e": info["delta_e"]})
    return mapper, aggregated, panel_changes, warnings


def _letter(index):
    letters = "abcdefghijklmnopqrstuvwxyz"
    if index < len(letters):
        return letters[index]
    return letters[index // len(letters) - 1] + letters[index % len(letters)]


# ---------------------------------------------------------------------------
# Hard verification
# ---------------------------------------------------------------------------

def verify_output(src_root, out_root, label, source_canvas, spec_canvas):
    diffs = common.compare_fidelity(src_root, out_root, label=label)
    if diffs:
        raise ApplyError("content verification FAILED for %s:\n  %s"
                         % (label, "\n  ".join(diffs[:12])))
    before = common.fidelity_fingerprint(src_root)
    after = common.fidelity_fingerprint(out_root)
    if before != after:
        raise ApplyError("content fingerprint changed for %s (%s -> %s)"
                         % (label, before[:12], after[:12]))
    out_canvas = common.svg_canvas(out_root)
    for key in ("width", "height"):
        want = spec_canvas.get(key)
        got = out_canvas.get(key)
        if want and got and abs(float(want) - float(got)) > 0.5:
            raise ApplyError("canvas %s changed for %s: %s -> %s"
                             % (key, label, common.fmt_num(want),
                                common.fmt_num(got)))
    if source_canvas.get("width") and out_canvas.get("width"):
        if abs(source_canvas["width"] - out_canvas["width"]) > 0.5:
            raise ApplyError("canvas width changed for %s" % label)
    return before, after


def count_text(root):
    return sum(1 for el in common.iter_elements(root)
               if isinstance(el.tag, str) and
               common.local_name(el.tag) == "text")


# ---------------------------------------------------------------------------
# Discovery / manifest
# ---------------------------------------------------------------------------

def _svg_files(input_dir):
    files = []
    for root, dirs, names in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.lower().endswith(".svg") and not name.startswith("."):
                files.append(os.path.join(root, name))
    return files


def _case_figure_paths(case_path, files):
    if not case_path or not os.path.isfile(case_path):
        return None
    try:
        case = common.read_json(case_path)
    except Exception:
        return None
    wanted = []
    stack = [case]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).lower() in ("figure", "figures", "figure_files",
                                        "source_figures", "panels"):
                    if isinstance(value, list):
                        for item in value:
                            if isinstance(item, str):
                                wanted.append(item)
                            elif isinstance(item, dict):
                                for k in ("path", "file", "svg", "input"):
                                    if isinstance(item.get(k), str):
                                        wanted.append(item[k])
                    elif isinstance(value, str):
                        wanted.append(value)
                stack.append(value)
        elif isinstance(node, list):
            stack.extend(node)
    if not wanted:
        return None
    selected = []
    for path in files:
        rel = common.relpath(path, os.path.dirname(case_path)).lower()
        base = os.path.basename(path).lower()
        for raw in wanted:
            candidate = raw.replace("\\", "/").lower()
            if candidate == rel or os.path.basename(candidate) == base:
                selected.append(path)
                break
    return selected or None


def _load_manifest(path):
    if not path:
        return None
    data = common.read_json(path)
    if isinstance(data, dict):
        data = data.get("figures") or data.get("items") or []
    if not isinstance(data, list):
        raise ApplyError("manifest must be a list or {'figures': [...]}")
    out = []
    for index, item in enumerate(data):
        if isinstance(item, str):
            out.append({"input": item, "output": os.path.basename(item)})
        elif isinstance(item, dict):
            src = item.get("input") or item.get("source") or item.get("path")
            if not src:
                raise ApplyError("manifest item #%d has no input path" % index)
            out.append({"input": src,
                        "output": item.get("output") or os.path.basename(src),
                        "id": item.get("id")})
        else:
            raise ApplyError("manifest item #%d is not a string/object" % index)
    return out


def resolve_figures(args):
    files = _svg_files(args.input)
    if not files:
        raise ApplyError("no .svg files under %s" % args.input)
    manifest = _load_manifest(args.manifest)
    if manifest:
        by_rel = {common.relpath(p, args.input).lower(): p for p in files}
        by_base = {}
        for path in files:
            by_base.setdefault(os.path.basename(path).lower(), []).append(path)
        resolved = []
        for item in manifest:
            key = item["input"].replace("\\", "/").lower()
            path = by_rel.get(key)
            if path is None and os.path.isabs(item["input"]) and \
                    os.path.isfile(item["input"]):
                path = item["input"]
            if path is None and os.path.basename(key) in by_base:
                options = by_base[os.path.basename(key)]
                if len(options) == 1:
                    path = options[0]
            if path is None:
                raise ApplyError("manifest input not found: %s" % item["input"])
            resolved.append((path, item["output"], item.get("id")))
        return resolved
    selected = _case_figure_paths(args.case, files)
    if selected:
        return [(p, os.path.basename(p), None) for p in selected]
    filtered = []
    for path in files:
        rel = common.relpath(path, args.input).lower()
        parts = rel.split("/")
        if any(part in ("reference", "references", "ref", "style",
                        "template") for part in parts[:-1]):
            continue
        if "-ref" in parts[-1] or "_ref" in parts[-1]:
            continue
        filtered.append(path)
    if not filtered:
        raise ApplyError("all SVGs look like references; pass --manifest or "
                         "--case to select figures")
    return [(p, os.path.basename(p), None) for p in filtered]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run(args):
    spec = st.normalize_style_spec(common.read_json(args.spec))
    report = st.validate_spec(spec)
    if report["status"] != "PASS":
        raise ApplyError("style spec is invalid:\n  " + "\n  ".join(
            report["errors"]))

    spec_canvas = spec.get("canvas") or {}
    figures = resolve_figures(args)
    outputs = set()
    for _src, out_name, _fid in figures:
        name = out_name.replace("\\", "/")
        if name in outputs:
            raise ApplyError("duplicate output name in manifest: %s" % name)
        outputs.add(name)

    pending = []
    logs = []
    all_warnings = []
    total_changes = 0
    for source_path, out_name, figure_id in figures:
        label = common.relpath(source_path, args.input)
        tree = common.parse_svg(source_path)
        root = tree.getroot()
        canvas = common.svg_canvas(root)
        if not canvas.get("width") or not canvas.get("height"):
            raise ApplyError("%s has no width/height; cannot verify canvas"
                             % label)
        want_w = spec_canvas.get("width")
        want_h = spec_canvas.get("height")
        if want_w and want_h:
            if abs(canvas["width"] - want_w) > 0.5 or \
                    abs(canvas["height"] - want_h) > 0.5:
                message = ("%s canvas is %sx%s but spec locks %sx%s"
                           % (label, common.fmt_num(canvas["width"]),
                              common.fmt_num(canvas["height"]),
                              common.fmt_num(want_w), common.fmt_num(want_h)))
                if not args.allow_canvas_mismatch:
                    raise ApplyError(
                        message + ". Re-export at the locked canvas, or set "
                        "the spec canvas to the series canvas, or pass "
                        "--allow-canvas-mismatch to keep the original size "
                        "(the consistency audit will still flag it).")
                all_warnings.append(message + " (kept; audit will flag)")

        mapper, changes, panel_changes, warnings = style_tree(
            tree, spec, args.renumber_panels)
        all_warnings.extend("%s: %s" % (label, w) for w in warnings)
        text = common.svg_to_text(tree)

        out_root = common.parse_svg_text(text).getroot()
        before, after = verify_output(root, out_root, label, canvas,
                                      spec_canvas)
        total_changes += sum(c["count"] for c in changes)
        logs.append({
            "id": figure_id or os.path.splitext(os.path.basename(out_name))[0],
            "input": os.path.abspath(source_path),
            "input_rel": label,
            "output": out_name.replace("\\", "/"),
            "bytes_in": len(common.read_text(source_path).encode("utf-8")),
            "bytes_out": len(text.encode("utf-8")),
            "canvas": {"width": canvas.get("width"),
                       "height": canvas.get("height")},
            "changes": changes,
            "change_count": sum(c["count"] for c in changes),
            "panel_labels": panel_changes,
            "fidelity": {
                "status": "PASS",
                "element_count": len(common.canonical_fidelity(root)),
                "text_elements": count_text(root),
                "fingerprint_before": before,
                "fingerprint_after": after,
            },
        })
        pending.append((out_name.replace("\\", "/"), text))

    result = {
        "schema_version": "1.0",
        "generated_at": now_iso(),
        "spec": {
            "path": os.path.abspath(args.spec),
            "name": spec.get("name"),
            "sha256": common.sha256_file(args.spec),
        },
        "input_root": os.path.abspath(args.input),
        "output_root": os.path.abspath(args.output),
        "dry_run": bool(args.dry_run),
        "figures": logs,
        "summary": {
            "figures": len(logs),
            "changes": total_changes,
            "status": "PASS",
        },
        "warnings": all_warnings,
    }

    if args.dry_run:
        print("dry-run: %d figure(s) would be written, %d style change(s)"
              % (len(logs), total_changes))
        for log in logs:
            print("  %s -> %s (%d changes)"
                  % (log["input_rel"], log["output"], log["change_count"]))
        return 0

    for out_name, text in pending:
        target = os.path.join(args.output, out_name)
        common.write_text(target, text)
    log_path = os.path.join(args.output, "change_log.json")
    common.write_json(log_path, result)
    print("styled %d figure(s), %d change(s); verified content unchanged"
          % (len(logs), total_changes))
    for log in logs:
        print("  %s -> %s (%d changes, %d elements)"
              % (log["input_rel"], log["output"], log["change_count"],
                 log["fidelity"]["element_count"]))
    if all_warnings:
        for warning in all_warnings:
            print("  WARN: %s" % warning)
    print("wrote %s" % log_path)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Deterministically restyle a series of SVG figures.")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--input", required=True, help="directory of figures")
    parser.add_argument("--output", required=True, help="output directory")
    parser.add_argument("--manifest", default=None,
                        help="JSON list mapping input -> output names")
    parser.add_argument("--case", default=None,
                        help="case.json used to select figure files")
    parser.add_argument("--renumber-panels", action="store_true",
                        help="renumber marked panel labels a, b, c ...")
    parser.add_argument("--allow-canvas-mismatch", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.input):
        common.eprint("ERROR: input directory not found: %s" % args.input)
        return 2
    try:
        return run(args)
    except ApplyError as exc:
        common.eprint("ERROR: %s" % exc)
        common.eprint("No output files were written.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
