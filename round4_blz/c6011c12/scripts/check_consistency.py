"""Audit a restyled figure series against the locked style spec.

Checks, per SVG:
  * canvas equals the spec canvas;
  * every colour is within CIE76 delta-E tolerance of the palette
    (reports the nearest palette colour and its delta-E);
  * exactly one font family is used and it matches the spec;
  * font sizes and stroke widths sit on the spec tiers;
  * marked panel labels are sequential a, b, c ...;
  * data-asset markers have consistent counts;
  * the content fingerprint from change_log.json is unchanged
    (tamper detection).

Every figure also has to parse.  A single ERROR makes the whole audit FAIL
(exit 1); warnings are reported but do not fail the audit unless --strict.

Usage:
    python check_consistency.py --spec style_spec.json \
        --input /app/output/figures [--change-log .../change_log.json] \
        [--case /input/case.json] [--json report.json] [--md report.md]
"""

import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import style_tokens as st  # noqa: E402

COLOR_PROPS = ("fill", "stroke", "stop-color", "flood-color",
               "lighting-color", "color")
ERROR = "ERROR"
WARN = "WARN"
INFO = "INFO"


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _issue(issues, level, code, message, **extra):
    item = {"level": level, "code": code, "message": message}
    item.update(extra)
    issues.append(item)


def _svg_files(directory):
    files = []
    for root, dirs, names in os.walk(directory):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.lower().endswith(".svg") and not name.startswith("."):
                files.append(os.path.join(root, name))
    return files


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------

def collect_colors(root):
    """Return {hex: {'count': n, 'props': {prop: n}, 'sources': set}}."""
    colors = {}

    def add(value, prop, source):
        parsed = common.parse_color(value)
        if parsed is None:
            return
        hexv = common.rgb_to_hex(parsed)
        slot = colors.setdefault(hexv, {"count": 0, "props": {},
                                        "sources": set()})
        slot["count"] += 1
        slot["props"][prop] = slot["props"].get(prop, 0) + 1
        slot["sources"].add(source)

    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        for prop in COLOR_PROPS:
            value, _channel = common.get_prop(el, prop)
            if value is not None:
                add(value, prop, "attribute")
        if common.local_name(el.tag) == "style" and (el.text or "").strip():
            for prop, token in common.css_color_tokens(el.text):
                add(token, prop, "css")
    return colors


def collect_fonts(root):
    families = []
    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        value, _channel = common.get_prop(el, "font-family")
        if value:
            families.append(value.strip())
        if common.local_name(el.tag) == "style" and (el.text or "").strip():
            for value in common.css_font_families(el.text):
                families.append(value.strip())
    bases = []
    for value in families:
        base = common.font_family_base(value)
        if base and base not in bases:
            bases.append(base)
    return families, bases


def collect_lengths(root, prop):
    values = []
    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        value, _channel = common.get_prop(el, prop)
        if value is not None:
            px, _unit = common.parse_length(value)
            if px is not None:
                values.append(px)
        if common.local_name(el.tag) == "style" and (el.text or "").strip():
            for css_prop, px in common.css_sizes(el.text):
                if css_prop == prop:
                    values.append(px)
    return values


def collect_panel_labels(root):
    labels = []
    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        if not common.is_panel_element(el):
            continue
        letter = common.panel_letter(el)
        if letter:
            labels.append(letter)
    return labels


def collect_assets(root):
    counts = {}
    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        token = el.get("data-asset")
        if token:
            counts[token] = counts.get(token, 0) + 1
    return counts


# ---------------------------------------------------------------------------
# Spec-derived expectations
# ---------------------------------------------------------------------------

def expected_letters(count):
    letters = "abcdefghijklmnopqrstuvwxyz"
    out = []
    for index in range(count):
        if index < len(letters):
            out.append(letters[index])
        else:
            out.append(letters[index // len(letters) - 1] +
                       letters[index % len(letters)])
    return out


def expected_assets(case_path):
    """Extract declared asset counts from case.json, if any."""
    if not case_path or not os.path.isfile(case_path):
        return {}
    try:
        case = common.read_json(case_path)
    except Exception:
        return {}
    wanted = {}
    stack = [case]
    seen = 0
    while stack and seen < 5000:
        node = stack.pop()
        seen += 1
        if isinstance(node, dict):
            for key in ("asset_mapping", "assets", "asset_counts"):
                value = node.get(key)
                if isinstance(value, dict):
                    for name, item in value.items():
                        if isinstance(item, dict):
                            count = item.get("count") or item.get(
                                "expected_count") or item.get("min_count")
                            if isinstance(count, int):
                                wanted[str(name)] = count
                        elif isinstance(item, int):
                            wanted[str(name)] = item
                elif isinstance(value, list):
                    for item in value:
                        if not isinstance(item, dict):
                            continue
                        name = item.get("id") or item.get("name") or \
                            item.get("asset") or item.get("token")
                        count = item.get("count") or item.get(
                            "expected_count") or item.get("min_count")
                        if name and isinstance(count, int):
                            wanted[str(name)] = count
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return wanted


# ---------------------------------------------------------------------------
# Per-figure audit
# ---------------------------------------------------------------------------

def audit_figure(path, rel, spec, allowed, tolerance, font_base, size_tiers,
                 width_tiers, log_entry, strict):
    issues = []
    checks = {}
    data = {
        "file": rel,
        "canvas": None,
        "colors": {},
        "fonts": [],
        "font_sizes": [],
        "stroke_widths": [],
        "panel_labels": [],
        "assets": {},
    }
    try:
        tree = common.parse_svg(path)
        root = tree.getroot()
    except Exception as exc:
        _issue(issues, ERROR, "parse", "cannot parse SVG: %s" % exc)
        return {"file": rel, "status": "FAIL", "checks": checks,
                "issues": issues}, data

    # Canvas
    canvas = common.svg_canvas(root)
    spec_canvas = spec.get("canvas") or {}
    want_w, want_h = spec_canvas.get("width"), spec_canvas.get("height")
    data["canvas"] = {"width": canvas.get("width"),
                      "height": canvas.get("height")}
    if not canvas.get("width") or not canvas.get("height"):
        _issue(issues, ERROR, "canvas-missing",
               "SVG has no resolvable width/height")
        checks["canvas"] = "FAIL"
    elif want_w and want_h and (
            abs(canvas["width"] - want_w) > 0.5 or
            abs(canvas["height"] - want_h) > 0.5):
        _issue(issues, ERROR, "canvas-mismatch",
               "canvas %sx%s differs from spec %sx%s"
               % (common.fmt_num(canvas["width"]),
                  common.fmt_num(canvas["height"]),
                  common.fmt_num(want_w), common.fmt_num(want_h)))
        checks["canvas"] = "FAIL"
    else:
        checks["canvas"] = "PASS"

    # Colours
    colors = collect_colors(root)
    data["colors"] = {hexv: info["count"] for hexv, info in colors.items()}
    offenders = []
    nearest_rows = []
    for hexv, info in sorted(colors.items(),
                             key=lambda kv: (-kv[1]["count"], kv[0])):
        rgb = common.hex_to_rgb(hexv)
        name, target, de = common.nearest_color(rgb, allowed)
        nearest_rows.append({"hex": hexv, "nearest": target,
                             "name": name, "delta_e": round(de, 2),
                             "count": info["count"],
                             "props": sorted(info["props"])})
        if target is None:
            offenders.append((hexv, None, 999.0, info))
        elif de > tolerance:
            offenders.append((hexv, target, de, info))
    if offenders:
        details = "; ".join(
            "%s (nearest %s, deltaE=%.1f, %d use(s))"
            % (hexv, target, de, info["count"])
            for hexv, target, de, info in offenders[:8])
        _issue(issues, ERROR, "palette-off",
               "%d colour(s) outside the palette tolerance %.1f: %s"
               % (len(offenders), tolerance, details))
        checks["palette"] = "FAIL"
    elif not colors:
        _issue(issues, WARN, "no-colours",
               "no explicit colours found; the figure may rely on defaults")
        checks["palette"] = "WARN"
    else:
        checks["palette"] = "PASS"
    data["nearest_colors"] = nearest_rows

    # Font family
    raw_families, bases = collect_fonts(root)
    data["fonts"] = bases
    spec_base = common.font_family_base(font_base)
    checks["fonts"] = "PASS"
    if len(bases) > 1:
        _issue(issues, ERROR, "font-multiple",
               "multiple font families in one figure: %s" % ", ".join(bases))
        checks["fonts"] = "FAIL"
    elif bases and spec_base and bases[0] != spec_base:
        _issue(issues, ERROR, "font-mismatch",
               "font family %r differs from spec %r"
               % (bases[0], spec_base))
        checks["fonts"] = "FAIL"
    elif not bases:
        _issue(issues, WARN, "font-missing",
               "no explicit font-family; rendering depends on the viewer "
               "default")
        checks["fonts"] = "WARN"

    # Font sizes
    sizes = collect_lengths(root, "font-size")
    data["font_sizes"] = sorted(set(round(s, 2) for s in sizes))
    bad_sizes = []
    for value in sizes:
        nearest = min(size_tiers, key=lambda t: abs(t - value)) if size_tiers else None
        if nearest is None or abs(nearest - value) > 0.6:
            bad_sizes.append((value, nearest))
    if bad_sizes:
        _issue(issues, ERROR, "font-size-off-tier",
               "%d font size(s) off the tier ladder: %s"
               % (len(bad_sizes),
                  ", ".join("%.2fpx (nearest %s)" %
                            (v, common.fmt_num(n)) for v, n in bad_sizes[:8])))
        checks["font_sizes"] = "FAIL"
    elif not sizes:
        _issue(issues, INFO, "font-size-none",
               "no explicit font-size; inherited default used")
        checks["font_sizes"] = "INFO"
    else:
        checks["font_sizes"] = "PASS"

    # Stroke widths
    widths = collect_lengths(root, "stroke-width")
    data["stroke_widths"] = sorted(set(round(w, 2) for w in widths))
    bad_widths = []
    for value in widths:
        nearest = min(width_tiers, key=lambda t: abs(t - value)) if width_tiers else None
        if nearest is None or abs(nearest - value) > 0.25:
            bad_widths.append((value, nearest))
    if bad_widths:
        _issue(issues, ERROR, "stroke-width-off-tier",
               "%d stroke width(s) off the tier ladder: %s"
               % (len(bad_widths),
                  ", ".join("%.2fpx (nearest %s)" %
                            (v, common.fmt_num(n)) for v, n in bad_widths[:8])))
        checks["stroke_widths"] = "FAIL"
    elif not widths:
        checks["stroke_widths"] = "INFO"
    else:
        checks["stroke_widths"] = "PASS"

    # Panel labels
    labels = collect_panel_labels(root)
    data["panel_labels"] = labels
    if len(labels) == 1:
        # A single panel letter per figure is validated as a series below.
        checks["panel_labels"] = "PASS"
    elif labels:
        expected = expected_letters(len(labels))
        got = [label.lower() for label in labels]
        if got != expected:
            _issue(issues, ERROR, "panel-sequence",
                   "panel labels %s are not sequential (expected %s)"
                   % ("".join(got), "".join(expected)))
            checks["panel_labels"] = "FAIL"
        else:
            checks["panel_labels"] = "PASS"
    else:
        checks["panel_labels"] = "INFO"

    # data-asset markers
    assets = collect_assets(root)
    data["assets"] = assets
    if assets:
        checks["assets"] = "PASS"
    else:
        checks["assets"] = "INFO"

    # Tamper / content fingerprint from change_log
    if log_entry:
        expected_fp = (log_entry.get("fidelity") or {}).get(
            "fingerprint_after")
        if expected_fp:
            actual_fp = common.fidelity_fingerprint(root)
            if actual_fp != expected_fp:
                _issue(issues, ERROR, "content-tampered",
                       "content fingerprint changed since apply_style "
                       "(expected %s..., got %s...); text, geometry, "
                       "structure or attributes were modified"
                       % (expected_fp[:12], actual_fp[:12]))
                checks["fidelity"] = "FAIL"
            else:
                checks["fidelity"] = "PASS"
        else:
            checks["fidelity"] = "SKIP"
            _issue(issues, WARN, "no-fingerprint",
                   "change_log entry has no fingerprint; tamper check skipped")
    else:
        checks["fidelity"] = "SKIP"
        _issue(issues, INFO, "no-change-log",
               "no change_log entry for this figure; tamper check skipped")

    # CJK fallback sanity
    text_all = "".join(common.element_text(el) for el in common.iter_elements(root)
                       if isinstance(el.tag, str))
    if common.has_cjk(text_all):
        cjk_ok = any(any(token in str(s).lower() for token in
                         ("cjk", "yahei", "simsun", "song", "hei", "pingfang",
                          "noto sans sc", "source han"))
                     for s in raw_families)
        if not cjk_ok:
            _issue(issues, WARN, "cjk-fallback",
                   "figure contains CJK text but the font stack has no "
                   "explicit CJK fallback")

    if strict:
        for issue in issues:
            if issue["level"] == WARN:
                issue["level"] = ERROR
    status = "FAIL" if any(i["level"] == ERROR for i in issues) else "PASS"
    return {"file": rel, "status": status, "checks": checks,
            "issues": issues}, data


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def render_markdown(report):
    lines = []
    lines.append("# Consistency report")
    lines.append("")
    lines.append("**Status: %s** - %d figure(s), %d passed, %d failed; "
                 "%d error(s), %d warning(s)."
                 % (report["status"], report["summary"]["figures"],
                    report["summary"]["passed"], report["summary"]["failed"],
                    report["summary"]["errors"],
                    report["summary"]["warnings"]))
    lines.append("")
    lines.append("Spec: `%s` (%s), tolerance deltaE %.1f."
                 % (report["spec"]["name"], report["spec"]["path"],
                    report["palette"]["tolerance"]))
    lines.append("")
    lines.append("| figure | status | canvas | palette | fonts | sizes | "
                 "strokes | panels | fidelity |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for fig in report["figures"]:
        c = fig["checks"]
        lines.append("| `%s` | %s | %s | %s | %s | %s | %s | %s | %s |"
                     % (fig["file"], fig["status"], c.get("canvas", "-"),
                        c.get("palette", "-"), c.get("fonts", "-"),
                        c.get("font_sizes", "-"), c.get("stroke_widths", "-"),
                        c.get("panel_labels", "-"), c.get("fidelity", "-")))
    if report.get("issues"):
        lines.append("")
        lines.append("## Issues")
        lines.append("")
        for item in report["issues"]:
            lines.append("- **%s** `%s` (%s): %s"
                         % (item["level"], item["code"], item["file"],
                            item["message"]))
    if report.get("palette", {}).get("colors"):
        lines.append("")
        lines.append("## Palette check")
        lines.append("")
        lines.append("| colour | uses | nearest palette | deltaE | status |")
        lines.append("|---|---|---|---|---|")
        for row in report["palette"]["colors"]:
            status = "PASS" if row["delta_e"] <= report["palette"]["tolerance"] \
                else "FAIL"
            lines.append("| %s | %d | %s | %.2f | %s |"
                         % (row["hex"], row["count"], row["nearest"],
                            row["delta_e"], status))
    if report.get("limitations"):
        lines.append("")
        lines.append("## Limitations")
        lines.append("")
        for item in report["limitations"]:
            lines.append("- %s" % item)
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Audit figure-series consistency against a style spec.")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--input", required=True, help="directory of outputs")
    parser.add_argument("--change-log", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--json", default=None)
    parser.add_argument("--md", default=None)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.input):
        common.eprint("ERROR: input directory not found: %s" % args.input)
        return 2
    try:
        raw_spec = common.read_json(args.spec)
    except Exception as exc:
        common.eprint("ERROR: cannot read style spec: %s" % exc)
        return 2
    spec = st.normalize_style_spec(raw_spec)
    validation = st.validate_spec(spec)
    limitations = []
    if validation["status"] != "PASS":
        limitations.append("style spec is invalid: " + "; ".join(
            validation["errors"]))

    tolerance = float(spec.get("tolerance", 6.0))
    allowed = common.color_role_table(spec)
    if not allowed:
        common.eprint("ERROR: style spec has no usable colours")
        return 2
    font_base = st.font_family(spec)
    size_tiers = [float(x) for x in (spec.get("font_sizes") or [])]
    size_tiers += [float(x) for x in (spec.get("font_size_roles") or {}).values()
                   if float(x) not in size_tiers]
    width_tiers = [float(x) for x in (spec.get("stroke_widths") or [])]
    width_tiers += [float(x) for x in
                    (spec.get("stroke_width_roles") or {}).values()
                    if float(x) not in width_tiers]

    log_path = args.change_log
    if not log_path:
        candidate = os.path.join(args.input, "change_log.json")
        if os.path.isfile(candidate):
            log_path = candidate
    log_entries = {}
    if log_path:
        try:
            log = common.read_json(log_path)
            for entry in log.get("figures") or []:
                name = entry.get("output") or entry.get("output_rel")
                if name:
                    log_entries[name.replace("\\", "/").lower()] = entry
            if log.get("spec", {}).get("sha256") and \
                    log["spec"]["sha256"] != common.sha256_file(args.spec):
                limitations.append("change_log was produced with a different "
                                   "style spec (sha256 mismatch)")
        except Exception as exc:
            limitations.append("change_log could not be read: %s" % exc)

    files = _svg_files(args.input)
    figure_reports = []
    figure_data = []
    for path in files:
        rel = common.relpath(path, args.input)
        entry = log_entries.get(rel.lower())
        report, data = audit_figure(
            path, rel, spec, allowed, tolerance, font_base, size_tiers,
            width_tiers, entry, args.strict)
        figure_reports.append(report)
        data["status"] = report["status"]
        figure_data.append(data)

    # Cross-figure checks
    cross_issues = []
    canvases = {}
    fonts_seen = set()
    sizes_seen = set()
    widths_seen = set()
    for data in figure_data:
        canvas = data.get("canvas") or {}
        if canvas.get("width") and canvas.get("height"):
            key = "%sx%s" % (common.fmt_num(canvas["width"]),
                             common.fmt_num(canvas["height"]))
            canvases[key] = canvases.get(key, 0) + 1
        fonts_seen.update(data.get("fonts") or [])
        sizes_seen.update(data.get("font_sizes") or [])
        widths_seen.update(data.get("stroke_widths") or [])
    if len(canvases) > 1:
        cross_issues.append({
            "level": ERROR, "code": "canvas-inconsistent", "file": "-",
            "message": "canvases differ across the series: %s"
                       % ", ".join("%s (%d)" % (k, v)
                                   for k, v in sorted(canvases.items()))})
    if len(fonts_seen) > 1:
        cross_issues.append({
            "level": ERROR, "code": "fonts-inconsistent", "file": "-",
            "message": "font families differ across the series: %s"
                       % ", ".join(sorted(fonts_seen))})
    single_panels = [(data["file"], data["panel_labels"][0].lower())
                     for data in figure_data if len(data.get("panel_labels")
                                                   or []) == 1]
    if len(single_panels) == len(figure_data) and len(single_panels) > 1:
        got = [letter for _file, letter in single_panels]
        expected = expected_letters(len(single_panels))
        if got != expected:
            cross_issues.append({
                "level": ERROR, "code": "panel-sequence", "file": "-",
                "message": "one panel per figure, but the series letters are "
                           "%s instead of %s" % ("".join(got),
                                                 "".join(expected))})
    if args.strict:
        for issue in cross_issues:
            pass

    declared = expected_assets(args.case)
    if declared:
        totals = {}
        for data in figure_data:
            for name, count in (data.get("assets") or {}).items():
                totals[name] = totals.get(name, 0) + count
        for name, want in sorted(declared.items()):
            got = totals.get(name, 0)
            if got != want:
                cross_issues.append({
                    "level": ERROR, "code": "asset-count", "file": "-",
                    "message": "asset %r used %d time(s) across the series, "
                               "case expects %d" % (name, got, want)})
    elif not any(d.get("assets") for d in figure_data):
        limitations.append("no data-asset markers in the output; object/asset "
                           "counts could not be machine-verified")

    all_issues = []
    for report in figure_reports:
        for issue in report["issues"]:
            issue = dict(issue)
            issue["file"] = report["file"]
            all_issues.append(issue)
    all_issues.extend(cross_issues)
    errors = [i for i in all_issues if i["level"] == ERROR]
    warnings = [i for i in all_issues if i["level"] == WARN]

    status = "FAIL" if errors else "PASS"
    summary = {
        "figures": len(figure_reports),
        "passed": sum(1 for r in figure_reports if r["status"] == "PASS"),
        "failed": sum(1 for r in figure_reports if r["status"] != "PASS"),
        "errors": len(errors),
        "warnings": len(warnings),
        "canvases": canvases,
        "fonts": sorted(fonts_seen),
        "font_sizes": sorted(sizes_seen),
        "stroke_widths": sorted(widths_seen),
    }
    palette_rows = []
    for data in figure_data:
        palette_rows.extend(data.get("nearest_colors") or [])
    # de-duplicate palette rows by colour
    seen = {}
    for row in palette_rows:
        if row["hex"] not in seen:
            seen[row["hex"]] = dict(row)
        else:
            seen[row["hex"]]["count"] += row["count"]
    palette_rows = sorted(seen.values(), key=lambda r: (-r["count"], r["hex"]))

    report = {
        "schema_version": "1.0",
        "generated_at": now_iso(),
        "status": status,
        "spec": {
            "path": os.path.abspath(args.spec),
            "name": spec.get("name"),
            "sha256": common.sha256_file(args.spec),
        },
        "input_root": os.path.abspath(args.input),
        "change_log": os.path.abspath(log_path) if log_path else None,
        "palette": {
            "tolerance": tolerance,
            "allowed": [{"name": n, "hex": h} for n, h in allowed],
            "colors": palette_rows,
        },
        "figures": figure_reports,
        "cross_figure": {
            "canvases": canvases,
            "fonts": sorted(fonts_seen),
            "font_sizes": sorted(sizes_seen),
            "stroke_widths": sorted(widths_seen),
            "declared_assets": declared,
            "issues": cross_issues,
        },
        "issues": all_issues,
        "summary": summary,
        "limitations": limitations,
    }

    json_path = args.json or os.path.join(args.input, "consistency_report.json")
    md_path = args.md or os.path.join(args.input, "consistency_report.md")
    common.write_json(json_path, report)
    common.write_text(md_path, render_markdown(report))

    print("consistency: %s - %d figure(s), %d error(s), %d warning(s)"
          % (status, len(figure_reports), len(errors), len(warnings)))
    for issue in all_issues[:20]:
        print("  %s [%s] %s: %s" % (issue["level"], issue["code"],
                                    issue["file"], issue["message"]))
    print("wrote %s and %s" % (json_path, md_path))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
