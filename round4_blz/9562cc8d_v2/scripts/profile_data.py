#!/usr/bin/env python3
"""Profile a dataset before plotting: types, units, missing, duplicates,
outliers. Usage:
  profile_data.py DATA.csv [--table T | --query SQL] [--out profile.json]
Supports CSV/TSV/JSON and SQLite (.db/.sqlite, read-only)."""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vizlib import read_table, profile_table


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("data")
    ap.add_argument("--table")
    ap.add_argument("--query")
    ap.add_argument("--out", default="profile.json")
    a = ap.parse_args()
    cols, rows = read_table(a.data, table=a.table, query=a.query)
    prof = {"source": os.path.basename(a.data), **profile_table(cols, rows)}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(prof, f, ensure_ascii=False, indent=2)
    print(f"{a.data}: {prof['n_rows']} rows x {prof['n_columns']} cols, "
          f"{prof['n_duplicate_rows']} duplicate rows -> {a.out}")
    for c, info in prof["columns"].items():
        unit = f" [{info['unit']}]" if info["unit"] else ""
        print(f"  {c}: {info['type']}{unit}, missing={info['n_missing']}, "
              f"unique={info['n_unique']}")
    for w in prof["warnings"]:
        print("  WARNING:", w)


if __name__ == "__main__":
    main()
