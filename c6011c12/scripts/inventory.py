"""Inventory an input directory for the figure-series style-unification skill.

Scans every regular file, hashes it, classifies it as figure / reference /
asset / config, reads SVG/PNG/JPEG dimensions, finds duplicate files and
writes inventory.json + inventory.md.

Usage:
    python inventory.py --input /input --out /app/work/inventory.json \
        --md /app/work/inventory.md [--case /input/case.json]
"""

import argparse
import datetime
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

VISUAL_EXT = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf",
              ".eps", ".ai", ".tif", ".tiff", ".bmp"}
CONFIG_EXT = {".json", ".yaml", ".yml", ".md", ".txt", ".csv", ".tsv",
              ".toml", ".ini"}

ROLE_KEYWORDS = {
    "figure": ("figure", "figures", "fig", "figs", "figure_files",
               "source_figures", "panels"),
    "reference": ("reference", "references", "ref", "style", "style_brief",
                  "style_reference", "target", "template", "example"),
    "asset": ("asset", "assets", "icon", "icons", "material", "materials",
              "logo", "logos", "element", "elements", "素材"),
    "config": ("config", "configuration", "meta", "metadata", "settings",
               "brief", "spec", "contract"),
}


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def read_png_size(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(33)
        if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
            return None
        w, h = struct.unpack(">II", head[16:24])
        return {"width": w, "height": h}
    except Exception:
        return None


def read_jpeg_size(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        if not data.startswith(b"\xff\xd8"):
            return None
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0xD9):
                i += 2
                continue
            length = (data[i + 2] << 8) + data[i + 3]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h = (data[i + 5] << 8) + data[i + 6]
                w = (data[i + 7] << 8) + data[i + 8]
                return {"width": w, "height": h}
            i += 2 + length
    except Exception:
        return None


def svg_info(path):
    try:
        tree = common.parse_svg(path)
    except Exception as exc:
        return {"error": str(exc)}
    root = tree.getroot()
    canvas = common.svg_canvas(root)
    elements = 0
    texts = 0
    for el in common.iter_elements(root):
        if not isinstance(el.tag, str):
            continue
        elements += 1
        if common.local_name(el.tag) == "text":
            texts += 1
    return {
        "width": canvas["width"],
        "height": canvas["height"],
        "viewBox": canvas["viewBox"],
        "elements": elements,
        "text_elements": texts,
    }


def visual_info(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".svg":
        return svg_info(path)
    if ext == ".png":
        size = read_png_size(path)
        return dict(size) if size else {}
    if ext in (".jpg", ".jpeg"):
        size = read_jpeg_size(path)
        return dict(size) if size else {}
    return {}


def _iter_case_paths(obj, hint=None, depth=0):
    if depth > 8:
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            lowered = str(key).lower()
            next_hint = hint
            if lowered in ("used_in", "appears_in", "figure_files",
                           "source_figures"):
                next_hint = "figure"
            else:
                for role, words in ROLE_KEYWORDS.items():
                    if any(word in lowered for word in words):
                        next_hint = role
                        break
            for item in _iter_case_paths(value, next_hint, depth + 1):
                yield item
    elif isinstance(obj, list):
        for value in obj:
            for item in _iter_case_paths(value, hint, depth + 1):
                yield item
    elif isinstance(obj, str):
        if hint and ("/" in obj or "\\" in obj or
                     os.path.splitext(obj)[1].lower() in VISUAL_EXT):
            yield hint, obj


def case_roles(case_path, files):
    """Map files to roles named explicitly in case.json."""
    if not case_path or not os.path.isfile(case_path):
        return {}, None
    try:
        case = common.read_json(case_path)
    except Exception:
        return {}, None
    hints = {}
    unresolved = []
    by_base = {}
    by_rel = {}
    for record in files:
        by_base.setdefault(os.path.basename(record["rel"]).lower(), []).append(
            record["rel"])
        by_rel[record["rel"].lower()] = record["rel"]
    for role, raw in _iter_case_paths(case):
        candidate = raw.replace("\\", "/").lstrip("./")
        base = os.path.basename(candidate).lower()
        match = by_rel.get(candidate.lower())
        if not match and base in by_base and len(by_base[base]) == 1:
            match = by_base[base][0]
        if match:
            hints[match] = role
        elif os.path.splitext(base)[1].lower() in VISUAL_EXT:
            unresolved.append({"path": raw, "role": role})
    return hints, {"case_id": case.get("case_id") or case.get("id"),
                   "unresolved_paths": unresolved}


def heuristic_role(rel, ext):
    lowered = rel.lower().replace("\\", "/")
    parts = lowered.split("/")
    dirs = parts[:-1]
    name = parts[-1]
    for directory in dirs:
        if any(word in directory for word in ("reference", "ref_", "style")):
            return "reference", "directory name"
        if any(word in directory for word in ("asset", "icon", "logo",
                                               "material")):
            return "asset", "directory name"
        if any(word in directory for word in ("config", "meta")):
            return "config", "directory name"
    if ext in CONFIG_EXT:
        return "config", "text/config extension"
    if re.search(r"(^|[-_])(ref|reference|style|template|brief)([-_.]|$)",
                 name):
        return "reference", "filename token"
    if re.search(r"(^|[-_])(asset|icon|logo|material)([-_.]|$)", name):
        return "asset", "filename token"
    if re.search(r"(fig|figure|panel|chart|plot|scheme|graph)", name):
        return "figure", "filename token"
    if ext in VISUAL_EXT:
        return "figure", "visual extension (default)"
    return "config", "fallback"


def build_inventory(input_dir, case_path):
    input_dir = os.path.abspath(input_dir)
    records = []
    warnings = []
    for root, dirs, filenames in os.walk(input_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            full = os.path.join(root, filename)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            rel = common.relpath(full, input_dir)
            ext = os.path.splitext(filename)[1].lower()
            record = {
                "path": full,
                "rel": rel,
                "ext": ext,
                "bytes": os.path.getsize(full),
                "sha256": common.sha256_file(full),
                "role": None,
                "role_reason": None,
                "visual": {},
                "duplicate_of": None,
            }
            if ext in VISUAL_EXT:
                record["visual"] = visual_info(full)
                if record["visual"].get("error"):
                    warnings.append("cannot parse %s: %s"
                                    % (rel, record["visual"]["error"]))
            records.append(record)

    hints, case_meta = case_roles(case_path, records)
    for record in records:
        if record["rel"] in hints:
            record["role"] = hints[record["rel"]]
            record["role_reason"] = "case.json"
        else:
            role, reason = heuristic_role(record["rel"], record["ext"])
            record["role"] = role
            record["role_reason"] = reason
        visual = record["visual"]
        if visual.get("width") and visual.get("height"):
            if min(visual["width"], visual["height"]) < 120 and \
                    record["ext"] in (".png", ".jpg", ".jpeg", ".webp"):
                warnings.append(
                    "%s: low-resolution raster (%dx%d); upscaling will blur"
                    % (record["rel"], visual["width"], visual["height"]))

    by_hash = {}
    for record in records:
        by_hash.setdefault(record["sha256"], []).append(record)
    duplicates = []
    for digest, group in by_hash.items():
        if len(group) < 2:
            continue
        first = group[0]["rel"]
        for record in group[1:]:
            record["duplicate_of"] = first
        duplicates.append({
            "sha256": digest,
            "files": [r["rel"] for r in group],
            "keep": first,
        })
    if duplicates:
        warnings.append("%d duplicate file group(s) found; keep one copy and "
                        "point the case at it" % len(duplicates))

    figures = [r["rel"] for r in records if r["role"] == "figure"]
    summary = {
        "files": len(records),
        "bytes": sum(r["bytes"] for r in records),
        "by_role": {
            role: sum(1 for r in records if r["role"] == role)
            for role in ("figure", "reference", "asset", "config")
        },
        "figures": len(figures),
        "duplicates": len(duplicates),
        "warnings": len(warnings),
        "unresolved_case_paths": len(
            (case_meta or {}).get("unresolved_paths") or []),
    }
    return {
        "schema_version": "1.0",
        "generated_at": now_iso(),
        "input_root": input_dir,
        "case": case_meta,
        "summary": summary,
        "files": records,
        "figures": figures,
        "duplicates": duplicates,
        "warnings": warnings,
    }


def render_markdown(inv):
    lines = []
    lines.append("# Input inventory")
    lines.append("")
    lines.append("Root: `%s`" % inv["input_root"])
    if inv.get("case") and inv["case"].get("case_id"):
        lines.append("")
        lines.append("Case id: `%s`" % inv["case"]["case_id"])
    s = inv["summary"]
    lines.append("")
    lines.append("**%d files**, %d figure(s), %d reference(s), %d asset(s), "
                 "%d config(s); %d duplicate group(s), %d warning(s)."
                 % (s["files"], s["by_role"]["figure"],
                    s["by_role"]["reference"], s["by_role"]["asset"],
                    s["by_role"]["config"], s["duplicates"], s["warnings"]))
    lines.append("")
    lines.append("| # | file | role | size | dimensions / detail | sha256 |")
    lines.append("|---|---|---|---|---|---|")
    for index, record in enumerate(inv["files"], 1):
        visual = record.get("visual") or {}
        detail = ""
        if visual.get("width") and visual.get("height"):
            detail = "%sx%s" % (common.fmt_num(visual["width"]),
                                common.fmt_num(visual["height"]))
            if visual.get("elements") is not None:
                detail += ", %d elements" % visual["elements"]
            if visual.get("text_elements") is not None:
                detail += ", %d text" % visual["text_elements"]
        note = ""
        if record.get("duplicate_of"):
            note = " (duplicate of `%s`)" % record["duplicate_of"]
        lines.append("| %d | `%s` | %s | %d B | %s | `%s`%s |"
                     % (index, record["rel"], record["role"],
                        record["bytes"], detail, record["sha256"][:12], note))
    if inv["warnings"]:
        lines.append("")
        lines.append("## Warnings")
        lines.append("")
        for warning in inv["warnings"]:
            lines.append("- %s" % warning)
    if inv.get("case") and inv["case"].get("unresolved_paths"):
        lines.append("")
        lines.append("## Case paths not found under the input root")
        lines.append("")
        for item in inv["case"]["unresolved_paths"]:
            lines.append("- `%s` (declared as %s)" % (item["path"],
                                                      item["role"]))
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inventory figure-series inputs (std-lib only).")
    parser.add_argument("--input", required=True, help="input directory")
    parser.add_argument("--out", default="inventory.json")
    parser.add_argument("--md", default="inventory.md")
    parser.add_argument("--case", default=None,
                        help="case.json (default: <input>/case.json if present)")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.input):
        common.eprint("ERROR: input directory not found: %s" % args.input)
        return 2
    case_path = args.case
    if not case_path:
        candidate = os.path.join(args.input, "case.json")
        if os.path.isfile(candidate):
            case_path = candidate
        else:
            candidate = os.path.join(os.path.dirname(os.path.abspath(
                args.input)), "case.json")
            if os.path.isfile(candidate):
                case_path = candidate
    inventory = build_inventory(args.input, case_path)
    common.write_json(args.out, inventory)
    common.write_text(args.md, render_markdown(inventory))
    s = inventory["summary"]
    print("inventory: %d files (%d figures, %d references, %d assets, "
          "%d configs), %d duplicate group(s), %d warning(s)"
          % (s["files"], s["by_role"]["figure"], s["by_role"]["reference"],
             s["by_role"]["asset"], s["by_role"]["config"], s["duplicates"],
             s["warnings"]))
    print("wrote %s and %s" % (args.out, args.md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
