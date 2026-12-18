"""dev: evidence -> plan blocks -> verify -> build -> (render). usage: run_demo.py NAME PLAN.txt TEMPLATE.pptx OUTDIR"""
import sys, os, json
sys.path.insert(0, "contests/cugb-p2/p2-06-paper-to-ppt/submission/scripts")
import evid, plan, build
name, plan_txt, tpl_path, outdir = sys.argv[1:5]
ev = evid.build(evid.jload(f"contests/cugb-p2/p2-06-paper-to-ppt/dev/out/{name}/parsed.json")); ix = evid.Index(ev)
blocks = plan.parse_blocks(open(plan_txt, encoding="utf-8").read())
pl = {"meta": {}, "slides": []}
n = 0
for b in blocks:
    if b["kind"] == "meta":
        pl["meta"] = {k: v for k, v in b["fields"]}
    elif b["kind"] == "slide":
        n += 1; s = plan.slide_from_block(b, "s%d" % n); s["order"] = n; pl["slides"].append(s)
lim = plan.DEFAULT_LIMITS
bad = 0
for s in pl["slides"]:
    for i in plan.verify_slide(s, ix, lim):
        print(i["level"], i["slide"], i["code"], i["msg"]); bad += i["level"] == "error"
for i in plan.check_plan(pl, ix, {}, lim): print(i["level"], i["slide"], i["code"], i["msg"])
os.makedirs(outdir, exist_ok=True)
pdf = f"contests/cugb-p2/p2-06-paper-to-ppt/dev/fixtures/real/{name.split('_')[0]}.pdf"
rep = build.build_deck(pl, ev, pdf, tpl_path, os.path.join(outdir, "presentation.pptx"), env={})
print(json.dumps({k: rep[k] for k in ("template", "aspect", "n_slides", "layout_use", "fallbacks", "sha256")}, ensure_ascii=False))
for r in rep["slides"]: print(r["n"], r["role"], r["layout"], "adj", r["adjust"], "risk", r["overflow_risk"], "pics", [p["anchor"] for p in r["pictures"]], "fb", r["fallbacks"])
