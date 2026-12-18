"""dev: naive baseline vs this Skill, measured by the SAME render checks + read-back. Baseline = what a plain 'turn the paper into slides' pass does:
one slide per section, the first paragraph pasted into the body placeholder at the template's default size, no notes, no figures, no source line.
Usage: baseline.py CASE TEMPLATE"""
import sys, os, json, re
sys.path.insert(0, "contests/cugb-p2/p2-06-paper-to-ppt/submission/scripts")
import evid, render, finalize
from pptx import Presentation
R = "contests/cugb-p2/p2-06-paper-to-ppt/dev"
def baseline(case, tpl):
    ev = evid.jload(f"{R}/work/{case}/evidence.json")
    prs = Presentation(tpl)
    for _ in range(len(prs.slides)): pass
    lay = {l.name: l for l in prs.slide_layouts}
    tl, cl = lay.get("Title Slide", prs.slide_layouts[0]), lay.get("Title and Content", prs.slide_layouts[1])
    s = prs.slides.add_slide(tl); s.shapes.title.text = ev["title"]
    secs = [x for x in ev["sections"] if x["role"] in ("abstract", "intro", "method", "result", "discussion", "conclusion") and x["units"]]
    units = {u["id"]: u for u in ev["units"]}
    n = 0
    for sec in secs:
        if sec["level"] > 1 and sec["role"] == "result": continue
        n += 1
        if n > 9: break
        s = prs.slides.add_slide(cl); s.shapes.title.text = sec["title"]
        body = [units[u]["text"] for u in sec["units"][:1]]
        s.placeholders[1].text = "\n".join(body)
    out = f"{R}/eval/{case}-baseline"; os.makedirs(out, exist_ok=True)
    p = out + "/presentation.pptx"; prs.save(p); return p, out
def measure(label, pptx, outdir):
    r = render.export_pdf(pptx, outdir); rep = render.check(pptx, r["pdf"], outdir) if r["ok"] else {"issues": [], "pages": 0}
    rb = finalize.readback(pptx)
    body = [x for x in rb if x["n"] > 1]
    ovf = sum(1 for i in rep["issues"] if i["code"] in ("OVERFLOW", "OFF_PAGE"))
    ovf_slides = len({i["slide"] for i in rep["issues"] if i["code"] in ("OVERFLOW", "OFF_PAGE")})
    return {"deck": label, "slides": len(rb), "overflow_slides": ovf_slides, "slides_with_notes": sum(1 for x in rb if x["notes"]), "slides_with_picture_or_table": sum(1 for x in rb if x["pictures"] or x["tables"]),
            "slides_with_source_line": sum(1 for x in rb if x["source"]), "avg_words_per_body_slide": round(sum(len(" ".join(x["body"]).split()) for x in body) / max(len(body), 1))}
if __name__ == "__main__":
    case, tpl = sys.argv[1], sys.argv[2]
    p, out = baseline(case, tpl)
    print(json.dumps(measure(case + " baseline (paste first paragraph)", p, out), ensure_ascii=False))
