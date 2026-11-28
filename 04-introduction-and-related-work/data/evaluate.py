#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Grade intro-ledger against the packaged answer key (data/fixture/gold.json).

Every check here is a hard check: the exit code is non-zero if any of them
fails, so a run that drifts from the fixture design cannot be reported as PASS.

    python3 evaluate.py --fixture-dir fixture --out-dir out --out-json evaluation.json
"""
import argparse
import json
import re
from pathlib import Path

import ledger
import make_fixture

HERE = Path(__file__).resolve().parent
MARKER_RE = re.compile(r"\[(C\d+)")


def _read(p):
    return Path(p).read_text(encoding="utf-8")


def grade(fixture_dir, out_dir, gold, rules_note=""):
    fixture_dir = Path(fixture_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    checks = {}

    def add(name, ok, detail=""):
        checks[name] = {"ok": bool(ok), "detail": detail}

    # 0. fixtures on disk are exactly what make_fixture.py renders
    drift = []
    for rel, text in make_fixture.artifacts().items():
        p = fixture_dir / Path(rel).name
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            drift.append(str(p))
    add("fixtures_match_make_fixture", not drift, "drifted: %s" % drift if drift else "")

    expectations = gold["expectations"]
    actual = {}
    for cid, exp in expectations.items():
        summary = ledger.run_case(fixture_dir / ("%s.json" % cid), out_dir)
        actual[cid] = summary
        led = json.loads(_read(out_dir / ("ledger_%s.json" % cid)))
        intro = _read(out_dir / ("intro_%s.md" % cid))
        src = _read(fixture_dir / ("%s.json" % cid))

        add("%s_codes" % cid, summary["codes"] == exp["codes"],
            "want %s got %s" % (exp["codes"], summary["codes"]))
        add("%s_counts" % cid, summary["counts"] == exp["counts"],
            "want %s got %s" % (exp["counts"], summary["counts"]))
        add("%s_citation_coverage" % cid, summary["citation_coverage"] == exp["citation_coverage"],
            "want %s got %s" % (exp["citation_coverage"], summary["citation_coverage"]))
        add("%s_support_coverage" % cid, summary["support_coverage"] == exp["support_coverage"],
            "want %s got %s" % (exp["support_coverage"], summary["support_coverage"]))
        add("%s_labels" % cid, led["labels"] == exp["labels"],
            "want %s got %s" % (exp["labels"], led["labels"]))

        sections = [t for t in ledger.SECTION_TITLES.values() if ("## " + t) in intro]
        add("%s_intro_sections" % cid, len(sections) == len(ledger.SECTION_TITLES),
            "sections found: %s" % sections)

        labels = set(led["labels"])
        plain_intro = re.sub(r"\[[^\]]*" + "未登记" + r"[^\]]*\]", "", intro)
        markers = set(MARKER_RE.findall(plain_intro))
        add("%s_markers_resolve" % cid, markers <= labels,
            "markers outside the ledger: %s" % sorted(markers - labels))

        has_unregistered = "UNREGISTERED_CITATION" in exp["codes"]
        add("%s_unregistered_flagged" % cid,
            ("未登记" in intro) == has_unregistered,
            "intro mentions an unregistered label: %s" % ("未登记" in intro))

        vague = [f for f in summary["findings"] if f["code"] == "VAGUE_GAP"]
        add("%s_gap_specificity" % cid, (not vague) == exp["gap_specific"],
            "vague findings: %s" % [f["where"] for f in vague])

        # anti-fabrication: every value written into the ledger is in the input
        invented = []
        for entry in led["entries"]:
            for field in ("title", "authors", "year", "venue"):
                value = entry[field]
                if value in (None, ""):
                    continue
                if str(value) not in src:
                    invented.append("%s.%s=%r" % (entry["label"], field, value))
        add("%s_ledger_values_from_input" % cid, not invented, "invented: %s" % invented)

        todos = [f for f in summary["findings"] if f["severity"] == "todo"]
        todo_lines = [ln for ln in intro.splitlines() if ln.startswith("- TODO(")]
        add("%s_todos_rendered" % cid, len(todo_lines) == len(todos),
            "todo findings=%d rendered lines=%d" % (len(todos), len(todo_lines)))
        if todos:
            add("%s_todos_carry_question" % cid,
                all("请补充" in ln for ln in todo_lines),
                "a TODO line lacks a follow-up question")

    # determinism: identical bytes on a second run
    tmp = out_dir / "_repeat"
    ledger.run_case(fixture_dir / "case_a.json", tmp)
    same = (_read(tmp / "intro_case_a.md") == _read(out_dir / "intro_case_a.md")
            and _read(tmp / "gap_case_a.json") == _read(out_dir / "gap_case_a.json"))
    add("deterministic_case_a", same, "second run differs")
    for p in tmp.glob("*"):
        p.unlink()
    tmp.rmdir()

    # exit-code contract: 0 clean / 1 findings / 2 usage+input+strict / 3 internal
    rc = ledger.main(["--input", str(fixture_dir / "case_b.json"),
                      "--out-dir", str(out_dir / "_rc"), "--strict", "--quiet"])
    add("strict_exit_code", rc == 2, "case_b --strict returned %s (want 2)" % rc)
    rc = ledger.main(["--input", str(fixture_dir / "case_b.json"),
                      "--out-dir", str(out_dir / "_rc"), "--quiet"])
    add("findings_exit_code", rc == 1, "case_b default run returned %s (want 1)" % rc)
    rc = ledger.main(["--input", str(fixture_dir / "case_a.json"),
                      "--out-dir", str(out_dir / "_rc"), "--quiet"])
    add("clean_exit_code", rc == 0, "case_a default run returned %s (want 0)" % rc)
    rc = ledger.main(["--input", str(fixture_dir / "missing.json"),
                      "--out-dir", str(out_dir / "_rc"), "--quiet"])
    add("missing_input_exit_code", rc == 2, "missing input returned %s (want 2)" % rc)
    for p in (out_dir / "_rc").glob("*") if (out_dir / "_rc").exists() else []:
        p.unlink()
    if (out_dir / "_rc").exists():
        (out_dir / "_rc").rmdir()

    failed = [k for k, v in checks.items() if not v["ok"]]
    return {
        "verdict": "PASS" if not failed else "FAIL",
        "cases": {cid: {k: actual[cid][k] for k in
                        ("citation_coverage", "support_coverage", "counts", "codes")}
                  for cid in actual},
        "checks": checks,
        "passed": len(checks) - len(failed),
        "total": len(checks),
        "failed": failed,
        "note": rules_note,
    }


def render_md(report):
    out = ["# intro-ledger evaluation", ""]
    out.append("| case | citation_coverage | support_coverage | errors | warnings | todos | codes |")
    out.append("|---|---|---|---|---|---|---|")
    for cid, info in report["cases"].items():
        c = info["counts"]
        out.append("| %s | %s | %s | %s | %s | %s | %s |"
                   % (cid, info["citation_coverage"], info["support_coverage"],
                      c["errors"], c["warnings"], c["todos"], ", ".join(info["codes"]) or "—"))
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
    ap = argparse.ArgumentParser(description="Grade intro-ledger output against gold.json.")
    ap.add_argument("--fixture-dir", default=str(HERE / "fixture"))
    ap.add_argument("--out-dir", default=str(HERE / "out"))
    ap.add_argument("--gold", default=str(HERE / "fixture" / "gold.json"))
    ap.add_argument("--out-json", default=str(HERE / "out" / "evaluation.json"))
    ap.add_argument("--out-md", default=str(HERE / "out" / "evaluation.md"))
    args = ap.parse_args(argv)

    gold = json.loads(_read(args.gold))
    report = grade(args.fixture_dir, args.out_dir, gold)
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    Path(args.out_md).write_text(render_md(report), encoding="utf-8")
    print("verdict: %s (%d/%d hard checks)" % (report["verdict"], report["passed"], report["total"]))
    for cid, info in report["cases"].items():
        print("  %s coverage=%s/%s counts=%s codes=%s"
              % (cid, info["citation_coverage"], info["support_coverage"],
                 info["counts"], info["codes"]))
    for name in report["failed"]:
        print("  FAIL %s: %s" % (name, report["checks"][name]["detail"]))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
