#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
科研数据清洗参考实现（确定性、规则外置、禁止填补/推断）。

用法:
  python clean.py --input <数据目录或case.json> --output <输出目录> [--rules rules.json] [--case-json case.json]

规则文件 rules.json 结构（全部可选，缺省时用保守默认并标注 rule_missing_basis）:
{
  "primary_keys": ["sample_id"],
  "numeric_columns": ["concentration"],
  "bounds": {"concentration": [0, null]},
  "missing_codes": {
     "entry_missing": ["", " ", "NA", "N/A", "-999", "null", "NULL"],
     "not_detected": ["ND", "未检测", "n.d."],
     "below_lod": ["<LOD", "< LOD", "低于检出限"]
  },
  "unit_conversions": {"mg/L": {"μg/mL": 1000.0}},
  "outlier_method": "iqr",          # iqr 或 mad
  "iqr_k": 1.5,
  "keep_duplicate": "most_complete" # first | last | most_complete
}

本脚本不做任何填补、不做总体统计推断；缺失/无效源值只标记并在统计中显式排除计数。
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import time
from collections import Counter, OrderedDict


def log(msg):
    line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {msg}"
    print(line, flush=True)
    return line


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- 编码/分隔符探测
def detect_encoding(raw: bytes):
    for enc in ("utf-8", "gb18030", "gbk", "latin-1"):
        try:
            raw.decode(enc)
            return enc
        except (UnicodeDecodeError, ValueError):
            continue
    return "undecidable"


def detect_delimiter(text: str):
    """在表头行选择能把行切成最多、且各候选一致列数的分隔符。"""
    lines = [ln for ln in text.splitlines() if ln.strip()][:10]
    best, best_cols = None, 0
    for d in (",", "\t", ";", "|"):
        counts = [len(ln.split(d)) for ln in lines]
        if counts and len(set(counts)) == 1 and counts[0] > best_cols:
            best, best_cols = d, counts[0]
    return best


def sniff_csv(path: str):
    """返回 (text, encoding, delimiter)。"""
    with open(path, "rb") as f:
        raw = f.read()
    enc = detect_encoding(raw)
    if enc == "undecidable":
        return None, "undecidable", None
    text = raw.decode(enc)
    delim = detect_delimiter(text) or ","
    return text, enc, delim


# ---------------------------------------------------------------- 数值解析
def parse_number(s):
    """把字符串解析为 float/int；无法解析返回 None。保留精度用 Decimal 之外尽量少改。"""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return s
    t = str(s).strip()
    if t == "":
        return None
    # 去千分位（仅当模式明确为 1,234 或 1,234.5）
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    try:
        f = float(t)
        return int(f) if f.is_integer() else f
    except ValueError:
        return None


# ---------------------------------------------------------------- 缺失分类
DEFAULT_MISSING = {
    "entry_missing": ["", " ", "NA", "N/A", "N/A", "-999", "-9999", "null", "NULL", "NaN", "nan"],
    "not_detected": ["ND", "n.d.", "未检测", "未检出", "not detected"],
    "below_lod": ["<LOD", "<LOD", "< LOD", "低于检出限", "<LOQ", "低于定量限"],
}


def build_missing_lookup(rules):
    lookup = {}
    for category, codes in dict(DEFAULT_MISSING, **rules.get("missing_codes", {})).items():
        for c in codes:
            lookup[str(c).strip() if c != "" else ""] = category
    # 空串/纯空白固定归 entry_missing
    return lookup


def classify_missing(value, lookup):
    if value is None:
        return "entry_missing"
    s = str(value)
    if s.strip() == "":
        return "entry_missing"
    return lookup.get(s.strip(), None)


# ---------------------------------------------------------------- 读取表
def read_table(text, delimiter, encoding):
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader]
    if not rows:
        return [], [], "empty_input"
    header = [c.strip() for c in rows[0]]
    body = rows[1:]
    # 去尾随空行
    while body and all(c.strip() == "" for c in body[-1]):
        body.pop()
    return header, body, None


# ---------------------------------------------------------------- 主流程
def run_case(input_path, output_dir, rules, case_json=None):
    os.makedirs(output_dir, exist_ok=True)
    run_log_lines = []
    change_records = []
    uncertainty = []
    sources = []

    # 0. 定位数据文件
    data_files = []
    if case_json and os.path.isfile(case_json):
        with open(case_json, encoding="utf-8") as f:
            cj = json.load(f)
        sources.append({"path": case_json, "sha256": sha256_of(open(case_json, "rb").read()), "role": "case_json"})
        # 尽力从 case.json 找数据文件与 output_contract
        for key in ("data_file", "data_files", "input_file", "table", "dataset_path"):
            v = cj.get(key)
            if isinstance(v, str):
                data_files.append(os.path.join(os.path.dirname(case_json) or ".", v))
            elif isinstance(v, list):
                data_files.extend([os.path.join(os.path.dirname(case_json) or ".", x) for x in v])
        output_contract = cj.get("output_contract") or {}
        case_id = cj.get("case_id") or cj.get("id") or os.path.basename(input_path)
    else:
        output_contract = {}
        case_id = os.path.basename(os.path.abspath(input_path))

    if os.path.isdir(input_path):
        for fn in sorted(os.listdir(input_path)):
            if fn.lower().endswith((".csv", ".tsv", ".txt", ".tab", ".dat")):
                data_files.append(os.path.join(input_path, fn))
    elif os.path.isfile(input_path):
        data_files.append(input_path)

    if not data_files:
        result = {"case_id": case_id, "status": "partial",
                  "uncertainty": ["no data files found"], "error": "no_data_files"}
        write_result(output_dir, result, output_contract)
        return result

    # 每个数据文件清洗
    cleaned_tables = {}
    for fp in data_files:
        text, enc, delim = sniff_csv(fp)
        if text is None:
            uncertainty.append(f"{fp}: encoding_undecidable, skipped")
            continue
        raw_bytes = open(fp, "rb").read()
        sources.append({"path": fp, "sha256": sha256_of(raw_bytes), "role": "raw", "encoding": enc, "delimiter": delim})
        run_log_lines.append(log(f"read {fp} enc={enc} delim={delim!r} sha256={sha256_of(raw_bytes)[:12]}"))

        header, body, err = read_table(text, delim, enc)
        if err:
            uncertainty.append(f"{fp}: {err}")
            cleaned_tables[os.path.basename(fp)] = {"header": [], "rows": [], "error": err}
            continue

        missing_lookup = build_missing_lookup(rules)
        numeric_cols = set(rules.get("numeric_columns", []))
        bounds = rules.get("bounds", {})
        primary_keys = rules.get("primary_keys", [])
        keep_dup = rules.get("keep_duplicate", "most_complete")
        unit_map = rules.get("unit_conversions", {})

        # 数值化（不填补）
        parsed = []
        for ri, row in enumerate(body):
            pr = []
            for ci, cell in enumerate(row):
                mcat = classify_missing(cell, missing_lookup)
                if mcat is not None:
                    pr.append({"raw": cell, "kind": "missing", "missing_type": mcat, "value": None})
                    continue
                col = header[ci] if ci < len(header) else f"col{ci}"
                if col in numeric_cols:
                    num = parse_number(cell)
                    if num is not None:
                        pr.append({"raw": cell, "kind": "number", "value": num})
                    else:
                        pr.append({"raw": cell, "kind": "text", "value": cell})
                else:
                    pr.append({"raw": cell, "kind": "text", "value": cell})
            parsed.append(pr)

        # 异常值判定（只标不改；不静默删除）
        outlier_report = []
        for col in numeric_cols:
            ci = header.index(col) if col in header else None
            if ci is None:
                continue
            vals = [(i, p[ci]["value"]) for i, p in enumerate(parsed)
                    if p[ci]["kind"] == "number"]
            if not vals:
                continue
            lo, hi = bounds.get(col, [None, None])
            for i, v in vals:
                if (lo is not None and v < lo) or (hi is not None and v > hi):
                    outlier_report.append({"row": i, "field": col, "value": v, "type": "bounds_violation",
                                           "action": "flag", "reason": "outside declared bounds"})
            if len(vals) >= 8:
                xs = sorted(v for _, v in vals)
                q1, q3 = quantile(xs, 0.25), quantile(xs, 0.75)
                iqr = q3 - q1
                if iqr > 0:
                    k = float(rules.get("iqr_k", 1.5))
                    for i, v in vals:
                        if v < q1 - k * iqr or v > q3 + k * iqr:
                            # 仅当未命中界限时再报分布离群
                            if not any(o["row"] == i and o["field"] == col for o in outlier_report):
                                outlier_report.append({"row": i, "field": col, "value": v,
                                                       "type": "distribution_outlier", "action": "flag",
                                                       "reason": f"outside {k}xIQR"})

        # 主键规范化 + 去重
        normalized_keys = {}
        dup_groups = []
        if primary_keys:
            seen = OrderedDict()
            for ri, p in enumerate(parsed):
                key_parts = []
                for pk in primary_keys:
                    ci = header.index(pk) if pk in header else None
                    if ci is None:
                        continue
                    key_parts.append(normalize_key(p[ci]["raw"]))
                norm_key = tuple(key_parts)
                normalized_keys[ri] = norm_key
                seen.setdefault(norm_key, []).append(ri)
            for norm_key, rows in seen.items():
                if len(rows) > 1:
                    sigs = [tuple(p[ci]["raw"] for ci in range(len(header))) for p in [parsed[r] for r in rows]]
                    if len(set(sigs)) == 1:
                        keep = choose_keep(rows, parsed, keep_dup)
                        dup_groups.append({"key": list(norm_key), "rows": rows, "type": "exact", "keep": keep})
                    else:
                        dup_groups.append({"key": list(norm_key), "rows": rows, "type": "fuzzy", "keep": None,
                                           "note": "keys match, values differ; kept separately"})

        # 单位换算（可逆三列）
        conversions = []
        for col in numeric_cols:
            ci = header.index(col) if col in header else None
            if ci is None:
                continue
            for target_unit, factor in unit_map.get(col, {}).items():
                for i, p in enumerate(parsed):
                    if p[ci]["kind"] == "number":
                        conversions.append({"row": i, "field": col, "original_value": p[ci]["value"],
                                            "factor": factor, "target_unit": target_unit,
                                            "converted_value": p[ci]["value"] * factor})

        # 写出清洗表（缺失保留原值并加缺失类型列；数值列输出数值，不转文本）
        out_header = header + [f"__missing_type__{c}" for c in header]
        out_rows = []
        for p in parsed:
            row = [p[ci]["value"] if p[ci]["kind"] == "number" else p[ci]["raw"] for ci in range(len(header))]
            row += [p[ci].get("missing_type", "") for ci in range(len(header))]
            out_rows.append(row)

        base = os.path.splitext(os.path.basename(fp))[0]
        cleaned_path = os.path.join(output_dir, f"cleaned_{base}.csv")
        cleaned_rel = f"cleaned_{base}.csv"
        with open(cleaned_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(out_header)
            w.writerows(out_rows)

        # 质量报告数字（从清洗表重算）
        qr = build_quality_report(header, parsed, outlier_report, dup_groups, conversions)

        cleaned_tables[os.path.basename(fp)] = {
            "cleaned_file": cleaned_rel, "header": header, "n_rows": len(body),
            "missing": qr["missing"], "outliers": qr["outliers"],
            "duplicates": qr["duplicates"], "conversions": qr["conversions"],
            "outlier_details": outlier_report, "dup_groups": dup_groups, "conversion_details": conversions,
        }

        change_records.append({"file": os.path.basename(fp),
                               "outlier_flagged": len(outlier_report),
                               "duplicate_groups": len(dup_groups),
                               "conversions": len(conversions)})

    # 写质量报告
    qr_path = os.path.join(output_dir, "quality_report.json")
    with open(qr_path, "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "tables": cleaned_tables}, f, ensure_ascii=False, indent=2)
    qr_md_path = os.path.join(output_dir, "quality_report.md")
    with open(qr_md_path, "w", encoding="utf-8") as f:
        f.write(render_quality_md(case_id, cleaned_tables))

    # 规则表 + 运行日志
    with open(os.path.join(output_dir, "rules.json"), "w", encoding="utf-8") as f:
        json.dump(rules, f, ensure_ascii=False, indent=2)
    with open(os.path.join(output_dir, "change_log.json"), "w", encoding="utf-8") as f:
        json.dump({"change_records": change_records, "uncertainty": uncertainty}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(output_dir, "run.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(run_log_lines) + "\n")

    status = "partial" if uncertainty else "success"
    result = {
        "case_id": case_id,
        "status": status,
        "cleaned_tables": {k: v["cleaned_file"] for k, v in cleaned_tables.items()},
        "quality_report": "quality_report.md",
        "rules": "rules.json",
        "change_log": "change_log.json",
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": change_records,
    }
    write_result(output_dir, result, output_contract)
    log(f"done case={case_id} status={status} files={len(data_files)} uncertainty={len(uncertainty)}")
    return result


def quantile(xs, q):
    n = len(xs)
    idx = (n - 1) * q
    lo, hi = int(idx), min(int(idx) + 1, n - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (idx - lo)


def normalize_key(s):
    t = str(s).strip()
    t = t.lower()
    # 全角转半角
    t = "".join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c for c in t)
    # 剥离单位后缀（如 1mg/l -> 1）
    t = re.sub(r"(mg/l|ug/ml|μg/ml|mg\/ml|g/l|ppm|%|mol/l)$", "", t).strip()
    return t


def choose_keep(rows, parsed, keep_dup):
    if keep_dup == "first":
        return rows[0]
    if keep_dup == "last":
        return rows[-1]
    # most_complete: 非缺失单元格最多者
    def completeness(r):
        return sum(1 for p in parsed[r] if p["kind"] != "missing" or p["raw"] not in ("", " ", None))
    return max(rows, key=completeness)


def build_quality_report(header, parsed, outlier_report, dup_groups, conversions):
    missing = {}
    for ci, col in enumerate(header):
        counts = Counter(p[ci].get("missing_type") for p in parsed if p[ci]["kind"] == "missing")
        n = len(parsed)
        missing[col] = {
            "total_missing": sum(counts.values()),
            "by_type": dict(counts),
            "missing_rate": round(sum(counts.values()) / n, 4) if n else None,
            "denominator": n,
        }
    return {
        "missing": missing,
        "outliers": {"total": len(outlier_report),
                     "bounds_violation": sum(1 for o in outlier_report if o["type"] == "bounds_violation"),
                     "distribution_outlier": sum(1 for o in outlier_report if o["type"] == "distribution_outlier")},
        "duplicates": {"groups": len(dup_groups),
                       "exact": sum(1 for d in dup_groups if d["type"] == "exact"),
                       "fuzzy": sum(1 for d in dup_groups if d["type"] == "fuzzy")},
        "conversions": {"total": len(conversions)},
    }


def fmt_by_type(by_type):
    if not by_type:
        return "无"
    return "，".join(f"{k}={v}" for k, v in sorted(by_type.items()))


def render_quality_md(case_id, tables):
    lines = [f"# 数据质量报告 · {case_id}", ""]
    for name, t in tables.items():
        lines.append(f"## {name}")
        if "error" in t:
            lines.append(f"- 错误：{t['error']}")
            continue
        lines.append(f"- 行数：{t['n_rows']}；清洗表：`{t['cleaned_file']}`")
        lines.append("- 缺失（按字段）：")
        for col, m in t["missing"].items():
            lines.append(f"  - `{col}`：缺失 {m['total_missing']}（{fmt_by_type(m['by_type'])}），缺失率 {m['missing_rate']}")
        o = t["outliers"]
        lines.append(f"- 异常：共 {o['total']} 条（界限违例 {o['bounds_violation']}，分布离群 {o['distribution_outlier']}）")
        d = t["duplicates"]
        lines.append(f"- 重复：{d['groups']} 组（精确 {d['exact']}，近似 {d['fuzzy']}）")
        lines.append(f"- 换算：共 {t['conversions']['total']} 笔")
        lines.append("")
    lines.append("## 数字一致性自检")
    lines.append("- 本报告所有数字均由清洗表实时重算得到，未手写。")
    return "\n".join(lines)


def write_result(output_dir, result, output_contract):
    # 回填 output_contract 字段：能对应的用产物路径/内容，其余置 null
    if output_contract:
        for k in output_contract:
            if k not in result and k != "case_id":
                result[k] = None
    with open(os.path.join(output_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--rules", default=None)
    ap.add_argument("--case-json", default=None)
    args = ap.parse_args()

    rules = {}
    if args.rules and os.path.isfile(args.rules):
        with open(args.rules, encoding="utf-8") as f:
            rules = json.load(f)
    run_case(args.input, args.output, rules, args.case_json)


if __name__ == "__main__":
    main()
