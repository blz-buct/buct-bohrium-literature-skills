#!/usr/bin/env python3
"""run_all.py — one-command pipeline: profile -> analyze -> charts -> report -> verify.

Usage:
  python3 run_all.py --data /input/data.csv --plan plan.json \
      --work-dir /app/work --out-dir /app/output --case-id CASE_ID \
      [--table NAME] [--id-column ID] [--dictionary dict.json] \
      [--question "..."] [--status completed|partial]

Work dir holds profile.json/cleaned.csv/cleaning_log.json/analysis.json;
out dir holds report.md/result.json/analysis.json/profile.json/cleaned.csv/
charts/verification.json (copied so the deliverable is self-contained).
Stops with a non-zero exit if verification fails — fix, don't ship.
"""
import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    print("+", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        raise SystemExit(f"step failed ({proc.returncode}): {cmd[1]}")
    return proc


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--case-id", default="unknown-case")
    ap.add_argument("--table", default=None)
    ap.add_argument("--id-column", default=None)
    ap.add_argument("--dictionary", default=None)
    ap.add_argument("--question", default="")
    ap.add_argument("--status", default="completed")
    ap.add_argument("--case-json", default=None,
                    help="passed to report.py for output_contract fields")
    ap.add_argument("--dedupe", choices=["exact", "none"], default="exact",
                    help="exact: drop logged exact-duplicate rows; none: "
                         "keep all (legitimate replicates / snapshot n)")
    args = ap.parse_args()
    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)
    py = sys.executable

    cmd = [py, f"{HERE}/profile_data.py", "--data", args.data, "--out-dir", args.work_dir,
           "--dedupe", args.dedupe]
    if args.table:
        cmd += ["--table", args.table]
    if args.id_column:
        cmd += ["--id-column", args.id_column]
    if args.dictionary:
        cmd += ["--dictionary", args.dictionary]
    run(cmd)

    cleaned = os.path.join(args.work_dir, "cleaned.csv")
    analysis = os.path.join(args.work_dir, "analysis.json")
    run([py, f"{HERE}/analyze.py", "--data", cleaned, "--plan", args.plan,
         "--out", analysis])

    charts_dir = os.path.join(args.out_dir, "charts")
    run([py, f"{HERE}/make_charts.py", "--data", cleaned, "--plan", args.plan,
         "--analysis", analysis, "--out-dir", charts_dir])

    cmd = [py, f"{HERE}/report.py", "--profile", os.path.join(args.work_dir, "profile.json"),
           "--analysis", analysis, "--out-dir", args.out_dir,
           "--case-id", args.case_id, "--question", args.question,
           "--charts-dir", charts_dir, "--status", args.status]
    if args.dictionary:
        cmd += ["--dictionary", args.dictionary]
    if args.case_json:
        cmd += ["--case-json", args.case_json]
    run(cmd)

    for name in ("analysis.json", "profile.json", "cleaned.csv", "cleaning_log.json"):
        shutil.copy(os.path.join(args.work_dir, name), os.path.join(args.out_dir, name))

    run([py, f"{HERE}/verify.py", "--data", cleaned, "--analysis", analysis,
         "--result", os.path.join(args.out_dir, "result.json"),
         "--report", os.path.join(args.out_dir, "report.md"),
         "--out", os.path.join(args.out_dir, "verification.json")])
    print(f"pipeline complete: {args.out_dir}/report.md, result.json, "
          f"analysis.json, charts/, verification.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
