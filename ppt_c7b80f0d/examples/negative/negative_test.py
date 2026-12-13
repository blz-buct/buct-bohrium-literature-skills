#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""negative_test.py -- prove that the checker rejects broken deliveries.

Four failure modes are injected on top of the working example deck:

  1. wrong slide count (deck has N slides, organizer asked for N+1);
  2. a slide with no claim line (content missing);
  3. a slide with no speaker notes (content missing);
  4. a plan whose evidence map lost a page (evidence missing).

The script copies ``examples/minimal`` to a temporary directory, runs the real
pipeline there, tampers with copies of the plan, and asserts that
``check_deck.py`` exits non-zero *and* names the right check id.  It never
touches the example files themselves.

Exit codes: 0 = every negative case was caught, 1 = a negative case slipped
through (the checker is broken), 2 = the positive case failed first.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(PKG, "scripts")
EXAMPLE = os.path.join(PKG, "examples", "minimal")


def run(cmd, cwd=None):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def py(script, *args):
    return [sys.executable, os.path.join(SCRIPTS, script)] + list(args)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="negative_test.py",
        description="Inject slide-count/content/evidence faults and assert check_deck.py "
                    "exits non-zero for each.")
    p.add_argument("--keep", action="store_true", help="keep the temporary workspace")
    p.add_argument("--verbose", action="store_true", help="print every subprocess output")
    args = p.parse_args(argv)

    if not os.path.isdir(EXAMPLE):
        sys.stderr.write("ERROR: example directory missing: %s\n" % EXAMPLE)
        return 2

    work = tempfile.mkdtemp(prefix="ppt_negative_")
    try:
        for name in os.listdir(EXAMPLE):
            src = os.path.join(EXAMPLE, name)
            dst = os.path.join(work, name)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copyfile(src, dst)

        spec = os.path.join(work, "spec.json")
        deck = os.path.join(work, "deck.pptx")
        plan_path = os.path.join(work, "deck_plan.json")
        code, out = run(py("extract_spec.py", "--input-dir", work, "--out", spec, "--quiet"))
        if code != 0:
            sys.stderr.write("ERROR: extract failed (%d)\n%s\n" % (code, out))
            return 2
        code, out = run(py("build_deck.py", "--spec", spec, "--out", deck,
                           "--plan-out", plan_path, "--work-dir", work, "--quiet"))
        if code != 0:
            sys.stderr.write("ERROR: build failed (%d)\n%s\n" % (code, out))
            return 2

        slides = json.load(open(plan_path, encoding="utf-8"))["slides"]
        total = len(slides)
        failures = []

        # 0. positive control: the untouched deck must pass
        code, out = run(py("check_deck.py", "--deck", deck, "--plan", plan_path,
                           "--spec", spec, "--expect-slides", str(total), "--quiet"))
        if code != 0:
            sys.stderr.write("ERROR: positive control failed (%d)\n%s\n" % (code, out))
            return 2
        print("PASS positive control: %d-slide deck, check exit 0" % total)

        # 1. slide count mismatch
        code, out = run(py("check_deck.py", "--deck", deck, "--plan", plan_path,
                           "--spec", spec, "--expect-slides", str(total + 1)))
        if code == 0 or "slide_count_expect" not in out:
            failures.append(("slide_count_expect", code, out))
        else:
            print("PASS negative 1/4: expect-slides %d on a %d-slide deck -> exit %d"
                  % (total + 1, total, code))

        # 2. plan slide with an empty claim
        bad = json.loads(json.dumps(slides))
        bad[1]["claim"] = ""
        bad_path = os.path.join(work, "plan_bad_claim.json")
        json.dump({"slides": bad, "language": "en"}, open(bad_path, "w", encoding="utf-8"))
        code, out = run(py("check_deck.py", "--deck", deck, "--plan", bad_path))
        if code == 0 or "slide02_claim" not in out:
            failures.append(("slide02_claim", code, out))
        else:
            print("PASS negative 2/4: slide 2 without a claim -> exit %d" % code)

        # 3. plan slide with empty notes
        bad = json.loads(json.dumps(slides))
        bad[2]["notes"] = ""
        bad_path = os.path.join(work, "plan_bad_notes.json")
        json.dump({"slides": bad, "language": "en"}, open(bad_path, "w", encoding="utf-8"))
        code, out = run(py("check_deck.py", "--deck", deck, "--plan", bad_path))
        if code == 0 or "slide03_notes" not in out:
            failures.append(("slide03_notes", code, out))
        else:
            print("PASS negative 3/4: slide 3 without notes -> exit %d" % code)

        # 4. evidence stripped from a body slide
        bad = json.loads(json.dumps(slides))
        for slide in bad:
            if slide.get("role") != "title":
                slide["evidence"] = []
                break
        bad_path = os.path.join(work, "plan_bad_evidence.json")
        json.dump({"slides": bad, "language": "en"}, open(bad_path, "w", encoding="utf-8"))
        code, out = run(py("check_deck.py", "--deck", deck, "--plan", bad_path))
        if code == 0 or "evidence" not in out:
            failures.append(("evidence", code, out))
        else:
            print("PASS negative 4/4: body slide without evidence -> exit %d" % code)

        if args.verbose:
            for name, code, out in failures:
                print("---- %s exit=%d\n%s" % (name, code, out))
        if failures:
            for name, code, out in failures:
                sys.stderr.write("FAIL %s was not caught (exit %d)\n%s\n" % (name, code, out[:800]))
            return 1
        print("ALL NEGATIVE CASES CAUGHT")
        return 0
    finally:
        if args.keep:
            print("workspace kept: %s" % work)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

