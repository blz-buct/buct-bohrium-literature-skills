#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-dependency PPTX writer (zipfile + hand-written OOXML).

Used automatically when python-pptx is unavailable, and testable on purpose with
``PPTX_BACKEND=ooxml``. Scope is deliberately small and honest:

* 16:9 widescreen, one text column per slide, a title rule and a footer;
* speaker notes as a real notesSlide part (readable by PowerPoint, LibreOffice and
  python-pptx);
* no images, no charts, no animations, no SmartArt. Those are reported as
  limitations instead of being faked.

The package it writes is a valid OPC/OOXML presentation: [Content_Types].xml,
_rels/.rels, presentation.xml + rels, one slide master, one blank layout, a theme,
slides + notesSlides + notesMaster, and docProps.
"""
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

EMU = 914400
SLIDE_W = 12192000
SLIDE_H = 6858000

INK = "1F2937"
NAVY = "1F3864"
ACCENT = "2563EB"
MUTED = "6B7280"
RULE = "E5E7EB"
PAPER = "FFFFFF"
LIGHT = "C9D2E3"

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def _t(text):
    return escape(str(text or ""))


def inch(v):
    return int(round(v * EMU))


def _run(text, size, bold=False, color=INK, italic=False):
    return (
        '<a:r><a:rPr lang="en-US" sz="%d" b="%s" i="%s" dirty="0">'
        '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>'
        '<a:latin typeface="Calibri"/><a:ea typeface="Microsoft YaHei"/>'
        '</a:rPr><a:t>%s</a:t></a:r>' % (size, 1 if bold else 0, 1 if italic else 0, color, _t(text))
    )


def _para(text, size, bold=False, color=INK, bullet=False, align="l", space_before=0,
          line_spacing=None, italic=False):
    ppr = '<a:pPr algn="%s"' % align
    inner = ""
    if line_spacing:
        inner += '<a:lnSpc><a:spcPct val="%d"/></a:lnSpc>' % int(
            round(line_spacing * 100000))
    if space_before:
        inner += '<a:spcBef><a:spcPts val="%d"/></a:spcBef>' % int(space_before)
    if bullet:
        inner += '<a:buFont typeface="Arial"/><a:buChar char="&#8226;"/>'
        ppr = '<a:pPr marL="%d" indent="%d" algn="%s"' % (inch(0.30), -inch(0.22), align)
    ppr += ">" + inner + "</a:pPr>"
    if not text:
        return "<a:p>%s</a:p>" % ppr
    return "<a:p>%s%s</a:p>" % (ppr, _run(text, size, bold, color, italic))


def _sp_locks():
    return ""


def textbox(sid, name, x, y, w, h, paras, anchor="t", fit=True, fill=None, line=None,
            ins=(0.0, 0.0, 0.0, 0.0), ph=""):
    body_attrs = ('wrap="square" lIns="%d" tIns="%d" rIns="%d" bIns="%d" anchor="%s"'
                  % (inch(ins[0]), inch(ins[1]), inch(ins[2]), inch(ins[3]), anchor))
    autofit = "<a:normAutofit/>" if fit else "<a:noAutofit/>"
    fill_xml = ""
    if fill:
        fill_xml = '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % fill
        line_xml = ('<a:ln w="12700"><a:solidFill><a:srgbClr val="%s"/></a:solidFill></a:ln>'
                    % line) if line else "<a:ln><a:noFill/></a:ln>"
        geom = '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    else:
        line_xml = ""
        geom = ""
    if ph:
        c_nv_sp_pr = "<p:cNvSpPr/>"
        nv_pr = '<p:nvPr><p:ph type="%s"/></p:nvPr>' % _t(ph)
    else:
        c_nv_sp_pr = '<p:cNvSpPr txBox="1"/>'
        nv_pr = "<p:nvPr/>"
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/>%s%s</p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>%s%s%s</p:spPr>'
        '<p:txBody><a:bodyPr %s>%s</a:bodyPr><a:lstStyle/>%s</p:txBody></p:sp>'
        % (sid, _t(name), c_nv_sp_pr, nv_pr, inch(x), inch(y), inch(w), inch(h), geom,
           fill_xml, line_xml, body_attrs, autofit, "".join(paras))
    )


def placeholder(sid, name, ph_type, x, y, w, h):
    """A layout/master placeholder (title or body) for the stdlib deck."""
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="%s"/></p:nvPr></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
        % (sid, _t(name), _t(ph_type), inch(x), inch(y), inch(w), inch(h))
    )


def rect(sid, name, x, y, w, h, color, line=None):
    line_xml = ('<a:ln w="12700"><a:solidFill><a:srgbClr val="%s"/></a:solidFill></a:ln>' % line) \
        if line else "<a:ln><a:noFill/></a:ln>"
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>%s</p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
        % (sid, _t(name), inch(x), inch(y), inch(w), inch(h), color, line_xml)
    )


def _sp_tree(shapes):
    return (
        '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>%s</p:spTree>'
        % "".join(shapes)
    )


def _units(text):
    return sum(1.0 if ord(ch) > 127 else 0.55 for ch in str(text or ""))


def _fit_size(bullets, width_in, height_in, sizes=(22, 21, 20, 19, 18, 17, 16, 15)):
    """Mirror of _util.fit_bullets so both backends size text the same way."""
    items = [b for b in bullets if str(b).strip()]
    if not items:
        return sizes[0], 12
    for size in sizes:
        space = max(8, int(size * 0.7))
        cap = max(8.0, width_in * 72.0 / size)
        lines = sum(max(1, int(-(-_units(b) // cap))) for b in items)
        est = (lines * size * 1.2 * 1.2 + (len(items) - 1) * space) / 72.0
        if est <= height_in:
            return size, space
    return sizes[-1], max(6, int(sizes[-1] * 0.6))


def _bg(color):
    return ('<p:bg><p:bgPr><a:solidFill><a:srgbClr val="%s"/></a:solidFill>'
            '<a:effectLst/></p:bgPr></p:bg>' % color)


def slide_xml(slide, lang="en", total=0):
    """Render one plan slide to a p:sld part (all shapes are explicit textboxes)."""
    role = slide.get("role", "content")
    number = "%d" % slide.get("index", 1)
    shapes = []
    title_text = slide.get("title", "")
    if role in ("title", "closing"):
        shapes.append(rect(2, "Background", 0, 0, 13.333, 7.5, NAVY))
        shapes.append(rect(3, "Accent", 0.9, 1.02 if role == "title" else 2.12, 1.3, 0.06, ACCENT))
        size = 3600 if len(title_text) <= 14 else (3200 if len(title_text) <= 24 else 2800)
        shapes.append(textbox(4, "Title", 0.9, 1.22 if role == "title" else 2.32, 12.0, 2.1,
                              [_para(title_text, size, True, "FFFFFF", line_spacing=0.98)],
                              ph="title"))
        if slide.get("subtitle"):
            shapes.append(textbox(5, "Subtitle", 0.92, 3.62 if role == "title" else 4.05,
                                  11.6, 0.95,
                                  [_para(slide["subtitle"], 1600 if role == "title" else 1800,
                                         False, LIGHT, line_spacing=1.1)]))
        src = (slide.get("evidence") or [{}])[0].get("source", "")
        if src:
            shapes.append(textbox(6, "Footer", 0.92, 6.5, 11.0, 0.4,
                                  [_para(("来源：%s" if lang == "zh" else "Source: %s") % src,
                                         1000, False, LIGHT)]))
        return ('<p:sld %s><p:cSld>%s%s</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
                '</p:sld>' % (NS, _bg(PAPER), _sp_tree(shapes)))

    # content
    shapes.append(rect(2, "TopRule", 0, 0, 13.333, 0.10, ACCENT))
    shapes.append(textbox(3, "Title", 0.9, 0.38, 10.4, 0.85,
                          [_para(title_text, 2500, True, NAVY, line_spacing=0.95)],
                          ph="title"))
    shapes.append(rect(4, "TitleRule", 0.9, 1.28, 11.53, 0.014, RULE))
    bullets = [b for b in slide.get("bullets", []) if str(b).strip()]
    take = slide.get("takeaway") or ""
    if role == "agenda" and bullets:
        cols = 2 if len(bullets) > 4 else 1
        per = (len(bullets) + cols - 1) // cols
        card_w = 5.55 if cols == 2 else 11.3
        sid = 20
        for i, item in enumerate(bullets):
            col, row = divmod(i, per)
            x = 0.9 + col * 6.0
            y = 2.0 + row * 1.30
            shapes.append(rect(sid, "Card%d" % (i + 1), x, y, card_w, 1.10, "F8FAFC"))
            shapes.append(rect(sid + 1, "CardRule%d" % (i + 1), x, y, 0.06, 1.10, ACCENT))
            shapes.append(textbox(sid + 2, "CardNum%d" % (i + 1), x + 0.20, y + 0.21, 0.7, 0.68,
                                  [_para("%02d" % (i + 1), 2000, True, ACCENT)], anchor="ctr"))
            shapes.append(textbox(sid + 3, "CardText%d" % (i + 1), x + 0.95, y + 0.19,
                                  card_w - 1.12, 0.72, [_para(item, 1900, False, NAVY)],
                                  anchor="ctr"))
            sid += 4
    else:
        paras = []
        if bullets:
            size, space = _fit_size(bullets, 11.55, 3.45)
            for b in bullets:
                paras.append(_para(b, int(size * 100), False, INK, bullet=True,
                                   space_before=int(space * 100),
                                   line_spacing=1.15))
        elif take:
            paras.append(_para(take, 2000, False, INK, line_spacing=1.25))
        shapes.append(textbox(5, "Body", 0.9, 1.80, 11.55, 3.55, paras, anchor="t", fit=True))
        if take and bullets:
            shapes.append(rect(10, "TakeBand", 0.9, 5.55, 11.55, 0.92, "EEF2FF"))
            shapes.append(rect(11, "TakeRule", 0.9, 5.55, 0.07, 0.92, ACCENT))
            shapes.append(textbox(12, "TakeLabel", 1.12, 5.72, 1.15, 0.5,
                                  [_para("本页结论" if lang == "zh" else "Takeaway",
                                         1100, True, ACCENT)], anchor="ctr"))
            shapes.append(textbox(13, "TakeText", 2.28, 5.60, 10.0, 0.82,
                                  [_para(take, 1400, True, NAVY, line_spacing=1.1)],
                                  anchor="ctr", fit=True))
    src = (slide.get("evidence") or [{}])[0].get("source", "")
    shapes.append(rect(14, "FooterRule", 0.9, 6.92, 11.53, 0.012, RULE))
    if src:
        shapes.append(textbox(15, "Footer", 0.9, 7.0, 9.6, 0.32,
                              [_para(src, 900, False, MUTED)]))
    shapes.append(textbox(16, "PageNum", 11.9, 7.0, 0.6, 0.32,
                          [_para("%s/%d" % (number, total), 900, False, MUTED)], anchor="ctr"))
    return ('<p:sld %s><p:cSld>%s%s</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
            '</p:sld>' % (NS, _bg(PAPER), _sp_tree(shapes)))


def notes_xml(slide):
    text = slide.get("notes") or ""
    paras = [_para(line, 1200, False, "000000") for line in text.splitlines()] or ["<a:p/>"]
    body = (
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder 1"/>'
        '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="685800" y="4343400"/><a:ext cx="5486400" cy="4114800"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        '<p:txBody><a:bodyPr wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720">'
        '<a:normAutofit/></a:bodyPr><a:lstStyle/>%s</p:txBody></p:sp>' % "".join(paras)
    )
    return ('<p:notes %s><p:cSld>%s%s</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
            '</p:notes>' % (NS, _bg(PAPER), _sp_tree([body])))


def notes_master_xml():
    body = (
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder 1"/>'
        '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="685800" y="4343400"/><a:ext cx="5486400" cy="4114800"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
    )
    return (XML_HEAD + '<p:notesMaster %s><p:cSld>%s%s</p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" '
            'hlink="hlink" folHlink="folHlink"/>'
            '<p:notesStyle><a:lvl1pPr marL="0" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" '
            'latinLnBrk="0" hangingPunct="1"><a:defRPr sz="1200" kern="1200">'
            '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
            '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/>'
            '</a:defRPr></a:lvl1pPr></p:notesStyle></p:notesMaster>'
            % (NS, _bg(PAPER), _sp_tree([body])))


def theme_xml(name="Office Theme"):
    colors = [("dk1", "windowText", "000000"), ("lt1", "window", "FFFFFF"),
              ("dk2", "1F3864", None), ("lt2", "EEF2F7", None),
              ("accent1", "2563EB", None), ("accent2", "C0504D", None),
              ("accent3", "9BBB59", None), ("accent4", "8064A2", None),
              ("accent5", "4BACC6", None), ("accent6", "F79646", None),
              ("hlink", "0000FF", None), ("folHlink", "800080", None)]
    clr = ""
    for key, a, b in colors:
        if key in ("dk1", "lt1"):
            clr += '<a:%s><a:sysClr val="%s" lastClr="%s"/></a:%s>' % (key, a, b, key)
        else:
            clr += '<a:%s><a:srgbClr val="%s"/></a:%s>' % (key, a, key)
    fill = ('<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>')
    ln = ('<a:ln w="9525" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/>'
          '</a:solidFill><a:prstDash val="solid"/></a:ln>')
    return (XML_HEAD +
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'name="%s"><a:themeElements>'
            '<a:clrScheme name="Office">%s</a:clrScheme>'
            '<a:fontScheme name="Office"><a:majorFont><a:latin typeface="Calibri Light"/>'
            '<a:ea typeface="Microsoft YaHei"/><a:cs typeface=""/></a:majorFont>'
            '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface="Microsoft YaHei"/>'
            '<a:cs typeface=""/></a:minorFont></a:fontScheme>'
            '<a:fmtScheme name="Office">'
            '<a:fillStyleLst>%s%s%s</a:fillStyleLst>'
            '<a:lnStyleLst>%s%s%s</a:lnStyleLst>'
            '<a:effectStyleLst>'
            '<a:effectStyle><a:effectLst/></a:effectStyle>'
            '<a:effectStyle><a:effectLst/></a:effectStyle>'
            '<a:effectStyle><a:effectLst><a:outerShdw blurRad="57150" dist="19050" dir="5400000" '
            'algn="ctr" rotWithShape="0"><a:srgbClr val="000000"><a:alpha val="63000"/></a:srgbClr>'
            '</a:outerShdw></a:effectLst></a:effectStyle>'
            '</a:effectStyleLst>'
            '<a:bgFillStyleLst>%s%s%s</a:bgFillStyleLst>'
            '</a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>'
            % (name, clr, fill, fill, fill, ln, ln, ln, fill, fill, fill))


def presentation_xml(slide_count):
    ids = "".join('<p:sldId id="%d" r:id="rId%d"/>' % (256 + i, i + 3) for i in range(slide_count))
    return (XML_HEAD + '<p:presentation %s saveSubsetFonts="1">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>'
            '<p:sldIdLst>%s</p:sldIdLst>'
            '<p:sldSz cx="%d" cy="%d"/><p:notesSz cx="6858000" cy="9144000"/>'
            '</p:presentation>' % (NS, ids, SLIDE_W, SLIDE_H))


def presentation_rels(slide_count):
    rels = ['<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>',
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/notesMaster" Target="notesMasters/notesMaster1.xml"/>']
    for i in range(slide_count):
        rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/'
                    'officeDocument/2006/relationships/slide" Target="slides/slide%d.xml"/>'
                    % (i + 3, i + 1))
    return (XML_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            'relationships">%s</Relationships>' % "".join(rels))


def master_xml():
    return (XML_HEAD + '<p:sldMaster %s><p:cSld>%s%s</p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" '
            'hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
            '<p:txStyles>'
            '<p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="2800" b="1">'
            '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
            '<a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/></a:defRPr></a:lvl1pPr></p:titleStyle>'
            '<p:bodyStyle><a:lvl1pPr marL="0" algn="l"><a:defRPr sz="1600">'
            '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
            '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr></p:bodyStyle>'
            '<p:otherStyle><a:lvl1pPr algn="l"><a:defRPr sz="1200">'
            '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill></a:defRPr></a:lvl1pPr></p:otherStyle>'
            '</p:txStyles></p:sldMaster>' % (NS, _bg(PAPER),
                                             _sp_tree([placeholder(2, "Title Placeholder 1",
                                                                   "title", 0.72, 0.42, 11.9, 0.95)])))


def layout_xml():
    return (XML_HEAD + '<p:sldLayout %s type="titleOnly" preserve="1">'
            '<p:cSld name="Title Only">%s</p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
            % (NS, _sp_tree([placeholder(2, "Title Placeholder 1", "title", 0.72, 0.42, 11.9, 0.95)])))


def content_types(slide_count):
    overrides = [
        ("/ppt/presentation.xml", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"),
        ("/ppt/slideMasters/slideMaster1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"),
        ("/ppt/slideLayouts/slideLayout1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"),
        ("/ppt/notesMasters/notesMaster1.xml", "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"),
        ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
        ("/ppt/theme/theme2.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
        ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
        ("/docProps/app.xml", "application/vnd.openxmlformats-officedocument.extended-properties+xml"),
    ]
    for i in range(1, slide_count + 1):
        overrides.append(("/ppt/slides/slide%d.xml" % i,
                          "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"))
        overrides.append(("/ppt/notesSlides/notesSlide%d.xml" % i,
                          "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"))
    body = "".join('<Override PartName="%s" ContentType="%s"/>' % (p, c) for p, c in overrides)
    return (XML_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Default Extension="jpeg" ContentType="image/jpeg"/>'
            '<Default Extension="jpg" ContentType="image/jpeg"/>'
            '%s</Types>' % body)


def root_rels():
    return (XML_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="ppt/presentation.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/'
            'relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/extended-properties" Target="docProps/app.xml"/>'
            '</Relationships>')


def rels(items):
    body = "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (i, t, g) for i, t, g in items)
    return (XML_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            'relationships">%s</Relationships>' % body)


def core_xml(title, author="academic-deck-builder"):
    from datetime import datetime, timezone
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (XML_HEAD + '<cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:title>%s</dc:title><dc:creator>%s</dc:creator><cp:lastModifiedBy>%s</cp:lastModifiedBy>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
            '</cp:coreProperties>' % (_t(title), _t(author), _t(author), ts, ts))


def app_xml(slide_count, notes=True):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
            'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
            '<Application>academic-deck-builder (stdlib OOXML)</Application>'
            '<PresentationFormat>Widescreen</PresentationFormat>'
            '<Slides>%d</Slides><Notes>%d</Notes><HiddenSlides>0</HiddenSlides>'
            '<Company></Company><AppVersion>1.0</AppVersion></Properties>'
            % (slide_count, slide_count if notes else 0))


def write_pptx(plan, out_path):
    """Write `plan` as a .pptx using only the standard library. Returns a report dict."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    slides = plan["slides"]
    n = len(slides)
    lang = plan.get("language", "en")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types(n))
        z.writestr("_rels/.rels", root_rels())
        z.writestr("docProps/core.xml", core_xml(plan.get("title", "Presentation")))
        z.writestr("docProps/app.xml", app_xml(n))
        z.writestr("ppt/presentation.xml", presentation_xml(n))
        z.writestr("ppt/_rels/presentation.xml.rels", presentation_rels(n))
        z.writestr("ppt/slideMasters/slideMaster1.xml", master_xml())
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels",
                   rels([("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",
                          "../slideLayouts/slideLayout1.xml"),
                         ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme",
                          "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", layout_xml())
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels",
                   rels([("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster",
                          "../slideMasters/slideMaster1.xml")]))
        z.writestr("ppt/theme/theme1.xml", theme_xml())
        z.writestr("ppt/theme/theme2.xml", theme_xml("Notes Theme"))
        z.writestr("ppt/notesMasters/notesMaster1.xml", notes_master_xml())
        z.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels",
                   rels([("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme",
                          "../theme/theme2.xml")]))
        for i, s in enumerate(slides, 1):
            z.writestr("ppt/slides/slide%d.xml" % i, slide_xml(s, lang, n))
            z.writestr("ppt/slides/_rels/slide%d.xml.rels" % i,
                       rels([("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",
                              "../slideLayouts/slideLayout1.xml"),
                             ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide",
                              "../notesSlides/notesSlide%d.xml" % i)]))
            z.writestr("ppt/notesSlides/notesSlide%d.xml" % i, notes_xml(s))
            z.writestr("ppt/notesSlides/_rels/notesSlide%d.xml.rels" % i,
                       rels([("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide",
                              "../slides/slide%d.xml" % i),
                             ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster",
                              "../notesMasters/notesMaster1.xml")]))
    return {"backend": "ooxml-stdlib", "path": str(out), "bytes": out.stat().st_size,
            "slides": n, "images": 0}


if __name__ == "__main__":
    import json
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    src = sys.argv[1] if len(sys.argv) > 1 else "deck_plan.json"
    dst = sys.argv[2] if len(sys.argv) > 2 else "deck.pptx"
    plan = json.loads(Path(src).read_text(encoding="utf-8-sig"))
    print(json.dumps(write_pptx(plan, dst), ensure_ascii=False))
