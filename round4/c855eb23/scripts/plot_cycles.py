#!/usr/bin/env python3
"""plot_cycles.py <data.csv> <config.json> <outdir>

Battery charge/discharge cycle-performance plotting.
- detects charge/discharge steps (explicit step column, or current sign, or capacity direction)
- converts capacity to specific capacity (mAh/g) using the active material mass in config
- computes per-cycle capacity, coulombic efficiency, retention vs the configured baseline
- writes figure.svg (+ figure.png preview) and result.json

Unknown columns/keys fail loudly with a report of what was seen.
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

CYCLES = ("cycle", "cycle_number", "cycle_no", "cycle_index", "loop", "n_cycle", "cycles")
STEPS = ("step", "step_type", "step_name", "mode", "state", "process", "work_step", "stage")
CAP = ("capacity", "specific_capacity", "capacity_mah", "charge_capacity", "discharge_capacity",
       "q", "value", "capacity_mah_g", "cap")
CAP_CHARGE = ("charge_capacity", "charging_capacity", "cap_charge", "q_charge")
CAP_DISCHARGE = ("discharge_capacity", "discharging_capacity", "cap_discharge", "q_discharge")
CURRENT = ("current", "current_ma", "i", "current_a")
VOLTAGE = ("voltage", "voltage_v", "v", "potential")
MASS = ("active_mass", "active_material_mass", "electrode_mass", "mass", "mass_mg", "m_active")
MASS_UNIT = ("mass_unit", "active_mass_unit", "unit_mass")
CAP_UNIT = ("capacity_unit", "unit_capacity", "cap_unit")
TARGET = ("target_cycles", "target_cycle", "cycles_target", "n_cycles", "target_n")
BASELINE = ("retention_baseline", "baseline_cycle", "retention_base", "base_cycle")
CAP_TYPE = ("capacity_type", "capacity_used", "which_capacity", "capacity_mode")
CE_DEF = ("coulombic_efficiency", "ce_definition", "ce", "ce_def")
WIDTH = ("figure_width_inches", "figure_width", "width_inches", "fig_width")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def find_key(d: dict, names: tuple[str, ...], label: str) -> str | None:
    normed = {norm(k): k for k in d}
    for n in names:
        if norm(n) in normed:
            return normed[norm(n)]
    for n in names:
        for nk, ok in normed.items():
            if n in nk:
                return ok
    print(f"[warn] config: no key for '{label}' (tried {list(names)})", file=sys.stderr)
    return None


def load_csv(path: str) -> list[dict]:
    raw = open(path, "rb").read()
    text = None
    for enc in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = (text or "").splitlines()[0] if text else ""
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    return list(csv.DictReader(text.splitlines(), delimiter=delim))


def find_col(fields: list[str], names: tuple[str, ...], label: str) -> str | None:
    normed = {norm(f): f for f in fields}
    for n in names:
        if norm(n) in normed:
            return normed[norm(n)]
    for n in names:
        for nf, of in normed.items():
            if n in nf:
                return of
    print(f"[warn] csv: no column for '{label}' (tried {list(names)})", file=sys.stderr)
    return None


def as_float(v) -> float | None:
    try:
        x = float(str(v).strip().replace(",", ""))
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def classify_step(row: dict, step_col: str | None, cur_col: str | None) -> str | None:
    if step_col:
        s = str(row[step_col]).strip().lower()
        if any(k in s for k in ("charge", "charging", "充", "c")):
            if not any(k in s for k in ("discharge", "放")):
                return "charge"
        if any(k in s for k in ("discharge", "discharging", "放")):
            return "discharge"
    if cur_col:
        cur = as_float(row[cur_col])
        if cur is not None:
            return "charge" if cur > 0 else "discharge" if cur < 0 else None
    return None


def mass_to_g(mass: float, unit: str) -> float:
    u = unit.strip().lower()
    if u in ("mg", "milligram", "milligrams"):
        return mass * 1e-3
    if u in ("g", "gram", "grams"):
        return mass
    if u in ("kg", "kilogram", "kilograms"):
        return mass * 1e3
    print(f"[warn] unknown mass unit {unit!r}; assuming g", file=sys.stderr)
    return mass


def cap_to_mah(cap: float, unit: str) -> float:
    u = unit.strip().lower().replace(" ", "")
    if u in ("mah",):
        return cap
    if u in ("ah",):
        return cap * 1e3
    if u in ("µah", "uah", "microah", "μah"):
        return cap * 1e-3
    if u in ("mah/g", "mahg-1", "mah·g-1", "mah_g"):
        return cap  # already specific
    print(f"[warn] unknown capacity unit {unit!r}; assuming mAh", file=sys.stderr)
    return cap


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    data_csv, config_json, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(outdir, exist_ok=True)
    cfg = json.load(open(config_json, encoding="utf-8-sig"))
    rows = load_csv(data_csv)
    if not rows:
        print("[error] empty data.csv", file=sys.stderr)
        return 1
    fields = list(rows[0].keys())

    c_cyc = find_col(fields, CYCLES, "cycle")
    c_step = find_col(fields, STEPS, "step")
    c_cur = find_col(fields, CURRENT, "current")
    c_cc = find_col(fields, CAP_CHARGE, "charge_capacity")
    c_dc = find_col(fields, CAP_DISCHARGE, "discharge_capacity")
    c_cap = find_col(fields, CAP, "capacity")
    if not c_cyc:
        print("[error] cannot identify cycle column; fieldnames =", fields, file=sys.stderr)
        return 1
    if not (c_cc or c_dc or c_cap):
        print("[error] cannot identify capacity column; fieldnames =", fields, file=sys.stderr)
        return 1

    k_mass = find_key(cfg, MASS, "active_mass")
    k_mass_unit = find_key(cfg, MASS_UNIT, "mass_unit")
    k_cap_unit = find_key(cfg, CAP_UNIT, "capacity_unit")
    k_target = find_key(cfg, TARGET, "target_cycles")
    k_base = find_key(cfg, BASELINE, "retention_baseline")
    k_type = find_key(cfg, CAP_TYPE, "capacity_type")
    k_ce = find_key(cfg, CE_DEF, "coulombic_efficiency")
    k_width = find_key(cfg, WIDTH, "figure_width")

    mass_scale = 1.0
    if k_mass and k_mass_unit:
        mass_scale = mass_to_g(float(cfg[k_mass]), str(cfg[k_mass_unit]))
    elif k_mass:
        mass_scale = float(cfg[k_mass])

    def to_specific(q: float) -> float:
        if k_cap_unit and "g" in str(cfg[k_cap_unit]).lower().replace(" ", ""):
            return q  # already mAh/g
        q_mah = cap_to_mah(q, str(cfg.get(k_cap_unit, "mAh")))
        return q_mah / mass_scale if mass_scale else q_mah

    per_cycle: dict[int, dict] = {}
    for row in rows:
        cyc = as_float(row[c_cyc])
        if cyc is None:
            continue
        cyc = int(round(cyc))
        rec = per_cycle.setdefault(cyc, {"charge": [], "discharge": []})
        if c_cc and c_dc:
            qc = as_float(row[c_cc])
            qd = as_float(row[c_dc])
            if qc is not None:
                rec["charge"].append(to_specific(qc))
            if qd is not None:
                rec["discharge"].append(to_specific(qd))
        else:
            step = classify_step(row, c_step, c_cur)
            q = as_float(row[c_cap]) if c_cap else None
            if q is None:
                continue
            if step in ("charge", "discharge"):
                rec[step].append(to_specific(q))
            elif rec["charge"] and not rec["discharge"]:
                rec["discharge"].append(to_specific(q))
            else:
                rec["charge"].append(to_specific(q))

    cap_type = str(cfg.get(k_type, "discharge")).lower() if k_type else "discharge"
    if "charge" in cap_type and "discharge" not in cap_type:
        cap_type = "charge"
    elif "both" in cap_type or "all" in cap_type:
        cap_type = "both"
    else:
        cap_type = "discharge"

    cycles = sorted(per_cycle)
    table = []
    for c in cycles:
        rec = per_cycle[c]
        qc = sum(rec["charge"]) / len(rec["charge"]) if rec["charge"] else None
        qd = sum(rec["discharge"]) / len(rec["discharge"]) if rec["discharge"] else None
        ce = (qd / qc * 100.0) if (qc and qd) else None
        table.append({"cycle": c, "charge": qc, "discharge": qd, "ce": ce})
    cap_key = "charge" if cap_type == "charge" else "discharge"
    caps = [(t["cycle"], t[cap_key]) for t in table if t.get(cap_key) is not None]
    if not caps:
        print("[error] no usable capacity values after conversion", file=sys.stderr)
        return 1

    base_cycle = None
    if k_base:
        base_cycle = int(round(float(cfg[k_base])))
    base_val = None
    for c, v in caps:
        if base_cycle is None or c == base_cycle:
            base_val = v
            break
    target = int(round(float(cfg[k_target]))) if k_target else caps[-1][0]
    target_val = dict(caps).get(target)
    if target_val is None:
        near = min(caps, key=lambda cv: abs(cv[0] - target))
        target, target_val = near
    retention = (target_val / base_val * 100.0) if base_val else None

    width = float(cfg[k_width]) if k_width else 6.2
    fig, ax = plt.subplots(figsize=(width, 4.2))
    for key, label, color in (("charge", "Charge", "#1F77B4"), ("discharge", "Discharge", "#D62728")):
        if not any(t.get(key) is not None for t in table):
            continue
        xs = [t["cycle"] for t in table if t.get(key) is not None]
        ys = [t[key] for t in table if t.get(key) is not None]
        ax.plot(xs, ys, marker="o", markersize=3, lw=1.4, color=color, label=label)
        if key == cap_key:
            ax.plot([target], [target_val], marker="*", markersize=12, color=color, zorder=5)
    ax.set_xlabel("Cycle number")
    ax.set_ylabel("Specific capacity (mAh g⁻¹)" if (k_cap_unit and "g" in str(cfg[k_cap_unit]).lower()) or mass_scale != 1.0 else "Capacity (mAh)")
    ax2 = ax.twinx()
    ce_pts = [(t["cycle"], t["ce"]) for t in table if t["ce"] is not None]
    if ce_pts and cap_type != "both":
        ax2.plot([p[0] for p in ce_pts], [p[1] for p in ce_pts], color="#2CA02C", lw=1.0,
                 linestyle="--", label="Coulombic efficiency")
        ax2.set_ylabel("Coulombic efficiency (%)")
        ax2.set_ylim(0, 110)
        ce_label = "CE = discharge/charge × 100%"
    else:
        ax2.set_visible(False)
        ce_label = ""
    if retention is not None:
        ax.annotate(f"Retention @ cycle {target}: {retention:.1f}% (vs cycle {base_cycle or cycles[0]})",
                    xy=(0.02, 0.04), xycoords="axes fraction", fontsize=8)
    ax.legend(loc="upper right", fontsize=8)
    ax.spines["top"].set_visible(False)
    plt.tight_layout()
    plt.rcParams["svg.fonttype"] = "none"
    fig.savefig(os.path.join(outdir, "figure.svg"))
    fig.savefig(os.path.join(outdir, "figure.png"), dpi=200)
    plt.close(fig)

    result = {
        "case_id": str(cfg.get("case_id") or "unknown"),
        "status": "ok",
        "artifacts": ["figure.svg", "figure.png"],
        "target_cycles": target,
        "retention_percent": retention,
        "capacity_type": cap_type,
        "coulombic_efficiency": ce_label,
        "per_cycle": [{"cycle": t["cycle"], "charge": t["charge"], "discharge": t["discharge"],
                       "ce_percent": t["ce"]} for t in table],
        "uncertainties": ([f"cycles missing {cap_type} capacity (skipped, not interpolated): {[t['cycle'] for t in table if t.get(cap_key) is None]}"])
        if any(t.get(cap_key) is None for t in table) else [],
    }
    json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps({"case_id": result["case_id"], "status": "ok", "target_cycles": target,
                      "retention": round(retention, 2) if retention else None,
                      "n_cycles": len(table)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
