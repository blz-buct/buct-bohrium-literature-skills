import sys, json, os
sys.path.insert(0, "contests/cugb-p2/p2-06-paper-to-ppt/submission/scripts")
import evid
for n in sys.argv[1:]:
    parsed = evid.jload(f"contests/cugb-p2/p2-06-paper-to-ppt/dev/out/{n}/parsed.json")
    ev = evid.build(parsed)
    print("=====", n, "| title:", ev["title"][:80], "| lang", ev["language"], "| units", len(ev["units"]), "| cues", len(ev["cues"]))
    for s in ev["sections"]:
        print("  %-10s L%d %-9s p%-8s u=%-3d %s" % (s["id"], s["level"], s["role"], s["pages"][:1] + s["pages"][-1:], s["n_units"], s["title"][:60]))
    print("  FIGS:", [(f["id"], f["page"], f["kind_hint"], f.get("bbox_source"), f["caption"][:40]) for f in ev["figures"]])
    print("  TABS:", [(t["id"], t["page"], (t["caption"] or "")[:40], t["n_rows"]) for t in ev["tables"]])
