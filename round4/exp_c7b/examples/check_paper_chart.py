"""Run the fictional paper through the public slide builder; inspect native and rendered data."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pymupdf
from pptx import Presentation

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import paper_chart


def exercise(base, template):
    base = Path(base).resolve()
    inp, out, work = [base / d for d in ("input", "out", "work")]
    inp.joinpath("artifacts").mkdir(parents=True)
    if template:
        shutil.copyfile(template, inp / "artifacts/target-template.pptx")
    else:
        Presentation().save(inp / "artifacts/target-template.pptx")
    (inp / "artifacts/slide-workorder.json").write_text('{"mode":"generate","total_slides":8,"language":"en"}', encoding="utf8")
    (inp / "case.json").write_text('{"case_id":"fictional-table-chart"}', encoding="utf8")
    subprocess.run([sys.executable, str(HERE / "make_example_paper.py"), str(inp / "paper.pdf")], check=True)
    cmd = [sys.executable, str(SCRIPTS / "pslide.py"), "--input", str(inp), "--work", str(work), "--out", str(out)]
    data = (HERE / "example-plan.txt").read_text(encoding="utf8")
    assert data.count("table: tab:1\n") == 1
    data = data.replace("table: tab:1\n", "table: tab:1 chart\nmeasure: Recall / %\n")
    for args, plan in ((["prepare"], None), (["ingest", "--drop-auto"], data), (["make"], None)):
        run = subprocess.run(cmd + args, input=plan, encoding="utf8", capture_output=True,
                             env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        (base / (args[0] + ".log")).write_text(run.stdout + run.stderr, encoding="utf8")
        if run.returncode:
            raise RuntimeError((run.stdout + run.stderr)[-1400:])
    evidence = json.loads((out / "slide_evidence_map.json").read_text(encoding="utf8"))
    slide, = [s for s in evidence["slides"] if "paper_chart" in s]
    series = slide["paper_chart"]
    assert series["verified"] and series["page"] == 3
    assert [(p["row"], p["column"], p["source_text"]) for p in series["points"]] == [(2, 3, "88"), (3, 3, "81"), (4, 3, "72")]
    prs = Presentation(out / "presentation.pptx")
    chart, = [sh.chart for sh in prs.slides[slide["slide"] - 1].shapes if sh.has_chart]
    assert paper_chart.verify(chart, series)
    with pymupdf.open(out / "presentation.pdf") as doc:
        assert len(doc) == len(prs.slides) == 8
        text = doc[slide["slide"] - 1].get_text()
        for word in ("Fused", "Slope", "88", "81", "72", "Recall"):
            assert word in text, (word, text)
    assert (out / "preview" / ("slide-%02d.png" % slide["slide"])).exists()
    invalid_sets = [
        [["Arm", "Rate"], ["One", "<2"], ["Two", "3"]],
        [["Arm", "Rate"], ["One", "2%"], ["Two", "3"]],
        [["Arm", "Rate"], ["One", "2"], ["One", "3"]],
        [["Arm", "Rate", "95% CI"], ["One", "2", "1–3"], ["Two", "3", "2–4"]],
    ]
    for rows in invalid_sets:
        try:
            paper_chart.source_series({"id": "tab:x", "rows": rows}, "Rate")
        except ValueError:
            continue
        raise AssertionError("Expected a source error for %r" % rows)
    print("PASS: PDF page, source coordinates, saved chart and workbook agree; four invalid source grids refused.", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", help="New or empty directory in which to keep the artifacts")
    ap.add_argument("--template", help="Optional template PPTX")
    args = ap.parse_args()
    if args.output:
        dest = Path(args.output)
        if dest.exists() and any(dest.iterdir()):
            ap.error("--output must be empty")
        exercise(dest, args.template)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            exercise(tmp, args.template)
