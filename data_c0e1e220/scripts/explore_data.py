#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 1 of the analysis pipeline: explore the data and propose analyses.

``explore_data.py`` is deliberately *conservative*: it profiles every column,
counts the quality problems that will later constrain the statistics
(missingness, exact duplicates, distribution outliers), and proposes candidate
group / outcome columns.  It never runs a test -- that is ``choose_test.py``'s
job -- so exploration stays cheap and safe to re-run.

Outputs (under ``--work``):
    explore.json   machine-readable profile, consumed by choose_test.py
    explore.md     the same profile as a short human-readable memo
"""

import os
import sys

import common
import design
import stats_core as sc

NAME_HINTS_PRE = ("pre", "before", "baseline", "week0", "t0", "start", "baseline_")
NAME_HINTS_POST = ("post", "after", "followup", "follow_up", "final", "end", "week12", "t1")


def _parse_args(argv):
    parser = common.build_parser(
        description="Profile the input data and propose candidate analyses.",
        epilog="Example: python explore_data.py --input ./examples/01_two_group "
               "--work ./examples/work --case ./examples/01_two_group/case.json")
    return parser.parse_args(argv)


def _numeric_stats(table, column):
    nums, _ = common.column_numbers(table, column)
    vals = [v for v in nums if v is not None]
    if not vals:
        return {}
    flags = common.outlier_flags(vals)
    return {
        "mean": sc.mean(vals), "sd": sc.sd(vals),
        "median": sc.median(vals), "min": min(vals), "max": max(vals),
        "n_outliers": flags.get("n_flagged", 0),
        "outlier_fences": flags.get("fences"),
    }


def _profile_table(table):
    columns = []
    for name in table["columns"]:
        vals = [row.get(name) for row in table["rows"]]
        info = common.infer_column(vals)
        info["column"] = name
        info["table"] = design.table_label(table)
        info["looks_like_id"] = common.looks_like_id(name, info)
        if info["type"] in ("category", "text", "date"):
            present = {str(v).strip() for v in vals
                       if v is not None and str(v).strip() and not common.is_missing(v)}
            info["n_levels"] = len(present)
        if info["type"] == "numeric":
            info.update(_numeric_stats(table, name))
        columns.append(info)
    dups = common.duplicate_rows(table)
    return {
        "source": design.table_label(table),
        "kind": table["kind"],
        "sqlite_table": table.get("sqlite_table"),
        "n_rows": table["n_rows"],
        "n_columns": len(table["columns"]),
        "columns": columns,
        "duplicate_rows": len(dups),
        "duplicate_examples": dups[:5],
    }


def _wide_pairs(profiles):
    """Find wide-format paired columns by name, e.g. bp_pre / bp_post."""
    pairs, seen = [], set()
    for prof in profiles:
        cols = prof["columns"]
        for a in cols:
            if a["type"] != "numeric":
                continue
            la = a["column"].lower()
            if not any(h in la for h in NAME_HINTS_PRE):
                continue
            for b in cols:
                if b["type"] != "numeric" or b["column"] == a["column"]:
                    continue
                lb = b["column"].lower()
                if not any(h in lb for h in NAME_HINTS_POST):
                    continue
                key = (a["column"], b["column"])
                if key in seen:
                    continue
                seen.add(key)
                pairs.append({"pre": a["column"], "post": b["column"],
                              "table": prof["source"],
                              "reason": "names suggest repeated measurement of the same subject"})
    return pairs


def _long_pairs(table, prof):
    """Detect long-format pairing: an id repeated across a 2-level condition."""
    cols = prof["columns"]
    id_cols = [c for c in cols
               if c["type"] in ("text", "category") and c["looks_like_id"]
               and c["n_present"] >= 6]
    cond_cols = [c for c in cols
                 if c["type"] == "category" and 2 <= c["n_levels"] <= 3
                 and c["missing_rate"] <= 0.2]
    num_cols = [c for c in cols if c["type"] == "numeric" and c["n_present"] >= 6]
    pairs = []
    for unit in id_cols:
        for cond in cond_cols:
            seen = {}
            for row in table["rows"]:
                u = str(row.get(unit["column"]) or "").strip()
                c = str(row.get(cond["column"]) or "").strip()
                if u and c:
                    seen.setdefault(u, set()).add(c)
            counts = [len(v) for v in seen.values()]
            if not counts:
                continue
            repeated = sum(1 for v in counts if v >= 2) / float(len(counts))
            if repeated >= 0.6 and sum(counts) / float(len(counts)) <= 3.0:
                for num in num_cols[:2]:
                    pairs.append({
                        "unit": unit["column"], "condition": cond["column"],
                        "outcome": num["column"], "table": prof["source"],
                        "reason": "id repeats across %d condition levels; numeric outcome "
                                  "available" % cond["n_levels"],
                    })
                break
    return pairs


def _score_outcome(col):
    score = float(col["n_present"]) - 12.0 * col["missing_rate"]
    if col["n_unique"] < 5:
        score -= 25.0
    return score


def _score_group(col):
    score = 100.0 - abs(col["n_levels"] - 2) * 12.0 - 30.0 * col["missing_rate"]
    if col["n_levels"] > 8:
        score -= 60.0
    return score


def _candidates(tables, profiles):
    outcomes, groups, wide, long_pairs, skipped = [], [], [], [], []
    by_label = {design.table_label(t): t for t in tables}
    for prof in profiles:
        for col in prof["columns"]:
            if col["looks_like_id"]:
                skipped.append({"column": col["column"], "table": col["table"],
                                "reason": "identifier-like column (rows are not independent units)"})
                continue
            if col["n_present"] < 6 or col["missing_rate"] > 0.5:
                skipped.append({"column": col["column"], "table": col["table"],
                                "reason": "too few usable values: %d present, %.0f%% missing"
                                          % (col["n_present"], 100 * col["missing_rate"])})
                continue
            if col["type"] == "numeric" and col["n_unique"] >= 5:
                outcomes.append({
                    "column": col["column"], "table": col["table"],
                    "n_present": col["n_present"], "missing_rate": col["missing_rate"],
                    "mean": col.get("mean"), "sd": col.get("sd"),
                    "n_outliers": col.get("n_outliers", 0),
                    "score": round(_score_outcome(col), 4),
                })
            if col["type"] == "category" and 2 <= col["n_levels"] <= 8:
                groups.append({
                    "column": col["column"], "table": col["table"],
                    "n_levels": col["n_levels"],
                    "levels": _levels(by_label.get(prof["source"]), col["column"]),
                    "missing_rate": col["missing_rate"],
                })
        wide.extend(_wide_pairs([prof]))
        table = by_label.get(prof["source"])
        if table is not None:
            long_pairs.extend(_long_pairs(table, prof))
        # A numeric column holding a few whole numbers is a coded group
        # (e.g. class = 1/2/3) as often as it is a measurement.
        if table is not None:
            for col in prof["columns"]:
                if col["type"] != "numeric" or not 2 <= col["n_unique"] <= 8:
                    continue
                levels = _integer_levels(table, col["column"])
                if levels:
                    groups.append({
                        "column": col["column"], "table": col["table"],
                        "n_levels": len(levels), "levels": levels,
                        "missing_rate": col["missing_rate"],
                        "coded": True,
                    })
    outcomes.sort(key=lambda d: (-d["score"], d["column"]))
    groups.sort(key=lambda d: (-_score_group(d), d["column"]))
    return outcomes, groups, wide, long_pairs, skipped


def _integer_levels(table, column):
    """Return the levels when a numeric column is a small set of whole numbers."""
    seen = []
    for row in table["rows"]:
        raw = row.get(column)
        if raw is None or common.is_missing(raw):
            continue
        value, _ = common.to_number(str(raw))
        if value is None or abs(value - round(value)) > 1e-9:
            return []
        text = str(int(round(value)))
        if text not in seen:
            seen.append(text)
    return seen if 2 <= len(seen) <= 8 else []


def _levels(table, column):
    if table is None:
        return []
    seen = []
    for row in table["rows"]:
        v = str(row.get(column) or "").strip()
        if v and not common.is_missing(v) and v not in seen:
            seen.append(v)
    return seen


def main(argv=None):
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    inp, work, out = common.prepare(args)
    common.log(args, "exploring data from %s" % inp)
    case = common.load_case(inp, args.case)
    files = case.get("data_files") or common.discover_data_files(inp)
    if not files:
        raise common.CliError(
            "no data files found in %s (looked for .csv/.tsv/.json/.jsonl/.db/.sqlite; "
            "case.json 'data_files' overrides discovery)" % inp)

    tables, errors = common.read_tables(files)
    if not tables:
        raise common.CliError(
            "none of the discovered files could be parsed as tabular data: %s%s"
            % (", ".join(files),
               (" (errors: %s)" % "; ".join("%s: %s" % (os.path.basename(e["file"]), e["error"])
                                             for e in errors)) if errors else ""))

    profiles = [_profile_table(t) for t in tables]
    outcomes, groups, wide, long_pairs, skipped = _candidates(tables, profiles)

    design_hint = case.get("design") or {}
    want_group = design_hint.get("group_column") or design_hint.get("group")
    want_outcome = design_hint.get("outcome_column") or design_hint.get("outcome")
    if want_group:
        groups.sort(key=lambda d: 0 if common.slugify(d["column"]) == common.slugify(want_group) else 1)
    if want_outcome:
        outcomes.sort(key=lambda d: 0 if common.slugify(d["column"]) == common.slugify(want_outcome) else 1)

    quality = {
        "duplicate_rows": sum(p["duplicate_rows"] for p in profiles),
        "duplicate_tables": [p["source"] for p in profiles if p["duplicate_rows"]],
        "columns_with_missing": sum(1 for p in profiles for c in p["columns"]
                                    if c["n_missing"] > 0),
        "columns_high_missing": [{"table": p["source"], "column": c["column"],
                                  "missing_rate": c["missing_rate"]}
                                 for p in profiles for c in p["columns"]
                                 if c["missing_rate"] > 0.3],
        "columns_with_outliers": [{"table": p["source"], "column": c["column"],
                                   "n_outliers": c.get("n_outliers", 0),
                                   "policy": "flag only: rows are kept, a leave-out "
                                             "sensitivity run is reported"}
                                  for p in profiles for c in p["columns"]
                                  if c["type"] == "numeric" and c.get("n_outliers", 0) > 0],
    }

    proposal = []
    for spec in design.auto_comparisons({"candidates": {
            "group_columns": groups, "outcome_columns": outcomes,
            "paired_columns": wide, "paired_long": long_pairs}}, case):
        proposal.append({"id": spec["id"], "type": spec["type"],
                         "outcome": spec.get("outcome"), "group": spec.get("group"),
                         "pre": spec.get("pre"), "post": spec.get("post"),
                         "unit": spec.get("unit"),
                         "question": spec["question"], "reason": spec.get("reason")})

    blockers = []
    if not groups:
        blockers.append("no categorical group column with 2-8 levels was found")
    if not outcomes:
        blockers.append("no numeric outcome column with >=5 distinct values was found")
    if not proposal:
        blockers.append("no candidate comparison could be proposed automatically")

    report = {
        "schema_version": "explore.v1",
        "generated_at": common.now_iso(),
        "task": {
            "challenge_id": case.get("case_id"),
            "title": case.get("title"),
            "question": case["raw"].get("question") if isinstance(case.get("raw"), dict) else None,
            "task_text": (case.get("task_text") or "")[:4000],
        },
        "inputs": {
            "input_dir": inp,
            "case_path": case.get("path"),
            "case_sha256": case.get("sha256"),
            "data_files": files,
            "read_errors": errors,
        },
        "tables": profiles,
        "candidates": {
            "outcome_columns": outcomes, "group_columns": groups,
            "paired_columns": wide, "paired_long": long_pairs,
            "skipped_columns": skipped,
        },
        "quality": quality,
        "proposed_comparisons": proposal,
        "blockers": blockers,
        "warnings": case.get("warnings", []) + [
            "%s: %s" % (os.path.basename(e["file"]), e["error"]) for e in errors],
        "backend": sc.backend_info(),
    }

    common.write_json(os.path.join(work, "explore.json"), report)
    common.write_text(os.path.join(work, "explore.md"), _memo(report))
    common.log(args, "wrote explore.json (%d table(s), %d proposed comparison(s), %d blocker(s))"
               % (len(profiles), len(proposal), len(blockers)))
    if not args.quiet:
        print(common.relpath(os.path.join(work, "explore.json"), os.getcwd()))
    return 0


def _memo(report):
    lines = ["# Data exploration memo", ""]
    question = report["task"].get("question")
    if question:
        lines += ["**Question.** %s" % question, ""]
    lines.append("## Tables")
    for t in report["tables"]:
        lines += ["", "### %s (%s, %d rows x %d columns)"
                  % (t["source"], t["kind"], t["n_rows"], t["n_columns"]), "",
                  "| column | type | present | missing | distinct | note |",
                  "|---|---|---|---|---|---|"]
        for c in t["columns"]:
            lines.append("| %s | %s | %d | %.1f%% | %d | %s |"
                         % (c["column"], c["type"], c["n_present"], 100 * c["missing_rate"],
                            c["n_unique"], c.get("reason", "")))
    q = report["quality"]
    lines += ["", "## Quality flags", "",
              "- exact duplicate rows: %d (%s)"
              % (q["duplicate_rows"], ", ".join(q["duplicate_tables"]) or "none"),
              "- columns with missing values: %d" % q["columns_with_missing"]]
    for c in q["columns_high_missing"]:
        lines.append("  - high missingness: %s.%s (%.0f%%)"
                     % (c["table"], c["column"], 100 * c["missing_rate"]))
    for c in q["columns_with_outliers"]:
        lines.append("- outliers: %s.%s -> %d value(s); %s"
                     % (c["table"], c["column"], c["n_outliers"], c["policy"]))
    lines += ["", "## Proposed comparisons"]
    for p in report["proposed_comparisons"]:
        lines.append("- `%s` (%s): %s" % (p["id"], p["type"], p["question"]))
    if report["blockers"]:
        lines += ["", "## Blockers"] + ["- " + b for b in report["blockers"]]
    if report["warnings"]:
        lines += ["", "## Warnings"] + ["- " + w for w in report["warnings"]]
    lines += ["", "_Next: choose_test.py turns this proposal into a gated analysis plan._", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(common.run_main(main))
