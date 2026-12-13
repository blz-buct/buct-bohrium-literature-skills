#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit an exported figure against the table it claims to visualise.

The checker is deliberately independent of the drawing code: it re-reads the
analysis table, the SVG and ``figure.json`` and re-derives every number. A
figure passes only when

* every mark in the SVG corresponds to a real row / aggregate of the table,
* pixel positions follow the declared axis mapping,
* axis labels, units, ticks, legend and provenance notes are present and honest,
* the file is genuinely vector (live ``<text>``, no raster, no embedded font),
* the statistics printed on the figure can be recomputed from the data,
* the series palette stays distinguishable in greyscale and under deuteranopia.

Exit codes: 0 = pass, 3 = audit failed (details on stderr and in the report),
2 = usage error.

Outputs
-------
``<work>/check_report.json``  machine-readable audit trail (default).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
TOL_PX = 0.65
TOL_VAL = 1e-6
FORBIDDEN_ATTR = ("data:", "base64", ".png", ".jpg", ".jpeg", ".gif", ".webp",
                  "http://", "https://")
MARK_IDS = {"scatter": "pt", "line": "pt", "bar": "bar", "box": "box",
            "histogram": "bin", "heatmap": "cell"}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="check_figure.py",
        description="Re-derive every plotted number from the source table and "
                    "audit the SVG for live text, honesty of units and provenance.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="exit 0 = pass, 3 = audit failure, 2 = usage error")
    p.add_argument("--case", required=True, help="case.json used for the run")
    p.add_argument("--work", default="work",
                   help="directory with analysis_data.csv / figure.json (default: work)")
    p.add_argument("--figure", default=None,
                   help="SVG to audit (default: <work>/figure.svg)")
    p.add_argument("--manifest", default=None,
                   help="manifest to audit (default: <work>/figure.json)")
    p.add_argument("--report", default=None,
                   help="audit report path (default: <work>/check_report.json)")
    p.add_argument("--tolerance-px", type=float, default=TOL_PX,
                   help=f"pixel tolerance for marks (default: {TOL_PX})")
    p.add_argument("--quiet", action="store_true", help="only print the verdict")
    return p.parse_args(argv)


# ---------------------------------------------------------------------------
# audit helpers
# ---------------------------------------------------------------------------

class Audit:
    def __init__(self) -> None:
        self.rows: List[Dict[str, Any]] = []

    def check(self, cid: str, ok: bool, detail: str, **extra: Any) -> bool:
        row = {"id": cid, "ok": bool(ok), "detail": detail}
        row.update(extra)
        self.rows.append(row)
        return bool(ok)

    def failures(self) -> List[Dict[str, Any]]:
        return [r for r in self.rows if not r["ok"]]

    def report(self) -> Dict[str, Any]:
        failed = self.failures()
        return {"ok": not failed, "n_checks": len(self.rows),
                "n_failed": len(failed), "checks": self.rows,
                "failures": [f"{r['id']}: {r['detail']}" for r in failed],
                "audited_at": C.iso_now()}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def close(a: Optional[float], b: Optional[float], tol: float) -> bool:
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= tol


def map_px(axis: Dict[str, Any], value: float, kind: str) -> Optional[float]:
    lo = axis.get("lo")
    hi = axis.get("hi")
    if lo is None or hi is None:
        return None
    lo, hi = float(lo), float(hi)
    p0, p1 = float(axis["p0"]), float(axis["p1"])
    if kind == "log":
        if lo <= 0 or hi <= 0 or value <= 0:
            return None
        t = (math.log10(value) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    else:
        if hi == lo:
            return None
        t = (value - lo) / (hi - lo)
    return p0 + t * (p1 - p0)


def num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def series_of(rows: Sequence[Dict[str, Any]], field: Optional[str]) -> Dict[int, str]:
    if not field:
        return {r["__row_id"]: "all observations" for r in rows}
    return {r["__row_id"]: C.format_category(r.get(field)) for r in rows}


def text_has(texts: Sequence[str], needle: str) -> bool:
    needle = str(needle)
    return any(needle in t for t in texts)


# ---------------------------------------------------------------------------
# individual audit stages
# ---------------------------------------------------------------------------

def audit_svg(a: Audit, svg_path: Path, manifest: Dict[str, Any],
              tol_px: float) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not a.check("files.svg", svg_path.is_file(), f"{svg_path} present"):
        return out
    try:
        tree = ET.parse(svg_path)
    except (ET.ParseError, OSError) as exc:
        a.check("svg.parse", False, f"cannot parse SVG: {exc}")
        return out
    root = tree.getroot()
    tags = [local(el.tag) for el in root.iter()]
    texts = [(el.text or "").strip() for el in root.iter() if local(el.tag) == "text"]
    groups: Dict[str, Dict[str, str]] = {}
    for el in root.iter():
        if local(el.tag) == "g" and el.get("id"):
            groups[str(el.get("id"))] = dict(el.attrib)
    a.check("svg.parse", local(root.tag) == "svg",
            f"root element is <{local(root.tag)}>")
    out.update(root=root, tags=tags, texts=texts, groups=groups)

    # geometry declared by the manifest must match the SVG canvas
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    w_pt, h_pt = manifest.get("width_pt"), manifest.get("height_pt")
    ok = (len(vb) == 4 and w_pt and h_pt
          and close(float(vb[2]), float(w_pt), 1.0)
          and close(float(vb[3]), float(h_pt), 1.0))
    a.check("svg.canvas", bool(ok),
            f"viewBox {vb} vs manifest {w_pt}x{h_pt}pt")

    # vector-only: no raster image, no embedded binary, no script
    raster_tags = {"image", "foreignObject", "script", "iframe", "video", "audio"}
    bad_tags = sorted(set(tags) & raster_tags)
    bad_attrs = []
    for el in root.iter():
        for k, v in el.attrib.items():
            low = str(v).lower()
            if any(tok in low for tok in FORBIDDEN_ATTR):
                bad_attrs.append(f"{local(el.tag)}@{local(k)}={str(v)[:48]}")
    body = svg_path.read_text(encoding="utf-8")
    embedded = [tok for tok in ("@font-face", "data:image", "base64,", "<image") if tok in body]
    a.check("svg.no_raster", not bad_tags and not bad_attrs and not embedded,
            f"forbidden tags={bad_tags}, attrs={bad_attrs[:3]}, embedded={embedded}")

    a.check("svg.live_text", len(texts) >= 12 and local(root.tag) == "svg",
            f"{len(texts)} live <text> elements")
    return out


def audit_manifest(a: Audit, work: Path, svg_path: Path,
                   manifest: Dict[str, Any]) -> None:
    a.check("manifest.svg_sha", manifest.get("svg", {}).get("sha256") == C.sha256_file(svg_path),
            "manifest sha256 equals the audited SVG")
    csv_path = work / "analysis_data.csv"
    a.check("manifest.analysis_csv", csv_path.is_file(), f"{csv_path} present")
    if csv_path.is_file():
        a.check("manifest.analysis_sha",
                manifest.get("source", {}).get("analysis_data_sha256") == C.sha256_file(csv_path),
                "analysis_data.csv sha256 matches manifest")


def audit_provenance(a: Audit, case_path: Path, case: Dict[str, Any], work: Path,
                     manifest: Dict[str, Any]) -> None:
    src = manifest.get("source") or {}
    data_name = src.get("data_path")
    case_dir = case_path.parent
    candidate = None
    for p in (case_dir / str(data_name), work / str(data_name)):
        if data_name and p.is_file():
            candidate = p
            break
    if candidate is None:
        extra = case.get("data_files") or []
        if extra:
            first = extra[0]
            rel = first.get("path") if isinstance(first, dict) else first
            candidate = case_dir / str(rel)
    if candidate is not None and candidate.is_file():
        a.check("provenance.data_sha",
                C.sha256_file(candidate) == src.get("data_sha256"),
                f"source data {candidate.name} sha256 matches manifest")
    else:
        a.check("provenance.data_sha", False,
                f"source data file {data_name!r} not found next to the case")

    log_path = work / "cleaning_log.json"
    if not a.check("provenance.cleaning_log", log_path.is_file(),
                   "cleaning_log.json present"):
        return
    log = C.read_json(log_path)
    summary = log.get("summary") or {}
    man = manifest.get("source") or {}
    a.check("provenance.row_count",
            summary.get("n_rows_used") == man.get("n_rows_used")
            == len(man.get("row_ids") or []),
            f"rows used: log={summary.get('n_rows_used')}, "
            f"manifest={man.get('n_rows_used')}, ids={len(man.get('row_ids') or [])}")
    a.check("provenance.rules", bool(log.get("rules")),
            f"{len(log.get('rules') or [])} cleaning rules recorded")


def audit_axes(a: Audit, manifest: Dict[str, Any], texts: Sequence[str]) -> None:
    axes = manifest.get("axes") or {}
    chart = manifest.get("chart")
    panels = manifest.get("panels") or []
    for key in ("x", "y"):
        ax = axes.get(key) or {}
        label = str(ax.get("label") or "")
        a.check(f"axes.{key}.label", bool(label), f"{key} axis label = {label!r}")
        if chart == "heatmap":
            continue
        categorical_axis = (key == "x" and chart in ("bar", "box"))
        if not categorical_axis:
            # a categorical axis carries levels, not a physical unit
            unit = ax.get("unit")
            if unit:
                a.check(f"units.{key}.stated", str(unit) in label,
                        f"{key} unit {unit!r} appears in label {label!r}")
            else:
                honest = "unit not specified" in label.lower()
                a.check(f"units.{key}.unknown_honest", honest,
                        f"{key} has no unit; label must say 'unit not specified' "
                        f"(got {label!r})")
        if key == "y" and chart == "histogram":
            continue
        sources = [p.get("axes", {}).get(key) or {} for p in panels] or [ax]
        ticks = []
        for src in sources:
            ticks = (src.get("ticks") or []) or ticks
        a.check(f"ticks.{key}.present", len(ticks) >= 2,
                f"{len(ticks)} ticks on {key}")
        labels_ok = all(str(t.get("label") or "").strip() for t in ticks)
        a.check(f"ticks.{key}.labels", labels_ok, "every tick carries a label")
        if chart == "heatmap":
            continue
        lo = sources[0].get("lo", ax.get("lo"))
        hi = sources[0].get("hi", ax.get("hi"))
        inside = True
        if lo is not None and hi is not None:
            span = abs(float(hi) - float(lo)) or 1.0
            for t in ticks:
                v = num(t.get("value"))
                if v is None or not (min(float(lo), float(hi)) - span * 1e-6 <= v
                                     <= max(float(lo), float(hi)) + span * 1e-6):
                    inside = False
        a.check(f"ticks.{key}.range", inside, f"{key} ticks inside axis range")
        pos = [float(t["pos"]) for t in ticks if num(t.get("pos")) is not None]
        mono = (all(pos[i] < pos[i + 1] for i in range(len(pos) - 1))
                or all(pos[i] > pos[i + 1] for i in range(len(pos) - 1)))
        a.check(f"ticks.{key}.monotonic", mono,
                "tick positions are monotonic")
        if panels:
            missing = [p.get("index") for p in panels
                       if len((p.get("axes", {}).get(key) or {}).get("ticks") or []) < 2]
            a.check(f"ticks.{key}.panels", not missing,
                    f"every panel has {key} ticks (missing={missing})")
    a.check("axes.units_unspecified",
            isinstance(manifest.get("units_unspecified"), list),
            f"units_unspecified={manifest.get('units_unspecified')}")


def audit_legend(a: Audit, manifest: Dict[str, Any], texts: Sequence[str],
                 groups: Dict[str, Dict[str, str]]) -> None:
    series = manifest.get("series") or []
    if manifest.get("chart") in ("histogram", "heatmap"):
        a.check("legend.not_applicable", True, "chart has no categorical legend")
        return
    names = [str(s.get("name")) for s in series]
    colors = [str(s.get("color")) for s in series]
    a.check("legend.series", bool(names) and len(names) == len(set(names)),
            f"{len(names)} distinct series: {names}")
    a.check("legend.hex_colors", all(HEX_RE.match(c) for c in colors),
            f"series colours are #RRGGBB: {colors}")
    grouped = bool(encoding_field(manifest, "group") or encoding_field(manifest, "series"))
    single_series = len(names) == 1 and not grouped
    if single_series:
        # one encoded series carries no legend by design: colour conveys nothing
        a.check("legend.not_needed", True,
                f"single series {names[0]!r} without a group field: legend optional")
    elif names and manifest.get("chart") != "heatmap":
        missing = [n for n in names if not text_has(texts, n)]
        a.check("legend.labels_in_svg", not missing,
                f"series labels present in SVG text ({missing or 'all'})")
        legend = manifest.get("legend") or {}
        got = [str(it.get("label")) for it in legend.get("items") or []]
        a.check("legend.manifest", got == names,
                f"manifest legend items {got} vs series {names}")
    if len(colors) >= 2:
        rep = C.palette_report(colors)
        a.check("palette.greyscale", rep["min_delta_luminance"] >= 0.03,
                f"minimum relative-luminance gap {rep['min_delta_luminance']:.4f} >= 0.03")
        a.check("palette.deuteranopia", rep["min_cvd_distance"] >= 0.10,
                f"minimum deuteranopia distance {rep['min_cvd_distance']:.4f} >= 0.10")


def audit_marks(a: Audit, manifest: Dict[str, Any], svg: Dict[str, Any],
                csv_rows: Sequence[Dict[str, Any]], tol_px: float) -> None:
    chart = manifest.get("chart")
    prefix = MARK_IDS.get(str(chart))
    if not prefix:
        return
    groups = svg.get("groups") or {}
    ids = [i for i in groups if i.startswith(prefix + "-")]
    svg_ids = {i for i in ids if re.match(rf"^{prefix}-\d", i)}
    items = (manifest.get("points") or manifest.get("bars") or manifest.get("boxes")
             or manifest.get("bins") or manifest.get("cells") or [])
    man_ids = {str(it.get("id")) for it in items}
    a.check("marks.ids_match", svg_ids == man_ids,
            f"{len(svg_ids)} SVG marks vs {len(man_ids)} manifest marks "
            f"(diff={sorted(svg_ids ^ man_ids)[:4]})")
    a.check("marks.count", len(man_ids) == len(items),
            f"{len(items)} marks, unique ids {len(man_ids)}")
    # element attributes must agree with the manifest values
    bad = []
    for it in items:
        attrs = groups.get(str(it.get("id")))
        if attrs is None:
            bad.append(f"missing {it.get('id')}")
            continue
        checks = []
        if prefix == "pt":
            checks = [("data-x", it.get("x")), ("data-y", it.get("y"))]
        elif prefix == "bar":
            checks = [("data-value", it.get("value")), ("data-n", it.get("n"))]
        elif prefix == "box":
            checks = [("data-median", it.get("median")), ("data-n", it.get("n"))]
        elif prefix == "bin":
            checks = [("data-count", it.get("count"))]
        elif prefix == "cell":
            checks = [("data-value", it.get("value"))]
        for k, v in checks:
            got = attrs.get(k)
            if prefix == "cell" and v is None:
                if got not in ("", None):
                    bad.append(f"{it.get('id')} {k}={got}")
                continue
            try:
                if not close(float(got), float(v), 1e-6):
                    bad.append(f"{it.get('id')} {k}={got} vs {v}")
            except (TypeError, ValueError):
                bad.append(f"{it.get('id')} {k}={got} vs {v}")
    a.check("marks.svg_attrs", not bad, f"mark attributes match manifest ({bad[:3]})")


def audit_points(a: Audit, manifest: Dict[str, Any], csv_rows: Sequence[Dict[str, Any]],
                 gf: Optional[str], tol_px: float) -> None:
    points = manifest.get("points") or []
    if not points:
        return
    rows = {r["__row_id"]: r for r in csv_rows}
    xf = encoding_field(manifest, "x")
    yf = encoding_field(manifest, "y")
    panels = {p["index"]: p["axes"] for p in manifest.get("panels") or []}
    first_ax = ((manifest.get("panels") or [{}])[0].get("axes") or {})
    xkind = str((first_ax.get("x") or {}).get("kind")
                or ((manifest.get("axes") or {}).get("x") or {}).get("kind")
                or "linear")

    def axis_value(v: Any, kind: str) -> Optional[float]:
        if kind == "date":
            if isinstance(v, dt.date):
                return float(v.toordinal())
            if isinstance(v, str):
                parsed = C.parse_date(v)
                return float(parsed.toordinal()) if parsed else None
        return num(v)
    bad_value, bad_px, bad_count = [], [], []
    seen = set()
    for p in points:
        rid = p.get("row_id")
        row = rows.get(rid)
        if row is None:
            bad_count.append(f"row {rid} missing")
            continue
        seen.add(rid)
        xv, yv = axis_value(row.get(xf), xkind), num(row.get(yf))
        if not close(p.get("x"), xv, TOL_VAL) or not close(p.get("y"), yv, TOL_VAL):
            bad_value.append(f"{p['id']} ({p.get('x')},{p.get('y')}) vs ({xv},{yv})")
            continue
        ax = panels.get(int(p.get("panel") or 0), {})
        ex = map_px(ax.get("x") or {}, float(xv), str((ax.get("x") or {}).get("kind") or "linear"))
        ey = map_px(ax.get("y") or {}, float(yv), str((ax.get("y") or {}).get("kind") or "linear"))
        if not close(p.get("cx"), ex, tol_px) or not close(p.get("cy"), ey, tol_px):
            bad_px.append(f"{p['id']} px=({p.get('cx')},{p.get('cy')}) expected=({ex},{ey})")
    # every usable row must be plotted exactly once
    expected = set()
    for r in csv_rows:
        xv = axis_value(r.get(xf), xkind)
        yv = num(r.get(yf))
        if xv is not None and yv is not None:
            expected.add(r["__row_id"])
    missing = sorted(expected - seen)
    extra = sorted(seen - expected)
    a.check("points.values", not bad_value, f"values re-read from the table ({bad_value[:3]})")
    a.check("points.positions", not bad_px, f"pixels follow axis mapping ({bad_px[:3]})")
    a.check("points.coverage", not missing and not extra,
            f"{len(seen)} points vs {len(expected)} complete rows "
            f"(missing={missing[:3]}, extra={extra[:3]})")


def encoding_field(manifest: Dict[str, Any], channel: str) -> Optional[str]:
    for e in manifest.get("encodings") or []:
        if e.get("channel") == channel:
            return e.get("field")
    return None


def audit_fits(a: Audit, manifest: Dict[str, Any], csv_rows: Sequence[Dict[str, Any]],
               gf: Optional[str]) -> None:
    fits = (manifest.get("stats") or {}).get("fit") or {}
    if not fits:
        return
    xf = encoding_field(manifest, "x")
    yf = encoding_field(manifest, "y")
    by_series = series_of(csv_rows, gf)
    bad = []
    for name, fit in fits.items():
        xs, ys = [], []
        for r in csv_rows:
            if gf and by_series.get(r["__row_id"]) != name:
                continue
            xv, yv = num(r.get(xf)), num(r.get(yf))
            if xv is None or yv is None:
                continue
            xs.append(xv)
            ys.append(yv)
        if len(xs) < 3:
            bad.append(f"{name}: only {len(xs)} points")
            continue
        loc = C.ols(xs, ys)
        for key, tol in (("slope", 1e-6), ("intercept", 1e-5), ("r", 1e-6),
                         ("r2", 1e-6), ("p", 1e-5)):
            if not close(float(fit.get(key)), float(loc[key]),
                         max(tol, abs(loc[key]) * 1e-4)):
                bad.append(f"{name}.{key} {fit.get(key)} vs {loc[key]}")
        if int(fit.get("n") or 0) != len(xs):
            bad.append(f"{name}.n {fit.get('n')} vs {len(xs)}")
    a.check("stats.fits", not bad, f"OLS statistics recomputed ({bad[:3]})")


def audit_bars(a: Audit, manifest: Dict[str, Any], csv_rows: Sequence[Dict[str, Any]],
               gf: Optional[str], tol_px: float) -> None:
    bars = manifest.get("bars") or []
    if not bars:
        return
    xf = encoding_field(manifest, "x")
    yf = encoding_field(manifest, "y")
    panels = {p["index"]: p["axes"] for p in manifest.get("panels") or []}
    ax = (panels.get(0) or {})
    by_series = series_of(csv_rows, gf)
    bad, bad_px = [], []
    for b in bars:
        vals = []
        for r in csv_rows:
            if C.format_category(r.get(xf)) != b.get("category"):
                continue
            if gf and by_series.get(r["__row_id"]) != b.get("series"):
                continue
            yv = num(r.get(yf))
            if yv is not None:
                vals.append(yv)
        if not vals:
            bad.append(f"{b['id']}: no rows")
            continue
        err = C.error_bar(vals, "ci95")
        if not close(b.get("value"), err["center"], 1e-6):
            bad.append(f"{b['id']} mean {b.get('value')} vs {err['center']}")
        if not close(b.get("ci95"), err["ci95"], 1e-5):
            bad.append(f"{b['id']} ci {b.get('ci95')} vs {err['ci95']}")
        if int(b.get("n") or 0) != len(vals):
            bad.append(f"{b['id']} n {b.get('n')} vs {len(vals)}")
        ey = map_px(ax.get("y") or {}, float(err["center"]), "linear")
        if not close(b.get("cy"), ey, tol_px):
            bad_px.append(f"{b['id']} cy {b.get('cy')} vs {ey}")
    a.check("bars.values", not bad, f"bar means / CI / n recomputed ({bad[:3]})")
    a.check("bars.positions", not bad_px, f"bar pixels follow y axis ({bad_px[:3]})")
    notes = " ".join(manifest.get("notes") or [])
    a.check("bars.error_definition", "95% confidence" in notes or "95% CI" in notes,
            "note states the error bar definition")


def audit_boxes(a: Audit, manifest: Dict[str, Any], csv_rows: Sequence[Dict[str, Any]],
                gf: Optional[str], tol_px: float) -> None:
    boxes = manifest.get("boxes") or []
    if not boxes:
        return
    xf = encoding_field(manifest, "x")
    yf = encoding_field(manifest, "y")
    by_series = series_of(csv_rows, gf)
    panels = {p["index"]: p["axes"] for p in manifest.get("panels") or []}
    ax = panels.get(0) or {}
    bad, bad_px = [], []
    for b in boxes:
        vals = []
        for r in csv_rows:
            if C.format_category(r.get(xf)) != b.get("category"):
                continue
            if gf and by_series.get(r["__row_id"]) != b.get("series"):
                continue
            yv = num(r.get(yf))
            if yv is not None:
                vals.append(yv)
        if not vals:
            bad.append(f"{b['id']}: no rows")
            continue
        fn = C.five_number(vals)
        for key in ("median", "q1", "q3", "whisker_lo", "whisker_hi"):
            if not close(b.get(key), fn[key], 1e-6):
                bad.append(f"{b['id']}.{key} {b.get(key)} vs {fn[key]}")
        if int(b.get("n") or 0) != len(vals):
            bad.append(f"{b['id']} n {b.get('n')} vs {len(vals)}")
        if len(b.get("outliers") or []) != len(fn["outliers"]):
            bad.append(f"{b['id']} outliers {len(b.get('outliers') or [])} vs {len(fn['outliers'])}")
        ey = map_px(ax.get("y") or {}, float(fn["median"]), "linear")
        if not close(b.get("cy"), ey, tol_px):
            bad_px.append(f"{b['id']} cy {b.get('cy')} vs {ey}")
    a.check("boxes.values", not bad, f"five-number summaries recomputed ({bad[:3]})")
    a.check("boxes.positions", not bad_px, f"box medians follow y axis ({bad_px[:3]})")


def audit_bins(a: Audit, manifest: Dict[str, Any], csv_rows: Sequence[Dict[str, Any]],
               tol_px: float) -> None:
    bins = manifest.get("bins") or []
    if not bins:
        return
    xf = encoding_field(manifest, "x")
    ys = [num(r.get(xf)) for r in csv_rows]
    ys = [v for v in ys if v is not None]
    panels = {p["index"]: p["axes"] for p in manifest.get("panels") or []}
    ax = panels.get(0) or {}
    bad = []
    total = 0
    for b in bins:
        lo, hi = float(b["lo"]), float(b["hi"])
        is_last = b is bins[-1]
        count = sum(1 for v in ys if (lo <= v < hi) or (is_last and lo <= v <= hi))
        total += int(b.get("count") or 0)
        if int(b.get("count") or 0) != count:
            bad.append(f"{b['id']} count {b.get('count')} vs {count}")
        ex0 = map_px(ax.get("x") or {}, lo, "linear")
        ex1 = map_px(ax.get("x") or {}, hi, "linear")
        ey = map_px(ax.get("y") or {}, float(b.get("count") or 0), "linear")
        if not (close(b.get("x0"), ex0, tol_px) and close(b.get("x1"), ex1, tol_px)
                and close(b.get("y0"), ey, tol_px)):
            bad.append(f"{b['id']} pixels off")
    a.check("bins.counts", not bad and total == len(ys),
            f"histogram counts recomputed, {total}/{len(ys)} values binned ({bad[:3]})")


def audit_cells(a: Audit, manifest: Dict[str, Any], csv_rows: Sequence[Dict[str, Any]],
                tol_px: float) -> None:
    cells = manifest.get("cells") or []
    if not cells:
        return
    stats = manifest.get("stats") or {}
    fields = stats.get("fields") or []
    matrix = stats.get("matrix") or []
    bad = []
    for c in cells:
        r, k = int(c["row"]), int(c["col"])
        try:
            expected = matrix[r][k]
        except (IndexError, TypeError):
            bad.append(f"{c['id']}: no matrix entry")
            continue
        if expected is None:
            if c.get("value") is not None:
                bad.append(f"{c['id']}: value {c.get('value')} vs None")
            continue
        xs, ys = [], []
        for row in csv_rows:
            xv, yv = num(row.get(fields[r])), num(row.get(fields[k]))
            if xv is not None and yv is not None:
                xs.append(xv)
                ys.append(yv)
        got = C.pearson(xs, ys)
        if got is None or not close(c.get("value"), got, 1e-5):
            bad.append(f"{c['id']} r {c.get('value')} vs {got}")
            continue
        fill = C.diverging_color(got, -1.0, 1.0)
        if str(c.get("fill")) != fill:
            bad.append(f"{c['id']} fill {c.get('fill')} vs {fill}")
    a.check("cells.pearson", not bad, f"Pearson r recomputed for every cell ({bad[:3]})")


def audit_text(a: Audit, manifest: Dict[str, Any], svg: Dict[str, Any],
               case: Dict[str, Any]) -> None:
    texts = svg.get("texts") or []
    title = str(manifest.get("title") or "")
    subtitle = str(manifest.get("subtitle") or "")
    notes = manifest.get("notes") or []
    a.check("text.title", bool(title) and text_has(texts, title),
            f"title present in SVG: {title!r}")
    a.check("text.subtitle", bool(subtitle) and text_has(texts, subtitle[:40]),
            "caption / subtitle present in SVG")
    a.check("text.notes", len(notes) >= 2, f"{len(notes)} provenance notes")
    joined = " ".join(notes)
    a.check("text.vector_note",
            "no raster image" in joined.lower() and "<text>" in joined,
            "note states the figure is live vector text")
    src = manifest.get("source") or {}
    sha16 = str(src.get("data_sha256") or "")[:16]
    a.check("text.source_sha", bool(sha16) and sha16 in joined,
            f"note quotes source sha256 prefix {sha16}")
    a.check("text.rows", f"{src.get('n_rows_used')} rows used" in joined,
            "note states the number of rows used")
    case_fig = case.get("figure") or {}
    want_w = case_fig.get("width_mm")
    if want_w is not None:
        a.check("case.width_mm", close(manifest.get("width_mm"), float(want_w), 0.01),
                f"width {manifest.get('width_mm')}mm vs case contract {want_w}mm")
    want_chart = case_fig.get("chart")
    if want_chart and want_chart != "auto":
        a.check("case.chart", manifest.get("chart") == want_chart,
                f"chart {manifest.get('chart')} vs case contract {want_chart}")


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    C.setup_stdout()
    args = parse_args(argv)
    if args.tolerance_px <= 0 or args.tolerance_px > 5:
        raise C.SkillError("--tolerance-px must be in (0, 5]")
    case_path = Path(args.case).resolve()
    if not case_path.is_file():
        raise C.SkillError(f"case file not found: {case_path}")
    case, _ = C.load_case(case_path)
    work = Path(args.work).resolve()
    if not work.is_dir():
        raise C.SkillError(f"work directory not found: {work}")
    figure_path = Path(args.figure).resolve() if args.figure else work / "figure.svg"
    manifest_path = Path(args.manifest).resolve() if args.manifest else work / "figure.json"
    report_path = Path(args.report).resolve() if args.report else work / "check_report.json"
    if not a_exists(manifest_path):
        raise C.SkillError(f"manifest not found: {manifest_path}")
    manifest = C.read_json(manifest_path)

    audit = Audit()
    svg = audit_svg(audit, figure_path, manifest, args.tolerance_px)
    audit_manifest(audit, work, figure_path, manifest)
    audit_provenance(audit, case_path, case, work, manifest)
    audit_axes(audit, manifest, svg.get("texts") or [])
    audit_legend(audit, manifest, svg.get("texts") or [], svg.get("groups") or {})
    audit_text(audit, manifest, svg, case)

    gf = None
    for e in manifest.get("encodings") or []:
        if e.get("channel") == "series":
            gf = e.get("field")
    rows: List[Dict[str, Any]] = []
    csv_path = work / "analysis_data.csv"
    if csv_path.is_file():
        table = C.load_table(csv_path)
        rows = list(table.rows)
    else:
        audit.check("data.analysis_csv", False, f"{csv_path} missing")
    audit_marks(audit, manifest, svg, rows, args.tolerance_px)
    if manifest.get("chart") in ("scatter", "line"):
        audit_points(audit, manifest, rows, gf, args.tolerance_px)
        audit_fits(audit, manifest, rows, gf)
    elif manifest.get("chart") == "bar":
        audit_bars(audit, manifest, rows, gf, args.tolerance_px)
    elif manifest.get("chart") == "box":
        audit_boxes(audit, manifest, rows, gf, args.tolerance_px)
    elif manifest.get("chart") == "histogram":
        audit_bins(audit, manifest, rows, args.tolerance_px)
    elif manifest.get("chart") == "heatmap":
        audit_cells(audit, manifest, rows, args.tolerance_px)

    report = audit.report()
    report.update({
        "skill": {"name": C.SKILL_NAME, "version": C.VERSION, "generated_by": "check_figure.py"},
        "case_id": manifest.get("case_id"),
        "chart": manifest.get("chart"),
        "figure": str(figure_path),
        "manifest": str(manifest_path),
        "data": str(csv_path),
    })
    C.write_json(report_path, report)
    if not args.quiet:
        for row in audit.rows:
            mark = "ok  " if row["ok"] else "FAIL"
            print(f"[check] {mark} {row['id']}: {row['detail']}")
    failed = audit.failures()
    if failed:
        print(f"[check] FAILED {len(failed)} of {len(audit.rows)} checks; "
              f"report: {report_path}", file=sys.stderr)
        for row in failed[:8]:
            print(f"[check]   - {row['id']}: {row['detail']}", file=sys.stderr)
        return 3
    print(json.dumps({"ok": True, "n_checks": len(audit.rows),
                      "report": str(report_path),
                      "figure_sha256": C.sha256_file(figure_path)},
                     ensure_ascii=False, indent=2))
    return 0


def a_exists(p: Path) -> bool:
    return p.is_file()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except C.SkillError as exc:
        print(f"[check] error: {exc}", file=sys.stderr)
        sys.exit(3)
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[check] unexpected failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(3)
