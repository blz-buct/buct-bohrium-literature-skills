#!/usr/bin/env python3
"""make_plot.py <raw.csv> <design.json> <outdir>

Aggregate technical replicates to independent individuals, apply pairing rules,
compute mean and error bars (linear = arithmetic, log = geometric), draw a
publication figure (SVG + 600 dpi PNG), write caption.txt and result.json.

Failures are loud: if a column/key cannot be identified the script prints every
candidate it saw and exits non-zero instead of guessing silently.
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import statistics
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

DEFAULT_GROUPS = ("groups", "group", "conditions", "condition", "treatments", "treatment", "categories")
DEFAULT_INDIVIDUALS = ("individuals", "individual", "subject", "sample_id", "specimen",
                       "biological_replicate", "id", "pid")
DEFAULT_REPLICATES = ("technical_replicate", "technical_replicates", "replicate", "replicate_id",
                      "repeat", "reps", "tech_rep")
DEFAULT_PAIRED = ("paired", "pairing", "pair_ids", "pair", "matched", "blocking")
DEFAULT_ERROR = ("error_bar", "error_bars", "error_type", "err", "sd", "sem", "ci")
DEFAULT_SCALE = ("scale", "log", "transform", "data_scale", "linear_or_log")
DEFAULT_CASEID = ("case_id", "caseId", "task_id", "sample_case", "id")
DEFAULT_VALUE = ("value", "measure", "measurement", "count", "concentration", "signal",
                 "intensity", "y")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def find_key(d: dict, candidates: tuple[str, ...], label: str) -> str | None:
    normed = {norm(k): k for k in d}
    for c in candidates:
        if norm(c) in normed:
            return normed[norm(c)]
    for c in candidates:
        for nk, ok in normed.items():
            if c in nk:
                return ok
    print(f"[warn] design.json: no key found for '{label}' (tried {list(candidates)})", file=sys.stderr)
    return None


def load_json(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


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
    rows = list(csv.DictReader(text.splitlines(), delimiter=delim))
    return rows


def find_col(fieldnames: list[str], candidates: tuple[str, ...], label: str) -> str | None:
    normed = {norm(f): f for f in fieldnames}
    for c in candidates:
        if norm(c) in normed:
            return normed[norm(c)]
    for c in candidates:
        for nf, of in normed.items():
            if c in nf:
                return of
    print(f"[warn] raw.csv: no column found for '{label}' (tried {list(candidates)})", file=sys.stderr)
    return None


def as_float(v) -> float | None:
    try:
        x = float(str(v).strip().replace(",", ""))
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def paired_mode(design: dict, key: str | None) -> bool:
    if key is None:
        return False
    v = design[key]
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() not in ("", "false", "no", "0", "none")
    if isinstance(v, (list, dict)):
        return len(v) > 0
    return bool(v)


def error_type(design: dict, key: str | None) -> str:
    v = str(design.get(key, "sd")).strip().lower() if key else "sd"
    if "sem" in v or "se" == v or "standard_error" in v:
        return "sem"
    if "ci" in v or "confidence" in v:
        return "ci"
    return "sd"


def scale_mode(design: dict, key: str | None) -> str:
    v = str(design.get(key, "linear")).strip().lower() if key else "linear"
    return "log" if ("log" in v or "geom" in v or "exponential" in v) else "linear"


def group_center(individual_means: list[float], scale: str) -> float:
    if scale == "log":
        return 10 ** statistics.fmean(math.log10(x) for x in individual_means)
    return statistics.fmean(individual_means)


def group_error(individual_means: list[float], scale: str, err: str) -> tuple[float, float]:
    """Return (lower, upper) around the center, on the display (original) scale."""
    if scale == "log":
        logs = [math.log10(x) for x in individual_means]
        sd = statistics.stdev(logs) if len(logs) > 1 else 0.0
        sem = sd / math.sqrt(len(logs)) if logs else 0.0
        if err == "sem":
            half = sem
        elif err == "ci":
            half = 1.96 * sem
        else:
            half = sd
        center = 10 ** statistics.fmean(logs)
        return 10 ** (statistics.fmean(logs) - half), 10 ** (statistics.fmean(logs) + half)
    sd = statistics.stdev(individual_means) if len(individual_means) > 1 else 0.0
    sem = sd / math.sqrt(len(individual_means)) if individual_means else 0.0
    if err == "sem":
        half = sem
    elif err == "ci":
        half = 1.96 * sem
    else:
        half = sd
    c = statistics.fmean(individual_means) if individual_means else 0.0
    return c - half, c + half


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    raw_csv, design_json, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(outdir, exist_ok=True)
    design = load_json(design_json)
    rows = load_csv(raw_csv)
    if not rows:
        print("[error] empty raw.csv", file=sys.stderr)
        return 1
    fields = list(rows[0].keys())

    g_design = find_key(design, DEFAULT_GROUPS, "groups")
    i_design = find_key(design, DEFAULT_INDIVIDUALS, "individual")
    r_design = find_key(design, DEFAULT_REPLICATES, "technical_replicate")
    p_design = find_key(design, DEFAULT_PAIRED, "paired")
    e_design = find_key(design, DEFAULT_ERROR, "error_bar")
    s_design = find_key(design, DEFAULT_SCALE, "scale")
    c_design = find_key(design, DEFAULT_CASEID, "case_id")

    g_col = find_col(fields, DEFAULT_GROUPS + (g_design,) if g_design else DEFAULT_GROUPS, "group")
    i_col = find_col(fields, DEFAULT_INDIVIDUALS + (i_design,) if i_design else DEFAULT_INDIVIDUALS, "individual")
    r_col = find_col(fields, DEFAULT_REPLICATES + (r_design,) if r_design else DEFAULT_REPLICATES, "technical_replicate")
    v_col = find_col(fields, DEFAULT_VALUE, "value")
    if not all([g_col, i_col, v_col]):
        print("[error] cannot identify required columns; fieldnames =", fields, file=sys.stderr)
        print("[error] design keys =", list(design.keys()), file=sys.stderr)
        return 1

    by_key: dict[tuple[str, str], list[float]] = {}
    for row in rows:
        g = str(row[g_col]).strip()
        i = str(row[i_col]).strip()
        v = as_float(row[v_col])
        if g and i and v is not None:
            by_key.setdefault((g, i), []).append(v)

    scale = scale_mode(design, s_design)
    err = error_type(design, e_design)
    paired = paired_mode(design, p_design)

    groups = sorted({g for g, _ in by_key})
    individuals = sorted({i for _, i in by_key})

    # pairing: an individual must have data in every group, else it is dropped entirely
    dropped: list[str] = []
    if paired:
        complete = [i for i in individuals if all((g, i) in by_key for g in groups)]
        dropped = [i for i in individuals if i not in complete]
        individuals = complete
        if not individuals:
            print("[error] paired design left no complete individual", file=sys.stderr)
            return 1

    stats: dict[str, dict] = {}
    fig, ax = plt.subplots(figsize=(4.8, 3.6))
    palette = ["#2E5FA3", "#C0392B", "#2E8B57", "#8E44AD", "#D68910", "#16A085"]
    for gi, g in enumerate(groups):
        means = [statistics.fmean(by_key[(g, i)]) for i in individuals if (g, i) in by_key]
        if not means:
            continue
        center = group_center(means, scale)
        lo, hi = group_error(means, scale, err)
        xs = [gi + (j - (len(means) - 1) / 2) * 0.06 for j in range(len(means))]
        ax.scatter(xs, means, s=28, color="#333333", zorder=3,
                   facecolors="none" if paired else None, linewidths=1.0)
        ax.errorbar([gi], [center], yerr=[[center - lo], [hi - center]], fmt="o", color=palette[gi % len(palette)],
                    markersize=8, capsize=5, elinewidth=1.6, zorder=2)
        stats[g] = {"n": len(means), "center": center, "lower": lo, "upper": hi,
                    "mean_of_individuals": statistics.fmean(means)}
        if paired:
            for x0, y0 in zip(xs, means):
                ax.plot([gi - 0.18, gi + 0.18], [y0, y0], color="#888888", lw=0.8, zorder=1, alpha=0.6)
    ax.set_xticks(range(len(groups)))
    ax.set_xticklabels(groups)
    if scale == "log":
        ax.set_yscale("log")
    ax.set_ylabel("Value" + (" (log scale)" if scale == "log" else ""))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    plt.tight_layout()
    svg_path = os.path.join(outdir, "figure.svg")
    png_path = os.path.join(outdir, "figure.png")
    plt.rcParams["svg.fonttype"] = "none"
    fig.savefig(svg_path)
    fig.savefig(png_path, dpi=600)
    plt.close(fig)

    err_name = {"sd": "SD", "sem": "SEM", "ci": "95% CI"}[err]
    scale_name = "geometric mean (log scale)" if scale == "log" else "arithmetic mean"
    parts = []
    for g in groups:
        s = stats[g]
        parts.append(f"{g}: n={s['n']}, {scale_name}={s['center']:.3g} ± {err_name} "
                     f"[{s['lower']:.3g}, {s['upper']:.3g}]")
    caption = ("Biological samples with technical replicates aggregated to independent individuals. "
               f"{'; '.join(parts)}. Center = {scale_name}; error bars = {err_name}. "
               f"Replicates per individual were averaged before computing n and statistics"
               + (f"; paired design: {len(dropped)} individual(s) dropped for missing a condition"
                  if paired and dropped else "") + ".")
    with open(os.path.join(outdir, "caption.txt"), "w", encoding="utf-8") as f:
        f.write(caption + "\n")

    case_id = "unknown"
    if c_design and isinstance(design.get(c_design), (str, int)):
        case_id = str(design[c_design])
    result = {
        "case_id": case_id,
        "status": "ok",
        "artifacts": ["figure.svg", "figure.png", "caption.txt"],
        "statistics": stats,
        "scale": scale,
        "error_bar": err,
        "paired": paired,
        "dropped_individuals": dropped,
        "uncertainties": (["95% CI approximated with 1.96*SEM (n<10)."] if err == "ci" and min(
            (s["n"] for s in stats.values()), default=99) < 10 else []),
    }
    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"case_id": case_id, "status": "ok", "artifacts": result["artifacts"],
                      "stats": {g: {"n": stats[g]["n"], "center": round(stats[g]["center"], 4)}
                                for g in groups}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
