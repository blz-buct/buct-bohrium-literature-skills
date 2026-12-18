"""dev: build a SYNTHETIC local case directory that mimics the runtime layout (input/ case.json, task.md, artifacts/slide-workorder.json, paper pdf, target-template.pptx).
All JSON here is self-made for testing - it is NOT the organiser's format, only a guess at its shape."""
import json, os, shutil, sys
name, pdf, tpl, total, audience, lang = sys.argv[1:7]
d = f"contests/cugb-p2/p2-06-paper-to-ppt/dev/cases/{name}"
shutil.rmtree(d, ignore_errors=True)
os.makedirs(d + "/artifacts")
shutil.copy(pdf, d + "/" + os.path.basename(pdf))
shutil.copy(tpl, d + "/artifacts/target-template.pptx")
json.dump({"case_id": "SYN-" + name, "kind": "synthetic-local-test", "output_contract": ["case_id", "status", "editable_source", "export_artifact", "content_map", "compliance_checks", "exceptions"], "material": os.path.basename(pdf)}, open(d + "/case.json", "w"), indent=1)
json.dump({"mode": "paper_to_slides", "total_slides": int(total), "audience": audience, "duration_minutes": 12, "language": lang, "template": "target-template.pptx"}, open(d + "/artifacts/slide-workorder.json", "w"), indent=1)
open(d + "/task.md", "w").write("Convert the paper into an academic talk of exactly %s slides for %s.\n" % (total, audience))
print(d)
