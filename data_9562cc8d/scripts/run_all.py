#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run the whole pipeline: explore -> plot -> check -> assemble.

This is the single entry point a Skill agent should call. It runs each step as
a subprocess with the *current* interpreter, forwards the relevant options,
stops at the first non-zero exit code, and records a machine-readable run log
(``<work>/run_log.json``) with durations, argv and output tails.

Exit codes: 0 = complete package, otherwise the failing step's code
(2 usage, 3 partial, 4 failed).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = Path(__file__).resolve().parent


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="run_all.py",
        description="End-to-end: profile the case data, draw the figure, audit it "
                    "and write the result package.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example: python scripts/run_all.py --case /input/case.json "
               "--task /input/task.md --work /app/work --output /app/output")
    p.add_argument("--case", default="/input/case.json",
                   help="case.json (default: /input/case.json)")
    p.add_argument("--task", default=None,
                   help="task.md; default: /input/task.md when it exists")
    p.add_argument("--work", default="work", help="working directory (default: work)")
    p.add_argument("--output", default="output",
                   help="delivery directory (default: output)")
    p.add_argument("--chart", choices=["auto", "scatter", "bar", "box", "line",
                                       "histogram", "heatmap"], default=None,
                   help="override the recommended chart type")
    p.add_argument("--x", default=None, help="override the x/category field")
    p.add_argument("--y", default=None, help="override the y/value field")
    p.add_argument("--group", default=None, help="override the grouping field")
    p.add_argument("--lang", choices=["en", "zh"], default=None,
                   help="caption language hint")
    p.add_argument("--width-mm", type=float, default=None,
                   help="figure width in mm (default: case contract or 165)")
    p.add_argument("--height-mm", type=float, default=None,
                   help="figure height in mm (default: 132; auto-widened if needed)")
    p.add_argument("--quiet", action="store_true", help="suppress step output")
    return p.parse_args(argv)


def run_step(name: str, argv: List[str], quiet: bool) -> Dict[str, Any]:
    started = time.time()
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    elapsed = round(time.time() - started, 3)
    row = {"step": name, "argv": argv, "returncode": proc.returncode,
           "duration_s": elapsed,
           "stdout_tail": proc.stdout[-4000:], "stderr_tail": proc.stderr[-4000:]}
    if not quiet:
        print(f"[run_all] {name}: exit {proc.returncode} in {elapsed:.2f}s")
        if proc.stdout.strip():
            print(proc.stdout.rstrip())
        if proc.returncode != 0 and proc.stderr.strip():
            print(proc.stderr.rstrip(), file=sys.stderr)
    return row


def main(argv: Optional[Sequence[str]] = None) -> int:
    C.setup_stdout()
    args = parse_args(argv)
    case_path = Path(args.case).resolve()
    if not case_path.is_file():
        raise C.SkillError(f"case file not found: {case_path}")
    work = C.ensure_dir(Path(args.work).resolve())
    output = C.ensure_dir(Path(args.output).resolve())
    task = Path(args.task).resolve() if args.task else None
    if task is None:
        guess = case_path.parent / "task.md"
        task = guess if guess.is_file() else None
    if task is not None and not task.is_file():
        raise C.SkillError(f"task file not found: {task}")
    if args.width_mm is not None and not (20 <= args.width_mm <= 1000):
        raise C.SkillError("--width-mm must be within [20, 1000]")
    if args.height_mm is not None and not (20 <= args.height_mm <= 1000):
        raise C.SkillError("--height-mm must be within [20, 1000]")

    py = sys.executable
    common = ["--case", str(case_path)]
    steps: List[tuple] = [
        ("explore", [py, str(HERE / "explore_data.py"), *common,
                     "--out", str(work)]
         + (["--task", str(task)] if task else [])
         + (["--chart", args.chart] if args.chart else [])
         + (["--x", args.x] if args.x else [])
         + (["--y", args.y] if args.y else [])
         + (["--group", args.group] if args.group else [])
         + (["--lang", args.lang] if args.lang else [])),
        ("plot", [py, str(HERE / "plot.py"), *common, "--work", str(work)]
         + (["--width-mm", str(args.width_mm)] if args.width_mm else [])
         + (["--height-mm", str(args.height_mm)] if args.height_mm else [])),
        ("check", [py, str(HERE / "check_figure.py"), *common, "--work", str(work)]),
        ("assemble", [py, str(HERE / "assemble_result.py"), *common,
                      "--work", str(work), "--output", str(output)]),
    ]

    log: Dict[str, Any] = {"skill": {"name": C.SKILL_NAME, "version": C.VERSION},
                           "case": str(case_path), "task": str(task) if task else None,
                           "work": str(work), "output": str(output),
                           "started_at": C.iso_now(), "steps": []}
    started = time.time()
    code = 0
    for name, step_argv in steps:
        row = run_step(name, step_argv, args.quiet)
        log["steps"].append(row)
        if row["returncode"] != 0:
            code = row["returncode"]
            break
    log["total_seconds"] = round(time.time() - started, 3)
    log["ok"] = code == 0
    log["finished_at"] = C.iso_now()
    C.write_json(work / "run_log.json", log)

    result = output / "result.json"
    if code == 0 and not result.is_file():
        code = 4
        print(f"[run_all] FAILED: {result} missing after a clean run", file=sys.stderr)
    if not args.quiet:
        print(f"[run_all] total {log['total_seconds']:.2f}s; "
              f"result.json: {result if result.is_file() else 'MISSING'}")
        if code == 0:
            payload = C.read_json(result)
            print(f"[run_all] status={payload.get('status')} "
                  f"figure={payload.get('figure', {}).get('path')} "
                  f"checks_ok={(payload.get('evidence') or {}).get('quality_checks', {}).get('ok')}")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except C.SkillError as exc:
        print(f"[run_all] error: {exc}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        print("[run_all] interrupted", file=sys.stderr)
        sys.exit(130)
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[run_all] unexpected failure: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        sys.exit(4)
