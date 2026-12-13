#!/usr/bin/env python3
"""Minimal, hand-written OOXML package construction (standard library only).

This module is the fallback that keeps the skill working when python-pptx is
not installed.  It writes a *valid* PresentationML package with the minimal
part set mandated by the ECMA-376 / ISO-29500 schema:

    [Content_Types].xml
    _rels/.rels
    docProps/core.xml, docProps/app.xml
    ppt/presentation.xml + ppt/_rels/presentation.xml.rels
    ppt/slideMasters/slideMaster1.xml (+ rels, + 6 layouts + rels)
    ppt/slideLayouts/slideLayoutN.xml (+ rels)
    ppt/notesMasters/notesMaster1.xml (+ rels)
    ppt/theme/theme1.xml

Deck writing (slides) lives in pptx_io.py and reuses the helpers here.
Nothing in this file touches the network, a template engine or a binary
blob: every byte written is UTF-8 XML or an empty zip entry.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

from _common import EMU_PER_INCH, EMU_PER_PT, SkillError, die, xml_escape

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"

XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

PPT_NS = (
    f'xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}"'
)

REL_TYPE = {
    "officeDocument": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
    "slide": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide",
    "slideMaster": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster",
    "slideLayout": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",
    "notesSlide": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide",
    "notesMaster": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster",
    "theme": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme",
    "image": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
    "core": "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
    "app": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties",
    "presProps": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/presProps",
    "viewProps": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/viewProps",
    "tableStyles": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/tableStyles",
    "comments": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments",
}

CT = {
    "presentation": "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    "slide": "application/vnd.openxmlformats-officedocument.presentationml.slide+xml",
    "slideMaster": "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml",
    "slideLayout": "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml",
    "notesSlide": "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml",
    "notesMaster": "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml",
    "theme": "application/vnd.openxmlformats-officedocument.theme+xml",
    "core": "application/vnd.openxmlformats-package.core-properties+xml",
    "app": "application/vnd.openxmlformats-officedocument.extended-properties+xml",
    "presProps": "application/vnd.openxmlformats-officedocument.presentationml.presProps+xml",
}

DEFAULT_COLORS = {
    "dk1": "1A1A1A",
    "lt1": "FFFFFF",
    "dk2": "1F2937",
    "lt2": "E9EEF5",
    "accent1": "1F4E79",
    "accent2": "2E75B6",
    "accent3": "C55A11",
    "accent4": "548235",
    "accent5": "7030A0",
    "accent6": "BF9000",
    "hlink": "0563C1",
    "folHlink": "954F72",
}


def emu(inches: float) -> int:
    return int(round(float(inches) * EMU_PER_INCH))


def rels_xml(entries) -> str:
    """entries: list of (rId, type_key, target)."""
    body = []
    for rid, kind, target in entries:
        body.append(
            f'<Relationship Id="{rid}" Type="{REL_TYPE[kind]}" Target="{xml_escape(target)}"/>'
        )
    return XML_DECL + f'<Relationships xmlns="{NS_PKG_REL}">' + "".join(body) + "</Relationships>"


def content_types_xml(overrides) -> str:
    """overrides: list of (part_name, ct_key) plus implicit defaults."""
    defaults = (
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
    )
    parts = []
    for part, key in overrides:
        parts.append(f'<Override PartName="{part}" ContentType="{CT[key]}"/>')
    return XML_DECL + f'<Types xmlns="{NS_CT}">' + defaults + "".join(parts) + "</Types>"


def sp_tree_head() -> str:
    return (
        "<p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
        "<p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"0\" cy=\"0\"/>"
        "<a:chOff x=\"0\" y=\"0\"/><a:chExt cx=\"0\" cy=\"0\"/></a:xfrm></p:grpSpPr>"
    )


def paragraph_xml(
    text: str,
    size_pt: float,
    *,
    bold: bool = False,
    italic: bool = False,
    color: str = None,
    align: str = "l",
    level: int = 0,
    latin: str = None,
    ea: str = None,
    space_after: float = 0,
    line_spacing: float = 1.15,
    bullet: bool = False,
    margin_pt: float = 0,
) -> str:
    run_props = [f'lang="zh-CN" sz="{int(round(size_pt * 100))}"']
    if bold:
        run_props.append('b="1"')
    if italic:
        run_props.append('i="1"')
    inner = ""
    if color:
        inner += f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
    if latin:
        inner += f'<a:latin typeface="{xml_escape(latin)}"/>'
    if ea:
        inner += f'<a:ea typeface="{xml_escape(ea)}"/>'
    rpr = f'<a:rPr {" ".join(run_props)}>{inner}</a:rPr>'
    ppr_parts = [
        f'<a:pPr algn="{align}" marL="{int(margin_pt * EMU_PER_PT)}" indent="0" lvl="{level}">'
    ]
    ppr_parts.append(f'<a:lnSpc><a:spcPct val="{int(line_spacing * 100000)}"/></a:lnSpc>')
    if space_after:
        ppr_parts.append(f'<a:spcAft><a:spcPts val="{int(space_after * 100)}"/></a:spcAft>')
    if bullet:
        ppr_parts.append('<a:buChar char="•"/>')
    else:
        ppr_parts.append("<a:buNone/>")
    ppr_parts.append("</a:pPr>")
    ppr = "".join(ppr_parts)
    text_xml = xml_escape(text) if text else ""
    return f"<a:p>{ppr}<a:r>{rpr}<a:t>{text_xml}</a:t></a:r></a:p>"


def tx_body_xml(
    paragraphs,
    *,
    anchor: str = "t",
    insets=(91440, 45720, 91440, 45720),
    wrap: bool = True,
) -> str:
    l, t, r, b = insets
    body_pr = (
        f'<a:bodyPr wrap="{"square" if wrap else "none"}" lIns="{l}" tIns="{t}" '
        f'rIns="{r}" bIns="{b}" anchor="{anchor}"><a:noAutofit/></a:bodyPr>'
    )
    content = "".join(paragraphs) if paragraphs else "<a:p><a:endParaRPr lang=\"zh-CN\"/></a:p>"
    return f"<p:txBody>{body_pr}<a:lstStyle/>{content}</p:txBody>"


def shape_xml(
    shape_id: int,
    name: str,
    box,
    *,
    geom: str = "rect",
    fill: str = None,
    line: str = None,
    line_w_pt: float = 1.0,
    tx_body: str = "",
    ph_type: str = None,
    ph_idx: int = None,
    adjust=None,
    dash: bool = False,
) -> str:
    """A generic `<p:sp>`; box is dict(x,y,w,h) in EMU."""
    ph = ""
    if ph_type is not None:
        idx = f' idx="{ph_idx}"' if ph_idx is not None else ""
        ph = f'<p:ph type="{ph_type}"{idx}/>'
    nv = (
        f'<p:nvSpPr><p:cNvPr id="{shape_id}" name="{xml_escape(name)}"/>'
        f'<p:cNvSpPr txBox="1"/><p:nvPr>{ph}</p:nvPr></p:nvSpPr>'
    )
    geom_el = f'<a:prstGeom prst="{geom}"><a:avLst>{adjust or ""}</a:avLst></a:prstGeom>'
    xfrm = (
        f'<a:xfrm><a:off x="{box["x"]}" y="{box["y"]}"/>'
        f'<a:ext cx="{box["w"]}" cy="{box["h"]}"/></a:xfrm>'
    )
    fill_el = (
        f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>'
        if fill
        else "<a:noFill/>"
    )
    line_el = "<a:ln><a:noFill/></a:ln>"
    if line:
        dash_el = '<a:prstDash val="dash"/>' if dash else ""
        line_el = (
            f'<a:ln w="{int(line_w_pt * EMU_PER_PT)}"><a:solidFill>'
            f'<a:srgbClr val="{line}"/></a:solidFill>{dash_el}</a:ln>'
        )
    return f"<p:sp>{nv}<p:spPr>{xfrm}{geom_el}{fill_el}{line_el}</p:spPr>{tx_body}</p:sp>"


def line_xml(shape_id: int, name: str, x1, y1, x2, y2, *, color, width_pt=1.5, arrow=True) -> str:
    """A connector line (arrow optional) built from a straight connector."""
    head = '<a:tailEnd type="triangle" w="med" len="med"/>' if arrow else ""
    flip_h = ' flipH="1"' if x2 < x1 else ""
    flip_v = ' flipV="1"' if y2 < y1 else ""
    off_x, off_y = min(x1, x2), min(y1, y2)
    ext_cx, ext_cy = max(1, abs(x2 - x1)), max(1, abs(y2 - y1))
    return (
        f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{shape_id}" name="{xml_escape(name)}"/>'
        f'<p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
        f'<p:spPr><a:xfrm{flip_h}{flip_v}><a:off x="{off_x}" y="{off_y}"/>'
        f'<a:ext cx="{ext_cx}" cy="{ext_cy}"/></a:xfrm>'
        f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
        f'<a:ln w="{int(width_pt * EMU_PER_PT)}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        f'{head}</a:ln></p:spPr></p:cxnSp>'
    )


# --------------------------------------------------------------------------
# Theme
# --------------------------------------------------------------------------

def theme_xml(theme) -> str:
    colors = dict(DEFAULT_COLORS)
    colors.update(theme.get("colors") or {})
    scheme = "".join(
        f'<a:{name}><a:srgbClr val="{colors[name]}"/></a:{name}>'
        for name in (
            "dk1", "lt1", "dk2", "lt2",
            "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
            "hlink", "folHlink",
        )
    )
    latin = xml_escape(theme.get("latin", "Arial"))
    ea = xml_escape(theme.get("east_asian", "Microsoft YaHei"))
    cs = xml_escape(theme.get("cs", "Arial"))

    def font(kind):
        return (
            f"<a:{kind}Font><a:latin typeface=\"{latin}\"/><a:ea typeface=\"{ea}\"/>"
            f"<a:cs typeface=\"{cs}\"/></a:{kind}Font>"
        )

    solid = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = (
        '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    )
    fill_styles = (
        f"<a:fillStyleLst>{solid}{solid}{solid}</a:fillStyleLst>"
    )
    line_styles = f"<a:lnStyleLst>{line}{line}{line}</a:lnStyleLst>"
    effect_styles = (
        "<a:effectStyleLst>"
        "<a:effectStyle><a:effectLst/></a:effectStyle>"
        "<a:effectStyle><a:effectLst/></a:effectStyle>"
        "<a:effectStyle><a:effectLst/></a:effectStyle>"
        "</a:effectStyleLst>"
    )
    bg_fills = (
        "<a:bgFillStyleLst>"
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        "</a:bgFillStyleLst>"
    )
    return (
        XML_DECL
        + f'<a:theme xmlns:a="{NS_A}" name="{xml_escape(theme.get("name", "Academic"))}">'
        + f'<a:themeElements><a:clrScheme name="Academic">{scheme}</a:clrScheme>'
        + f'<a:fontScheme name="Academic">{font("major")}{font("minor")}</a:fontScheme>'
        + f'<a:fmtScheme name="Academic">{fill_styles}{line_styles}{effect_styles}{bg_fills}</a:fmtScheme>'
        + "</a:themeElements></a:theme>"
    )


# --------------------------------------------------------------------------
# Slide master / layouts
# --------------------------------------------------------------------------

def _master_placeholder_xml(shape_id, name, ph_type, idx, box, size_pt, *, bold=False, align="l"):
    paragraphs = [
        paragraph_xml("", size_pt, bold=bold, align=align, bullet=False),
    ]
    body = tx_body_xml(paragraphs, anchor="ctr" if ph_type in ("title", "ctrTitle") else "t")
    return shape_xml(
        shape_id,
        name,
        box,
        geom="rect",
        tx_body=body,
        ph_type=ph_type,
        ph_idx=idx,
    )


def master_xml(spec, layout_ids) -> str:
    ladder = spec.get("font_ladder") or {}
    title_pt = float(ladder.get("title", 28))
    body_pt = float(ladder.get("body", 18))
    sw = emu(spec["slide_size"]["width_in"])
    sh = emu(spec["slide_size"]["height_in"])
    margin = spec.get("margins") or {}
    left = emu(margin.get("left", 0.85))
    top = emu(margin.get("top", 0.55))
    width = sw - left * 2
    title_box = {"x": left, "y": top, "w": width, "h": emu(1.0)}
    body_box = {"x": left, "y": emu(1.75), "w": width, "h": emu(4.6)}
    shapes = [
        _master_placeholder_xml(2, "Title", "title", 0, title_box, title_pt, bold=True),
        _master_placeholder_xml(3, "Body", "body", 1, body_box, body_pt),
        _master_placeholder_xml(
            4, "Date", "dt", 11, {"x": sw - emu(3.2), "y": sh - emu(0.62), "w": emu(1.6), "h": emu(0.3)}, 10
        ),
        _master_placeholder_xml(
            5, "Footer", "ftr", 10, {"x": left, "y": sh - emu(0.62), "w": width - emu(2.4), "h": emu(0.3)}, 10
        ),
        _master_placeholder_xml(
            6, "Slide Number", "sldNum", 12, {"x": sw - emu(1.2), "y": sh - emu(0.62), "w": emu(0.9), "h": emu(0.3)}, 10, align="r"
        ),
    ]
    layout_entries = "".join(
        f'<p:sldLayoutId id="{2147483649 + i}" r:id="{rid}"/>' for i, rid in enumerate(layout_ids)
    )
    return (
        XML_DECL
        + f"<p:sldMaster {PPT_NS}>"
        + "<p:cSld><p:bg><p:bgRef idx=\"1001\"><a:schemeClr val=\"bg1\"/></p:bgRef></p:bg>"
        + "<p:spTree>" + sp_tree_head() + "".join(shapes) + "</p:spTree></p:cSld>"
        + '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        + f"<p:sldLayoutIdLst>{layout_entries}</p:sldLayoutIdLst>"
        + "<p:txStyles>"
        + f'<p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="{int(title_pt*100)}" b="1"/></a:lvl1pPr></p:titleStyle>'
        + f'<p:bodyStyle><a:lvl1pPr><a:defRPr sz="{int(body_pt*100)}"/></a:lvl1pPr>'
        + '<a:lvl2pPr marL="457200"><a:defRPr sz="' + str(int(body_pt * 0.9 * 100)) + '"/></a:lvl2pPr></p:bodyStyle>'
        + '<p:otherStyle><a:lvl1pPr><a:defRPr sz="1000"/></a:lvl1pPr></p:otherStyle>'
        + "</p:txStyles></p:sldMaster>"
    )


def _layout_placeholder_shape(shape_id, ph, spec):
    name = ph.get("name") or ph.get("type")
    ph_type = ph["type"]
    default_size = {
        "title": 28,
        "ctrTitle": 36,
        "subTitle": 18,
        "body": 18,
        "pic": 14,
        "ftr": 10,
        "sldNum": 10,
    }.get(ph_type, 18)
    size = float(ph.get("size", default_size))
    box = {k: emu(ph["box"][k]) for k in ("x", "y", "w", "h")}
    bold = bool(ph.get("bold", ph_type in ("title", "ctrTitle")))
    align = ph.get("align", "ctr" if ph_type in ("ctrTitle", "subTitle") else "l")
    anchor = ph.get("anchor", "ctr" if ph_type in ("title", "ctrTitle", "subTitle") else "t")
    text = ph.get("prompt", "")
    paragraphs = [paragraph_xml(text, size, bold=bold, align=align, bullet=False)]
    body = tx_body_xml(paragraphs, anchor=anchor)
    return shape_xml(
        shape_id,
        name,
        box,
        geom="rect",
        tx_body=body,
        ph_type=ph_type,
        ph_idx=int(ph["idx"]),
    )


def layout_xml(layout, spec) -> str:
    shapes = [
        _layout_placeholder_shape(i + 2, ph, spec)
        for i, ph in enumerate(layout.get("placeholders") or [])
    ]
    layout_type = layout.get("type")
    type_attr = f' type="{layout_type}"' if layout_type else ""
    return (
        XML_DECL
        + f"<p:sldLayout {PPT_NS}{type_attr} preserve=\"1\">"
        + f'<p:cSld name="{xml_escape(layout.get("name", "Layout"))}">'
        + "<p:spTree>" + sp_tree_head() + "".join(shapes) + "</p:spTree></p:cSld>"
        + "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
    )


def notes_master_xml() -> str:
    body = tx_body_xml(
        [paragraph_xml("", 11, bullet=False)],
        anchor="t",
        insets=(91440, 91440, 91440, 91440),
    )
    shape = shape_xml(
        2,
        "Notes Placeholder",
        {"x": emu(0.8), "y": emu(1.0), "w": emu(5.2), "h": emu(4.5)},
        tx_body=body,
        ph_type="body",
        ph_idx=1,
    )
    return (
        XML_DECL
        + f"<p:notesMaster {PPT_NS}>"
        + "<p:cSld><p:bg><p:bgRef idx=\"1001\"><a:schemeClr val=\"bg1\"/></p:bgRef></p:bg>"
        + "<p:spTree>" + sp_tree_head() + shape + "</p:spTree></p:cSld>"
        + '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        + '<p:notesStyle><a:lvl1pPr><a:defRPr sz="1100"/></a:lvl1pPr></p:notesStyle>'
        + "</p:notesMaster>"
    )


def build_template_parts(spec) -> "dict[str, bytes]":
    """Materialise a template .pptx byte-part dictionary from a template spec."""
    if "slide_size" not in spec or "layouts" not in spec:
        die("template spec must declare slide_size and layouts")
    width_in = float(spec["slide_size"]["width_in"])
    height_in = float(spec["slide_size"]["height_in"])
    if not (4.0 <= width_in <= 20.0 and 2.5 <= height_in <= 15.0):
        die("template spec slide_size is outside 4-20in x 2.5-15in")
    layouts = spec["layouts"]
    if not layouts:
        die("template spec must declare at least one layout")

    parts: "dict[str, bytes]" = {}
    overrides = [
        ("/ppt/presentation.xml", "presentation"),
        ("/ppt/slideMasters/slideMaster1.xml", "slideMaster"),
        ("/ppt/notesMasters/notesMaster1.xml", "notesMaster"),
        ("/ppt/theme/theme1.xml", "theme"),
        ("/docProps/core.xml", "core"),
        ("/docProps/app.xml", "app"),
    ]
    layout_rids = []
    master_layout_rels = []
    for i, layout in enumerate(layouts, start=1):
        rid = f"rId{100 + i}"
        layout_rids.append(rid)
        master_layout_rels.append((rid, "slideLayout", f"../slideLayouts/slideLayout{i}.xml"))
        part = f"/ppt/slideLayouts/slideLayout{i}.xml"
        overrides.append((part, "slideLayout"))
        parts[f"ppt/slideLayouts/slideLayout{i}.xml"] = layout_xml(layout, spec).encode("utf-8")
        parts[f"ppt/slideLayouts/_rels/slideLayout{i}.xml.rels"] = rels_xml(
            [("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]
        ).encode("utf-8")

    parts["[Content_Types].xml"] = content_types_xml(overrides).encode("utf-8")
    parts["_rels/.rels"] = rels_xml(
        [
            ("rId1", "officeDocument", "ppt/presentation.xml"),
            ("rId2", "core", "docProps/core.xml"),
            ("rId3", "app", "docProps/app.xml"),
        ]
    ).encode("utf-8")
    parts["docProps/core.xml"] = (
        XML_DECL
        + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        + f'<dc:title>{xml_escape(spec.get("name", "Academic template"))}</dc:title>'
        + "<dc:creator>academic-deck skill</dc:creator>"
        + "<cp:lastModifiedBy>academic-deck skill</cp:lastModifiedBy>"
        + "</cp:coreProperties>"
    ).encode("utf-8")
    parts["docProps/app.xml"] = (
        XML_DECL
        + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        + "<Application>academic-deck skill</Application><Slides>0</Slides>"
        + "<PresentationFormat>Widescreen</PresentationFormat></Properties>"
    ).encode("utf-8")

    parts["ppt/presentation.xml"] = (
        XML_DECL
        + f"<p:presentation {PPT_NS}>"
        + '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        + '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>'
        + "<p:sldIdLst/>"
        + f'<p:sldSz cx="{emu(width_in)}" cy="{emu(height_in)}"/>'
        + '<p:notesSz cx="6858000" cy="9144000"/>'
        + "<p:defaultTextStyle><a:lvl1pPr><a:defRPr sz=\"1800\"/></a:lvl1pPr></p:defaultTextStyle>"
        + "</p:presentation>"
    ).encode("utf-8")

    parts["ppt/_rels/presentation.xml.rels"] = rels_xml(
        [
            ("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
            ("rId2", "notesMaster", "notesMasters/notesMaster1.xml"),
            ("rId3", "theme", "theme/theme1.xml"),
        ]
    ).encode("utf-8")

    parts["ppt/slideMasters/slideMaster1.xml"] = master_xml(spec, layout_rids).encode("utf-8")
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = rels_xml(
        master_layout_rels + [("rId1", "theme", "../theme/theme1.xml")]
    ).encode("utf-8")
    parts["ppt/notesMasters/notesMaster1.xml"] = notes_master_xml().encode("utf-8")
    parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = rels_xml(
        [("rId1", "theme", "../theme/theme1.xml")]
    ).encode("utf-8")
    parts["ppt/theme/theme1.xml"] = theme_xml(spec.get("theme") or {}).encode("utf-8")
    return parts


def write_package(parts: "dict[str, bytes]", out_path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    if not parts.get("[Content_Types].xml"):
        die("refusing to write a package without [Content_Types].xml")
    order = ["[Content_Types].xml"] + sorted(k for k in parts if k != "[Content_Types].xml")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in order:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, parts[name])
    tmp.replace(p)
    return p


def read_package(path) -> "dict[str, bytes]":
    p = Path(path)
    if not p.is_file():
        die(f"package not found: {p}")
    try:
        with zipfile.ZipFile(p, "r") as zf:
            return {info.filename: zf.read(info.filename) for info in zf.infolist()}
    except zipfile.BadZipFile as exc:
        die(f"not a readable zip/OOXML package: {p}: {exc}")


def rewrite_package(src_parts: "dict[str, bytes]", out_path, remove=(), add=None) -> Path:
    parts = dict(src_parts)
    for name in remove:
        parts.pop(name, None)
    if add:
        parts.update(add)
    return write_package(parts, out_path)
