#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Grade method-repro against the packaged answer key (data/gold.json).

Hard checks only: any failure makes evaluate.py exit 1, so a drifted run cannot
be reported as PASS.

    python3 evaluate.py --materials-dir materials --out-dir out \
            --out-json out/evaluation.json --out-md out/evaluation.md
"""
import argparse
import json
import re
from pathlib import Path

import make_fixture
import repro

HERE = Path(__file__).resolve().parent
SECTION_TITLES = ["1. Materials and data", "2. Hardware", "3. Software",
                  "4. Statistical analysis", "5. Ethics and data availability",
                  "6. Run parameters", "7. Checklist status"]


def _read(p):
    return Path(p).read_text(encoding="utf-8")


def _md_param_rows(md):
    rows = {}
    for line in md.splitlines():
        m = re.match(r"^\|\s*([a-z][a-z0-9_]{1,20})\s*\|(.*)\|\s*$", line)
        if not m:
            continue
        cells = [c.strip() for c in m.group(2).split("|")]
        if len(cells) < 2:
            continue
        rows[m.group(1)] = {"value": cells[0], "source": cells[1]}
    return rows


def grade(materials_dir, out_dir, gold):
    materials_dir = Path(materials_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    checks = {}

    def add(name, ok, detail=""):
        checks[name] = {"ok": bool(ok), "detail": detail}

    # 0. fixture bundles on disk match make_fixture.py
    drift = []
    for rel, text in make_fixture.FILES.items():
        p = materials_dir / rel
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            drift.append(str(p))
    if (HERE / "gold.json").exists() and _read(HERE / "gold.json") != make_fixture.gold_text():
        drift.append(str(HERE / "gold.json"))
    add("fixtures_match_make_fixture", not drift, "drifted: %s" % drift if drift else "")

    expectations = gold["expectations"]
    summary = {}
    for cid, exp in sorted(expectations.items()):
        bundle = materials_dir / cid
        case_out = out_dir / cid
        case_out.mkdir(parents=True, exist_ok=True)
        checklist = repro.run(bundle, case_out)
        cl = json.loads(_read(case_out / ("checklist_%s.json" % bundle.name)))
        md = _read(case_out / ("methods_%s.md" % bundle.name))
        src = "\n".join(_read(p) for p in repro.list_material(bundle))

        found = [c["id"] for c in cl["categories"] if c["status"] == "found"]
        missing = [c["id"] for c in cl["categories"] if c["status"] == "missing"]

        add("%s_coverage" % cid, cl["coverage"]["categories"] == exp["coverage"],
            "want %s got %s" % (exp["coverage"], cl["coverage"]["categories"]))
        add("%s_found" % cid, found == exp["found"], "want %s got %s" % (exp["found"], found))
        add("%s_missing" % cid, missing == exp["missing"], "want %s got %s" % (exp["missing"], missing))
        add("%s_todos" % cid, len(cl["todos"]) == exp["todos"],
            "want %s got %s" % (exp["todos"], len(cl["todos"])))
        add("%s_conflicts" % cid,
            [{"key": c["key"], "values": [v["value"] for v in c["values"]]} for c in cl["conflicts"]]
            == exp["conflicts"],
            "want %s got %s" % (exp["conflicts"], cl["conflicts"]))

        params_ok, params_detail = True, []
        for key, want in exp["parameters"].items():
            info = cl["parameters"].get(key)
            if not info or info["value"] != want:
                params_ok = False
                params_detail.append("%s want %r got %r" % (key, want, info and info["value"]))
        for c in exp["conflicts"]:
            info = cl["parameters"].get(c["key"])
            if not info or info["value"] is not None or not info["conflict"]:
                params_ok = False
                params_detail.append("%s should be an unresolved conflict" % c["key"])
        add("%s_parameters" % cid, params_ok, "; ".join(params_detail))

        rc = repro.main(["--materials", str(bundle), "--out-dir", str(case_out),
                         "--strict", "--quiet"])
        add("%s_strict_exit" % cid, rc == exp["strict_exit"],
            "want %s got %s" % (exp["strict_exit"], rc))

        default_rc = repro.main(["--materials", str(bundle), "--out-dir", str(case_out),
                                 "--quiet"])
        want_default = 1 if (exp["missing"] or exp["conflicts"]) else 0
        add("%s_default_exit" % cid, default_rc == want_default,
            "want %s got %s" % (want_default, default_rc))

        add("%s_md_sections" % cid,
            all(("## " + t) in md for t in SECTION_TITLES),
            "missing sections: %s" % [t for t in SECTION_TITLES if ("## " + t) not in md])
        todo_lines = [ln for ln in md.splitlines() if ln.startswith("- TODO(")]
        add("%s_md_todos" % cid, len(todo_lines) == len(cl["todos"]) + len(cl["conflicts"]),
            "todos=%d conflicts=%d rendered=%d"
            % (len(cl["todos"]), len(cl["conflicts"]), len(todo_lines)))
        if todo_lines:
            add("%s_md_todo_questions" % cid, all("？" in ln for ln in todo_lines),
                "a TODO line has no follow-up question")

        rows = _md_param_rows(md)
        table_ok, table_detail = True, []
        for key, info in cl["parameters"].items():
            row = rows.get(key)
            if row is None:
                table_ok = False
                table_detail.append("missing row %s" % key)
            elif info["conflict"]:
                values = [v["value"] for c in cl["conflicts"] if c["key"] == key
                          for v in c["values"]]
                if "CONFLICT" not in row["value"] or not all(v in row["value"] for v in values):
                    table_ok = False
                    table_detail.append("row %s does not show both values" % key)
            elif row["value"] != info["value"]:
                table_ok = False
                table_detail.append("row %s=%r != checklist %r" % (key, row["value"], info["value"]))
        add("%s_md_parameter_table" % cid, table_ok, "; ".join(table_detail))

        invented = [c["value"] for c in cl["categories"]
                    if c["status"] == "found" and c["value"] not in src]
        add("%s_values_from_input" % cid, not invented, "values absent from the material: %s" % invented)

        summary[cid] = {"coverage": cl["coverage"]["categories"],
                        "found": found, "missing": missing,
                        "todos": len(cl["todos"]),
                        "conflicts": [c["key"] for c in cl["conflicts"]],
                        "strict_exit": rc}

    # determinism + missing-directory contract
    a = out_dir / "_rp1"
    b = out_dir / "_rp2"
    repro.run(materials_dir / "case_full", a)
    repro.run(materials_dir / "case_full", b)
    same = (_read(a / "checklist_case_full.json") == _read(b / "checklist_case_full.json")
            and _read(a / "methods_case_full.md") == _read(b / "methods_case_full.md"))
    add("deterministic_case_full", same, "two runs produced different bytes")
    for d in (a, b):
        for p in d.glob("*"):
            p.unlink()
        d.rmdir()

    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        rc = repro.main(["--materials", str(materials_dir / "nope"), "--out-dir", str(out_dir),
                         "--quiet"])
    add("missing_materials_exit_code", rc == 2, "missing dir returned %s (want 2)" % rc)

    empty = materials_dir / "_empty_probe"
    empty.mkdir()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc_empty = repro.main(["--materials", str(empty), "--out-dir", str(out_dir / "_e"),
                                   "--quiet"])
        add("empty_materials_exit_code", rc_empty == 2, "empty dir returned %s (want 2)" % rc_empty)
    finally:
        empty.rmdir()

    failed = [k for k, v in checks.items() if not v["ok"]]
    return {"verdict": "PASS" if not failed else "FAIL", "cases": summary,
            "checks": checks, "passed": len(checks) - len(failed), "total": len(checks),
            "failed": failed}


def render_md(report):
    out = ["# method-repro evaluation", ""]
    out.append("| case | coverage | found | missing | todos | conflicts | strict exit |")
    out.append("|---|---|---|---|---|---|---|")
    for cid, info in report["cases"].items():
        out.append("| %s | %s | %s | %s | %s | %s | %s |"
                   % (cid, info["coverage"], ", ".join(info["found"]),
                      ", ".join(info["missing"]) or "—", info["todos"],
                      ", ".join(info["conflicts"]) or "—", info["strict_exit"]))
    out.append("")
    out.append("## Hard checks (%d/%d)" % (report["passed"], report["total"]))
    out.append("")
    out.append("| check | ok | detail |")
    out.append("|---|---|---|")
    for name, info in report["checks"].items():
        out.append("| %s | %s | %s |" % (name, "PASS" if info["ok"] else "FAIL", info["detail"]))
    out.append("")
    out.append("verdict: **%s**" % report["verdict"])
    out.append("")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Grade method-repro output against gold.json.")
    ap.add_argument("--materials-dir", default=str(HERE / "materials"))
    ap.add_argument("--out-dir", default=str(HERE / "out"))
    ap.add_argument("--gold", default=str(HERE / "gold.json"))
    ap.add_argument("--out-json", default=str(HERE / "out" / "evaluation.json"))
    ap.add_argument("--out-md", default=str(HERE / "out" / "evaluation.md"))
    args = ap.parse_args(argv)

    gold = json.loads(_read(args.gold))
    report = grade(args.materials_dir, args.out_dir, gold)
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    Path(args.out_md).write_text(render_md(report), encoding="utf-8")
    print("verdict: %s (%d/%d hard checks)" % (report["verdict"], report["passed"], report["total"]))
    for cid, info in report["cases"].items():
        print("  %s coverage=%s todos=%d conflicts=%s strict_exit=%s"
              % (cid, info["coverage"], info["todos"], info["conflicts"], info["strict_exit"]))
    for name in report["failed"]:
        print("  FAIL %s: %s" % (name, report["checks"][name]["detail"]))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
