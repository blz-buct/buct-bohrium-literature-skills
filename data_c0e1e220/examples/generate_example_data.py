#!/usr/bin/env python3
"""Regenerate the three example datasets deterministically (stdlib only).

The CSV files shipped under examples/01_two_group/data, examples/02_paired/data
and examples/03_categorical/data are the canonical inputs. This script lets a
reviewer rebuild them byte-for-byte from fixed seeds, so the promised example
conclusions are reproducible without shipping a binary artifact.

Usage:
  python examples/generate_example_data.py            # write the CSV files
  python examples/generate_example_data.py --check    # verify they match

Exit codes: 0 ok/matched, 1 verification mismatch, 2 usage error.
"""
import argparse
import csv
import io
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _csv_bytes(header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def build_two_group():
    """30+30 exam scores: control N(66, 8), treatment N(72, 8)."""
    rng = random.Random(20240101)
    rows = []
    for i in range(1, 31):
        rows.append([i, "control", "%.1f" % rng.gauss(66.0, 8.0)])
    for i in range(31, 61):
        rows.append([i, "treatment", "%.1f" % rng.gauss(72.0, 8.0)])
    return (["participant_id", "group", "score"], rows)


def build_paired():
    """24 participants measured before/after; true mean change +5, SD 3.5."""
    rng = random.Random(20240102)
    rows = []
    for i in range(1, 25):
        pre = round(rng.gauss(62.0, 7.0), 1)
        post = round(pre + rng.gauss(5.0, 3.5), 1)
        cohort = "A" if i % 2 else "B"
        rows.append([i, "%.1f" % pre, "%.1f" % post, cohort])
    return (["participant_id", "pre_score", "post_score", "cohort"], rows)


def build_categorical():
    """2x2 arm x outcome with two unusable outcome cells and two missing ages."""
    # Fixed integers keep the contingency table independent of RNG behaviour.
    rows = []
    pid = 1
    outcome_control = ["success"] * 42 + ["failure"] * 78 + [""]
    for i, outcome in enumerate(outcome_control):
        age = "" if i in (7, 88) else str(18 + (i * 7) % 45)
        rows.append([pid, "control", outcome, age])
        pid += 1
    outcome_treatment = ["success"] * 66 + ["failure"] * 54 + [""]
    for i, outcome in enumerate(outcome_treatment):
        age = "" if i in (3, 101) else str(18 + (i * 5) % 45)
        rows.append([pid, "treatment", outcome, age])
        pid += 1
    return (["participant_id", "arm", "outcome", "age"], rows)


EXAMPLES = {
    "01_two_group": ("data/measurements.csv", build_two_group),
    "02_paired": ("data/pre_post.csv", build_paired),
    "03_categorical": ("data/outcomes.csv", build_categorical),
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true",
                        help="only verify that shipped CSV files match the generator")
    parser.add_argument("--examples-dir", default=HERE,
                        help="examples/ directory to write or verify (default: script dir)")
    args = parser.parse_args(argv)
    failures = []
    for name, (rel, fn) in sorted(EXAMPLES.items()):
        header, rows = fn()
        payload = _csv_bytes(header, rows)
        path = os.path.join(args.examples_dir, name, rel)
        if args.check:
            try:
                with open(path, "rb") as fh:
                    existing = fh.read()
            except OSError as exc:
                failures.append("%s: %s" % (path, exc))
                continue
            if existing != payload:
                failures.append("%s: content differs from generator output" % path)
            else:
                print("ok   %s (%d bytes, %d rows)" % (path, len(payload), len(rows)))
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(payload)
            print("wrote %s (%d bytes, %d rows)" % (path, len(payload), len(rows)))
    if args.check and failures:
        for f in failures:
            print("FAIL " + f, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
