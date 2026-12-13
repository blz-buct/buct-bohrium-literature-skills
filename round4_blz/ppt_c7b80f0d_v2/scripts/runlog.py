#!/usr/bin/env python3
"""Append-only run log: one record per workflow step.

The efficiency evidence: model calls per step, verify iterations and
elapsed time are computed from records, not asserted in prose.
"""
import argparse, json, sys, time
from pathlib import Path


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init"); i.add_argument("--case", required=True)
    i.add_argument("--out", required=True)
    r = sub.add_parser("record"); r.add_argument("--log", required=True)
    r.add_argument("--step", required=True)
    r.add_argument("--model-calls", type=int, default=0)
    r.add_argument("--note", default="")
    s = sub.add_parser("summary"); s.add_argument("--log", required=True)
    a = ap.parse_args()
    if a.cmd == "init":
        Path(a.out).write_text(json.dumps(
            {"case_id": a.case, "started_unix": time.time(), "records": []},
            ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"OK run log {a.out}")
    elif a.cmd == "record":
        log = load(a.log)
        log["records"].append({"step": a.step, "model_calls": a.model_calls,
                               "note": a.note, "unix": time.time(),
                               "elapsed_s": round(time.time() - log["started_unix"], 1)})
        Path(a.log).write_text(json.dumps(log, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        print(f"OK recorded {a.step}")
    else:
        log = load(a.log)
        print(json.dumps({
            "records": len(log["records"]),
            "model_calls_total": sum(r["model_calls"] for r in log["records"]),
            "verify_runs": sum(1 for r in log["records"] if "verify" in r["step"]
                               or "validate" in r["step"]),
            "elapsed_s": round(time.time() - log["started_unix"], 1)},
            ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
