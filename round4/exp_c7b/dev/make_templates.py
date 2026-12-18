"""Build 3 dev-only template fixtures (self-made, no third-party content):
  tplA-4x3-default.pptx   python-pptx default template (4:3, Calibri)
  tplB-16x9-custom.pptx   16:9, custom theme fonts/colours, footer + slide number on layouts
  tplC-minimal.pptx       16:9, ONLY title + title/content layouts (tests missing-layout fallbacks)
"""
import copy, re, sys, os
from pptx import Presentation
from pptx.util import Emu
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
OUT = os.path.join(os.path.dirname(__file__), "fixtures", "templates")
os.makedirs(OUT, exist_ok=True)
NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main", "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}

def scale_x(prs, factor):
    def fix(el):
        for off in el.iter("{%s}off" % NS["a"]):
            off.set("x", str(int(int(off.get("x")) * factor)))
        for ext in el.iter("{%s}ext" % NS["a"]):
            if ext.get("cx"):
                ext.set("cx", str(int(int(ext.get("cx")) * factor)))
    for mas in prs.slide_masters:
        fix(mas._element)
        for lay in mas.slide_layouts:
            fix(lay._element)

def retheme(prs, major, minor, ea, colors):
    mas = prs.slide_masters[0]
    part = mas.part.part_related_by(RT.THEME)
    xml = part.blob.decode("utf-8")
    xml = re.sub(r'(<a:majorFont>\s*<a:latin typeface=")[^"]*', r'\g<1>' + major, xml)
    xml = re.sub(r'(<a:minorFont>\s*<a:latin typeface=")[^"]*', r'\g<1>' + minor, xml)
    xml = re.sub(r'(<a:minorFont>.*?<a:ea typeface=")[^"]*', r'\g<1>' + ea, xml, flags=re.S)
    xml = re.sub(r'(<a:majorFont>.*?<a:ea typeface=")[^"]*', r'\g<1>' + ea, xml, flags=re.S)
    for k, v in colors.items():
        xml = re.sub(r'(<a:%s>\s*<a:srgbClr val=")[0-9A-Fa-f]{6}' % k, r'\g<1>' + v, xml)
    part._blob = xml.encode("utf-8")

def add_footer_placeholders(prs):
    """default template layouts already carry date/footer/slide-number placeholders; make sure the master has visible text fields."""
    return

# A
a = Presentation(); a.save(os.path.join(OUT, "tplA-4x3-default.pptx"))
# B
b = Presentation(); b.slide_width = Emu(12192000); scale_x(b, 12192000 / 9144000)
retheme(b, "Georgia", "Arial", "Songti SC", {"accent1": "1F4E79", "accent2": "C55A11", "dk2": "203040"})
b.save(os.path.join(OUT, "tplB-16x9-custom.pptx"))
# C: keep layouts 0 (title) and 1 (title+content) only
c = Presentation(); c.slide_width = Emu(12192000); scale_x(c, 12192000 / 9144000)
lays = c.slide_masters[0].slide_layouts
keep = {0, 1}
for i in reversed(range(len(lays))):
    if i not in keep:
        lays.remove(lays[i])
c.save(os.path.join(OUT, "tplC-minimal.pptx"))
print("ok")
