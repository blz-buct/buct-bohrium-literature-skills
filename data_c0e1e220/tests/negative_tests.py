#!/usr/bin/env python3
"""negative_tests.py -- prove that the pipeline detects bad statistics work.

Each case intentionally violates one rule and the test asserts that at least
one stage exits non-zero with a message naming the problem:

  N1 method_mismatch     a parametric test is forced although the normality
                         gate rejected it -> choose_test.py --strict fails with
                         a method_violation (the plan still records the request
                         and the violation instead of hiding it);
  N2 insufficient_sample 2 observations per group -> run_test.py refuses to
                         test and marks the comparison blocked;
  N3 fake_p_value        a recorded p value is edited to 0.42 in a copy of a
                         valid analysis -> check_analysis.py fails because the
                         p value no longer follows from the statistic and the
                         decision no longer follows from the p value;
  N4 wrong_method_after_the_fact  the selected method is swapped for a
                         parametric test although normality was rejected ->
                         check_analysis.py rejects the method as incompatible
                         with the recorded assumptions.

The script exits 0 when every negative case is caught (i.e. the tools return
non-zero and name the problem) and 1 otherwise.  It only needs Python's
standard library and the files shipped in this package.

Usage:
  python tests/negative_tests.py [--keep] [--verbose]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
PY = sys.executable


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def run(script, *args, **kwargs):
    cmd = [PY, os.path.join(SCRIPTS, script)] + [str(a) for a in args]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          timeout=kwargs.pop("timeout", 300))
    return proc


def load(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def save(path, obj):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(obj, handle, indent=1, ensure_ascii=False)
        handle.write("\n")


def copy_example(name, dest):
    shutil.copytree(os.path.join(ROOT, "examples", name), dest)


def write_case(dest, case):
    os.makedirs(os.path.join(dest, "data"), exist_ok=True)
    save(os.path.join(dest, "case.json"), case)


def pipeline(case_dir, work, out):
    results = []
    for script in ("explore_data.py", "choose_test.py", "run_test.py"):
        results.append(run(script, "--input", case_dir, "--work", work,
                           "--output", out, "--quiet"))
    return results


class Case(object):
    def __init__(self, name, expectation):
        self.name = name
        self.expectation = expectation
        self.ok = False
        self.detail = ""

    def fail(self, detail):
        self.detail = detail
        return self


def _contains(text, *needles):
    low = text.lower()
    return all(n.lower() in low for n in needles)


# ---------------------------------------------------------------------------
# N1: forced parametric test on non-normal data
# ---------------------------------------------------------------------------
def case_method_mismatch(tmp, verbose):
    case = Case("N1 method_mismatch", "choose_test.py --strict exits non-zero with a method_violation")
    src = os.path.join(tmp, "n1")
    copy_example("03_categorical", src)
    case_path = os.path.join(src, "case.json")
    doc = load(case_path)
    age = [c for c in doc["comparisons"] if c["id"] == "cmp_arm_age"][0]
    age["method"] = "student_t"
    age["force_method"] = True
    doc["comparisons"] = [age]
    save(case_path, doc)
    work = os.path.join(tmp, "n1_work")
    out = os.path.join(tmp, "n1_out")
    explore = run("explore_data.py", "--input", src, "--work", work, "--output", out, "--quiet")
    if explore.returncode != 0:
        return case.fail("explore_data.py failed unexpectedly: %s" % explore.stderr[-400:])
    proc = run("choose_test.py", "--input", src, "--work", work, "--output", out,
               "--quiet", "--strict")
    combined = (proc.stdout + proc.stderr)
    if proc.returncode == 0:
        return case.fail("choose_test.py --strict accepted the forced mismatch (exit 0)")
    plan_path = os.path.join(work, "plan.json")
    if not os.path.isfile(plan_path):
        return case.fail("plan.json was not written")
    plan = load(plan_path)
    codes = [f.get("code") for f in plan.get("strict_failures") or []]
    entry = [e for e in plan["comparisons"] if e["id"] == "cmp_arm_age"][0]
    violation = (entry.get("method") or {}).get("violation")
    if not violation:
        return case.fail("plan.json does not record the violation (strict codes %r)" % codes)
    if "method_violation" not in codes:
        return case.fail("strict_failures does not name method_violation: %r" % codes)
    if entry["method"].get("requested_method") != "student_t":
        return case.fail("plan.json lost the requested method")
    case.ok = True
    case.detail = ("choose_test exit=%d, strict codes=%s; violation note: %s"
                   % (proc.returncode, codes, violation.get("note")))
    if verbose:
        print(combined[-600:])
    return case


# ---------------------------------------------------------------------------
# N2: insufficient sample size
# ---------------------------------------------------------------------------
def case_insufficient_sample(tmp, verbose):
    case = Case("N2 insufficient_sample", "run_test.py exits non-zero and blocks a 2-per-group test")
    src = os.path.join(tmp, "n2")
    os.makedirs(os.path.join(src, "data"))
    with open(os.path.join(src, "data", "tiny.csv"), "w", encoding="utf-8", newline="") as handle:
        handle.write("participant_id,group,score\n")
        handle.write("p1,control,10\np2,control,12\np3,treatment,20\np4,treatment,22\n")
    doc = {
        "case_id": "negative-tiny",
        "title": "Negative test: two observations per group",
        "question": "Does the score differ between groups?",
        "data_files": ["data/tiny.csv"],
        "output_contract": {
            "files": ["result.json", "analysis.md", "tables/", "figures/"],
            "required_fields": ["case_id", "status", "summary", "data_quality",
                                "methods", "comparisons", "artifacts", "verification",
                                "uncertainty", "notes"],
        },
        "design": {"type": "two_group", "outcome": "score", "group": "group"},
        "comparisons": [{
            "id": "cmp_tiny", "kind": "two_group", "outcome": "score", "group": "group",
            "groups": ["control", "treatment"], "alpha": 0.05, "seed": 7,
        }],
        "alpha": 0.05,
        "seed": 7,
    }
    save(os.path.join(src, "case.json"), doc)
    work = os.path.join(tmp, "n2_work")
    out = os.path.join(tmp, "n2_out")
    results = pipeline(src, work, out)
    proc = results[-1]
    if proc.returncode == 0:
        return case.fail("run_test.py tested a 2-per-group comparison (exit 0)")
    analysis_path = os.path.join(out, "analysis.json")
    if not os.path.isfile(analysis_path):
        return case.fail("run_test.py exited %d but wrote no analysis.json" % proc.returncode)
    analysis = load(analysis_path)
    if analysis.get("status") != "blocked":
        return case.fail("analysis status is %r, expected blocked" % analysis.get("status"))
    blocked = analysis.get("blocked") or []
    if not blocked:
        return case.fail("no blocked comparison recorded")
    blocked_comps = [c for c in analysis.get("comparisons") or []
                     if c.get("status") == "blocked"]
    if not blocked_comps:
        return case.fail("no blocked comparison record with details")
    bcomp = blocked_comps[0]
    codes = [b.get("code") for b in bcomp.get("blocking") or []]
    reasons = " ".join([str(bcomp.get("conclusion") or ""), ",".join(str(c) for c in codes)]
                       + [str(b.get("detail") or "") for b in bcomp.get("blocking") or []])
    if "insufficient_sample" not in reasons:
        return case.fail("blocked record does not flag insufficient_sample: %s" % reasons[:300])
    case.ok = True
    case.detail = "run_test exit=%d; blocked reason: %s" % (proc.returncode, reasons[:200])
    if verbose:
        print(proc.stderr[-600:])
    return case


# ---------------------------------------------------------------------------
# N3 / N4: tampered analyses
# ---------------------------------------------------------------------------
def _prepare_valid(example, tmp, tag):
    src = os.path.join(tmp, tag + "_case")
    copy_example(example, src)
    work = os.path.join(tmp, tag + "_work")
    out = os.path.join(tmp, tag + "_out")
    results = pipeline(src, work, out)
    codes = [p.returncode for p in results]
    if codes != [0, 0, 0]:
        raise RuntimeError("%s pipeline failed: %r\n%s" % (example, codes, results[-1].stderr[-500:]))
    check = run("check_analysis.py", "--input", src, "--work", work, "--output", out, "--quiet")
    if check.returncode != 0:
        raise RuntimeError("%s baseline check failed: %s" % (example, check.stdout + check.stderr))
    return src, work, out


def _check_tampered(case, src, work, out, verbose):
    proc = run("check_analysis.py", "--input", src, "--work", work, "--output", out)
    if proc.returncode == 0:
        return case.fail("check_analysis.py accepted a tampered analysis (exit 0)")
    checks_path = os.path.join(work, "checks.json")
    if not os.path.isfile(checks_path):
        return case.fail("check_analysis.py did not write checks.json")
    report = load(checks_path)
    if report.get("summary", {}).get("n_failed", 0) < 1:
        return case.fail("checks.json reports no failures")
    failed_names = [c.get("name") for c in report.get("failed") or []]
    case.failed_names = failed_names
    if verbose:
        print(proc.stdout[-800:])
    return failed_names


def case_fake_p_value(tmp, verbose):
    case = Case("N3 fake_p_value", "check_analysis.py rejects an edited p value (exit 1)")
    try:
        src, work, out = _prepare_valid("01_two_group", tmp, "n3")
    except RuntimeError as exc:
        return case.fail(str(exc))
    analysis_path = os.path.join(out, "analysis.json")
    analysis = load(analysis_path)
    comp = analysis["comparisons"][0]
    comp["result"]["p"] = 0.42
    comp["p_value"] = 0.42
    comp["decision"]["reject"] = True
    comp["decision"]["reject_adjusted"] = True
    comp["conclusion"] = "score: a significant difference; reject H0 (two-sided p below alpha=0.05)"
    save(analysis_path, analysis)
    failed = _check_tampered(case, src, work, out, verbose)
    if not isinstance(failed, list):
        return failed
    names = " ".join(failed)
    if "recomputed" not in names:
        return case.fail("p value no longer derived from the statistic was not flagged: %r" % failed)
    if "consistent with p" not in names and "decision matches expectation" not in names:
        return case.fail("decision/p inconsistency was not flagged: %r" % failed)
    case.ok = True
    case.detail = "failed checks: %s" % ", ".join(failed[:4])
    return case


def case_wrong_method(tmp, verbose):
    case = Case("N4 wrong_method_after_the_fact", "check_analysis.py rejects a parametric method with rejected normality")
    try:
        src, work, out = _prepare_valid("03_categorical", tmp, "n4")
    except RuntimeError as exc:
        return case.fail(str(exc))
    analysis_path = os.path.join(out, "analysis.json")
    analysis = load(analysis_path)
    comp = [c for c in analysis["comparisons"] if c["id"] == "cmp_arm_age"][0]
    comp["method"]["name"] = "student_t"
    comp["method"]["label"] = "Student two-sample t test"
    save(analysis_path, analysis)
    failed = _check_tampered(case, src, work, out, verbose)
    if not isinstance(failed, list):
        return failed
    names = " ".join(failed)
    if "fits assumptions" not in names:
        return case.fail("parametric method against rejected normality was not flagged: %r" % failed)
    case.ok = True
    case.detail = "failed checks: %s" % ", ".join(failed[:4])
    return case


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run negative tests: method mismatch, insufficient sample, fake p value.",
        epilog="Exit codes: 0 all bad cases caught, 1 at least one case slipped through.")
    parser.add_argument("--keep", action="store_true", help="keep the temporary workspace")
    parser.add_argument("--verbose", action="store_true", help="print tool output for each case")
    args = parser.parse_args(argv)

    for script in ("explore_data.py", "choose_test.py", "run_test.py",
                   "check_analysis.py", "assemble_result.py"):
        if not os.path.isfile(os.path.join(SCRIPTS, script)):
            print("FAIL missing script %s" % script)
            return 1

    tmp = tempfile.mkdtemp(prefix="statskill-negative-")
    cases = []
    try:
        cases.append(case_method_mismatch(tmp, args.verbose))
        cases.append(case_insufficient_sample(tmp, args.verbose))
        cases.append(case_fake_p_value(tmp, args.verbose))
        cases.append(case_wrong_method(tmp, args.verbose))
    finally:
        if args.keep:
            print("temporary workspace kept at %s" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    width = max(len(c.name) for c in cases) + 2
    for case in cases:
        mark = "CAUGHT" if case.ok else "MISSED"
        print("%-*s %s  %s" % (width, case.name, mark, case.detail))
    missed = [c for c in cases if not c.ok]
    print("\nnegative tests: %d caught, %d missed" % (len(cases) - len(missed), len(missed)))
    return 0 if not missed else 1


if __name__ == "__main__":
    sys.exit(main())
