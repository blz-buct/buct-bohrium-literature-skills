#!/usr/bin/env python3
"""Generate the seeded example datasets (illustrative only, NOT a formal case).

sample-data.csv deliberately contains the seven failure modes: missing values
(several token spellings), one exact duplicate row, flagged outliers, a
skewed biomarker (forces the rank-based path), a categorical outcome, and a
unit-bearing column name. sample-paired.csv is a long-format pre/post table.
Re-running this script with the same seed reproduces both files byte-for-byte.
"""
import csv
import random

rng = random.Random(20261211)
rows = []
for i in range(1, 181):
    arm = ["control", "low_dose", "high_dose"][(i - 1) // 60]
    age = round(rng.gauss(52, 9))
    sex = rng.choice(["F", "M"])
    # skewed biomarker (lognormal); high dose shifts it down
    shift = {"control": 0.0, "low_dose": -0.18, "high_dose": -0.42}[arm]
    biomarker = round(rng.lognormvariate(2.6 + shift, 0.55), 2)
    # roughly normal score; dose-response
    score = round(rng.gauss(50 + {"control": 0, "low_dose": 3, "high_dose": 6.5}[arm], 8), 1)
    responder = "yes" if rng.random() < {"control": 0.32, "low_dose": 0.45,
                                         "high_dose": 0.58}[arm] else "no"
    rows.append({"subject_id": f"S{i:03d}", "arm": arm, "age_years": age, "sex": sex,
                 "biomarker_mg": biomarker, "score": score, "responder": responder})
# inject documented defects
rows[7]["biomarker_mg"] = ""          # missing (empty)
rows[23]["score"] = "NA"              # missing (token)
rows[41]["biomarker_mg"] = "n/a"      # missing (token)
rows[55]["score"] = 148.0             # outlier (flag, do not delete)
rows[101]["biomarker_mg"] = 96.4      # outlier (flag, do not delete)
rows.append(dict(rows[10]))           # exact duplicate row
rng.shuffle(rows)
with open("sample-data.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

paired = []
for i in range(1, 41):
    base = rng.gauss(120, 10)
    paired.append({"subject_id": f"P{i:02d}", "timepoint": "baseline",
                   "sbp_mmhg": round(base, 1)})
    paired.append({"subject_id": f"P{i:02d}", "timepoint": "week8",
                   "sbp_mmhg": round(base - rng.gauss(6, 5), 1)})
paired = paired[:-1]  # P40 has no week8 row: incomplete pair, must be counted
with open("sample-paired.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["subject_id", "timepoint", "sbp_mmhg"])
    w.writeheader()
    w.writerows(paired)
print("wrote sample-data.csv (181 rows incl. 1 exact duplicate) and "
      "sample-paired.csv (79 rows, 1 incomplete pair)")
