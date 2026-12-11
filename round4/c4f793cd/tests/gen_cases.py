#!/usr/bin/env python3
"""Generate three self-test cases for make_plot.py under tests/."""
import csv
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))


def write_case(name: str, rows: list[dict], design: dict) -> None:
    d = os.path.join(HERE, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "raw.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(d, "design.json"), "w", encoding="utf-8") as f:
        json.dump(design, f, ensure_ascii=False, indent=2)


def main() -> None:
    rng = random.Random(7)

    # 1) linear + SD: 2 groups x 3 individuals x 2 technical replicates
    rows = []
    for gi, g in enumerate(["control", "treated"]):
        base = [10.0, 11.0, 12.0][gi % 2:] * 3
        for ii in range(3):
            ind = f"{g}-{ii+1}"
            mu = 10.0 + 2 * gi + ii
            for r in range(2):
                rows.append({"group": g, "individual": ind, "technical_replicate": r + 1,
                             "value": round(mu + rng.uniform(-0.3, 0.3), 3)})
    write_case("linear_sd", rows, {
        "case_id": "linear_sd",
        "groups": ["control", "treated"],
        "individual_id": "individual",
        "technical_replicate_id": "technical_replicate",
        "paired": False,
        "error_bar": "sd",
        "scale": "linear",
    })

    # 2) log + SEM: measurements are 10^x so geometric mean matters
    rows = []
    for gi, g in enumerate(["ctrl", "exp"]):
        for ii in range(3):
            ind = f"{g}{ii+1}"
            log_mu = 1.0 + 0.3 * gi + 0.1 * ii
            for r in range(2):
                rows.append({"condition": g, "subject": ind, "replicate_id": r + 1,
                             "concentration": round(10 ** (log_mu + rng.uniform(-0.04, 0.04)), 4)})
    write_case("log_sem", rows, {
        "case_id": "log_sem",
        "conditions": ["ctrl", "exp"],
        "subject_id": "subject",
        "replicate_id": "replicate_id",
        "paired": False,
        "error_bar": "sem",
        "scale": "log",
    })

    # 3) paired + drop: 2 conditions x 4 individuals, one individual misses a condition
    rows = []
    for ii in range(4):
        for g in ["before", "after"]:
            if ii == 3 and g == "after":
                continue  # drop this individual entirely
            ind = f"p{ii+1}"
            mu = 5 + ii + (1.5 if g == "after" else 0)
            for r in range(2):
                rows.append({"group": g, "individual": ind, "technical_replicate": r + 1,
                             "value": round(mu + rng.uniform(-0.2, 0.2), 3)})
    write_case("paired_drop", rows, {
        "case_id": "paired_drop",
        "groups": ["before", "after"],
        "individual_id": "individual",
        "technical_replicate_id": "technical_replicate",
        "paired": True,
        "error_bar": "sem",
        "scale": "linear",
    })
    print("generated 3 cases under", HERE)


if __name__ == "__main__":
    main()
