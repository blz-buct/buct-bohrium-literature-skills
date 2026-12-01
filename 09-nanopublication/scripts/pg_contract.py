"""Read the case contract, scaffold the result, and verify it before delivery.

Two commands, both standard library only:

    python3 scripts/pg_contract.py scaffold /input/case.json --out /app/output/result.json
    python3 scripts/pg_contract.py verify   /input/case.json /app/output/result.json \
        --report /app/output/contract-check.json

`scaffold` never guesses content: it copies `case_id`, adds an honest `status`,
and creates every field named by `output_contract` as an empty container so the
agent cannot silently drop one. `verify` fails loudly on a missing, null or empty
required field, and on a `status` that does not match the evidence.
"""

import argparse
import json
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Fields that may honestly be empty when the material supports nothing for them.
MAY_BE_EMPTY = {
    "uncertainties", "uncertainty", "limitations", "warnings", "issues", "gaps",
    "conflicts", "errors", "missing", "not_reported", "change_records", "changes",
    "violations", "unresolved",
}
STATUS_ENUM = ["complete", "partial", "blocked", "failed", "needs_review", "not_reported"]
LISTISH = {
    "anchors", "evidence", "sections", "findings", "knowledge_points", "claims",
    "notes", "tables", "figures", "equations", "references", "citations", "changes",
    "change_records", "uncertainties", "limitations", "sources", "artifacts", "files",
    "outputs", "issues", "warnings", "checks", "steps", "blocks", "paragraphs",
    "triples", "entities", "relations", "chunks", "segments", "errors", "items",
    "assertions", "concepts", "summary_points", "gaps", "conflicts", "dimensions",
    "groups", "entries", "records",
}
DICTISH = {
    "paper_card", "summary", "coverage", "meta", "metadata", "statistics", "stats",
    "counts", "manifest", "build", "translation", "glossary", "terminology",
    "evaluation", "score", "rubric", "report", "diagnostics", "quality",
}


def load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def dump(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)


def contract_of(case, contract=None):
    """Return (case_id, [required field names], contract dict)."""
    case_id = case.get("case_id") or case.get("id") or case.get("caseId") or ""
    oc = contract
    if oc is None:
        oc = case.get("output_contract") or case.get("outputContract") or {}
    if isinstance(oc, dict) and isinstance(oc.get("required_fields"), list):
        fields = [str(f) for f in oc["required_fields"]]
    elif isinstance(oc, dict):
        keys = [k for k in oc.keys() if not k.startswith("_")]
        fields = [k for k in keys if not (isinstance(oc[k], (dict, list)))]
        fields = keys or fields
    elif isinstance(oc, list):
        fields = [str(f) for f in oc]
    else:
        fields = []
    return case_id, fields, oc


def default_for(name):
    low = name.lower()
    if low in ("case_id", "caseid"):
        return ""
    if low == "status":
        return "partial"
    if low in ("uncertainty", "uncertainties", "limitations", "notes"):
        return []
    if low in LISTISH or low.endswith("s") or low.endswith("_list"):
        return []
    if low in DICTISH:
        return {}
    return ""


def cmd_scaffold(args):
    case = load(args.case)
    case_id, fields, oc = contract_of(case, load(args.contract) if args.contract else None)
    skeletons = {"<string>": "", "<number>": 0, "<object>": {}, "<array>": []}
    if isinstance(oc, dict):
        for k, v in oc.items():
            if isinstance(v, str) and v.strip().lower() in skeletons:
                pass
    if os.path.exists(args.out) and not args.force:
        existing = load(args.out)
    else:
        existing = {}
    result = {}
    if isinstance(existing, dict):
        result.update(existing)
    if case_id:
        result["case_id"] = result.get("case_id") or case_id
    result.setdefault("status", "partial")
    missing = []
    for name in fields:
        if name not in result:
            result[name] = default_for(name)
            missing.append(name)
    dump(args.out, result)

    checklist = args.checklist
    lines = ["# Result checklist", "",
             "case_id: `%s`" % (result.get("case_id") or "(none)"), "",
             "| field | scaffolded as | what to put there |", "|---|---|---|"]
    for name in fields:
        got = result.get(name)
        kind = type(got).__name__
        lines.append("| `%s` | %s | fill with case-derived content; never leave empty |" % (name, kind))
    lines += ["", "## Verify before delivery", "",
              "```bash",
              "python3 scripts/pg_contract.py verify /input/case.json /app/output/result.json",
              "```", ""]
    with open(checklist, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    print("scaffolded %s: %d required fields (%d created now) -> %s"
          % (args.out, len(fields), len(missing), args.out))
    if missing:
        print("  created: " + ", ".join(missing))
    print("  checklist: " + checklist)
    return 0


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip().lower() in ("null", "none", "todo", "tbd", "...")
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def cmd_verify(args):
    case = load(args.case)
    if not os.path.exists(args.result):
        print("FAIL  result file missing: %s" % args.result)
        return 2
    result = load(args.result)
    case_id, fields, _ = contract_of(case, load(args.contract) if args.contract else None)

    problems, warnings = [], []
    if not isinstance(result, dict):
        print("FAIL  result.json must be an object")
        return 2
    if case_id and str(result.get("case_id", "")) != str(case_id):
        problems.append("case_id mismatch: contract=%r result=%r" % (case_id, result.get("case_id")))
    status = str(result.get("status", "")).strip()
    if not status:
        problems.append("status missing (expected one of %s)" % ", ".join(STATUS_ENUM))
    elif status not in STATUS_ENUM:
        warnings.append("status %r is not in %s" % (status, ", ".join(STATUS_ENUM)))
    for name in fields:
        if name not in result:
            problems.append("missing required field: %s" % name)
        elif is_empty(result[name]) and not args.allow_empty and name not in MAY_BE_EMPTY:
            problems.append("required field is empty: %s" % name)
    extra = [k for k in result.keys() if fields and k not in fields and k != "case_id"]
    if extra:
        warnings.append("extra fields beyond the contract (allowed): %s" % ", ".join(sorted(extra)[:8]))
    if status == "complete":
        gaps = result.get("uncertainties") or result.get("uncertainty") or []
        if isinstance(gaps, list) and gaps:
            warnings.append("status=complete but %d uncertainties are recorded; use partial if they block the task"
                            % len(gaps))
    if args.require and status not in args.require:
        problems.append("status %r not in required set %s" % (status, args.require))

    print("case_id: %r | status: %r | contract fields: %d" % (result.get("case_id"), status, len(fields)))
    for name in fields:
        value = result.get(name)
        shown = "MISSING" if name not in result else ("empty(ok)" if (is_empty(value) and name in MAY_BE_EMPTY) else ("empty" if is_empty(value) else type(value).__name__))
        n = len(value) if isinstance(value, (list, dict, str)) else ""
        print("  %-28s %-8s %s" % (name, shown, n))
    for w in warnings:
        print("WARN  %s" % w)
    for p in problems:
        print("FAIL  %s" % p)
    ok = not problems
    print("contract: %s" % ("PASS" if ok else "%d problem(s)" % len(problems)))
    if args.report:
        dump(args.report, {"ok": ok, "case_id": case_id, "status": status,
                           "required_fields": fields, "problems": problems,
                           "warnings": warnings})
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Scaffold and verify the case output contract.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold")
    s.add_argument("case")
    s.add_argument("--out", required=True)
    s.add_argument("--contract", default=None)
    s.add_argument("--checklist", default=None)
    s.add_argument("--force", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("case")
    v.add_argument("result")
    v.add_argument("--contract", default=None)
    v.add_argument("--report", default=None)
    v.add_argument("--allow-empty", action="store_true")
    v.add_argument("--require", nargs="*", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "scaffold":
        if not args.checklist:
            args.checklist = os.path.join(os.path.dirname(os.path.abspath(args.out)) or ".",
                                          "result-checklist.md")
        return cmd_scaffold(args)
    return cmd_verify(args)


if __name__ == "__main__":
    raise SystemExit(main())
