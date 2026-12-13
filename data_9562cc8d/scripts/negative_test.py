#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Negative tests: prove that check_figure.py rejects dishonest figures.

Three tampering scenarios are built from a clean run and fed to the auditor:

1. ``data_mismatch``  a plotted value/pixel is changed so the mark no longer
   equals the row in ``analysis_data.csv``;
2. ``unit_claim``     the manifest claims a unit that the axis label does not
   carry (a silent unit invention);
3. ``raster_embed``   a base64 PNG is embedded in the SVG, i.e. a raster image
   masquerading as a vector figure;
4. ``point_hidden``   one observation is removed from the manifest so the figure
   no longer covers every row.

Each scenario must make ``check_figure.py`` exit non-zero and cite the expected
check id. Exit 0 only when every negative case is detected.

Usage::

    python scripts/negative_test.py --case examples/anscombe/case.json \
        --source-work work --evidence work/negative_test.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = Path(__file__).resolve().parent
COPY = ["analysis_data.csv", "figure.json", "figure.svg", "cleaning_log.json",
        "profile.json"]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="negative_test.py",
        description="Tamper with a clean figure in four ways and require the "
                    "auditor to reject each one with the right check id.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="exit 0 = all tampering detected, 4 = the auditor missed one")
    p.add_argument("--case", default="examples/anscombe/case.json",
                   help="case.json used for the clean run")
    p.add_argument("--source-work", default=None,
                   help="reuse this work directory instead of running the pipeline")
    p.add_argument("--evidence", default=None,
                   help="write the evidence JSON here (default: <source-work>/negative_test.json)")
    p.add_argument("--keep-temp", action="store_true",
                   help="keep the temporary directory for inspection")
    return p.parse_args(argv)


def clean_work(case_path: Path, source_work: Optional[Path], root: Path) -> Path:
    """Return a work dir holding the clean run products."""
    if source_work is not None:
        work = root / "clean"
        work.mkdir(parents=True, exist_ok=True)
        for name in COPY:
            src = source_work / name
            if not src.is_file():
                raise C.SkillError(f"clean run is missing {src}")
            shutil.copyfile(src, work / name)
        return work
    work = root / "clean"
    py = sys.executable
    steps = [
        [py, str(HERE / "explore_data.py"), "--case", str(case_path),
         "--out", str(work), "--quiet"],
        [py, str(HERE / "plot.py"), "--case", str(case_path), "--work", str(work)],
        [py, str(HERE / "check_figure.py"), "--case", str(case_path),
         "--work", str(work), "--quiet"],
    ]
    for argv in steps:
        proc = subprocess.run(argv, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise C.SkillError(
                f"clean pipeline step failed: {' '.join(argv[1:])}\n"
                f"{proc.stdout[-800:]}\n{proc.stderr[-800:]}")
    return work


def mutate_json(work: Path, name: str, edit) -> Path:
    dst = work.parent / name
    shutil.copytree(work, dst)
    man_path = dst / "figure.json"
    man = C.read_json(man_path)
    edit(man)
    C.write_json(man_path, man)
    return dst


def run_audit(case: Path, work: Path) -> Dict[str, Any]:
    report_path = work / "check_report.json"
    argv = [sys.executable, str(HERE / "check_figure.py"),
            "--case", str(case), "--work", str(work), "--quiet"]
    proc = subprocess.run(argv, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    report = C.read_json(report_path) if report_path.is_file() else {}
    failures = [str(f) for f in report.get("failures") or []]
    if not failures:
        failures = [ln for ln in (proc.stdout + proc.stderr).splitlines()
                    if "FAIL" in ln]
    return {"returncode": proc.returncode,
            "failures": failures,
            "stdout": proc.stdout[-1200:], "stderr": proc.stderr[-1200:]}


def tamper_data(man: Dict[str, Any]) -> None:
    point = man["points"][0]
    point["x"] = float(point["x"]) + 1.0
    point["cx"] = float(point["cx"]) + 4.0


def tamper_unit(man: Dict[str, Any]) -> None:
    man["axes"]["x"]["unit"] = "mm"
    man["axes"]["x"]["label"] = "x"


def tamper_hidden(man: Dict[str, Any]) -> None:
    man["points"] = man["points"][:-1]


def tamper_raster(work: Path) -> None:
    svg = (work / "figure.svg").read_text(encoding="utf-8")
    payload = ('<image x="0" y="0" width="10" height="10" '
               'href="data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=="/>')
    svg = svg.replace("</svg>", payload + "</svg>", 1)
    (work / "figure.svg").write_text(svg, encoding="utf-8")


def main(argv: Optional[Sequence[str]] = None) -> int:
    C.setup_stdout()
    args = parse_args(argv)
    case_path = Path(args.case).resolve()
    if not case_path.is_file():
        raise C.SkillError(f"case file not found: {case_path}")
    source = Path(args.source_work).resolve() if args.source_work else None
    tmp = Path(tempfile.mkdtemp(prefix="rdv-neg-"))
    evidence_path = (Path(args.evidence).resolve() if args.evidence
                     else (source or tmp) / "negative_test.json")
    cases: List[Dict[str, Any]] = []
    try:
        clean = clean_work(case_path, source, tmp)
        base = run_audit(case_path, clean)
        cases.append({"name": "clean_control", "expected": None,
                      "returncode": base["returncode"],
                      "failures": base["failures"][:5],
                      "ok": base["returncode"] == 0,
                      "note": "sanity: the untampered run must pass"})

        scenarios = [
            ("data_mismatch", "points.values", lambda w: mutate_json(w, "data_mismatch", tamper_data)),
            ("unit_claim", "units.x", lambda w: mutate_json(w, "unit_claim", tamper_unit)),
            ("point_hidden", "marks.ids_match", lambda w: mutate_json(w, "point_hidden", tamper_hidden)),
        ]
        for name, expected, build in scenarios:
            work = build(clean)
            result = run_audit(case_path, work)
            hit = any(exp in f for f in result["failures"] for exp in (expected,))
            cases.append({"name": name, "expected": expected,
                          "returncode": result["returncode"],
                          "failures": result["failures"][:5],
                          "ok": result["returncode"] != 0 and hit,
                          "stderr_tail": result["stderr"][-400:]})

        raster_work = tmp / "raster_embed"
        shutil.copytree(clean, raster_work)
        tamper_raster(raster_work)
        result = run_audit(case_path, raster_work)
        hit = any("svg.no_raster" in f for f in result["failures"])
        cases.append({"name": "raster_embed", "expected": "svg.no_raster",
                      "returncode": result["returncode"],
                      "failures": result["failures"][:5],
                      "ok": result["returncode"] != 0 and hit,
                      "stderr_tail": result["stderr"][-400:]})
    finally:
        if not args.keep_temp and not args.source_work:
            shutil.rmtree(tmp, ignore_errors=True)

    ok = bool(cases) and all(c["ok"] for c in cases)
    payload = {
        "ok": ok,
        "skill": {"name": C.SKILL_NAME, "version": C.VERSION,
                  "script": "negative_test.py"},
        "case": str(case_path),
        "cases": cases,
        "note": "Each tampered copy must be rejected by check_figure.py with the "
                "cited check id; exit codes are the auditor's.",
        "generated_at": C.iso_now(),
    }
    C.ensure_dir(evidence_path.parent)
    C.write_json(evidence_path, payload)
    for row in cases:
        mark = "PASS" if row["ok"] else "MISS"
        print(f"[negative] {mark} {row['name']}: exit={row['returncode']} "
              f"expected={row['expected']} "
              f"failures={row['failures'][:2]}")
    print(f"[negative] {'all negative cases rejected' if ok else 'AUDITOR MISSED A CASE'}; "
          f"evidence: {evidence_path}")
    if not ok:
        print("[negative] FAILED: a dishonest figure was accepted", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except C.SkillError as exc:
        print(f"[negative] error: {exc}", file=sys.stderr)
        sys.exit(2)
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[negative] unexpected failure: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        sys.exit(4)
