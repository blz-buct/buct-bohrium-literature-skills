#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Acceptance self-test: compile, end-to-end run, golden comparison, negative tests, limits.

Everything runs in a temporary directory; the package itself is left untouched.
Exit codes: 0 all checks pass, 1 any check fails, 2 bad arguments.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MUTATION_EXPECTATIONS = [
    "p_value_mismatch", "wrong_unit", "missing_evidence", "direction_flip",
    "inconsistent_claim", "summary_contradiction", "report_mean",
    "report_missing_claim", "missing_figure",
]

TEXT_EXTENSIONS = {".md", ".py", ".json", ".csv", ".txt", ".svg", ".yaml", ".yml"}


class Selftest:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.failures = []
        self.lines = []

    def ok(self, label, detail=""):
        line = "PASS  %s%s" % (label, ("  " + detail) if detail else "")
        self.lines.append(line)
        print(line)

    def fail(self, label, detail=""):
        line = "FAIL  %s%s" % (label, ("  " + detail) if detail else "")
        self.lines.append(line)
        self.failures.append(line)
        print(line, file=sys.stderr)

    def check(self, label, condition, detail=""):
        if condition:
            self.ok(label, detail)
        else:
            self.fail(label, detail)
        return condition


def run(args, cwd, env=None):
    merged = dict(os.environ)
    merged["PYTHONIOENCODING"] = "utf-8"
    merged["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        merged.update(env)
    return subprocess.run(args, cwd=cwd, env=merged, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def approx(a, b, tol):
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))
    except (TypeError, ValueError):
        return False


def clean_bytecode(root):
    """Remove __pycache__ directories created by py_compile so the package stays cache-free."""
    for dirpath, dirnames, _filenames in os.walk(root):
        for name in list(dirnames):
            if name == "__pycache__":
                shutil.rmtree(os.path.join(dirpath, name), ignore_errors=True)
                dirnames.remove(name)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="selftest.py",
        description="Run the full acceptance suite in a temporary directory.",
        epilog="Exit codes: 0 pass, 1 failure, 2 bad arguments.")
    parser.add_argument("--examples", default=os.path.join(PACKAGE, "examples", "example_min"),
                        help="example directory holding input/ and expected/")
    parser.add_argument("--keep", action="store_true", help="keep the temporary directory")
    parser.add_argument("--verbose", action="store_true", help="print captured stdout on success")
    args = parser.parse_args(argv)

    python = sys.executable
    suite = Selftest(verbose=args.verbose)
    temp_root = tempfile.mkdtemp(prefix="playground-selftest-")
    try:
        # ------------------------------------------------------------------
        # 1. byte-compile every script
        # ------------------------------------------------------------------
        scripts = sorted(name for name in os.listdir(os.path.join(PACKAGE, "scripts"))
                         if name.endswith(".py"))
        result = run([python, "-m", "py_compile"] + [os.path.join("scripts", name) for name in scripts],
                     cwd=PACKAGE)
        suite.check("py_compile %d scripts" % len(scripts), result.returncode == 0,
                    result.stderr.strip()[:300])
        clean_bytecode(PACKAGE)
        for name in scripts:
            helped = run([python, os.path.join("scripts", name), "--help"], cwd=PACKAGE)
            suite.check("%s --help exits 0" % name, helped.returncode == 0,
                        helped.stderr.strip()[:200])

        # ------------------------------------------------------------------
        # 2. end-to-end run in the temp directory
        # ------------------------------------------------------------------
        work = os.path.join(temp_root, "work")
        out = os.path.join(temp_root, "out")
        input_dir = os.path.join(temp_root, "input")
        shutil.copytree(os.path.join(args.examples, "input"), input_dir)
        os.makedirs(work)
        os.makedirs(out)

        steps = [
            ("explore_data.py", ["--input", input_dir, "--work", work, "--output", out]),
            ("analyze.py", ["--input", input_dir, "--work", work, "--output", out]),
            ("check_analysis.py", ["--input", input_dir, "--work", work, "--output", out]),
            ("assemble_result.py", ["--input", input_dir, "--work", work, "--output", out]),
        ]
        outputs = {}
        for name, arguments in steps:
            done = run([python, os.path.join(PACKAGE, "scripts", name)] + arguments, cwd=PACKAGE)
            outputs[name] = done
            suite.check("%s exit 0" % name, done.returncode == 0,
                        (done.stderr or done.stdout).strip()[:400])

        # check again with the assembled result present (deeper audit)
        deep = run([python, os.path.join(PACKAGE, "scripts", "check_analysis.py"),
                    "--input", input_dir, "--work", work, "--output", out], cwd=PACKAGE)
        suite.check("check_analysis.py with result.json", deep.returncode == 0,
                    (deep.stderr or deep.stdout).strip()[:400])

        result_path = os.path.join(out, "result.json")
        if not os.path.isfile(result_path):
            suite.fail("result.json exists")
            return 1
        with open(result_path, encoding="utf-8") as handle:
            result = json.load(handle)
        suite.ok("result.json parsed", "%d bytes" % os.path.getsize(result_path))

        with open(os.path.join(args.examples, "expected", "result_expected.json"), encoding="utf-8") as handle:
            expected = json.load(handle)
        with open(os.path.join(input_dir, "case.json"), encoding="utf-8") as handle:
            case = json.load(handle)

        # ------------------------------------------------------------------
        # 3. contract + golden values
        # ------------------------------------------------------------------
        required = []
        contract = case.get("output_contract") or {}
        for entry in contract.get("required_fields") or []:
            required.append(entry if isinstance(entry, str) else entry.get("name"))
        required = [name for name in required if name]
        suite.check("contract required_fields found", len(required) >= 8, str(required))
        for field in required:
            suite.check("result.%s non-empty" % field, result.get(field) not in (None, "", [], {}),
                        repr(result.get(field))[:80])
        for name in ("result.json", "report.md", "figure.svg", "evidence.json", "cleaned.csv"):
            suite.check("%s written" % name, os.path.isfile(os.path.join(out, name)))

        suite.check("status == completed", result.get("status") == "completed",
                    "status=%r" % (result.get("status"),))
        primary = result.get("results", {}).get("primary", {})
        worst = 0.0
        for name, want in expected["primary"].items():
            if name in ("groups", "group_sizes", "means", "effect_size", "test", "statistic_name",
                        "direction", "significant", "ci95_difference"):
                continue
            got = primary.get(name)
            worst = max(worst, abs(float(got) - float(want)) / max(1.0, abs(float(want))))
            suite.check("primary.%s == %r" % (name, want), approx(got, want, 1e-6), "got %r" % (got,))
        for index, want in enumerate(expected["primary"]["ci95_difference"]):
            got = (primary.get("ci95_difference") or [None, None])[index]
            suite.check("primary.ci95_difference[%d] == %r" % (index, want), approx(got, want, 1e-6),
                        "got %r" % (got,))
        for group, want in expected["primary"]["means"].items():
            suite.check("mean[%s] == %r" % (group, want),
                        approx(primary["means"].get(group), want, 1e-6),
                        "got %r" % (primary["means"].get(group),))
        suite.check("group_sizes", primary.get("group_sizes") == expected["primary"]["group_sizes"],
                    "got %r" % (primary.get("group_sizes"),))
        suite.check("significant == True", primary.get("significant") is True)
        effect = primary.get("effect_size") or {}
        suite.check("cohens_d", approx(effect.get("value"), expected["primary"]["effect_size"]["value"], 1e-6),
                    "got %r" % (effect.get("value"),))
        suite.check("hedges_g", approx(effect.get("hedges_g"), expected["primary"]["effect_size"]["hedges_g"], 1e-6),
                    "got %r" % (effect.get("hedges_g"),))
        suite.ok("max relative deviation", "%.3e" % worst)

        counts = (result.get("cleaning") or {}).get("counts") or {}
        for name, want in expected["cleaning_counts"].items():
            suite.check("cleaning.%s == %r" % (name, want), counts.get(name) == want,
                        "got %r" % (counts.get(name),))

        claim_ids = [claim.get("id") for claim in result.get("claims") or []]
        suite.check("claim ids", claim_ids == expected["claim_ids"], "got %r" % (claim_ids,))
        steps_count = len((result.get("evidence") or {}).get("steps") or [])
        suite.check("evidence steps >= 7", steps_count >= 7, "%d steps" % steps_count)
        suite.check("figure is SVG box", (result.get("figure") or {}).get("chart_type") == expected["expected_chart"],
                    repr((result.get("figure") or {}).get("chart_type")))
        units = {stat["name"]: stat["unit"] for stat in result.get("statistics") or []
                 if stat.get("kind") == "inference"}
        for name, want in expected["expected_units"].items():
            if name in units:
                suite.check("unit[%s] == %r" % (name, want), units[name] == want, "got %r" % (units[name],))
        descriptive_units = {stat["unit"] for stat in result.get("statistics") or []
                             if stat.get("kind") == "descriptive" and stat.get("name") == "mean"}
        suite.check("descriptive mean unit == U/mL", descriptive_units == {"U/mL"},
                    "got %r" % (descriptive_units,))

        quality = result.get("quality") or {}
        suite.check("quality.status == passed", quality.get("status") == "passed",
                    "got %r" % (quality.get("status"),))
        suite.check("contract.unfilled_fields empty",
                    (result.get("contract") or {}).get("unfilled_fields") == [],
                    repr((result.get("contract") or {}).get("unfilled_fields")))
        suite.check("result.json under 2 MB", os.path.getsize(result_path) <= 2 * 1024 * 1024)

        # ------------------------------------------------------------------
        # 4. negative tests
        # ------------------------------------------------------------------
        for mutation in MUTATION_EXPECTATIONS:
            bad = os.path.join(temp_root, "bad_" + mutation)
            shutil.copytree(out, bad)
            applied = run([python, os.path.join("examples", "negative", "make_bad_case.py"),
                           "--dir", bad, "--mutation", mutation], cwd=PACKAGE)
            if applied.returncode != 0:
                suite.fail("mutation %s applied" % mutation, applied.stderr.strip()[:300])
                continue
            rejected = run([python, os.path.join(PACKAGE, "scripts", "check_analysis.py"),
                            "--input", input_dir, "--work", work, "--output", bad, "--quiet"], cwd=PACKAGE)
            suite.check("negative %-22s rejected by check (exit 1)" % mutation,
                        rejected.returncode == 1, "exit=%d" % rejected.returncode)
            if mutation == "missing_figure":
                refused = run([python, os.path.join(PACKAGE, "scripts", "assemble_result.py"),
                               "--input", input_dir, "--work", work, "--output", bad, "--quiet"],
                              cwd=PACKAGE)
                suite.check("negative %-22s refused by assemble (exit 1)" % mutation,
                            refused.returncode == 1, "exit=%d" % refused.returncode)

        # ------------------------------------------------------------------
        # 5. package limits
        # ------------------------------------------------------------------
        files = []
        for root, dirnames, filenames in os.walk(PACKAGE):
            dirnames[:] = [name for name in dirnames
                           if name not in ("__pycache__", ".git", "_run", ".pytest_cache")]
            for name in filenames:
                if name.endswith((".pyc", ".pyo")):
                    continue
                path = os.path.join(root, name)
                files.append((os.path.relpath(path, PACKAGE), os.path.getsize(path)))
        files.sort()
        total = sum(size for _, size in files)
        biggest = max(files, key=lambda item: item[1])
        suite.check("file count <= 50", len(files) <= 50, "%d files" % len(files))
        suite.check("single file <= 500 KB", biggest[1] <= 500 * 1024,
                    "%s = %d bytes" % (biggest[0], biggest[1]))
        suite.check("total size <= 2 MB", total <= 2 * 1024 * 1024, "%d bytes" % total)
        binary = [name for name, _ in files if os.path.splitext(name)[1].lower() not in TEXT_EXTENSIONS]
        suite.check("no unexpected binary files", not binary, repr(binary[:5]))
        absolute_paths = []
        for name, _ in files:
            if not name.endswith((".py", ".md", ".json", ".txt", ".csv", ".svg")):
                continue
            full = os.path.join(PACKAGE, name)
            if name.startswith(os.path.join("examples", "example_min", "input")):
                continue
            with open(full, encoding="utf-8", errors="replace") as handle:
                for number, line in enumerate(handle, 1):
                    if ("C:\\Users\\" in line) or ("/home/" in line and "--input" not in line):
                        absolute_paths.append("%s:%d" % (name, number))
        suite.check("no local absolute paths in the package", not absolute_paths,
                    repr(absolute_paths[:5]))

        print("-" * 72)
        print("files=%d  total=%d bytes  biggest=%s (%d bytes)"
              % (len(files), total, biggest[0], biggest[1]))
        for name, size in files:
            print("  %7d  %s" % (size, name))
        print("-" * 72)
        if suite.failures:
            print("SELFTEST FAIL: %d failing checks" % len(suite.failures), file=sys.stderr)
            return 1
        print("SELFTEST PASS")
        return 0
    finally:
        if args.keep:
            print("kept: %s" % temp_root)
        else:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
