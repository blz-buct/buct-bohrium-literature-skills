#!/usr/bin/env python3
"""make_template.py - materialise a real .pptx template from template-spec.json.

The template spec is a small, reviewable JSON document describing the slide
size, theme colours/fonts, and the layout/placeholder geometry that the deck
must inherit.  This script validates it and writes a genuine OOXML template
(master + layouts + theme + notes master) that both python-pptx and the
hand-written fallback can consume.  It is also the reproducibility anchor for
the examples: the same spec always produces the same template.

Usage:
  python make_template.py --spec template-spec.json --out template.pptx
"""

import argparse
import sys
from pathlib import Path

from _common import (
    SkillError,
    die,
    log,
    warn,
    ensure_dir,
    load_json,
    sha256_file,
    now_iso,
)
import ooxml_pkg as P

PH_TYPES = {
    "title",
    "ctrTitle",
    "subTitle",
    "body",
    "obj",
    "pic",
    "tbl",
    "chart",
    "ftr",
    "sldNum",
    "dt",
}


def validate(spec):
    if not isinstance(spec, dict):
        raise SkillError("template spec must be a JSON object")
    size = spec.get("slide_size")
    if not isinstance(size, dict) or "width_in" not in size or "height_in" not in size:
        raise SkillError("slide_size must declare width_in and height_in")
    width = float(size["width_in"])
    height = float(size["height_in"])
    if not 4.0 <= width <= 20.0:
        raise SkillError("slide_size.width_in must be between 4 and 20")
    if not 2.5 <= height <= 15.0:
        raise SkillError("slide_size.height_in must be between 2.5 and 15")
    layouts = spec.get("layouts")
    if not isinstance(layouts, list) or not layouts:
        raise SkillError("layouts must be a non-empty list")
    names = set()
    for i, layout in enumerate(layouts):
        if not isinstance(layout, dict) or not layout.get("name"):
            raise SkillError(f"layouts[{i}] must be an object with a name")
        name = str(layout["name"])
        if name in names:
            raise SkillError(f"duplicate layout name: {name}")
        names.add(name)
        placeholders = layout.get("placeholders") or []
        if not isinstance(placeholders, list):
            raise SkillError(f"layout '{name}': placeholders must be a list")
        idx_seen = set()
        for j, ph in enumerate(placeholders):
            where = f"layout '{name}' placeholder {j}"
            if not isinstance(ph, dict):
                raise SkillError(f"{where} must be an object")
            ph_type = ph.get("type")
            if ph_type not in PH_TYPES:
                raise SkillError(f"{where}: unsupported type {ph_type!r} (allowed: {sorted(PH_TYPES)})")
            idx = int(ph.get("idx", j))
            if idx in idx_seen:
                raise SkillError(f"{where}: duplicate placeholder idx {idx} inside the layout")
            idx_seen.add(idx)
            box = ph.get("box")
            if not isinstance(box, dict) or any(k not in box for k in ("x", "y", "w", "h")):
                raise SkillError(f"{where}: box must declare x, y, w, h in inches")
            bx, by, bw, bh = (float(box[k]) for k in ("x", "y", "w", "h"))
            if bw <= 0 or bh <= 0:
                raise SkillError(f"{where}: box must have positive width/height")
            if bx < -0.01 or by < -0.01 or bx + bw > width + 0.01 or by + bh > height + 0.01:
                raise SkillError(f"{where}: box falls outside the {width}x{height}in slide")
            ph["idx"] = idx
        layout.setdefault("type", "cust")
    ladder = spec.get("font_ladder") or {}
    for key, value in ladder.items():
        try:
            if not 6 <= float(value) <= 96:
                raise SkillError(f"font_ladder.{key} must be between 6 and 96 pt")
        except (TypeError, ValueError):
            raise SkillError(f"font_ladder.{key} must be numeric")
    return spec


def self_check(path):
    parts = P.read_package(path)
    required = [
        "[Content_Types].xml",
        "_rels/.rels",
        "ppt/presentation.xml",
        "ppt/_rels/presentation.xml.rels",
        "ppt/slideMasters/slideMaster1.xml",
        "ppt/theme/theme1.xml",
    ]
    missing = [name for name in required if name not in parts]
    if missing:
        raise SkillError(f"generated template is missing parts: {missing}")
    import xml.etree.ElementTree as ET

    for name, blob in parts.items():
        if name.endswith(".xml") or name.endswith(".rels"):
            try:
                ET.fromstring(blob)
            except ET.ParseError as exc:
                raise SkillError(f"generated template part is not well-formed XML: {name}: {exc}")
    return parts


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build a valid academic .pptx template from a small JSON spec."
    )
    parser.add_argument("--spec", default="template-spec.json", help="template spec JSON (default template-spec.json)")
    parser.add_argument("--out", default="template.pptx", help="output template path (default template.pptx)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing output file")
    parser.add_argument("--summary", action="store_true", help="print the layout/placeholder summary")
    args = parser.parse_args(argv)

    spec_path = Path(args.spec)
    if not spec_path.is_file():
        die(f"template spec not found: {spec_path}")
    spec = validate(load_json(spec_path, what="template spec"))
    out = Path(args.out)
    if out.exists() and not args.force:
        die(f"output already exists (use --force): {out}")

    parts = P.build_template_parts(spec)
    written = P.write_package(parts, out)
    parts = self_check(written)
    size = written.stat().st_size
    if size > 2 * 1024 * 1024:
        warn(f"template is {size} bytes; examples should stay well under the 500 KB budget")
    log(f"template written: {written}  ({size} bytes, {len(parts)} parts, sha256 {sha256_file(written)[:16]}…)")
    log(f"produced at {now_iso()} by make_template.py")

    try:
        from pptx import Presentation

        prs = Presentation(str(written))
        log(f"python-pptx opened it: {len(prs.slide_layouts)} layouts, {len(prs.slides)} slides")
    except ImportError:
        warn("python-pptx is not installed here; fallback backend will be used")
    except Exception as exc:  # noqa: BLE001 - report, do not hide
        raise SkillError(f"python-pptx rejected the generated template: {exc}")

    if args.summary:
        for layout in spec["layouts"]:
            boxes = ", ".join(
                f"{ph['type']}#{ph['idx']}" for ph in layout.get("placeholders") or []
            )
            log(f"  layout {layout['name']!r}: {boxes or 'no placeholders'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SkillError as exc:
        print("ERROR: " + exc.message, file=sys.stderr)
        sys.exit(exc.code)
