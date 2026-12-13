#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 2: turn the exploration profile into a gated analysis plan.

For every comparison this script:

1. resolves the comparison to real tables/columns (explicit spec in case.json,
   or the data-driven proposal from explore.json);
2. builds the analysis frame and records *why* rows were excluded;
3. runs the assumption gates (normality, variance homogeneity, expected counts,
   sample size, zero variance, pairing integrity);
4. records the method choice and the reason the gates led there, including the
   case where the case requested a method the data do not support;
5. writes ``plan.json`` (machine) and ``plan.md`` (human memo).

The plan is a pure description: no test statistics are computed here, so this
step is cheap and can be reviewed before any p-value exists.  That separation is
what makes the p-value audit in ``check_analysis.py`` meaningful.
"""

import os
import sys

import common
import design
import stats_core as sc


def _parse_args(argv):
    parser = common.build_parser(
        description="Choose the statistical method for each comparison and write plan.json.",
        epilog="Example: python choose_test.py --input ./examples/01_two_group "
               "--work ./examples/work --case ./examples/01_two_group/case.json")
    parser.add_argument("--explore", default=None,
                        help="explore.json produced by explore_data.py "
                             "(default: <work>/explore.json)")
    parser.add_argument("--plan", default=None,
                        help="output path for the plan (default: <work>/plan.json)")
    return parser.parse_args(argv)


def _load_explore(path):
    if not os.path.isfile(path):
        raise common.CliError(
            "explore profile not found: %s -- run explore_data.py first" % path)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return __import__("json").load(fh)
    except ValueError as exc:
        raise common.CliError("explore.json is not valid JSON: %s" % exc)


def _dedupe(specs):
    seen, out = set(), []
    for spec in specs:
        key = (spec.get("table"), spec.get("outcome"), spec.get("group"),
               spec.get("pre"), spec.get("post"), spec.get("x"), spec.get("y"))
        if key in seen:
            continue
        seen.add(key)
        out.append(spec)
    return out


def main(argv=None):
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    inp, work, out_dir = common.prepare(args)
    case = common.load_case(inp, args.case)
    explore_path = args.explore or os.path.join(work, "explore.json")
    explore = _load_explore(explore_path)
    common.log(args, "choosing methods for %s" % os.path.basename(explore_path))

    files = case.get("data_files") or explore.get("inputs", {}).get("data_files") or []
    if not files:
        raise common.CliError("no data files to analyse: case.json names none and "
                              "explore.json has no inputs.data_files")
    tables, read_errors = common.read_tables(files)
    if not tables:
        raise common.CliError("data files could not be parsed: %s"
                              % "; ".join("%s: %s" % (os.path.basename(e["file"]), e["error"])
                                          for e in read_errors))

    specs, alpha, seed = design.build_comparisons(case, explore)
    specs = _dedupe(specs)
    if not specs:
        raise common.CliError("case.json lists no comparisons and the data offered no "
                              "candidate; add 'comparisons' to case.json")
    if args.alpha is not None:
        alpha = args.alpha
    if args.seed is not None:
        seed = args.seed

    plan_entries, errors = [], []
    for spec in specs:
        try:
            comp = design.resolve_comparison(spec, tables, case, alpha, seed)
            frame = design.analysis_frame(comp, comp["alpha"])
            gates, gate_result = design.evaluate_gates(comp, frame, comp["alpha"])
            method = design.choose_method(comp, gates, gate_result)
            entry = design.plan_comparison(comp, frame, gates, gate_result, method)
            entry["method_label"] = method["label"]
            plan_entries.append(entry)
        except common.CliError as exc:
            errors.append({"id": spec.get("id") or str(spec), "error": str(exc)})

    if not plan_entries:
        raise common.CliError("no comparison could be resolved: %s"
                              % "; ".join("%s -> %s" % (e["id"], e["error"]) for e in errors))

    overrides = [e for e in plan_entries if e["method"].get("override")]
    violations = [e for e in plan_entries if e["method"].get("violation")]
    blocked = [e for e in plan_entries if e["blocked"]]
    strict_failures = []
    if args.strict:
        strict_failures = [{"id": e["id"], "code": "requested_method_unsupported",
                            "detail": e["method"]["override"]["reason"]}
                           for e in overrides]
        strict_failures += [{"id": e["id"], "code": "method_violation",
                             "detail": e["method"]["violation"]["note"]}
                            for e in violations]
        strict_failures += [{"id": e["id"], "code": "blocked",
                             "detail": b["detail"]}
                            for e in blocked for b in e["blocking"]]

    plan = {
        "schema_version": "plan.v1",
        "generated_at": common.now_iso(),
        "challenge_id": case.get("case_id"),
        "title": case.get("title") or explore.get("task", {}).get("title"),
        "question": (case["raw"].get("question") if isinstance(case.get("raw"), dict) else None)
                    or explore.get("task", {}).get("question"),
        "seed": seed,
        "alpha": alpha,
        "backend": sc.backend_info(),
        "inputs": {"input_dir": inp, "explore": explore_path,
                   "case_path": case.get("path"), "data_files": files},
        "design": case.get("design") or {},
        "comparisons": plan_entries,
        "unsupported_specs": errors,
        "warnings": case.get("warnings", []) + [
            "unresolved comparison %s: %s" % (e["id"], e["error"]) for e in errors],
        "summary": {
            "n_comparisons": len(plan_entries),
            "n_blocked": len(blocked),
            "n_method_overrides": len(overrides),
            "n_forced_violations": len(violations),
            "methods": [{"id": e["id"], "method": e["method"]["name"],
                         "label": e["method"]["label"]} for e in plan_entries],
        },
        "strict_failures": strict_failures,
    }

    plan_path = args.plan or os.path.join(work, "plan.json")
    common.write_json(plan_path, plan)
    common.write_text(os.path.join(work, "plan.md"), _memo(plan))

    if strict_failures:
        for f in strict_failures:
            common.log(args, "strict: %s [%s] %s" % (f["id"], f["code"], f["detail"]))
        common.log(args, "plan written with %d strict failure(s)" % len(strict_failures))
        return 3

    common.log(args, "planned %d comparison(s): %s"
               % (len(plan_entries), ", ".join(e["method"]["name"] for e in plan_entries)))
    if blocked:
        common.log(args, "warning: %d comparison(s) blocked by data quality: %s"
                   % (len(blocked), ", ".join(e["id"] for e in blocked)))
    if overrides:
        common.log(args, "warning: %d requested method(s) overridden by the data: %s"
                   % (len(overrides), ", ".join(e["id"] for e in overrides)))
    if not args.quiet:
        print(common.relpath(plan_path, os.getcwd()))
    return 0


def _memo(plan):
    lines = ["# Analysis plan", ""]
    if plan.get("question"):
        lines += ["**Question.** %s" % plan["question"], ""]
    lines += ["| id | design | method | gate |", "|---|---|---|---|"]
    for e in plan["comparisons"]:
        lines.append("| %s | %s | %s | %s |"
                     % (e["id"], e["kind"], e["method"]["label"],
                        "blocked" if e["blocked"] else "passed"))
    lines += ["", "## Decisions"]
    for e in plan["comparisons"]:
        lines += ["", "### %s -- %s" % (e["id"], e["method"]["label"]), "",
                  "Question: %s" % e["question"], "",
                  "Data: %d observations used (%s)" % (
                      e["data"]["n_used"],
                      ", ".join("%s n=%d" % (g, n) for g, n in e["data"]["n_per_group"].items())
                      or "no group breakdown"),
                  ""]
        for r in e["method"]["rationale"]:
            lines.append("- %s" % r)
        if e["method"].get("override"):
            lines.append("- **override**: requested `%s` but the data support `%s`"
                         % (e["method"]["override"]["requested"], e["method"]["name"]))
        if e["method"].get("violation"):
            lines.append("- **forced violation**: %s" % e["method"]["violation"]["note"])
        for b in e["blocking"]:
            lines.append("- **blocked** (%s): %s" % (b["code"], b["detail"]))
        sens = e["method"].get("sensitivity") or []
        if sens:
            lines.append("- sensitivity checks to run: %s" % ", ".join(sens))
    if plan["unsupported_specs"]:
        lines += ["", "## Unresolved comparisons"] + [
            "- %s: %s" % (u["id"], u["error"]) for u in plan["unsupported_specs"]]
    lines += ["", "_Next: run_test.py executes this plan and records every number._", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(common.run_main(main))
