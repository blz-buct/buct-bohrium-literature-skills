#!/usr/bin/env python3
"""Self-test for the data-cleaning skill package.

Runs both bundled examples end to end (explore -> clean -> check ->
assemble_result -> check) and then injects deliberate errors into copies of the
cleaned output to prove that check.py actually fails when it should.

Usage:
    python scripts/selftest.py [--keep] [--examples examples]

Exit code 0 only when every positive and negative assertion passes.
"""

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = HERE
PIPELINE = ("explore", "clean", "check", "assemble_result", "check")


def run(script, input_dir, work_dir, output_dir):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [sys.executable, os.path.join(SCRIPTS, script + ".py"),
           "--input", input_dir, "--work", work_dir, "--output", output_dir]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    return proc.returncode, proc.stdout, proc.stderr


def run_pipeline(input_dir, root):
    work = os.path.join(root, "work")
    out = os.path.join(root, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    results = {}
    for script in PIPELINE:
        rc, stdout, stderr = run(script, input_dir, work, out)
        results[script] = rc
        if rc != 0:
            raise AssertionError("%s exited %d\nSTDOUT:\n%s\nSTDERR:\n%s" % (
                script, rc, stdout[-4000:], stderr[-4000:]))
    return out, work, results


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_csv(path, headers, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def fail(message):
    print("FAIL  " + message)
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the packaged self-tests.")
    parser.add_argument("--examples", default=os.path.join(ROOT, "examples"))
    parser.add_argument("--keep", action="store_true", help="keep temporary directories")
    args = parser.parse_args(argv)

    passed = 0
    failed = 0
    tmp = tempfile.mkdtemp(prefix="data-cleaning-selftest-")
    try:
        # ---------------- example 1: long format --------------------------------
        long_in = os.path.join(args.examples, "long")
        long_out, long_work, _ = run_pipeline(long_in, os.path.join(tmp, "long"))
        ev = read_json(os.path.join(long_out, "evidence.json"))
        cleaned = read_csv(os.path.join(long_out, "cleaned.csv"))
        result = read_json(os.path.join(long_out, "result.json"))

        checks = [
            ("long: 27 input rows accounted for", ev["counts"]["input_rows"] == 27),
            ("long: 24 cleaned + 3 quarantined", (ev["counts"]["cleaned_rows"],
                                                  ev["counts"]["quarantined_rows"]) == (24, 3)),
            ("long: cleaned.csv has 24 data rows", len(cleaned) == 24),
            ("long: status completed", result.get("status") == "completed"),
            ("long: no unfilled contract fields", result.get("unfilled_contract_fields") == []),
            ("long: result points at check evidence", bool(result.get("quality", {}).get("checks_passed"))),
            ("long: every change has rule + affected count",
             all("rule" in step and "affected_rows" in step for step in ev["steps"])),
        ]
        by_key = {(row["sample_id"], row["metric"]): row for row in cleaned}
        checks += [
            ("long: NH4-N 120 ug/L -> 0.12 mg/L", by_key[("S01", "NH4-N")]["value"] == "0.12"),
            ("long: DOC 5400 ug/L -> 5.4 mg/L", by_key[("S03", "DOC")]["value"] == "5.4"),
            ("long: TSS 1234 ug/L -> 1.23 mg/L rounded", by_key[("S04", "TSS")]["value"] == "1.23"),
            ("long: pH 7.149 rounded to 7.15", by_key[("S08", "pH")]["value"] == "7.15"),
            ("long: pH 16.2 flagged out_of_range", "out_of_range" in by_key[("S02", "pH")]["_qc_notes"]),
            ("long: ND/-999/<0.01 kept null, not imputed",
             all(by_key[key]["value"] == "" for key in [("S02", "DOC"), ("S02", "NH4-N"), ("S02", "NO3-N")])),
            ("long: duplicate rows quarantined",
             len(read_csv(os.path.join(long_out, "quarantine.csv"))) == 3),
            ("long: raw snapshot keeps original cells",
             any(row["value"].startswith("5400") for row in read_csv(os.path.join(long_out, "raw_snapshot.csv")))),
        ]
        for label, condition in checks:
            if condition:
                print("PASS  " + label)
                passed += 1
            else:
                failed += fail(label)

        # ---------------- example 2: wide format --------------------------------
        wide_in = os.path.join(args.examples, "wide")
        wide_out, wide_work, _ = run_pipeline(wide_in, os.path.join(tmp, "wide"))
        wide = read_csv(os.path.join(wide_out, "cleaned.csv"))
        wev = read_json(os.path.join(wide_out, "evidence.json"))
        wby = {row["sample_id"]: row for row in wide}
        wchecks = [
            ("wide: 8 input rows accounted for", wev["counts"]["input_rows"] == 8),
            ("wide: 7 cleaned + 1 quarantined", (len(wide), wev["counts"]["quarantined_rows"]) == (7, 1)),
            ("wide: header unit rewritten to Celsius", "temperature (C)" in wide[0]),
            ("wide: 68.5 F -> 20.28 C", wby["W01"]["temperature (C)"] == "20.28"),
            ("wide: 120 F flagged out of range, not deleted",
             "out_of_range" in wby["W05"]["_qc_notes"] and wby["W05"]["temperature (C)"] == "48.89"),
            ("wide: blank temperature stays blank", wby["W03"]["temperature (C)"] == ""),
        ]
        for label, condition in wchecks:
            if condition:
                print("PASS  " + label)
                passed += 1
            else:
                failed += fail(label)

        # ---------------- negative tests ---------------------------------------
        negatives = []
        base_headers = list(cleaned[0].keys())

        # 1. a silently dropped row breaks row accounting
        tampered = os.path.join(tmp, "neg_drop")
        shutil.copytree(long_out, tampered)
        rows = read_csv(os.path.join(tampered, "cleaned.csv"))
        write_csv(os.path.join(tampered, "cleaned.csv"), base_headers, rows[:-1])
        rc, out, _ = run("check", long_in, os.path.join(tampered, "work"), tampered)
        negatives.append(("dropped row -> row_accounting fails", rc == 1 and "row_accounting" in out))

        # 2. duplicated primary key breaks key uniqueness
        tampered = os.path.join(tmp, "neg_dup")
        shutil.copytree(long_out, tampered)
        rows = read_csv(os.path.join(tampered, "cleaned.csv"))
        dup = dict(rows[0])
        rows.append(dup)
        write_csv(os.path.join(tampered, "cleaned.csv"), base_headers, rows)
        rc, out, _ = run("check", long_in, os.path.join(tampered, "work"), tampered)
        negatives.append(("duplicate key -> key_unique fails", rc == 1 and "key_unique" in out))

        # 3. an out-of-range value without a QC flag breaks range enforcement
        tampered = os.path.join(tmp, "neg_range")
        shutil.copytree(long_out, tampered)
        rows = read_csv(os.path.join(tampered, "cleaned.csv"))
        for row in rows:
            if row["metric"] == "NH4-N":
                row["value"] = "999"
                row["_qc_status"] = "ok"
                row["_qc_notes"] = ""
                break
        write_csv(os.path.join(tampered, "cleaned.csv"), base_headers, rows)
        rc, out, _ = run("check", long_in, os.path.join(tampered, "work"), tampered)
        negatives.append(("unflagged out-of-range value -> metric_range_flagged fails",
                          rc == 1 and "metric_range_flagged" in out))

        # 4. swapped unit family breaks unit consistency
        tampered = os.path.join(tmp, "neg_unit")
        shutil.copytree(long_out, tampered)
        rows = read_csv(os.path.join(tampered, "cleaned.csv"))
        for row in rows:
            if row["metric"] == "DOC":
                row["unit"] = "mg/kg"
                break
        write_csv(os.path.join(tampered, "cleaned.csv"), base_headers, rows)
        rc, out, _ = run("check", long_in, os.path.join(tampered, "work"), tampered)
        negatives.append(("inconsistent unit family -> unit_family fails",
                          rc == 1 and "unit_family" in out))

        for label, condition in negatives:
            if condition:
                print("PASS  " + label)
                passed += 1
            else:
                failed += fail(label)

        print("\n%d passed, %d failed" % (passed, failed))
        if args.keep:
            print("temporary directory kept at " + tmp)
            tmp = None
        return 0 if failed == 0 else 1
    finally:
        if tmp and os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
