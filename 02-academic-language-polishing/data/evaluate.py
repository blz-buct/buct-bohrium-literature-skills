#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""evaluate — grade a lint report against the bundled answer key.

This is the part that keeps the package honest.  It does not re-lint and it
does not trust the report: it compares the report with fixture/gold.json and
with the two texts, then fails (exit 1) if any of the following does not hold.

  1. recall     every injected defect is reported at the injected
                (paragraph, sentence, rule) coordinate
  2. precision  no reported finding falls outside the answer key
  3. coverage   all rules of rules.json are exercised, no coordinate is
                reported twice
  4. locatable  for non-excerpt findings, the quoted text really sits at the
                reported line/column of the manuscript
  5. autofix    the mechanical pass changed exactly the auto rules, the
                remaining findings equal the manual rules, and no protected
                token (numbers, citations, figure/table pointers) changed
  6. control    the rewritten control text produces zero findings

Usage:
    python evaluate.py --gold fixture/gold.json \
        --report out/report.json --clean-report out/clean.json \
        --manuscript fixture/manuscript.md --fixed out/fixed.md \
        [--out-json out/evaluation.json] [--out-md out/evaluation.md]
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

import lint

HERE = Path(__file__).resolve().parent

#: rules whose ``quote`` is an excerpt of the sentence, not an exact substring
EXCERPT_RULES = {"LEN-01", "PAS-01", "TNS-01"}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def grade(gold, report, clean_report, manuscript, fixed, rules):
    by_id = {r["id"]: r for r in rules}
    key = {(g["para"], g["sentence"], g["rule_id"]): g for g in gold["injected"]}
    got = {}
    duplicates = []
    for it in report["issues"]:
        c = (it["para"], it["sentence"], it["rule_id"])
        if c in got:
            duplicates.append(c)
        got[c] = it

    missed = [k for k in key if k not in got]
    matched = [k for k in key if k in got]
    unexpected = [k for k in got if k not in key]

    # ---- locatable: the quoted text really sits where the report says ------
    mlines = Path(manuscript).read_text(encoding="utf-8").splitlines()
    bad_locations = []
    for c, it in got.items():
        if it["rule_id"] in EXCERPT_RULES:
            continue
        line = mlines[it["line"] - 1] if 1 <= it["line"] <= len(mlines) else ""
        seg = line[it["col_start"] - 1:it["col_end"]]
        if seg != it["quote"]:
            bad_locations.append({"at": list(c), "expected": it["quote"],
                                  "found_at_line": seg})
    empty_fields = [list(c) for c, it in got.items()
                    if not all(it.get(f) for f in
                               ("quote", "suggestion", "evidence", "rule_id",
                                "category", "severity"))]

    # ---- autofix -----------------------------------------------------------
    af = report.get("autofix", {})
    auto_ids = {r["id"] for r in rules if r.get("auto")}
    applied_ids = sorted({a["rule_id"] for a in af.get("applied", [])})
    fixed_text = Path(fixed).read_text(encoding="utf-8")
    before = lint.protected_tokens(Path(manuscript).read_text(encoding="utf-8"))
    after = lint.protected_tokens(fixed_text)
    opcodes = [o for o in difflib.SequenceMatcher(
        None,
        Path(manuscript).read_text(encoding="utf-8").splitlines(),
        fixed_text.splitlines()).get_opcodes() if o[0] != "equal"]
    changed_lines = sum(o[2] - o[1] for o in opcodes)
    # a mechanical repair must rewrite lines in place: no line may be added,
    # dropped or reordered, otherwise the "未改坏" claim is unverified.
    in_place = all(o[0] == "replace" and o[2] - o[1] == o[4] - o[3]
                   for o in opcodes)

    checks = {
        "recall": (len(matched) == len(key), "%d/%d" % (len(matched), len(key))),
        "precision": (not unexpected,
                      "%d unexpected of %d findings" % (len(unexpected),
                                                       len(report["issues"]))),
        "coverage": (len({k[2] for k in matched}) == len(rules),
                     "%d/%d rules hit" % (len({k[2] for k in matched}), len(rules))),
        "no_duplicate_coordinates": (not duplicates,
                                     "%d duplicates" % len(duplicates)),
        "locations_exact": (not bad_locations,
                            "%d of %d quotes not at the reported line/column"
                            % (len(bad_locations), len(got) - len(
                                [1 for it in got.values()
                                 if it["rule_id"] in EXCERPT_RULES]))),
        "fields_filled": (not empty_fields, "%d incomplete" % len(empty_fields)),
        "autofix_scope": (set(applied_ids) <= auto_ids and
                          len(af.get("applied", [])) ==
                          gold["expected"]["auto_findings"],
                          "applied %d edits over %d auto rules"
                          % (len(af.get("applied", [])), len(auto_ids))),
        "autofix_remaining": (af.get("remaining") ==
                              gold["expected"]["manual_findings"] and
                              af.get("remaining_auto") == 0,
                              "remaining=%s remaining_auto=%s"
                              % (af.get("remaining"), af.get("remaining_auto"))),
        "protected_tokens": (sorted(before) == sorted(after) and
                             af.get("protected_count") == len(before),
                             "%d tokens, unchanged=%s"
                             % (len(before), sorted(before) == sorted(after))),
        "line_diff_scope": (changed_lines == gold["expected"]["auto_findings"]
                            and in_place,
                            "%d changed lines in %d blocks, in place=%s"
                            % (changed_lines, len(opcodes), in_place)),
        "clean_control": (clean_report["issue_count"] == 0,
                          "%d findings on the control text"
                          % clean_report["issue_count"]),
    }

    failed = sorted(k for k, (ok, _) in checks.items() if not ok)
    return {
        "gold_findings": len(key),
        "reported_findings": len(report["issues"]),
        "recall": "%d/%d" % (len(matched), len(key)),
        "precision": "%d/%d" % (len(report["issues"]) - len(unexpected),
                                len(report["issues"])),
        "rule_coverage": "%d/%d" % (len({k[2] for k in matched}), len(rules)),
        "missed": [{"para": p, "sentence": s, "rule_id": r} for p, s, r in missed],
        "unexpected": [{"para": p, "sentence": s, "rule_id": r,
                        "quote": got[(p, s, r)]["quote"]}
                       for p, s, r in unexpected],
        "bad_locations": bad_locations,
        "duplicates": [{"para": p, "sentence": s, "rule_id": r}
                       for p, s, r in duplicates],
        "autofix": {
            "applied": len(af.get("applied", [])),
            "rules": applied_ids,
            "remaining": af.get("remaining"),
            "remaining_auto": af.get("remaining_auto"),
            "changed_lines": changed_lines,
            "changed_blocks": len(opcodes),
            "protected_before": len(before),
            "protected_after": len(after),
            "protected_preserved": sorted(before) == sorted(after),
        },
        "by_severity": report["by_severity"],
        "by_rule": report["by_rule"],
        "clean_control_findings": clean_report["issue_count"],
        "checks": {k: {"ok": ok, "detail": d} for k, (ok, d) in checks.items()},
        "failed": failed,
        "verdict": "PASS" if not failed else "FAIL",
    }


def render_md(ev):
    out = ["# academic-lint 评测（对照 fixture 答案键）", "",
           "- verdict: **%s**" % ev["verdict"],
           "- recall: %s；precision: %s；规则覆盖：%s"
           % (ev["recall"], ev["precision"], ev["rule_coverage"]),
           "- 自动修复：%d 处（%s），剩余 %s 条，其中仍可自动修复 %s 条"
           % (ev["autofix"]["applied"], ", ".join(ev["autofix"]["rules"]),
              ev["autofix"]["remaining"], ev["autofix"]["remaining_auto"]),
           "- 受保护 token：修复前 %d / 修复后 %d，一致=%s"
           % (ev["autofix"]["protected_before"], ev["autofix"]["protected_after"],
              ev["autofix"]["protected_preserved"]),
           "- 干净对照文本命中：%d 条" % ev["clean_control_findings"],
           "", "| 检查 | 结果 | 说明 |", "|---|---|---|"]
    for k in sorted(ev["checks"]):
        c = ev["checks"][k]
        out.append("| %s | %s | %s |" % (k, "PASS" if c["ok"] else "FAIL",
                                         c["detail"]))
    if ev["missed"]:
        out += ["", "## 未命中", ""]
        out += ["- P%d·S%d %s" % (m["para"], m["sentence"], m["rule_id"])
                for m in ev["missed"]]
    if ev["unexpected"]:
        out += ["", "## 误报", ""]
        out += ["- P%d·S%d %s `%s`" % (m["para"], m["sentence"], m["rule_id"],
                                       m["quote"]) for m in ev["unexpected"]]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="grade a lint report against gold")
    ap.add_argument("--gold", default=str(HERE / "fixture" / "gold.json"))
    ap.add_argument("--report", required=True)
    ap.add_argument("--clean-report", required=True)
    ap.add_argument("--manuscript", default=str(HERE / "fixture" / "manuscript.md"))
    ap.add_argument("--fixed", required=True)
    ap.add_argument("--rules", default=str(HERE / "rules.json"))
    ap.add_argument("--out-json")
    ap.add_argument("--out-md")
    args = ap.parse_args(argv)

    rules = load(args.rules)["rules"]
    ev = grade(load(args.gold), load(args.report), load(args.clean_report),
               args.manuscript, args.fixed, rules)
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(
            json.dumps(ev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if args.out_md:
        Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_md).write_text(render_md(ev), encoding="utf-8")
    print("verdict: %s | recall %s | precision %s | coverage %s | failed: %s"
          % (ev["verdict"], ev["recall"], ev["precision"], ev["rule_coverage"],
             ", ".join(ev["failed"]) or "-"))
    return 0 if not ev["failed"] else 1


if __name__ == "__main__":
    sys.exit(main())
