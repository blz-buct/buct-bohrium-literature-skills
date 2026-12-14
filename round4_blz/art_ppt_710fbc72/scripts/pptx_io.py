#!/usr/bin/env python3
"""OOXML I/O for the academic deck skill: probe, inspect, render.

Two interchangeable backends:

* ``python-pptx`` when installed (preferred: real layout inheritance, native
  tables, notes and pictures through the library API);
* a hand-written OOXML writer (``ooxml_pkg``) that injects slides into a copy
  of the template package, re-pointing every slide at its template layout.

Both consume the same backend-neutral *page plan* produced by build_deck.py,
so the two paths use identical boxes, text and font sizes.
"""

from __future__ import annotations

import posixpath
import re
import struct
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import ooxml_pkg as P
from _common import EMU_PER_INCH, EMU_PER_PT, SkillError, die, warn

NS = {"a": P.NS_A, "p": P.NS_P, "r": P.NS_R}
R_ID = f"{{{P.NS_R}}}id"
EMU = lambda inches: int(round(float(inches) * EMU_PER_INCH))


# --------------------------------------------------------------------------
# Backend probe
# --------------------------------------------------------------------------

def probe_backend(force: str = "auto") -> dict:
    if force not in ("auto", "python-pptx", "ooxml"):
        die(f"--backend must be auto|python-pptx|ooxml, got {force!r}")
    if force in ("auto", "python-pptx"):
        try:
            import pptx  # noqa: F401

            return {
                "name": "python-pptx",
                "internal": "python-pptx",
                "version": getattr(pptx, "__version__", "unknown"),
                "python": sys.version.split()[0],
            }
        except Exception as exc:  # pragma: no cover - environment dependent
            if force == "python-pptx":
                die(f"python-pptx requested but import failed: {exc}")
            warn(f"python-pptx not importable ({exc}); using stdlib OOXML backend")
    return {
        "name": "ooxml-stdlib",
        "internal": "ooxml",
        "version": "hand-written OOXML",
        "python": sys.version.split()[0],
    }


def python_pptx_version():
    try:
        import pptx

        return getattr(pptx, "__version__", None)
    except Exception:
        return None


# --------------------------------------------------------------------------
# Package relations helpers
# --------------------------------------------------------------------------

def rels_path(part: str) -> str:
    d, f = posixpath.split(part)
    return posixpath.join(d, "_rels", f + ".rels")


def read_rels(parts: dict, part: str) -> dict:
    path = rels_path(part)
    if path not in parts:
        return {}
    try:
        root = ET.fromstring(parts[path])
    except ET.ParseError as exc:
        die(f"invalid relationship part {path}: {exc}")
    out = {}
    base = posixpath.dirname(part)
    for rel in root:
        rid = rel.get("Id")
        target = rel.get("Target") or ""
        if rel.get("TargetMode") == "External":
            continue
        resolved = posixpath.normpath(
            posixpath.join(base, target.lstrip("/")) if not target.startswith("/") else target.lstrip("/")
        )
        out[rid] = {"target": resolved, "type": rel.get("Type", ""), "raw": target}
    return out


def _shape_box(sp):
    xfrm = sp.find("p:spPr/a:xfrm", NS)
    if xfrm is None:
        xfrm = sp.find(".//a:xfrm", NS)
    if xfrm is None:
        return None
    off = xfrm.find("a:off", NS)
    ext = xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return None
    try:
        return {
            "x": int(off.get("x")),
            "y": int(off.get("y")),
            "w": int(ext.get("cx")),
            "h": int(ext.get("cy")),
        }
    except (TypeError, ValueError):
        return None


def _default_box(ph_type: str, w: int, h: int) -> dict:
    left = EMU(0.85)
    width = w - 2 * left
    if ph_type in ("title", "ctrTitle"):
        return {"x": left, "y": EMU(0.55), "w": width, "h": EMU(1.0)}
    if ph_type == "subTitle":
        return {"x": left, "y": EMU(2.4), "w": width, "h": EMU(1.3)}
    if ph_type in ("ftr", "dt"):
        return {"x": left, "y": h - EMU(0.62), "w": width - EMU(2.4), "h": EMU(0.3)}
    if ph_type == "sldNum":
        return {"x": w - EMU(1.2), "y": h - EMU(0.62), "w": EMU(0.9), "h": EMU(0.3)}
    if ph_type == "pic":
        return {"x": left, "y": EMU(1.75), "w": width, "h": h - EMU(2.6)}
    return {"x": left, "y": EMU(1.75), "w": width, "h": h - EMU(2.6)}


def _placeholders(parts: dict, part: str, w: int, h: int, fallback=None) -> list:
    try:
        root = ET.fromstring(parts[part])
    except KeyError:
        return []
    fallback = fallback or {}
    out = []
    for sp in root.iter(f"{{{P.NS_P}}}sp"):
        ph = sp.find("p:nvSpPr/p:nvPr/p:ph", NS)
        if ph is None:
            continue
        ptype = ph.get("type", "obj")
        try:
            idx = int(ph.get("idx", 0))
        except (TypeError, ValueError):
            idx = 0
        name_el = sp.find("p:nvSpPr/p:cNvPr", NS)
        name = name_el.get("name") if name_el is not None else f"Placeholder {idx}"
        box = _shape_box(sp) or fallback.get(ptype) or _default_box(ptype, w, h)
        out.append({"idx": idx, "type": ptype, "name": name, "box": box})
    out.sort(key=lambda x: (x["idx"], x["type"]))
    return out


def _theme_info(parts: dict) -> dict:
    names = [n for n in parts if n.startswith("ppt/theme/") and n.endswith(".xml")]
    info = {"part": names[0] if names else None, "latin": None, "east_asian": None, "colors": {}}
    if not names:
        return info
    try:
        root = ET.fromstring(parts[names[0]])
    except ET.ParseError:
        return info
    scheme = root.find(".//a:clrScheme", NS)
    if scheme is not None:
        for child in scheme:
            tag = child.tag.split("}")[-1]
            color = child.find("a:srgbClr", NS)
            if color is None:
                color = child.find("a:sysClr", NS)
            if color is not None:
                info["colors"][tag] = color.get("val") or color.get("lastClr")
    for kind in ("majorFont", "minorFont"):
        node = root.find(f".//a:{kind}", NS)
        if node is None:
            continue
        latin = node.find("a:latin", NS)
        ea = node.find("a:ea", NS)
        if kind == "majorFont":
            info["latin"] = latin.get("typeface") if latin is not None else None
            info["east_asian"] = ea.get("typeface") if ea is not None else None
    return info


def role_map(layouts: list) -> dict:
    """Map semantic roles to concrete template layouts (names win)."""
    def find(pred):
        for lay in layouts:
            if pred(lay["name"].lower()):
                return lay
        return None

    content = find(
        lambda n: "title and content" in n
        or ("content" in n and "two" not in n and "comparison" not in n and "caption" not in n)
        or ("内容" in n and "双栏" not in n and "目录" not in n)
    )
    roles = {
        "content": content,
        "cover": find(lambda n: "title slide" in n or n.strip() in ("cover", "封面") or n.startswith("title slide")),
        "section": find(lambda n: "section" in n or "divider" in n or "章节" in n),
        "two-col": find(lambda n: "two content" in n or "two column" in n or "comparison" in n or "双栏" in n),
        "figure": find(lambda n: ("picture" in n and "caption" in n) or "figure" in n or "图表" in n),
        "closing": find(lambda n: "closing" in n or "thank" in n or "结束" in n or "结论" in n),
    }
    if roles["cover"] is None:
        roles["cover"] = layouts[0]
    for role in ("section", "two-col", "figure", "closing", "content"):
        if roles[role] is None:
            roles[role] = roles["content"] or layouts[min(1, len(layouts) - 1)]
    return roles


def load_template_inventory(path) -> dict:
    parts = P.read_package(path)
    return inventory_from_parts(parts, source=str(path))


def inventory_from_parts(parts: dict, source: str = "<package>") -> dict:
    pres_name = "ppt/presentation.xml"
    if pres_name not in parts:
        die(f"template has no {pres_name}: {source}")
    try:
        pres = ET.fromstring(parts[pres_name])
    except ET.ParseError as exc:
        die(f"template presentation.xml is not valid XML: {exc}")
    sz = pres.find("p:sldSz", NS)
    if sz is None:
        die(f"template presentation.xml has no p:sldSz: {source}")
    width, height = int(sz.get("cx")), int(sz.get("cy"))
    prels = read_rels(parts, pres_name)
    master = None
    notes_master = None
    for rel in prels.values():
        if rel["type"].endswith("/slideMaster") and master is None:
            master = rel["target"]
        if rel["type"].endswith("/notesMaster"):
            notes_master = rel["target"]
    if master is None:
        cands = [n for n in parts if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n)]
        if not cands:
            die(f"template has no slide master: {source}")
        master = sorted(cands)[0]
    master_ph = {}
    for ph in _placeholders(parts, master, width, height):
        master_ph.setdefault(ph["type"], ph["box"])
    mrels = read_rels(parts, master)
    layouts = []
    try:
        mroot = ET.fromstring(parts[master])
    except ET.ParseError as exc:
        die(f"template slide master is not valid XML: {exc}")
    id_list = mroot.find("p:sldLayoutIdLst", NS)
    if id_list is not None:
        for order, item in enumerate(id_list):
            target = mrels.get(item.get(R_ID), {}).get("target")
            if target and target in parts:
                layouts.append(_layout_info(parts, target, len(layouts) + 1, width, height, master_ph))
    if not layouts:
        for name in sorted(n for n in parts if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)):
            layouts.append(_layout_info(parts, name, len(layouts) + 1, width, height, master_ph))
    if not layouts:
        die(f"template has no slide layouts: {source}")
    theme = _theme_info(parts)
    inventory = {
        "source": source,
        "package_sha256": None,
        "slide_width": width,
        "slide_height": height,
        "slide_width_in": round(width / EMU_PER_INCH, 3),
        "slide_height_in": round(height / EMU_PER_INCH, 3),
        "master_part": master,
        "notes_master_part": notes_master,
        "theme": theme,
        "layouts": layouts,
        "roles": {k: v["name"] for k, v in role_map(layouts).items()},
        "parts_count": len(parts),
    }
    return inventory


def _layout_info(parts, part, order, width, height, master_ph) -> dict:
    try:
        root = ET.fromstring(parts[part])
    except ET.ParseError as exc:
        die(f"template layout is not valid XML: {part}: {exc}")
    cSld = root.find("p:cSld", NS)
    name = (cSld.get("name") if cSld is not None else None) or f"Layout {order}"
    return {
        "order": order,
        "part": part,
        "name": name,
        "type": root.get("type"),
        "placeholders": _placeholders(parts, part, width, height, master_ph),
    }


# --------------------------------------------------------------------------
# Shared text helpers
# --------------------------------------------------------------------------

ALIGN_MAP = {"l": 1, "ctr": 2, "r": 3, "just": 4, "dist": 5}


def _insets(obj):
    val = obj.get("insets") or [91440, 45720, 91440, 45720]
    return [int(v) for v in val]


def _paras(obj):
    return obj.get("paragraphs") or []


def _ooxml_text(obj, shape_id, rels=None) -> str:
    ph = obj.get("ph") or {}
    chunks = []
    for para in _paras(obj):
        runs = para.get("runs") or [
            {
                "text": para.get("text", ""),
                "size": para.get("size", 18),
                "bold": para.get("bold", False),
                "color": para.get("color"),
            }
        ]
        for run in runs:
            chunks.append(
                P.paragraph_xml(
                    run.get("text", ""),
                    float(run.get("size", para.get("size", 18))),
                    bold=bool(run.get("bold", para.get("bold", False))),
                    italic=bool(run.get("italic", False)),
                    color=run.get("color") or para.get("color"),
                    align=para.get("align", obj.get("align", "l")),
                    level=int(para.get("level", 0)),
                    latin=para.get("latin") or obj.get("latin"),
                    ea=para.get("ea") or obj.get("ea"),
                    space_after=float(para.get("space_after", 0)),
                    line_spacing=float(para.get("line_spacing", 1.15)),
                    bullet=bool(para.get("bullet", False)),
                    margin_pt=float(para.get("margin_pt", 0)),
                )
            )
    body = P.tx_body_xml(
        chunks,
        anchor=obj.get("anchor", "t"),
        insets=tuple(_insets(obj)),
        wrap=obj.get("wrap", True),
    )
    return P.shape_xml(
        shape_id,
        obj.get("name") or "Text",
        obj["box"],
        geom="rect",
        fill=obj.get("fill"),
        line=obj.get("line"),
        tx_body=body,
        ph_type=ph.get("type"),
        ph_idx=ph.get("idx"),
    )


# --------------------------------------------------------------------------
# python-pptx renderer
# --------------------------------------------------------------------------

def render_pypptx(template, pages, out_path, inventory=None) -> dict:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Pt

    inventory = inventory or load_template_inventory(template)
    prs = Presentation(str(template))
    layouts = list(prs.slide_layouts)
    by_name = {lay.name: lay for lay in layouts}
    by_part = {}
    # Map inventory part -> python-pptx layout by order (package order is stable).
    for idx, lay in enumerate(layouts):
        if idx < len(inventory["layouts"]):
            by_part[inventory["layouts"][idx]["name"]] = lay

    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids):
        r_id = sld_id.get(qn("r:id"))
        prs.part.drop_rel(r_id)
        sld_ids.remove(sld_id)

    warnings = []
    shape_count = 0
    align_values = {
        "l": PP_ALIGN.LEFT,
        "ctr": PP_ALIGN.CENTER,
        "r": PP_ALIGN.RIGHT,
        "just": PP_ALIGN.JUSTIFY,
    }

    def fill_tf(tf, obj):
        nonlocal shape_count
        tf.word_wrap = bool(obj.get("wrap", True))
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.vertical_anchor = {
            "t": MSO_ANCHOR.TOP,
            "ctr": MSO_ANCHOR.MIDDLE,
            "b": MSO_ANCHOR.BOTTOM,
        }.get(obj.get("anchor", "t"), MSO_ANCHOR.TOP)
        l, t, r, b = _insets(obj)
        tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = (
            Emu(l),
            Emu(t),
            Emu(r),
            Emu(b),
        )
        tf.clear()
        for i, para in enumerate(_paras(obj)):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align_values.get(para.get("align", obj.get("align", "l")), PP_ALIGN.LEFT)
            p.level = min(int(para.get("level", 0)), 8)
            p.space_after = Pt(float(para.get("space_after", 0)))
            p.space_before = Pt(float(para.get("space_before", 0)))
            p.line_spacing = float(para.get("line_spacing", 1.15))
            if para.get("bullet"):
                _set_bullet(p, qn)
            runs = para.get("runs") or [
                {
                    "text": para.get("text", ""),
                    "size": para.get("size", 18),
                    "bold": para.get("bold", False),
                    "color": para.get("color"),
                }
            ]
            for rd in runs:
                run = p.add_run()
                run.text = rd.get("text", "")
                run.font.size = Pt(float(rd.get("size", para.get("size", 18))))
                run.font.bold = bool(rd.get("bold", para.get("bold", False)))
                run.font.italic = bool(rd.get("italic", False))
                if obj.get("latin"):
                    run.font.name = obj["latin"]
                if obj.get("ea"):
                    _set_ea(run, obj["ea"], qn)
                if rd.get("color") or para.get("color"):
                    run.font.color.rgb = RGBColor.from_string(rd.get("color") or para["color"])

    def add_text(obj):
        nonlocal shape_count
        ph = obj.get("ph") or {}
        target = None
        if ph:
            try:
                target = slide.placeholders[ph.get("idx")]
            except (KeyError, ValueError):
                target = None
        if target is not None:
            fill_tf(target.text_frame, obj)
            shape_count += 1
            return
        box = obj["box"]
        tb = slide.shapes.add_textbox(Emu(box["x"]), Emu(box["y"]), Emu(box["w"]), Emu(box["h"]))
        tb.name = obj.get("name") or "Text"
        fill_tf(tb.text_frame, obj)
        shape_count += 1

    def add_bars(obj):
        nonlocal shape_count
        box, data, style = obj["box"], obj["data"], obj.get("style") or {}
        items = data["items"]
        color = style.get("color") or "1F4E79"
        axis = style.get("axis") or "BFBFBF"
        label_h = EMU(0.34)
        value_h = EMU(0.26)
        plot_x = box["x"] + EMU(0.55)
        plot_y = box["y"] + value_h
        plot_w = box["w"] - EMU(0.75)
        plot_h = box["h"] - label_h - value_h
        max_v = max(float(i["value"]) for i in items) or 1.0
        n = len(items)
        slot = plot_w / n
        bar_w = int(slot * 0.52)
        axis_line = slide.shapes.add_connector(
            1, Emu(plot_x), Emu(plot_y + plot_h + 1), Emu(plot_x + plot_w), Emu(plot_y + plot_h + 1)
        )
        axis_line.line.color.rgb = RGBColor.from_string(axis)
        axis_line.line.width = Pt(1)
        shape_count += 1
        for i, item in enumerate(items):
            h = int(plot_h * float(item["value"]) / max_v)
            x = int(plot_x + slot * i + (slot - bar_w) / 2)
            y = int(plot_y + plot_h - h)
            bar = slide.shapes.add_shape(1, Emu(x), Emu(y), Emu(bar_w), Emu(max(1, h)))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGBColor.from_string(item.get("color") or color)
            bar.line.fill.background()
            bar.name = f"Bar {i + 1}"
            shape_count += 1
            _label(slide, x - EMU(0.15), y - value_h, bar_w + EMU(0.3), value_h,
                   _fmt(item["value"], data.get("unit")), 10, True, style.get("value_color", "404040"))
            _label(slide, int(plot_x + slot * i), int(plot_y + plot_h + EMU(0.06)), int(slot),
                   label_h, str(item["label"]), 10, False, "595959")
            shape_count += 2

    def add_table(obj):
        nonlocal shape_count
        box, data, style = obj["box"], obj["data"], obj.get("style") or {}
        header, rows = data["header"], data["rows"]
        n_rows, n_cols = len(rows) + 1, len(header)
        shape = slide.shapes.add_table(
            n_rows, n_cols, Emu(box["x"]), Emu(box["y"]), Emu(box["w"]), Emu(box["h"])
        )
        table = shape.table
        table.first_row = True
        table.horz_banding = False
        header_fill = style.get("header_fill", "1F4E79")
        body_fill = style.get("body_fill", "FFFFFF")
        alt_fill = style.get("alt_fill", "EEF3F8")
        for c in range(n_cols):
            width = int(box["w"] / n_cols)
            table.columns[c].width = Emu(width)
        for r in range(n_rows):
            table.rows[r].height = Emu(int(box["h"] / n_rows))
            for c in range(n_cols):
                cell = table.cell(r, c)
                cell.margin_left = Emu(54864)
                cell.margin_right = Emu(54864)
                cell.margin_top = Emu(27432)
                cell.margin_bottom = Emu(27432)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                if r == 0:
                    cell.fill.fore_color.rgb = RGBColor.from_string(header_fill)
                else:
                    cell.fill.fore_color.rgb = RGBColor.from_string(
                        alt_fill if r % 2 == 0 else body_fill
                    )
                tf = cell.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.CENTER if (r == 0 or c > 0) else PP_ALIGN.LEFT
                run = p.add_run()
                run.text = str(header[c] if r == 0 else rows[r - 1][c])
                run.font.size = Pt(11)
                run.font.bold = r == 0
                run.font.color.rgb = RGBColor.from_string("FFFFFF" if r == 0 else "262626")
        shape_count += 1

    def add_diagram(obj):
        nonlocal shape_count
        box, data, style = obj["box"], obj["data"], obj.get("style") or {}
        nodes = {n["id"]: n for n in data["nodes"]}
        rows = max(int(n.get("row", 0)) for n in data["nodes"]) + 1
        cols = max(int(n.get("col", 0)) for n in data["nodes"]) + 1
        gap = EMU(0.25)
        cw = int((box["w"] - gap * (cols - 1)) / cols)
        ch = int((box["h"] - gap * (rows - 1)) / rows)
        boxes = {}
        for node in data["nodes"]:
            r, c = int(node.get("row", 0)), int(node.get("col", 0))
            nb = {
                "x": int(box["x"] + c * (cw + gap)),
                "y": int(box["y"] + r * (ch + gap)),
                "w": cw,
                "h": ch,
            }
            boxes[node["id"]] = nb
            shp = slide.shapes.add_shape(5, Emu(nb["x"]), Emu(nb["y"]), Emu(nb["w"]), Emu(nb["h"]))
            shp.fill.solid()
            shp.fill.fore_color.rgb = RGBColor.from_string(node.get("fill") or style.get("fill", "1F4E79"))
            shp.line.color.rgb = RGBColor.from_string(style.get("line", "FFFFFF"))
            shp.name = f"Node {node['id']}"
            tf = shp.text_frame
            tf.word_wrap = True
            tf.margin_left = tf.margin_right = Emu(45720)
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            run = p.add_run()
            run.text = str(node["text"])
            run.font.size = Pt(float(node.get("size", 11)))
            run.font.color.rgb = RGBColor.from_string(node.get("text_color", "FFFFFF"))
            shape_count += 1
        for src, dst in data.get("edges", []):
            if src not in boxes or dst not in boxes:
                continue
            a, b = boxes[src], boxes[dst]
            _arrow(slide, a, b, style.get("edge_color", "7F7F7F"), shape_count)
            shape_count += 1

    def add_image(obj):
        nonlocal shape_count
        box = obj["box"]
        path = Path(obj["path"])
        if not path.is_file():
            raise SkillError(f"image not found: {path}")
        pic = slide.shapes.add_picture(str(path), Emu(box["x"]), Emu(box["y"]), width=Emu(box["w"]))
        if pic.height > box["h"]:
            ratio = box["h"] / float(pic.height)
            pic.width = int(pic.width * ratio)
            pic.height = Emu(box["h"])
        pic.left = Emu(int(box["x"] + (box["w"] - pic.width) / 2))
        pic.top = Emu(int(box["y"] + (box["h"] - pic.height) / 2))
        shape_count += 1

    role_to_layout = {}
    for role, name in (inventory.get("roles") or {}).items():
        if name in by_name:
            role_to_layout[role] = by_name[name]
    for page in pages:
        lay = by_name.get(page["layout_name"]) or role_to_layout.get(page.get("role"))
        if lay is None:
            die(f"layout not found in template: {page['layout_name']!r}")
        slide = prs.slides.add_slide(lay)
        for obj in page["objects"]:
            kind = obj["kind"]
            if kind == "text":
                add_text(obj)
            elif kind == "bars":
                add_bars(obj)
            elif kind == "table":
                add_table(obj)
            elif kind == "diagram":
                add_diagram(obj)
            elif kind == "image":
                add_image(obj)
            else:
                die(f"unsupported object kind: {kind}")
        if page.get("notes"):
            slide.notes_slide.notes_text_frame.text = page["notes"]
        else:
            warnings.append(f"slide {page['id']} has no speaker notes")
    prs.core_properties.title = (pages[0].get("title") if pages and pages[0].get("title") else "Academic deck")
    prs.core_properties.author = "academic-deck skill"
    prs.save(str(out_path))
    return {
        "backend": "python-pptx",
        "shapes": shape_count,
        "slides": len(pages),
        "warnings": warnings,
        "table_mode": "native",
    }


def _set_bullet(paragraph, qn):
    pPr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    bu = pPr.makeelement(qn("a:buChar"), {"char": "•"})
    pPr.append(bu)


def _set_ea(run, typeface, qn):
    """Force an East-Asian typeface on a run (python-pptx has no API for it)."""
    rPr = run._r.get_or_add_rPr()
    for el in rPr.findall(qn("a:ea")):
        rPr.remove(el)
    ea = rPr.makeelement(qn("a:ea"), {"typeface": typeface})
    latin = rPr.find(qn("a:latin"))
    if latin is not None:
        latin.addnext(ea)
    else:
        rPr.append(ea)


def _label(slide, x, y, w, h, text, size, bold, color):
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Emu, Pt

    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    tf = tb.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _arrow(slide, a, b, color, sid):
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Pt

    ax, ay = a["x"] + a["w"] // 2, a["y"] + a["h"] // 2
    bx, by = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
    conn = slide.shapes.add_connector(1, Emu(ax), Emu(ay), Emu(bx), Emu(by))
    conn.line.color.rgb = RGBColor.from_string(color)
    conn.line.width = Pt(1.5)
    ln = conn.line._get_or_add_ln()
    ln.append(ln.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd",
                             {"type": "triangle", "w": "med", "len": "med"}))


def _fmt(value, unit):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if num == int(num):
        num = int(num)
    return f"{num}{unit or ''}"


# --------------------------------------------------------------------------
# Stdlib OOXML renderer
# --------------------------------------------------------------------------

def render_ooxml(template, pages, out_path, inventory=None) -> dict:
    inventory = inventory or load_template_inventory(template)
    parts = P.read_package(template)
    pres_part = "ppt/presentation.xml"
    pres_text = parts[pres_part].decode("utf-8")
    prels_text = parts.get(rels_path(pres_part), b"").decode("utf-8")

    prels = _parse_rels(prels_text)
    layout_by_name = {lay["name"]: lay for lay in inventory["layouts"]}
    notes_master = inventory.get("notes_master_part")

    # ---- 1. drop all existing slides (and their notes + media) -----------
    removed = set()
    sld_ids = re.findall(r"<p:sldId\b[^>]*?/>", pres_text)
    for tag in sld_ids:
        m = re.search(r'r:id="([^"]+)"', tag)
        if not m:
            continue
        rid = m.group(1)
        rel = prels.get(rid)
        if not rel:
            continue
        slide_part = rel["target"]
        removed.add(slide_part)
        for srel in read_rels(parts, slide_part).values():
            if srel["type"].endswith(("/notesSlide", "/image")):
                removed.add(srel["target"])
        removed.add(rels_path(slide_part))
        pres_text = pres_text.replace(tag, "")
        prels_text = re.sub(
            r'<Relationship\b[^>]*Id="%s"[^>]*/>' % re.escape(rid), "", prels_text
        )
        prels.pop(rid, None)
    for name in list(parts):
        if re.match(r"ppt/slides/slide\d+\.xml$", name) or re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", name):
            removed.add(name)
            removed.add(rels_path(name))
        if name.startswith("ppt/media/"):
            removed.add(name)

    # ---- 2. notes master (create a minimal one if the template lacks it) -
    added_parts = {}
    added_overrides = []
    if not notes_master or notes_master not in parts:
        notes_master = "ppt/notesMasters/notesMaster1.xml"
        added_parts[notes_master] = P.notes_master_xml().encode("utf-8")
        added_parts[rels_path(notes_master)] = P.rels_xml(
            [("rId1", "theme", "../theme/theme1.xml")]
        ).encode("utf-8")
        prels_text = prels_text.replace(
            "</Relationships>",
            f'<Relationship Id="rIdNotesMaster" Type="{P.REL_TYPE["notesMaster"]}" '
            f'Target="notesMasters/notesMaster1.xml"/></Relationships>',
        )
        pres_text = _ensure_notes_master_id(pres_text)
        added_overrides.append((f"/{notes_master}", "notesMaster"))

    # ---- 3. append new slides --------------------------------------------
    max_rid = max(
        [int(m) for m in re.findall(r'Id="rId(\d+)"', prels_text)] or [0]
    )
    slide_numbers = []
    slide_reports = []
    media_counter = 0
    for page in pages:
        lay = layout_by_name.get(page["layout_name"])
        if lay is None:
            die(f"layout not found in template: {page['layout_name']!r}")
        n = len(slide_numbers) + 1
        part = f"ppt/slides/slide{n}.xml"
        rels_part = rels_path(part)
        layout_rel = posixpath.relpath(lay["part"], "ppt/slides")
        media_rels = []
        body, used, media_counter = _ooxml_slide(page, layout_rel, media_rels, added_parts, media_counter)
        added_parts[part] = body.encode("utf-8")
        slide_rels = [("rId1", "slideLayout", layout_rel)]
        for rid, target_rel, media_name, data in media_rels:
            slide_rels.append((rid, "image", target_rel))
            added_parts[media_name] = data
            media_counter += 1
        notes_text = page.get("notes") or ""
        notes_part = None
        if notes_text.strip():
            notes_part = f"ppt/notesSlides/notesSlide{n}.xml"
            notes_rid = f"rId{2 + len(media_rels)}"
            slide_rels.append((notes_rid, "notesSlide", posixpath.relpath(notes_part, "ppt/slides")))
            added_parts[notes_part] = _notes_slide_xml(notes_text).encode("utf-8")
            added_parts[rels_path(notes_part)] = P.rels_xml(
                [
                    ("rId1", "notesMaster", posixpath.relpath(notes_master, "ppt/notesSlides")),
                    ("rId2", "slide", posixpath.relpath(part, "ppt/notesSlides")),
                ]
            ).encode("utf-8")
            added_overrides.append((f"/{notes_part}", "notesSlide"))
        added_parts[rels_part] = _rels_xml_entries(
            [
                {
                    "Id": rid,
                    "Type": P.REL_TYPE[kind],
                    "Target": target,
                }
                for rid, kind, target in slide_rels
            ]
        ).encode("utf-8")

        max_rid += 1
        rid = f"rId{max_rid}"
        prels_text = prels_text.replace(
            "</Relationships>",
            f'<Relationship Id="{rid}" Type="{P.REL_TYPE["slide"]}" '
            f'Target="slides/slide{n}.xml"/></Relationships>',
        )
        pres_text = _append_sld_id(pres_text, 256 + n, rid)
        added_overrides.append((f"/{part}", "slide"))
        slide_numbers.append(n)
        slide_reports.append(
            {"index": n, "layout": lay["name"], "layout_part": lay["part"], "objects": used}
        )

    added_parts[pres_part] = pres_text.encode("utf-8")
    added_parts[rels_path(pres_part)] = prels_text.encode("utf-8")
    added_parts["[Content_Types].xml"] = _patch_content_types(
        parts["[Content_Types].xml"].decode("utf-8"), added_overrides, added_parts
    ).encode("utf-8")

    for name in removed:
        parts.pop(name, None)
    parts.update(added_parts)
    P.write_package(parts, out_path)

    notes_written = sum(1 for p in pages if (p.get("notes") or "").strip())
    return {
        "backend": "ooxml-stdlib",
        "shapes": sum(r["objects"] for r in slide_reports),
        "slides": len(pages),
        "notes": notes_written,
        "table_mode": "shapes",
        "slide_reports": slide_reports,
        "warnings": [] if notes_written == len(pages) else ["some slides have no speaker notes"],
    }


def _parse_rels(text: str) -> dict:
    out = {}
    if not text:
        return out
    for m in re.finditer(r"<Relationship\b([^>]*?)/>", text):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        if attrs.get("TargetMode") == "External":
            continue
        target = attrs.get("Target", "")
        out[attrs.get("Id")] = {
            "target": posixpath.normpath(posixpath.join("ppt", target)),
            "type": attrs.get("Type", ""),
            "raw": target,
        }
    return out


def _rels_xml_entries(entries) -> str:
    body = "".join(
        f'<Relationship Id="{e["Id"]}" Type="{e["Type"]}" Target="{e["Target"]}"/>' for e in entries
    )
    return P.XML_DECL + f'<Relationships xmlns="{P.NS_PKG_REL}">' + body + "</Relationships>"


def _append_sld_id(pres_text: str, sid: int, rid: str) -> str:
    item = f'<p:sldId id="{sid}" r:id="{rid}"/>'
    if re.search(r"<p:sldIdLst\s*/>", pres_text):
        return re.sub(r"<p:sldIdLst\s*/>", f"<p:sldIdLst>{item}</p:sldIdLst>", pres_text, count=1)
    if "<p:sldIdLst>" in pres_text:
        return pres_text.replace("</p:sldIdLst>", item + "</p:sldIdLst>", 1)
    return pres_text.replace(
        "<p:sldSz", f"<p:sldIdLst>{item}</p:sldIdLst><p:sldSz", 1
    )


def _ensure_notes_master_id(pres_text: str) -> str:
    if "p:notesMasterIdLst" in pres_text:
        return pres_text
    item = '<p:notesMasterIdLst><p:notesMasterId r:id="rIdNotesMaster"/></p:notesMasterIdLst>'
    return pres_text.replace("<p:sldIdLst", item + "<p:sldIdLst", 1)


def _patch_content_types(text: str, overrides, added_parts) -> str:
    have = set(re.findall(r'PartName="([^"]+)"', text))
    additions = []
    for part, kind in overrides:
        if part not in have:
            additions.append(f'<Override PartName="{part}" ContentType="{P.CT[kind]}"/>')
    exts = set(re.findall(r'Extension="([^"]+)"', text))
    for name in added_parts:
        suffix = name.rsplit(".", 1)[-1].lower()
        mapping = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp"}
        if suffix in mapping and suffix not in exts:
            additions.append(f'<Default Extension="{suffix}" ContentType="{mapping[suffix]}"/>')
            exts.add(suffix)
    if not additions:
        return text
    return text.replace("</Types>", "".join(additions) + "</Types>")


def _ooxml_slide(page, layout_rel, media_rels, added_parts, media_counter):
    shape_id = 2
    chunks = []
    for obj in page["objects"]:
        kind = obj["kind"]
        if kind in ("text", "bars", "table", "diagram"):
            xml, shape_id = _ooxml_object(obj, shape_id, media_rels, added_parts)
            chunks.append(xml)
        elif kind == "image":
            media_counter += 1
            suffix = Path(obj["path"]).suffix.lower() or ".png"
            media_name = f"ppt/media/image{media_counter}{suffix}"
            rel = f"rId{len(media_rels) + 2}"
            xml, shape_id = _ooxml_picture(obj, shape_id, rel, media_name)
            media_rels.append(
                (
                    rel,
                    posixpath.relpath(media_name, "ppt/slides"),
                    media_name,
                    Path(obj["path"]).read_bytes(),
                )
            )
            chunks.append(xml)
        else:
            die(f"unsupported object kind: {kind}")
    body = (
        P.XML_DECL
        + f'<p:sld {P.PPT_NS}><p:cSld><p:spTree>'
        + P.sp_tree_head()
        + "".join(chunks)
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )
    used = sum(1 for c in chunks if c.startswith("<p:sp>") or c.startswith("<p:pic>") or c.startswith("<p:cxnSp>"))
    return body, used, media_counter


def _ooxml_object(obj, shape_id, media_rels, added_parts):
    kind = obj["kind"]
    if kind == "text":
        xml = _ooxml_text(obj, shape_id)
        return xml, shape_id + 1
    if kind == "bars":
        return _ooxml_bars(obj, shape_id)
    if kind == "table":
        return _ooxml_table(obj, shape_id)
    if kind == "diagram":
        return _ooxml_diagram(obj, shape_id)
    die(f"unsupported object kind: {kind}")


def _ooxml_bars(obj, sid):
    box, data, style = obj["box"], obj["data"], obj.get("style") or {}
    items = data["items"]
    color = style.get("color", "1F4E79")
    axis = style.get("axis", "BFBFBF")
    label_h, value_h = EMU(0.34), EMU(0.26)
    px, py = box["x"] + EMU(0.55), box["y"] + value_h
    pw, ph = box["w"] - EMU(0.75), box["h"] - label_h - value_h
    max_v = max(float(i["value"]) for i in items) or 1.0
    n = len(items)
    slot = pw / n
    bar_w = int(slot * 0.52)
    out = [P.line_xml(sid, "Axis", px, py + ph, px + pw, py + ph, color=axis, width_pt=1, arrow=False)]
    sid += 1
    for i, item in enumerate(items):
        h = int(ph * float(item["value"]) / max_v)
        x = int(px + slot * i + (slot - bar_w) / 2)
        y = int(py + ph - h)
        out.append(
            P.shape_xml(
                sid,
                f"Bar {i+1}",
                {"x": x, "y": y, "w": bar_w, "h": max(1, h)},
                fill=item.get("color") or color,
            )
        )
        sid += 1
        out.append(
            P.shape_xml(
                sid,
                f"Value {i+1}",
                {"x": int(x - slot * 0.2), "y": int(y - value_h), "w": int(slot * 1.4), "h": value_h},
                tx_body=P.tx_body_xml(
                    [P.paragraph_xml(_fmt(item["value"], data.get("unit")), 10, bold=True, align="ctr", color=style.get("value_color", "404040"))],
                    insets=(0, 0, 0, 0),
                ),
            )
        )
        sid += 1
        out.append(
            P.shape_xml(
                sid,
                f"Label {i+1}",
                {"x": int(px + slot * i), "y": int(py + ph + EMU(0.06)), "w": int(slot), "h": label_h},
                tx_body=P.tx_body_xml(
                    [P.paragraph_xml(str(item["label"]), 10, align="ctr", color="595959")],
                    insets=(0, 0, 0, 0),
                ),
            )
        )
        sid += 1
    return "".join(out), sid


def _ooxml_table(obj, sid):
    box, data, style = obj["box"], obj["data"], obj.get("style") or {}
    header, rows = data["header"], data["rows"]
    n_rows, n_cols = len(rows) + 1, len(header)
    out = []
    row_h = int(box["h"] / n_rows)
    col_w = int(box["w"] / n_cols)
    for r in range(n_rows):
        for c in range(n_cols):
            cell_box = {
                "x": box["x"] + c * col_w,
                "y": box["y"] + r * row_h,
                "w": col_w,
                "h": row_h,
            }
            fill = style.get("header_fill", "1F4E79") if r == 0 else (
                style.get("alt_fill", "EEF3F8") if r % 2 == 0 else style.get("body_fill", "FFFFFF")
            )
            text = str(header[c] if r == 0 else rows[r - 1][c])
            out.append(
                P.shape_xml(
                    sid,
                    f"Cell {r}-{c}",
                    cell_box,
                    fill=fill,
                    line="FFFFFF" if r else style.get("header_fill", "1F4E79"),
                    line_w_pt=1.0,
                    tx_body=P.tx_body_xml(
                        [
                            P.paragraph_xml(
                                text,
                                11,
                                bold=(r == 0),
                                align="ctr" if (r == 0 or c > 0) else "l",
                                color="FFFFFF" if r == 0 else "262626",
                            )
                        ],
                        anchor="ctr",
                        insets=(EMU(0.06), EMU(0.03), EMU(0.06), EMU(0.03)),
                    ),
                )
            )
            sid += 1
    return "".join(out), sid


def _ooxml_diagram(obj, sid):
    box, data, style = obj["box"], obj["data"], obj.get("style") or {}
    rows = max(int(n.get("row", 0)) for n in data["nodes"]) + 1
    cols = max(int(n.get("col", 0)) for n in data["nodes"]) + 1
    gap = EMU(0.25)
    cw = int((box["w"] - gap * (cols - 1)) / cols)
    ch = int((box["h"] - gap * (rows - 1)) / rows)
    boxes, out = {}, []
    for node in data["nodes"]:
        nb = {
            "x": int(box["x"] + int(node.get("col", 0)) * (cw + gap)),
            "y": int(box["y"] + int(node.get("row", 0)) * (ch + gap)),
            "w": cw,
            "h": ch,
        }
        boxes[node["id"]] = nb
        out.append(
            P.shape_xml(
                sid,
                f"Node {node['id']}",
                nb,
                geom="roundRect",
                fill=node.get("fill") or style.get("fill", "1F4E79"),
                line=style.get("line", "FFFFFF"),
                tx_body=P.tx_body_xml(
                    [P.paragraph_xml(str(node["text"]), float(node.get("size", 11)), align="ctr", color=node.get("text_color", "FFFFFF"))],
                    anchor="ctr",
                    insets=(EMU(0.08), EMU(0.04), EMU(0.08), EMU(0.04)),
                ),
            )
        )
        sid += 1
    for src, dst in data.get("edges", []):
        if src not in boxes or dst not in boxes:
            continue
        a, b = boxes[src], boxes[dst]
        if abs(a["y"] - b["y"]) < a["h"]:
            x1, y1 = a["x"] + a["w"], a["y"] + a["h"] // 2
            x2, y2 = b["x"], b["y"] + b["h"] // 2
        else:
            x1, y1 = a["x"] + a["w"] // 2, a["y"] + a["h"]
            x2, y2 = b["x"] + b["w"] // 2, b["y"]
        out.append(
            P.line_xml(sid, f"Edge {src}-{dst}", min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2),
                       color=style.get("edge_color", "7F7F7F"), width_pt=1.5)
        )
        sid += 1
    return "".join(out), sid


def _ooxml_picture(obj, sid, rel_id, media_name):
    box = dict(obj["box"])
    path = Path(obj["path"])
    if not path.is_file():
        raise SkillError(f"image not found: {path}")
    aspect = _image_aspect(path)
    if aspect:
        target = box["w"] / float(box["h"])
        if aspect >= target:
            h = int(box["w"] / aspect)
            box["y"] += (box["h"] - h) // 2
            box["h"] = h
        else:
            w = int(box["h"] * aspect)
            box["x"] += (box["w"] - w) // 2
            box["w"] = w
    xml = (
        f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="{P.xml_escape(path.name)}"/>'
        f'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        f'<p:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr><a:xfrm><a:off x="{box["x"]}" y="{box["y"]}"/>'
        f'<a:ext cx="{box["w"]}" cy="{box["h"]}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
    )
    return xml, sid + 1


def _image_aspect(path):
    data = Path(path).read_bytes()[:65536]
    size = png_size(data)
    if size:
        return size[0] / float(size[1])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                if w and h:
                    return w / float(h)
                return None
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack(">H", data[i + 2:i + 4])[0]
            i += 2 + seg
        return None
    if data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return w / float(h) if h else None
    return None


def _notes_slide_xml(text: str) -> str:
    paras = []
    for line in str(text).splitlines():
        if line.strip():
            paras.append(P.paragraph_xml(line.strip(), 11, align="l"))
    if not paras:
        paras = [P.paragraph_xml("", 11)]
    body = P.tx_body_xml(paras, anchor="t", insets=(EMU(0.1), EMU(0.1), EMU(0.1), EMU(0.1)))
    return (
        P.XML_DECL
        + f'<p:notes {P.PPT_NS}><p:cSld><p:spTree>{P.sp_tree_head()}'
        + P.shape_xml(
            2,
            "Notes",
            {"x": EMU(0.8), "y": EMU(1.0), "w": EMU(6.0), "h": EMU(4.5)},
            tx_body=body,
            ph_type="body",
            ph_idx=1,
        )
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>"
    )


# --------------------------------------------------------------------------
# Deck inspection (shared with check_deck)
# --------------------------------------------------------------------------

def read_deck(path) -> dict:
    parts = P.read_package(path)
    if "ppt/presentation.xml" not in parts:
        die(f"deck has no ppt/presentation.xml: {path}")
    try:
        pres = ET.fromstring(parts["ppt/presentation.xml"])
        sz = pres.find("p:sldSz", NS)
        width, height = (int(sz.get("cx")), int(sz.get("cy"))) if sz is not None else (0, 0)
        lst = pres.find("p:sldIdLst", NS)
        ids = [] if lst is None else [el.get(R_ID) for el in lst]
        prels = read_rels(parts, "ppt/presentation.xml")
        slides = []
        for order, rid in enumerate(ids, start=1):
            part = prels.get(rid, {}).get("target")
            if not part or part not in parts:
                slides.append({"order": order, "part": None, "error": f"unresolved presentation rel {rid}"})
                continue
            slides.append(_slide_info(parts, part, order))
        return {
            "parts": parts,
            "slide_width": width,
            "slide_height": height,
            "slides": slides,
            "notes_master": any(n.startswith("ppt/notesMasters/") for n in parts),
        }
    except ET.ParseError as exc:
        die(f"deck presentation.xml is not valid XML: {exc}")


def _slide_info(parts, part, order) -> dict:
    try:
        root = ET.fromstring(parts[part])
    except ET.ParseError as exc:
        return {"order": order, "part": part, "error": f"invalid slide XML: {exc}"}
    layout_rel = None
    rels = read_rels(parts, part)
    for rid, rel in rels.items():
        if rel["type"].endswith("/slideLayout"):
            layout_rel = rel
            break
    shapes = []
    for sp in root.iter():
        tag = sp.tag.split("}")[-1]
        if tag not in ("sp", "pic", "graphicFrame", "cxnSp", "grpSp"):
            continue
        if sp.find("p:nvSpPr/p:nvPr/p:ph", NS) is not None or tag in ("pic", "graphicFrame"):
            ph = sp.find("p:nvSpPr/p:nvPr/p:ph", NS)
            text = "".join(t.text or "" for t in sp.iter(f"{{{P.NS_A}}}t"))
            shapes.append(
                {
                    "tag": tag,
                    "ph_idx": int(ph.get("idx", 0)) if ph is not None else None,
                    "ph_type": ph.get("type", "obj") if ph is not None else None,
                    "box": _shape_box(sp),
                    "text": text,
                    "name": (sp.find("p:nvSpPr/p:cNvPr", NS).get("name") if sp.find("p:nvSpPr/p:cNvPr", NS) is not None else None),
                }
            )
    texts = [_sp_text(sp) for sp in root.iter(f"{{{P.NS_A}}}p")]
    notes = _notes_text(parts, rels)
    return {
        "order": order,
        "part": part,
        "layout_part": layout_rel["target"] if layout_rel else None,
        "layout_target": layout_rel["target"] if layout_rel else None,
        "placeholders": shapes,
        "text": "\n".join(t for t in texts if t),
        "notes": notes,
        "body_bytes": len(parts[part]),
    }


def _sp_text(p) -> str:
    return "".join(t.text or "" for t in p.iter(f"{{{P.NS_A}}}t"))


def _notes_text(parts, slide_rels) -> str:
    for rel in slide_rels.values():
        if rel["type"].endswith("/notesSlide") and rel["target"] in parts:
            try:
                root = ET.fromstring(parts[rel["target"]])
            except ET.ParseError:
                return ""
            return "\n".join(t.text or "" for t in root.iter(f"{{{P.NS_A}}}t"))
    return ""


# --------------------------------------------------------------------------
# Minimal PNG writer used by the geometry preview (no third-party code)
# --------------------------------------------------------------------------

def write_png(path, width: int, height: int, pixels) -> Path:
    """pixels: flat list of (r,g,b) ints, row-major."""
    import zlib

    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            r, g, b = pixels[y * width + x]
            raw += bytes((r, g, b))
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(png)
    return p


def png_size(data: bytes):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return w, h

