#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- one-command end-to-end demo of the skill.

Copies ``examples/minimal`` into a temporary directory, runs the four stages
(extract -> build -> check -> assemble) exactly as ``SKILL.md`` describes, and
prints every command, exit code and headline value.  It never writes inside the
package.

Exit codes: 0 = all four stages exited 0 and result.json says status=ok;
1 = the produced result was not ok; 2 = a stage failed.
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
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, "scripts")
EXAMPLE = os.path.join(HERE, "minimal")


def run(cmd):
    print("$ %s" % " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stdout.strip():
        print(proc.stdout.strip())
    if proc.returncode != 0 and proc.stderr.strip():
        sys.stderr.write(proc.stderr.strip() + "\n")
    print("[exit %d]\n" % proc.returncode)
    return proc.returncode


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="run_example.py",
        description="Run the minimal example through extract/build/check/assemble "
                    "and report the delivered result.json.")
    p.add_argument("--keep", action="store_true", help="keep the temporary workspace")
    p.add_argument("--writer", default=None, choices=["pptx", "ooxml"],
                   help="force a renderer (default: auto)")
    args = p.parse_args(argv)

    work = tempfile.mkdtemp(prefix="ppt_example_")
    try:
        for name in os.listdir(EXAMPLE):
            src, dst = os.path.join(EXAMPLE, name), os.path.join(work, name)
            shutil.copytree(src, dst) if os.path.isdir(src) else shutil.copyfile(src, dst)
        spec = os.path.join(work, "spec.json")
        deck = os.path.join(work, "deck.pptx")
        plan = os.path.join(work, "deck_plan.json")
        check = os.path.join(work, "check.json")
        result = os.path.join(work, "result.json")
        py = sys.executable

        cases = [
            [py, os.path.join(SCRIPTS, "extract_spec.py"), "--input-dir", work,
             "--out", spec, "--quiet"],
            [py, os.path.join(SCRIPTS, "build_deck.py"), "--spec", spec,
             "--out", deck, "--plan-out", plan, "--work-dir", work, "--quiet"],
            [py, os.path.join(SCRIPTS, "check_deck.py"), "--deck", deck,
             "--spec", spec, "--plan", plan, "--report", check,
             "--expect-slides", "6", "--quiet"],
            [py, os.path.join(SCRIPTS, "assemble_result.py"), "--spec", spec,
             "--plan", plan, "--deck", deck, "--check", check, "--out", result,
             "--quiet"],
        ]
        if args.writer:
            cases[1].extend(["--writer", args.writer])
        for cmd in cases:
            if run(cmd) != 0:
                sys.stderr.write("ERROR: stage failed: %s\n" % cmd[1])
                return 2

        with open(result, encoding="utf-8") as fh:
            payload = json.load(fh)
        print("result.json status=%s case=%s slides=%s deck=%s bytes"
              % (payload.get("status"), payload.get("case_id"),
                 (payload.get("main_result") or {}).get("slide_count"),
                 (payload.get("main_result") or {}).get("deck_bytes")))
        print("workspace: %s" % work)
        return 0 if payload.get("status") == "ok" else 1
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)
        else:
            print("kept workspace: %s" % work)


if __name__ == "__main__":
    sys.exit(main())
