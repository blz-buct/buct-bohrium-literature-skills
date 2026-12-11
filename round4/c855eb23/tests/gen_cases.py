#!/usr/bin/env python3
"""Generate three self-test cases for plot_cycles.py under tests/."""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def write_case(name: str, rows: list[dict], cfg: dict) -> None:
    d = os.path.join(HERE, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "data.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def main() -> None:
    # 1) mAh + active mass 2 mg -> specific capacity = mAh / 0.002 g
    rows = []
    for c in range(1, 6):
        q = 0.50 * (1 - 0.01 * (c - 1))  # mAh, slow fade
        rows.append({"cycle": c, "step": "charge", "capacity_mah": round(q * 1.02, 5)})
        rows.append({"cycle": c, "step": "discharge", "capacity_mah": round(q, 5)})
    write_case("mAh_mass", rows, {
        "case_id": "mAh_mass",
        "active_mass": 2.0, "mass_unit": "mg",
        "capacity_unit": "mAh",
        "target_cycles": 5, "retention_baseline": 1,
        "capacity_type": "discharge",
        "coulombic_efficiency": "discharge_over_charge",
        "figure_width_inches": 6.0,
    })

    # 2) explicit charge/discharge columns already in mAh/g
    rows = []
    for c in range(1, 6):
        qd = 300 * (1 - 0.005 * (c - 1))
        rows.append({"cycle_no": c, "charge_capacity": round(qd * 1.01, 2),
                     "discharge_capacity": round(qd, 2)})
    write_case("mah_g", rows, {
        "case_id": "mah_g",
        "capacity_unit": "mAh/g",
        "target_cycles": 4, "retention_baseline": 1,
        "capacity_type": "discharge",
    })

    # 3) missing discharge capacity at cycle 3
    rows = []
    for c in range(1, 6):
        q = 120 * (1 - 0.02 * (c - 1))
        rows.append({"cycle": c, "step": "charge", "capacity_mah": round(q * 1.01, 4)})
        if c != 3:
            rows.append({"cycle": c, "step": "discharge", "capacity_mah": round(q, 4)})
    write_case("missing", rows, {
        "case_id": "missing",
        "capacity_unit": "mAh/g",
        "target_cycles": 5, "retention_baseline": 1,
        "capacity_type": "discharge",
    })
    print("generated 3 cases under", HERE)


if __name__ == "__main__":
    main()
