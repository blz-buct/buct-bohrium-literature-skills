#!/usr/bin/env python3
"""build_deck.py - plan pages against the template and render an editable .pptx.

Pipeline stage 2 of 4.  It reads ``spec.json`` (from extract_spec.py), inspects
the template's real layouts/placeholders, chooses a layout per page, packs the
outline into placeholder boxes with an honest text-fit estimate, and renders
the deck through python-pptx or the stdlib OOXML fallback.

Every box/size decision is written to ``deck-plan.json`` so the result can be
reproduced and audited without re-running the renderer.

Usage:
  python build_deck.py --spec spec.json --out deck.pptx [--template t.pptx]
"""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

from _common import (
    SkillError,
    die,
    log,
    warn,
    ensure_dir,
    load_json,
    save_json,
    read_text,
    fit_report,
    now_iso,
    sha256_file,
    EMU_PER_INCH,
    EMU_PER_PT,
)
import ooxml_pkg as P
import pptx_io as IO

EMU = lambda inches: int(round(float(inches) * EMU_PER_INCH))
INSETS = (EMU(0.1), EMU(0.05), EMU(0.1), EMU(0.05))
DEFAULT_LADDER = {"title": 28, "section": 28, "body": 18, "body_small": 15, "caption": 11, "small": 10}


def emu_box(box):
    return {k: int(box[k]) for k in ("x", "y", "w", "h")}


def load_template_spec(spec):
    base = Path(spec.get("input_root") or ".")
    ref = spec.get("template") or {}
    rel = ref.get("spec") or "template-spec.json"
    path = base / rel
    if path.is_file():
        return load_json(path, what="template spec"), path
    return {}, None


def ensure_template(spec, work, backend):
    """Return (template_path, template_spec_or_empty).  Auto-build if absent."""
    ref = spec.get("template") or {}
    base = Path(spec.get("input_root") or ".")
    if ref.get("file"):
        candidate = base / ref["file"]
        if candidate.is_file():
            return candidate
    tspec, tpath = load_template_spec(spec)
    if not tspec:
        die("template .pptx not found and no template spec to build one from")
    out = work / "template.pptx"
    parts = P.build_template_parts(tspec)
    P.write_package(parts, out)
    log(f"template auto-built from {tpath.name}: {out} ({out.stat().st_size} bytes)")
    return out


def role_layout(inventory, page):
    role = (page.get("role") or "content").lower()
    names = {lay["name"]: lay for lay in inventory["layouts"]}
    for wanted in (page.get("layout"), (spec_layout_hint(role))):
        if wanted and wanted in names:
            return names[wanted]
    predicates = {
        "cover": lambda n: "封面" in n or "title slide" in n or n.strip() == "cover",
        "section": lambda n: "章节" in n or "section" in n or "divider" in n,
        "two-col": lambda n: "双栏" in n or "two content" in n or "comparison" in n or "two column" in n,
        "figure": lambda n: "图表" in n or "figure" in n or ("picture" in n and "caption" in n),
        "closing": lambda n: "结论" in n or "closing" in n or "thank" in n or "结束" in n,
        "content": lambda n: "内容" in n or "title and content" in n,
    }
    pred = predicates.get(role) or predicates["content"]
    for lay in inventory["layouts"]:
        if pred(lay["name"].lower()):
            return lay
    return inventory["layouts"][0] if role == "cover" else inventory["layouts"][-1]


def spec_layout_hint(role):
    return {
        "cover": "封面",
        "section": "章节过渡",
        "two-col": "双栏对比",
        "figure": "结果图表",
        "closing": "结论页",
        "content": "内容页",
    }.get(role)


def ph_by_type(layout, types):
    for ph in layout["placeholders"]:
        if ph["type"] in types:
            return ph
    return None


def _title_ph(layout):
    return ph_by_type(layout, ("ctrTitle", "title"))


def _body_phs(layout):
    return [ph for ph in layout["placeholders"] if ph["type"] in ("body", "obj")]


def _has_ph(layout, ph_type):
    return any(ph["type"] == ph_type for ph in layout["placeholders"])


def shrink_text(text, size, box, *, bold=False, max_lines=None, min_size=10):
    """Return (size, fit) shrinking the font until the estimate fits."""
    probe = {
        "kind": "text",
        "box": box,
        "paragraphs": [{"text": text, "size": size, "bold": bold, "line_spacing": 1.05}],
    }
    fit = fit_report(box, probe["paragraphs"], insets=INSETS, line_factor=1.22)
    while fit["overflows"] and size > min_size:
        size -= 1
        probe["paragraphs"][0]["size"] = size
        fit = fit_report(box, probe["paragraphs"], insets=INSETS, line_factor=1.22)
    if max_lines and fit["height_needed"] > max_lines * size * 1.22 * EMU_PER_PT:
        warn(f"text still tall after shrinking ({len(text)} chars): {text[:36]}…")
    return size, fit


def paragraphs_for(texts, size, *, color=None, align="l", bullet=True, space_after=6):
    out = []
    for item in texts:
        out.append(
            {
                "text": item,
                "size": size,
                "bold": False,
                "align": align,
                "bullet": bullet,
                "level": 0,
                "space_after": space_after,
                "line_spacing": 1.05,
                "color": color,
                "margin_pt": 14 if bullet else 0,
            }
        )
    return out


def text_object(name, box, paragraphs, *, ph=None, anchor="t", align="l", color=None):
    obj = {
        "kind": "text",
        "name": name,
        "box": emu_box(box),
        "paragraphs": paragraphs,
        "anchor": anchor,
        "align": align,
        "insets": list(INSETS),
    }
    if ph:
        obj["ph"] = {"type": ph["type"], "idx": ph["idx"]}
    if color:
        obj["color"] = color
    return obj


def plan_page(page, layout, inventory, ladder, fonts, page_total):
    objs = []
    width = inventory["slide_width"]
    height = inventory["slide_height"]
    title_ph = _title_ph(layout)
    bodies = _body_phs(layout)

    # ---- title ----------------------------------------------------------
    if title_ph:
        base_size = ladder.get("title", 28)
        size, fit = shrink_text(page["title"], base_size, title_ph["box"], bold=True)
        paras = [
            {
                "text": page["title"],
                "size": size,
                "bold": True,
                "align": "l",
                "bullet": False,
                "line_spacing": 1.0,
                "color": "1A1A1A",
            }
        ]
        objs.append(
            text_object("Title", title_ph["box"], paras, ph=title_ph, anchor="ctr", align="l")
        )

    # ---- subtitle (cover/section) --------------------------------------
    subtitle = page.get("subtitle") or ""
    sub_ph = ph_by_type(layout, ("subTitle",))
    if subtitle and sub_ph:
        size, _ = shrink_text(subtitle, ladder.get("body", 18), sub_ph["box"])
        objs.append(
            text_object(
                "Subtitle",
                sub_ph["box"],
                [{"text": subtitle, "size": size, "align": "l", "bullet": False, "color": "595959"}],
                ph=sub_ph,
                anchor="t",
            )
        )

    # ---- bullets --------------------------------------------------------
    bullets = page.get("bullets") or []
    body_size = ladder.get("body", 18)
    if page.get("role") == "two-col":
        body_size = ladder.get("body_small", 16)
    if len(bullets) >= 7:
        body_size = ladder.get("body_small", 16)

    columns = page.get("columns")
    if page.get("role") == "two-col" and len(bodies) >= 2:
        if columns:
            left = [b["text"] for b in columns[0]]
            right = [b["text"] for b in columns[1]]
        else:
            half = math.ceil(len(bullets) / 2)
            left = [b["text"] for b in bullets[:half]]
            right = [b["text"] for b in bullets[half:]]
        for ph, texts, label in ((bodies[0], left, "Left column"), (bodies[1], right, "Right column")):
            size, _ = shrink_text(" ".join(texts), body_size, ph["box"], min_size=11)
            objs.append(
                text_object(
                    label,
                    ph["box"],
                    paragraphs_for(texts, size, space_after=8),
                    ph=ph,
                    anchor="t",
                )
            )
    elif bullets and bodies:
        first = bullets[0]["text"]
        joined = "\n".join(b["text"] for b in bullets)
        size, fit = shrink_text(joined, body_size, bodies[0]["box"], min_size=12)
        # If the estimate still overflows, split into two body placeholders when available.
        if fit["overflows"] and len(bodies) > 1 and len(bullets) > 3:
            half = math.ceil(len(bullets) / 2)
            for ph, chunk in ((bodies[0], bullets[:half]), (bodies[1], bullets[half:])):
                objs.append(
                    text_object(
                        "Bullets",
                        ph["box"],
                        paragraphs_for([b["text"] for b in chunk], size, space_after=6),
                        ph=ph,
                    )
                )
        else:
            objs.append(
                text_object(
                    "Bullets",
                    bodies[0]["box"],
                    paragraphs_for([b["text"] for b in bullets], size, space_after=8),
                    ph=bodies[0],
                )
            )
    elif (
        page.get("notes")
        and not bullets
        and not page.get("table")
        and not page.get("chart")
        and page.get("role") not in ("cover", "section")
    ):
        warn(f"page {page['id']} has no bullets; only a title will be rendered")

    # ---- figure ---------------------------------------------------------
    figure = page.get("figure")
    if figure and figure.get("path"):
        fig_path = (Path(inventory["input_root"]) / figure["path"]).resolve()
        if not fig_path.is_file():
            raise SkillError(f"page {page['id']}: figure not found: {figure['path']}")
        left = bodies[0]["box"] if bodies else {"x": EMU(0.85), "y": EMU(1.7), "w": width // 2, "h": height - EMU(2.4)}
        img_box = {
            "x": left["x"] + left["w"] + EMU(0.3),
            "y": left["y"],
            "w": width - (left["x"] + left["w"] + EMU(0.3)) - EMU(0.85),
            "h": left["h"] - EMU(0.55),
        }
        if img_box["w"] < EMU(2.0):
            img_box = {"x": left["x"], "y": left["y"] + left["h"] + EMU(0.1), "w": left["w"], "h": height - (left["y"] + left["h"]) - EMU(0.7)}
            if bodies:
                objs = [o for o in objs if o.get("ph", {}).get("idx") != bodies[0]["idx"]]
                objs.append(
                    text_object(
                        "Figure caption",
                        left,
                        [
                            {
                                "text": figure.get("caption", ""),
                                "size": ladder.get("caption", 11),
                                "align": "l",
                                "bullet": False,
                                "color": "595959",
                            }
                        ],
                        ph=bodies[0],
                        anchor="ctr",
                    )
                )
        objs.append(
            {
                "kind": "image",
                "name": "Figure",
                "path": str(fig_path),
                "box": emu_box(img_box),
            }
        )
        if figure.get("caption") and not any(o["name"] == "Figure caption" for o in objs):
            cap_h = EMU(0.4)
            objs.append(
                {
                    "kind": "text",
                    "name": "Figure caption",
                    "box": {
                        "x": img_box["x"],
                        "y": img_box["y"] + img_box["h"] + EMU(0.08),
                        "w": img_box["w"],
                        "h": cap_h,
                    },
                    "paragraphs": [
                        {
                            "text": figure["caption"],
                            "size": ladder.get("caption", 11),
                            "align": "ctr",
                            "bullet": False,
                            "color": "595959",
                        }
                    ],
                    "insets": [0, 0, 0, 0],
                }
            )

    # ---- table / chart --------------------------------------------------
    table = page.get("table")
    chart = page.get("chart")
    target = bodies[0]["box"] if bodies else {"x": EMU(0.85), "y": EMU(1.7), "w": width - EMU(1.7), "h": height - EMU(2.6)}
    if table:
        header = [str(x) for x in table.get("header") or []]
        rows = [[str(x) for x in row] for row in table.get("rows") or []]
        if not header or not rows:
            raise SkillError(f"page {page['id']}: table needs a header and at least one row")
        if any(len(row) != len(header) for row in rows):
            raise SkillError(f"page {page['id']}: table rows must match the header column count")
        for obj in list(objs):
            if obj.get("ph", {}).get("idx") == (bodies[0]["idx"] if bodies else -1):
                objs.remove(obj)
        objs.append(
            {
                "kind": "table",
                "name": "Results table",
                "box": emu_box(target),
                "data": {"header": header, "rows": rows},
                "style": {"header_fill": "1F4E79", "alt_fill": "EEF3F8", "body_fill": "FFFFFF"},
            }
        )
    if chart:
        items = chart.get("items") or []
        if not items:
            raise SkillError(f"page {page['id']}: chart needs items")
        for item in items:
            item["value"] = float(item["value"])
        for obj in list(objs):
            if obj.get("ph", {}).get("idx") == (bodies[0]["idx"] if bodies else -1):
                objs.remove(obj)
        objs.append(
            {
                "kind": "bars",
                "name": "Bar chart",
                "box": emu_box(target),
                "data": {"items": items, "unit": chart.get("unit", "")},
                "style": {"color": "2E75B6", "axis": "BFBFBF"},
            }
        )

    # ---- footer + page number ------------------------------------------
    if page.get("role") != "cover":
        footer_h = EMU(0.3)
        footer_y = height - EMU(0.62)
        footer_text = f"{inventory.get('case_id', '') or ''} · 学术汇报".strip(" ·") or "学术汇报"
        objs.append(
            {
                "kind": "text",
                "name": "Footer",
                "box": {"x": EMU(0.85), "y": footer_y, "w": EMU(9.4), "h": footer_h},
                "paragraphs": [
                    {"text": footer_text, "size": ladder.get("small", 10), "align": "l", "bullet": False, "color": "808080"}
                ],
                "insets": [0, 0, 0, 0],
            }
        )
        objs.append(
            {
                "kind": "text",
                "name": "PageNumber",
                "box": {"x": width - EMU(1.6), "y": footer_y, "w": EMU(0.9), "h": footer_h},
                "paragraphs": [
                    {
                        "text": f"{page['index']} / {page_total}",
                        "size": ladder.get("small", 10),
                        "align": "r",
                        "bullet": False,
                        "color": "808080",
                    }
                ],
                "insets": [0, 0, 0, 0],
            }
        )

    notes = page.get("notes") or ""
    if not notes:
        refs = []
        for b in bullets:
            refs.extend(r.get("raw", "") for r in b.get("refs") or [] if r.get("status") == "ok")
        notes = "自动生成讲稿提示：先给结论，再对照来源。证据：" + ("；".join(refs) if refs else "（本页无行级引用）")
    return {
        "index": page["index"],
        "id": page["id"],
        "role": page.get("role"),
        "layout_name": layout["name"],
        "layout_part": layout["part"],
        "objects": objs,
        "notes": notes,
        "evidence": page.get("evidence") or [],
        "bullet_evidence": [
            {"bullet": b["id"], "refs": b.get("refs") or []} for b in bullets
        ],
    }


def fit_checks(page, ladder):
    problems = []
    for obj in page["objects"]:
        if obj["kind"] != "text":
            continue
        paras = obj["paragraphs"]
        fit = fit_report(obj["box"], paras, insets=tuple(obj.get("insets") or INSETS))
        obj["fit"] = {"ratio": fit["ratio"], "overflows": fit["overflows"]}
        if fit["overflows"]:
            problems.append(
                f"slide {page['index']} ({page['id']}) object {obj['name']!r} overflows: ratio {fit['ratio']}"
            )
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Plan and render the academic deck against a real template (stage 2 of 4)."
    )
    parser.add_argument("--spec", default="spec.json", help="spec.json from extract_spec.py")
    parser.add_argument("--out", default="deck.pptx", help="output deck path (default deck.pptx)")
    parser.add_argument("--template", default=None, help="template .pptx (default: from spec, auto-built if absent)")
    parser.add_argument("--work", default=None, help="work dir for plan/build report (default: spec's directory)")
    parser.add_argument("--backend", default="auto", choices=["auto", "python-pptx", "ooxml"], help="renderer backend")
    parser.add_argument("--plan", default="deck-plan.json", help="page-plan output name (in work dir)")
    parser.add_argument("--report", default="build-report.json", help="build report output name (in work dir)")
    parser.add_argument("--no-shrink", action="store_true", help="keep planned sizes even when the fit estimate overflows")
    args = parser.parse_args(argv)

    spec_path = Path(args.spec)
    spec = load_json(spec_path, required=("case_id", "pages"), what="spec.json")
    work = ensure_dir(Path(args.work) if args.work else spec_path.parent)
    out = Path(args.out)
    if out.exists():
        out.unlink()
    if not spec.get("pages"):
        die("spec has no pages to build")

    pages = spec["pages"]
    target = (spec.get("requirements") or {}).get("target_slides")
    warnings = []
    if target and int(target) != len(pages):
        warnings.append(f"outline has {len(pages)} pages but target_slides is {target}")

    template = Path(args.template) if args.template else None
    if template is None:
        template = ensure_template(spec, work, args.backend)
    if not template.is_file():
        die(f"template not found: {template}")
    if args.template:
        template = Path(args.template).resolve()
    inventory = IO.load_template_inventory(template)
    inventory["case_id"] = spec["case_id"]
    inventory["input_root"] = spec.get("input_root") or str(Path.cwd())
    tspec, _ = load_template_spec(spec)
    ladder = dict(DEFAULT_LADDER)
    ladder.update(tspec.get("font_ladder") or {})
    fonts = tspec.get("theme") or {}
    for key in ("latin", "east_asian"):
        if not fonts.get(key):
            fonts[key] = (inventory.get("theme") or {}).get(key)

    planned = []
    for page in pages:
        layout = role_layout(inventory, page)
        planned.append(plan_page(page, layout, inventory, ladder, fonts, len(pages)))
    plan = {
        "schema": "playground.ppt.plan/1",
        "case_id": spec["case_id"],
        "generated_at": now_iso(),
        "template": {"path": str(template), "sha256": sha256_file(template), "layouts": [l["name"] for l in inventory["layouts"]]},
        "slide_size": {"cx": inventory["slide_width"], "cy": inventory["slide_height"]},
        "fonts": fonts,
        "font_ladder": ladder,
        "pages": planned,
    }
    problems = []
    for page in planned:
        problems.extend(fit_checks(page, ladder))
    if problems:
        for problem in problems:
            warn(problem)
        warnings.extend(problems)

    backend = IO.probe_backend(args.backend)
    save_json(work / args.plan, plan)
    log(f"plan written: {work / args.plan}  pages: {len(planned)}  backend: {backend['name']}")
    result = IO.render_pypptx(template, planned, out, inventory) if backend["internal"] == "python-pptx" else IO.render_ooxml(template, planned, out, inventory)
    if not out.is_file():
        die(f"renderer reported success but produced no file: {out}")
    deck_info = IO.read_deck(out)
    report = {
        "schema": "playground.ppt.build-report/1",
        "case_id": spec["case_id"],
        "generated_at": now_iso(),
        "backend": backend,
        "template": plan["template"],
        "deck": {"path": str(out), "bytes": out.stat().st_size, "sha256": sha256_file(out)},
        "slides": len(deck_info["slides"]),
        "render": result,
        "fit_warnings": problems,
        "warnings": warnings,
        "plan": str(work / args.plan),
    }
    save_json(work / args.report, report)
    log(f"deck written: {out}  ({out.stat().st_size} bytes, {len(deck_info['slides'])} slides, backend {result['backend']})")
    for warning in warnings:
        warn(warning)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SkillError as exc:
        print("ERROR: " + exc.message, file=sys.stderr)
        sys.exit(exc.code)
