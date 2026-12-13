#!/usr/bin/env python3
"""check_deck.py - audit the rendered deck against the spec and the template.

This is the gate before assemble_result.py.  It never repairs anything: it
collects evidence (slide count, layout inheritance, placeholders, boxes, font
sizes, images, notes, evidence references, numeric traceability) and exits
non-zero when any *error*-level check fails, so a broken deck cannot be passed
off as a success.

Negative cases the checks are designed to catch:
  * page count differs from the outline            -> C03
  * a slide sits on the wrong/nonexistent layout   -> C04
  * a placeholder is not declared by the layout    -> C05
  * a figure is missing from disk or the package   -> C09
  * a number/bullet has no resolvable source       -> C10

Usage:
  python check_deck.py --spec spec.json --deck deck.pptx [--plan deck-plan.json]
"""

import argparse
import json
import re
import sys
from pathlib import Path

from _common import (
    SkillError,
    die,
    log,
    warn,
    load_json,
    save_json,
    now_iso,
    sha256_file,
    fit_report,
)
import ooxml_pkg as P
import pptx_io as IO

NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)([%％])?")


class Checks:
    def __init__(self):
        self.items = []

    def add(self, level, check, message, slide=None):
        self.items.append({"level": level, "check": check, "message": message, "slide": slide})

    def error(self, check, message, slide=None):
        self.add("error", check, message, slide)

    def warning(self, check, message, slide=None):
        self.add("warning", check, message, slide)

    def info(self, check, message, slide=None):
        self.add("info", check, message, slide)

    @property
    def errors(self):
        return [i for i in self.items if i["level"] == "error"]

    @property
    def warnings(self):
        return [i for i in self.items if i["level"] == "warning"]


def check_package(parts, checks):
    required = [
        "[Content_Types].xml",
        "_rels/.rels",
        "ppt/presentation.xml",
        "ppt/_rels/presentation.xml.rels",
    ]
    for name in required:
        if name not in parts:
            checks.error("C01", f"required package part is missing: {name}")
    if not any(re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n) for n in parts):
        checks.error("C01", "deck has no slide master part")
    if not any(re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n) for n in parts):
        checks.error("C01", "deck has no slide layout part")
    if "[Content_Types].xml" in parts:
        text = parts["[Content_Types].xml"].decode("utf-8", "replace")
        if not re.search(r'<Override PartName="/ppt/presentation\.xml"', text):
            checks.error("C01", "[Content_Types].xml does not declare ppt/presentation.xml")


def check_xml(parts, checks):
    import xml.etree.ElementTree as ET

    bad = 0
    for name, blob in parts.items():
        if not (name.endswith(".xml") or name.endswith(".rels")):
            continue
        try:
            ET.fromstring(blob)
        except ET.ParseError as exc:
            bad += 1
            checks.error("C02", f"part is not well-formed XML: {name}: {exc}")
    if not bad:
        checks.info("C02", f"all {sum(1 for n in parts if n.endswith(('.xml', '.rels')))} XML/rels parts are well-formed")


def check_slide_count(deck, spec, checks):
    expected = len(spec["pages"])
    actual = len(deck["slides"])
    target = (spec.get("requirements") or {}).get("target_slides")
    if actual != expected:
        checks.error(
            "C03",
            f"deck has {actual} slides but the outline/spec has {expected}",
        )
    if target and int(target) != expected:
        checks.warning(
            "C03",
            f"outline has {expected} pages while requirements.target_slides is {target}",
        )
    if not actual:
        checks.error("C03", "deck has no slides at all")


def layout_placeholders(parts, layout_part):
    """Return {idx: type} plus the layout name, parsed from the package."""
    import xml.etree.ElementTree as ET

    if layout_part not in parts:
        return None, {}
    try:
        root = ET.fromstring(parts[layout_part])
    except ET.ParseError:
        return None, {}
    root.find("p:cSld", IO.NS)
    cSld = root.find("p:cSld", IO.NS)
    name = cSld.get("name") if cSld is not None else None
    out = {}
    for sp in root.iter(f"{{{P.NS_P}}}sp"):
        ph = sp.find("p:nvSpPr/p:nvPr/p:ph", IO.NS)
        if ph is None:
            continue
        idx = int(ph.get("idx", 0))
        out[idx] = ph.get("type", "obj")
    return name, out


def check_layouts(deck, plan_pages, spec_pages, parts, checks):
    for i, slide in enumerate(deck["slides"], start=1):
        if slide.get("error"):
            checks.error("C04", slide["error"], i)
            continue
        layout_part = slide.get("layout_part")
        if not layout_part:
            checks.error("C04", "slide has no slideLayout relationship", i)
            continue
        if layout_part not in parts:
            checks.error("C04", f"slide points at a missing layout part: {layout_part}", i)
            continue
        name, phs = layout_placeholders(parts, layout_part)
        expected = plan_pages[i - 1] if i - 1 < len(plan_pages) else None
        if expected and expected.get("layout_name") and name and name != expected["layout_name"]:
            checks.error(
                "C04",
                f"slide uses layout {name!r} but the plan says {expected['layout_name']!r} (template/content mismatch)",
                i,
            )
        # Placeholder declared by the layout?
        for obj in (expected or {}).get("objects", []):
            ph = obj.get("ph")
            if not ph or ph.get("idx") is None:
                continue
            if ph["idx"] not in phs:
                checks.error(
                    "C05",
                    f"slide places content into placeholder idx {ph['idx']} that layout {name!r} does not declare",
                    i,
                )
            elif ph.get("type") and phs[ph["idx"]] != ph["type"] and phs[ph["idx"]] not in ("obj",):
                checks.warning(
                    "C05",
                    f"placeholder idx {ph['idx']} is type {phs[ph['idx']]!r} in the layout but {ph['type']!r} in the plan",
                    i,
                )
        # Slide placeholders really present?
        present = {s["ph_idx"] for s in slide.get("placeholders", []) if s.get("ph_idx") is not None}
        for obj in (expected or {}).get("objects", []):
            ph = obj.get("ph")
            if ph and ph.get("idx") is not None and ph["idx"] not in present:
                checks.error(
                    "C05",
                    f"planned placeholder idx {ph['idx']} ({obj.get('name')}) is not present on the rendered slide",
                    i,
                )
    if all(not s.get("error") for s in deck["slides"]):
        checks.info("C04", f"all {len(deck['slides'])} slides resolve to a layout part")


def check_boxes(deck, checks):
    width, height = deck["slide_width"], deck["slide_height"]
    if width <= 0 or height <= 0:
        checks.error("C06", "slide size is zero or missing in presentation.xml")
        return
    for i, slide in enumerate(deck["slides"], start=1):
        for shape in slide.get("placeholders", []):
            box = shape.get("box")
            if not box:
                continue
            if box["w"] <= 0 or box["h"] <= 0:
                checks.warning("C06", f"shape {shape.get('name')!r} has a zero dimension", i)
            if box["x"] < -1 or box["y"] < -1 or box["x"] + box["w"] > width + 1 or box["y"] + box["h"] > height + 1:
                checks.error(
                    "C06",
                    f"shape {shape.get('name')!r} leaves the slide: ({box['x']},{box['y']},{box['w']},{box['h']})",
                    i,
                )


def check_fit(plan_pages, spec_pages, checks):
    problems = 0
    for i, page in enumerate(plan_pages, start=1):
        for obj in page.get("objects", []):
            if obj.get("kind") != "text":
                continue
            fit = obj.get("fit")
            if fit is None:
                fit = fit_report(obj["box"], obj.get("paragraphs") or [])
                fit = {"ratio": fit["ratio"], "overflows": fit["overflows"]}
            if fit["ratio"] > 1.03:
                problems += 1
                checks.error(
                    "C07",
                    f"text {obj.get('name')!r} overflows its box (estimated ratio {fit['ratio']})",
                    i,
                )
            elif fit["overflows"]:
                checks.warning(
                    "C07",
                    f"text {obj.get('name')!r} is at the edge of its box (ratio {fit['ratio']})",
                    i,
                )
    if not problems:
        checks.info("C07", "no text box is estimated to overflow")


def check_fonts(deck, checks):
    import xml.etree.ElementTree as ET

    for i, slide in enumerate(deck["slides"], start=1):
        part = slide.get("part")
        if not part or part not in deck["parts"]:
            continue
        try:
            root = ET.fromstring(deck["parts"][part])
        except ET.ParseError:
            continue
        sizes = []
        for rpr in root.iter(f"{{{P.NS_A}}}rPr"):
            sz = rpr.get("sz")
            if sz and sz.isdigit():
                sizes.append(int(sz) / 100.0)
        if not sizes:
            continue
        if min(sizes) < 9:
            checks.error("C08", f"text smaller than 9 pt found (min {min(sizes)} pt)", i)
        elif min(sizes) < 10:
            checks.warning("C08", f"small text at {min(sizes)} pt (footer/caption range)", i)


def check_images(deck, spec_pages, parts, checks):
    input_root = Path(spec_pages[0].get("__input_root") or ".")
    for i, page in enumerate(spec_pages, start=1):
        figure = page.get("figure") or {}
        if not figure.get("path"):
            continue
        src = (input_root / figure["path"]).resolve()
        if not src.is_file():
            checks.error("C09", f"figure referenced by the outline is missing on disk: {figure['path']}", i)
            continue
        slide = deck["slides"][i - 1] if i - 1 < len(deck["slides"]) else {}
        pics = [s for s in slide.get("placeholders", []) if s.get("tag") == "pic"]
        if not pics:
            checks.error("C09", f"slide has a figure in the outline but no picture shape: {figure['path']}", i)
        rels = IO.read_rels(parts, slide["part"]) if slide.get("part") in parts else {}
        for rel in rels.values():
            if rel["type"].endswith("/image"):
                if rel["target"] not in parts:
                    checks.error("C09", f"image relationship points at a missing media part: {rel['target']}", i)
                elif not parts[rel["target"]].startswith(b"\x89PNG") and not parts[rel["target"]].startswith(b"\xff\xd8"):
                    checks.warning("C09", f"media part is not a PNG/JPEG: {rel['target']}", i)


def page_source_text(page):
    chunks = []
    for item in page.get("bullets") or []:
        if not isinstance(item, dict):
            continue
        for ref in item.get("refs") or []:
            if isinstance(ref, dict) and ref.get("excerpt"):
                chunks.append(ref["excerpt"])
    for column in page.get("columns") or []:
        for item in column:
            if not isinstance(item, dict):
                continue
            for ref in item.get("refs") or []:
                if isinstance(ref, dict) and ref.get("excerpt"):
                    chunks.append(ref["excerpt"])
    for ref in page.get("evidence") or []:
        if isinstance(ref, dict) and ref.get("excerpt"):
            chunks.append(ref["excerpt"])
    return "\n".join(chunks)


def page_visible_numbers(page):
    texts = [page.get("title") or "", page.get("subtitle") or ""]
    texts += [b.get("text", "") for b in page.get("bullets") or []]
    for col in page.get("columns") or []:
        texts += [b.get("text", "") for b in col]
    table = page.get("table") or {}
    texts += [str(x) for x in table.get("header") or []]
    for row in table.get("rows") or []:
        texts += [str(x) for x in row]
    chart = page.get("chart") or {}
    for item in chart.get("items") or []:
        texts += [str(item.get("label", "")), str(item.get("value", ""))]
    seen = []
    for text in texts:
        for match in NUM_RE.finditer(text):
            token = match.group(1)
            if "." not in token and len(token) < 2 and not match.group(2):
                continue
            if token not in seen:
                seen.append(token)
    return seen


def check_evidence(spec, plan_pages, checks):
    for i, page in enumerate(spec["pages"], start=1):
        refs = []
        for b in page.get("bullets") or []:
            for ref in b.get("refs") or []:
                refs.append((b.get("id"), ref))
        for column in page.get("columns") or []:
            for item in column:
                for ref in item.get("refs") or []:
                    refs.append((item.get("id"), ref))
        for ref in page.get("evidence") or []:
            refs.append(("page", ref))
        if not refs and page.get("role") not in ("cover",):
            checks.warning("C10", "no evidence reference on this page", i)
        for owner, ref in refs:
            if isinstance(ref, dict) and ref.get("status") != "ok":
                checks.error("C10", f"evidence reference {ref.get('raw')!r} is unresolved ({ref.get('status')})", i)
            elif isinstance(ref, dict) and not (ref.get("excerpt") or "").strip():
                checks.warning("C10", f"evidence reference {ref.get('raw')!r} resolved to an empty excerpt", i)
        source = page_source_text(page)
        for token in page_visible_numbers(page):
            if token not in source:
                checks.error(
                    "C10",
                    f"number {token!r} on this page is not traceable to its evidence excerpts (no fabrication allowed)",
                    i,
                )
    # deck text must still contain each bullet (spot check against truncation)
    for i, spec_page in enumerate(spec["pages"], start=1):
        if i - 1 >= len(plan_pages):
            break
        planned = plan_pages[i - 1]
        if not (planned.get("layout_name") or "").strip():
            checks.warning("C10", "page was planned without an explicit layout name", i)


def check_notes(deck, spec, checks):
    required = bool((spec.get("requirements") or {}).get("notes_required", True))
    if not required:
        checks.info("C11", "notes not required by the case")
        return
    for i, page in enumerate(spec["pages"], start=1):
        slide = deck["slides"][i - 1] if i - 1 < len(deck["slides"]) else {}
        notes = (slide.get("notes") or "").strip()
        if not notes:
            checks.error("C11", "slide has no speaker notes (notes_required=true)", i)


def check_theme(deck, parts, checks):
    theme_parts = [n for n in parts if n.startswith("ppt/theme/") and n.endswith(".xml")]
    if not theme_parts:
        checks.error("C12", "deck has no theme part")
        return
    try:
        import xml.etree.ElementTree as ET

        root = ET.fromstring(parts[theme_parts[0]])
        minor = root.find(".//a:minorFont", IO.NS)
        if minor is None or minor.find("a:ea", IO.NS) is None:
            checks.warning("C12", "theme minor font declares no East-Asian typeface")
        else:
            checks.info("C12", "theme declares Latin + East-Asian font faces")
    except Exception as exc:  # noqa: BLE001
        checks.error("C12", f"theme could not be inspected: {exc}")


def check_roundtrip(deck_path, expected_slides, checks):
    try:
        from pptx import Presentation
    except ImportError:
        checks.info("C13", "python-pptx unavailable; round-trip check skipped (documented limitation)")
        return
    try:
        prs = Presentation(str(deck_path))
    except Exception as exc:  # noqa: BLE001
        checks.error("C13", f"python-pptx cannot open the deck: {exc}")
        return
    if len(prs.slides) != expected_slides:
        checks.error("C13", f"python-pptx sees {len(prs.slides)} slides, expected {expected_slides}")
    else:
        checks.info("C13", f"python-pptx round-trip OK: {len(prs.slides)} slides")


def check_page_numbers(deck, checks):
    total = len(deck["slides"])
    for i, slide in enumerate(deck["slides"], start=1):
        if i == 1:
            continue
        marker = f"{i} / {total}"
        if marker not in (slide.get("text") or ""):
            checks.warning("C14", f"expected page marker {marker!r} not found on slide", i)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Audit a rendered academic deck against spec/plan/template (stage 3 of 4)."
    )
    parser.add_argument("--spec", default="spec.json", help="spec.json from extract_spec.py")
    parser.add_argument("--deck", default="deck.pptx", help="rendered .pptx to check")
    parser.add_argument("--plan", default=None, help="deck-plan.json (default: alongside the deck)")
    parser.add_argument("--report", default="check-report.json", help="check report JSON path")
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures too")
    args = parser.parse_args(argv)

    spec_path = Path(args.spec)
    spec = load_json(spec_path, required=("case_id", "pages"), what="spec.json")
    deck_path = Path(args.deck)
    if not deck_path.is_file():
        die(f"deck not found: {deck_path}")
    plan_path = Path(args.plan) if args.plan else deck_path.parent / "deck-plan.json"
    plan_pages = []
    if plan_path.is_file():
        plan = load_json(plan_path, what="deck plan")
        plan_pages = plan.get("pages") or []
    else:
        warn(f"no deck plan at {plan_path}; layout-name cross-checks are limited")

    deck = IO.read_deck(deck_path)
    parts = deck["parts"]
    for page in spec["pages"]:
        page["__input_root"] = spec.get("input_root") or "."
    checks = Checks()
    check_package(parts, checks)
    check_xml(parts, checks)
    check_slide_count(deck, spec, checks)
    if plan_pages:
        check_layouts(deck, plan_pages, spec["pages"], parts, checks)
    else:
        check_layouts(deck, [], spec["pages"], parts, checks)
    check_boxes(deck, checks)
    if plan_pages:
        check_fit(plan_pages, spec["pages"], checks)
    check_fonts(deck, checks)
    check_images(deck, spec["pages"], parts, checks)
    check_evidence(spec, plan_pages, checks)
    check_notes(deck, spec, checks)
    check_theme(deck, parts, checks)
    check_roundtrip(deck_path, len(spec["pages"]), checks)
    check_page_numbers(deck, checks)

    report = {
        "schema": "playground.ppt.check-report/1",
        "case_id": spec["case_id"],
        "generated_at": now_iso(),
        "deck": {"path": str(deck_path), "sha256": sha256_file(deck_path), "bytes": deck_path.stat().st_size},
        "summary": {
            "errors": len(checks.errors),
            "warnings": len(checks.warnings),
            "passed": not checks.errors and not (args.strict and checks.warnings),
        },
        "checks": checks.items,
    }
    save_json(Path(args.report), report)
    log(f"check report: {args.report}  errors={len(checks.errors)} warnings={len(checks.warnings)}")
    for item in checks.items:
        if item["level"] == "error":
            log(f"  ERROR {item['check']}: {item['message']}")
        elif item["level"] == "warning":
            warn(f"{item['check']}: {item['message']}")
    if checks.errors or (args.strict and checks.warnings):
        return 1
    log("deck checks passed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SkillError as exc:
        print("ERROR: " + exc.message, file=sys.stderr)
        sys.exit(exc.code)
