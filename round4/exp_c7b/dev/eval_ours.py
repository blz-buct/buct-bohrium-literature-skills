import sys, os, json
sys.path.insert(0, "contests/cugb-p2/p2-06-paper-to-ppt/dev"); sys.path.insert(0, "contests/cugb-p2/p2-06-paper-to-ppt/submission/scripts")
import baseline, evid, plan
R = baseline.R
rows = []
for case, label in (("arxiv", "arxiv: Skill + authored plan (9 slides)"), ("elife", "elife: Skill auto-draft only (floor, no model)"), ("nhess", "nhess: Skill auto-draft only (floor, no model)")):
    pptx = f"{R}/output/{case}/presentation.pptx"
    m = baseline.measure(label, pptx, f"{R}/eval/{case}-skill")
    pl = json.load(open(f"{R}/work/{case}/plan.json")); ev = evid.jload(f"{R}/work/{case}/evidence.json"); ix = evid.Index(ev)
    nb = sum(len(s["bullets"]) for s in pl["slides"]); anch = sum(1 for s in pl["slides"] for b in s["bullets"] if b["anchors"] and all(ix.resolve(a) for a in b["anchors"]))
    errs = [i for s in pl["slides"] for i in plan.verify_slide(s, ix, plan.DEFAULT_LIMITS) if i["level"] == "error"]
    m["bullets_with_valid_anchor"] = "%d/%d" % (anch, nb); m["plan_verification_errors"] = len(errs)
    rows.append(m)
for case in ("arxiv", "elife", "nhess"):
    pass
print(json.dumps(rows, ensure_ascii=False, indent=0))
