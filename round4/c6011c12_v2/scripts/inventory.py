#!/usr/bin/env python3
"""Inventory the case inputs before touching any figure.

Scans a directory (the case input, /app/work, or an asset folder) and
reports, for every file: role guess (figure / reference / asset / config /
other, from name keywords), format, byte size, SHA-256 (duplicate
detection), and for images the pixel dimensions and DPI where readable
without third-party libraries (SVG viewBox/width/height, PNG IHDR+pHYs,
JPEG SOF, GIF header). Naming-convention check: figure files should sort
in series order (fig01, fig02, ... or a/b/c); mixed schemes are flagged.

Why first: the scored failure "指定对象和素材是否用对" usually starts as
an inventory failure -- an asset nobody listed, a reference mistaken for a
figure, a duplicate with different content. List first, then map.

Usage: python3 scripts/inventory.py --input <dir> [--out inventory.json]
       [--md inventory.md]
Stdlib only.
"""
import argparse
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import file_sha256, list_files, parse_svg, svg_dimensions  # noqa: E402

ROLE_KEYWORDS = [
    ("reference", ("reference", "ref_", "ref-", "style_ref", "target_style",
                   "样例", "参考")),
    ("asset", ("asset", "icon", "素材", "图标", "logo", "sprite")),
    ("figure", ("fig", "figure", "panel", "图")),
    ("config", ("case.json", "task.md", "style", "spec", "mapping",
                "config", ".json", ".yaml", ".yml", ".toml", ".md")),
]


def guess_role(name):
    low = name.lower()
    for role, keys in ROLE_KEYWORDS:
        if any(k in low for k in keys):
            return role
    return "other"


def png_info(path):
    with open(path, "rb") as fh:
        data = fh.read(65536)
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return {}
    w, h = struct.unpack(">II", data[16:24])
    info = {"width_px": w, "height_px": h}
    idx = data.find(b"pHYs")
    if idx > 0 and idx + 13 <= len(data):
        ppux, ppuy, unit = struct.unpack(">IIB", data[idx + 4:idx + 13])
        if unit == 1 and ppux:
            info["dpi"] = round(ppux * 0.0254)
    return info


def jpeg_info(path):
    with open(path, "rb") as fh:
        data = fh.read(262144)
    if data[:2] != b"\xff\xd8":
        return {}
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return {"width_px": w, "height_px": h}
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        i += 2 + length
    return {}


def image_info(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".svg":
            _, root = parse_svg(path)
            d = svg_dimensions(root)
            info = {k: v for k, v in d.items() if v is not None}
            info["vector"] = True
            return info
        if ext == ".png":
            return png_info(path)
        if ext in (".jpg", ".jpeg"):
            return jpeg_info(path)
        if ext == ".gif":
            with open(path, "rb") as fh:
                head = fh.read(10)
            w, h = struct.unpack("<HH", head[6:10])
            return {"width_px": w, "height_px": h}
    except Exception as exc:
        return {"error": str(exc)}
    return {}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="inventory.json")
    ap.add_argument("--md")
    ap.add_argument("--min-dpi", type=int, default=300,
                    help="flag raster figures below this DPI (default 300)")
    ap.add_argument("--min-width-px", type=int, default=1000,
                    help="flag raster figures narrower than this")
    args = ap.parse_args()

    if os.path.isdir(args.input):
        paths = list_files(args.input)
    else:
        paths = [args.input]
    entries, by_hash = [], {}
    for p in paths:
        rel = os.path.relpath(p, args.input) if os.path.isdir(args.input) \
            else os.path.basename(p)
        entry = {"path": rel, "role_guess": guess_role(os.path.basename(p)),
                 "format": os.path.splitext(p)[1].lower().lstrip("."),
                 "bytes": os.path.getsize(p), "sha256": file_sha256(p)}
        entry.update(image_info(p))
        entries.append(entry)
        by_hash.setdefault(entry["sha256"], []).append(rel)

    warnings = []
    for h, names in by_hash.items():
        if len(names) > 1:
            warnings.append("duplicate content (same sha256): %s"
                            % ", ".join(names))
    figs = [e for e in entries if e["role_guess"] == "figure"]
    numbered = [e["path"] for e in figs
                if re.search(r"\d+", os.path.basename(e["path"]))]
    if figs and len(numbered) < len(figs):
        warnings.append("some figure files carry no number; series order "
                        "is ambiguous: %s"
                        % ", ".join(e["path"] for e in figs
                                    if e["path"] not in numbered))
    for e in entries:
        if e["format"] in ("png", "jpg", "jpeg") \
                and e["role_guess"] in ("figure", "reference"):
            if e.get("dpi") and e["dpi"] < args.min_dpi:
                warnings.append("%s: %d DPI < %d (print may look soft)"
                                % (e["path"], e["dpi"], args.min_dpi))
            if e.get("width_px") and e["width_px"] < args.min_width_px:
                warnings.append("%s: width %d px < %d"
                                % (e["path"], e["width_px"],
                                   args.min_width_px))
        if e["bytes"] == 0:
            warnings.append("%s: empty file" % e["path"])

    report = {"input": args.input, "file_count": len(entries),
              "roles": {r: sum(1 for e in entries if e["role_guess"] == r)
                        for r in ("figure", "reference", "asset",
                                  "config", "other")},
              "warnings": warnings, "files": entries}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    if args.md:
        lines = ["# Input inventory", "",
                 "%d files: %s" % (len(entries), report["roles"]), "",
                 "| Path | Role | Format | Size | Dimensions |",
                 "|---|---|---|---|---|"]
        for e in entries:
            dim = ("%sx%s" % (e.get("width_px"), e.get("height_px"))
                   if e.get("width_px") else "-")
            if e.get("dpi"):
                dim += " @%ddpi" % e["dpi"]
            lines.append("| %s | %s | %s | %d B | %s |"
                         % (e["path"], e["role_guess"], e["format"],
                            e["bytes"], dim))
        if warnings:
            lines += ["", "## Warnings"] + ["- " + w for w in warnings]
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    print("%d files  roles=%s  warnings=%d -> %s"
          % (len(entries), report["roles"], len(warnings), args.out))
    for w in warnings:
        print("  WARN:", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
