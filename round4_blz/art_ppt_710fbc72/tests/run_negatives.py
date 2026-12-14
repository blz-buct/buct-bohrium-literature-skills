#!/usr/bin/env python3
"""run_negatives.py - prove the checks catch broken or dishonest decks.

Builds the example once from scratch, then runs four controlled mutations and
requires each one to fail the way it should:

1. layout-mismatch  : plan asks for a layout the deck does not use (C04)
2. page-count       : outline has fewer pages than the deck (C03)
3. missing-figure   : a figure referenced by the outline disappears (C09)
4. fabricated-number: a bullet gains a number absent from its evidence (C10)

The script exits 0 only when every mutation is detected with the expected check
id; otherwise it exits 1 and prints what slipped through.

Usage:
  python run_negatives.py [--work DIR] [--keep]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
SCRIPTS = PACKAGE / "scripts"
EXAMPLES = PACKAGE / "examples"


def run(cmd, cwd=None):
    proc = subprocess.run(
        cmd,
        cwd=str(cwd or PACKAGE),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    return proc.returncode, proc.stdout or ""


def python(script, *args):
    return [sys.executable, str(SCRIPTS / script), *map(str, args)]


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_baseline(root):
    """Run setup -> extract -> build -> preview -> check; return paths."""
    input_dir = root / "input"
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    code, out = run([sys.executable, str(EXAMPLES / "setup_example.py"), "--out", str(input_dir), "--force"])
    if code != 0:
        raise SystemExit(f"setup_example failed ({code}):\n{out}")
    steps = [
        ("extract", python("extract_spec.py", "--input", input_dir, "--work", work, "--out", "spec.json")),
        ("build", python("build_deck.py", "--spec", work / "spec.json", "--out", work / "deck.pptx", "--work", work)),
        ("preview", python("render_preview.py", "--plan", work / "deck-plan.json",
                           "--out", work / "deck-preview.pdf", "--summary", work / "preview-summary.json")),
        ("check", python("check_deck.py", "--spec", work / "spec.json", "--deck", work / "deck.pptx",
                         "--plan", work / "deck-plan.json", "--report", work / "check-report.json")),
    ]
    for name, cmd in steps:
        code, out = run(cmd)
        print(f"[baseline] {name}: exit {code}")
        if code != 0:
            raise SystemExit(f"baseline {name} failed:\n{out}")
    return {
        "input": input_dir,
        "work": work,
        "spec": work / "spec.json",
        "deck": work / "deck.pptx",
        "plan": work / "deck-plan.json",
    }


def check_script(spec, deck, plan, report):
    return python("check_deck.py", "--spec", spec, "--deck", deck, "--plan", plan, "--report", report)


def scenario_layout(base, root):
    plan_path = root / "plan-layout.json"
    plan = read_json(base["plan"])
    target = next((p for p in plan["pages"] if p.get("layout_name") and p.get("role") not in ("cover",)), plan["pages"][0])
    target["layout_name"] = "不存在的版式"
    write_json(plan_path, plan)
    report = root / "report-layout.json"
    code, out = run(check_script(base["spec"], base["deck"], plan_path, report))
    return code, out, "C04"


def scenario_count(base, root):
    spec_path = root / "spec-count.json"
    spec = read_json(base["spec"])
    spec["pages"] = spec["pages"][:-1]
    write_json(spec_path, spec)
    report = root / "report-count.json"
    code, out = run(check_script(spec_path, base["deck"], base["plan"], report))
    return code, out, "C03"


def scenario_missing_figure(base, root):
    figure = next((p["figure"]["path"] for p in read_json(base["spec"])["pages"] if p.get("figure")), None)
    if not figure:
        return 1, "example spec has no figure; cannot run this scenario", "C09"
    victim = base["input"] / figure
    hidden = victim.with_suffix(victim.suffix + ".hidden")
    report = root / "report-figure.json"
    try:
        victim.rename(hidden)
        code, out = run(check_script(base["spec"], base["deck"], base["plan"], report))
    finally:
        if hidden.exists():
            hidden.rename(victim)
    return code, out, "C09"


def scenario_fabricated_number(base, root):
    spec_path = root / "spec-fabricated.json"
    spec = read_json(base["spec"])
    page = next(p for p in spec["pages"] if p.get("bullets") and p.get("role") not in ("cover",))
    page["bullets"][0]["text"] = page["bullets"][0]["text"] + " 证据覆盖率 999%。"
    write_json(spec_path, spec)
    report = root / "report-fabricated.json"
    code, out = run(check_script(spec_path, base["deck"], base["plan"], report))
    return code, out, "C10"


SCENARIOS = [
    ("layout-mismatch", "template and content disagree about the layout", scenario_layout),
    ("page-count", "deck and outline disagree about the number of pages", scenario_count),
    ("missing-figure", "a planned figure is missing on disk", scenario_missing_figure),
    ("fabricated-number", "a number has no evidence in the source material", scenario_fabricated_number),
]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run negative tests: each mutation must make check_deck.py exit non-zero."
    )
    parser.add_argument("--work", help="directory for the temporary baseline and reports (default: system temp)")
    parser.add_argument("--keep", action="store_true", help="keep the temporary directory for inspection")
    args = parser.parse_args(argv)

    if not (SCRIPTS / "check_deck.py").is_file():
        print(f"ERROR: scripts/check_deck.py not found next to {HERE}", file=sys.stderr)
        return 2
    root = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="ppt710-neg-"))
    if args.work:
        root.mkdir(parents=True, exist_ok=True)
    print(f"work dir: {root}")

    base = build_baseline(root)
    print()

    failures = []
    results = []
    for name, description, func in SCENARIOS:
        code, out, expected = func(base, root)
        detected = code != 0 and expected in out
        status = "DETECTED" if detected else "MISSED"
        print(f"[{status}] {name}: exit {code}, expected check {expected} - {description}")
        tail = [line for line in out.splitlines() if "ERROR" in line or "WARNING" in line]
        for line in tail[:4]:
            print(f"    {line.strip()}")
        results.append({"scenario": name, "expected_check": expected, "exit": code,
                        "detected": detected, "description": description})
        if not detected:
            failures.append(name)

    summary = {"passed": not failures, "scenarios": results, "work": str(root)}
    write_json(root / "negatives-report.json", summary)
    print(f"\nreport: {root / 'negatives-report.json'}")
    if failures:
        print(f"FAILED: {len(failures)} scenario(s) were not detected: {', '.join(failures)}", file=sys.stderr)
        return 1
    print(f"all {len(results)} negative scenarios were detected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
