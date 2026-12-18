import sys, os, json
sys.path.insert(0, "contests/cugb-p2/p2-06-paper-to-ppt/submission/scripts")
import render
pptx, outdir = sys.argv[1], sys.argv[2]
r = render.export_pdf(pptx, outdir); print({k: v for k, v in r.items() if k != "tool"})
if r["ok"]:
    rep = render.check(pptx, r["pdf"], outdir)
    print("pages", rep["pages"], "errors", rep["errors"], "warn", rep["warnings"], "unverified", rep["unverified_boxes"])
    for i in rep["issues"]: print(" ", i["level"], i["code"], i["slide"], i["msg"][:150])
    print("fonts rendered:", rep["fonts_rendered"][:6], "requested:", rep["fonts_requested"])
