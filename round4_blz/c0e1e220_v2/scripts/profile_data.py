#!/usr/bin/env python3
"""profile_data.py — Step 1: profile a dataset and emit an auditable cleaned copy.

Usage:
  python3 profile_data.py --data input.csv --out-dir /app/work \
      [--table NAME] [--id-column ID] [--dedupe exact|none] [--dictionary dict.json]

Outputs in --out-dir:
  profile.json   source fingerprint, per-column kinds/missing/coercion,
                 duplicate groups, outlier flags, data-dictionary gaps
  cleaned.csv    cleaned table (exact duplicates removed iff --dedupe exact,
                 missing kept as empty, numbers normalized); every change is
                 itemized in cleaning_log.json — nothing is silently altered
  cleaning_log.json  row-level record of removals/coercions with reasons

Outliers are FLAGGED in profile.json, never removed here: removal is an
analysis decision that must be justified per question (see SKILL.md).
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio
import statlib


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True, help="CSV/TSV/JSON/SQLite input path")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--table", default=None, help="SQLite table name")
    ap.add_argument("--id-column", default=None, help="row identifier column, if any")
    ap.add_argument("--dedupe", choices=["exact", "none"], default="exact",
                    help="remove exact duplicate rows (logged) or keep all")
    ap.add_argument("--dictionary", default=None,
                    help="optional data-dictionary JSON {column: {unit, meaning, ...}}")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    columns, rows, info = dataio.load_table(args.data, table=args.table)
    dictionary = {}
    if args.dictionary:
        with open(args.dictionary, encoding="utf-8") as f:
            dictionary = json.load(f)

    profiles = [dataio.column_profile(rows, c) for c in columns]
    dup_groups, n_dup_extra = dataio.find_duplicates(rows, columns)
    id_dup = None
    if args.id_column and args.id_column in columns:
        g, extra = dataio.find_duplicates(rows, columns, key_columns=[args.id_column])
        id_dup = {"id_column": args.id_column, "duplicate_id_groups": g[:20],
                  "n_rows_with_repeated_id_beyond_first": extra}

    # outlier flags per numeric column (flag only)
    outlier_flags = {}
    for prof in profiles:
        if prof["inferred_kind"].startswith("numeric"):
            vals, ids = [], []
            for i, r in enumerate(rows):
                v, status = dataio.coerce_number(r.get(prof["column"]))
                if status == "ok":
                    vals.append(v)
                    ids.append(r.get(args.id_column) if args.id_column else i)
            flags = statlib.outliers(vals, ids=ids)
            if flags:
                outlier_flags[prof["column"]] = {
                    "n_flagged": len(flags), "pct_of_nonmissing":
                        round(100 * len(flags) / len(vals), 3) if vals else None,
                    "flags_sample": flags[:20],
                    "policy": "flagged only; retained in cleaned.csv; sensitivity "
                              "analysis with/without is required before any exclusion"}

    dict_gaps = [c for c in columns if c not in dictionary]
    warnings = []
    for prof in profiles:
        if prof["missing_pct"] and prof["missing_pct"] > 20:
            warnings.append(f"column '{prof['column']}': {prof['missing_pct']}% missing "
                            "(>20%) — investigate mechanism (MCAR/MAR/MNAR) before "
                            "complete-case analysis; report n per analysis")
        if prof["n_coercion_failed"] and prof["n_numeric_coercible"] > 0:
            warnings.append(f"column '{prof['column']}': {prof['n_coercion_failed']} "
                            "non-missing values failed numeric coercion (see sample); "
                            "they are treated as missing for numeric analysis, listed, "
                            "never read as 0")
        if prof["unit_hint_from_name"] and prof["column"] not in dictionary:
            warnings.append(f"column '{prof['column']}': unit hint "
                            f"'{prof['unit_hint_from_name']}' from name only — confirm "
                            "unit with data dictionary before reporting magnitudes")
    if n_dup_extra:
        warnings.append(f"{n_dup_extra} exact duplicate row(s) beyond first occurrence "
                        f"in {len(dup_groups)} group(s)")

    profile = {"source": info, "columns": columns, "column_profiles": profiles,
               "duplicates": {"exact_duplicate_groups": dup_groups[:50],
                              "n_duplicate_rows_beyond_first": n_dup_extra,
                              "dedupe_policy": args.dedupe},
               "id_duplicates": id_dup, "outlier_flags": outlier_flags,
               "data_dictionary_provided_for": sorted(dictionary.keys()),
               "data_dictionary_missing_for": dict_gaps,
               "warnings": warnings}
    with open(os.path.join(args.out_dir, "profile.json"), "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)

    # cleaned copy with itemized log
    keep_idx, removed, coercion_log = [], [], []
    seen_keys = {}
    for i, r in enumerate(rows):
        key = tuple("" if dataio.is_missing(r.get(c)) else str(r.get(c)).strip()
                    for c in columns)
        if args.dedupe == "exact" and key in seen_keys:
            removed.append({"row_index": i, "reason": "exact_duplicate_of_row",
                            "duplicate_of": seen_keys[key]})
            continue
        seen_keys[key] = i
        keep_idx.append(i)
    with open(os.path.join(args.out_dir, "cleaned.csv"), "w", newline="",
              encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for i in keep_idx:
            out_row = []
            for c in columns:
                raw = rows[i].get(c)
                if dataio.is_missing(raw):
                    out_row.append("")
                    continue
                prof = next(p for p in profiles if p["column"] == c)
                if prof["inferred_kind"].startswith("numeric"):
                    val, status = dataio.coerce_number(raw)
                    if status == "ok":
                        if str(raw).strip() != repr(val) and str(raw).strip() != str(val):
                            coercion_log.append({"row_index": i, "column": c,
                                                 "raw": str(raw), "cleaned": val})
                        out_row.append(repr(val))
                    else:
                        coercion_log.append({"row_index": i, "column": c, "raw": str(raw),
                                             "cleaned": "", "reason": "coercion_failed -> missing"})
                        out_row.append("")
                else:
                    out_row.append(str(raw).strip())
            w.writerow(out_row)
    cleaning_log = {"n_rows_in": len(rows), "n_rows_out": len(keep_idx),
                    "removed_rows": removed, "n_removed": len(removed),
                    "coercions_sample": coercion_log[:100],
                    "n_coercions": len(coercion_log),
                    "missing_policy": "missing kept as empty; never imputed or zero-filled "
                                      "by this script",
                    "outlier_policy": "flagged in profile.json, retained in cleaned.csv"}
    with open(os.path.join(args.out_dir, "cleaning_log.json"), "w", encoding="utf-8") as f:
        json.dump(cleaning_log, f, ensure_ascii=False, indent=2)

    print(f"profiled {info['n_rows_raw']} rows x {len(columns)} cols -> "
          f"{args.out_dir}/profile.json; cleaned {len(keep_idx)} rows "
          f"({len(removed)} duplicates removed); {len(warnings)} warning(s)")
    for w_ in warnings:
        print("  WARNING:", w_)
    return 0


if __name__ == "__main__":
    sys.exit(main())
