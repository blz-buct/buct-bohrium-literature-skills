#!/usr/bin/env python3
"""Independent, element-level verifier for visualize.py artifacts.

This program intentionally does not import the plotting implementation. It reads
frozen source bytes, recomputes values, then parses the actual SVG geometry and
checks physical PDF/PNG properties and all manifest/hash chains.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from PIL import Image
from scipy import stats

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def close(a, b, tol=2e-4):
    if a is None or b is None:
        return a is None and b is None
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=tol)
    except (TypeError, ValueError):
        return False


def read_sqlite(path, source):
    query = source.get("query")
    if query is None:
        table = source.get("table")
        if not table or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
            raise ValueError("Verifier accepts a simple declared SQLite table")
        query = f'PRAGMA table_info("{table}")' if source.get("operation") == "schema" else f'SELECT * FROM "{table}"'
    q = query.strip().rstrip(";").strip()
    if not q or ";" in q or "--" in q or "/*" in q:
        raise ValueError("Unsafe/multiple SQL rejected")
    schema = bool(re.fullmatch(r"PRAGMA\s+(?:main\.)?(?:table_info|table_xinfo)\s*\([^)]*\)", q, re.I))
    if not re.match(r"^(?:SELECT|WITH)\b", q, re.I) and not schema:
        raise ValueError("Only SELECT/schema SQLite input is accepted")
    con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        return pd.read_sql_query(q, con)
    finally:
        con.close()


def load_frame(root, source):
    path = Path(source["path"])
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    fmt = source.get("format") or path.suffix.lower().lstrip(".")
    if fmt in {"sqlite", "sqlite3", "db"}:
        return read_sqlite(path, source), path
    return pd.read_csv(path, sep="\t" if fmt == "tsv" else ",", encoding=source.get("encoding", "utf-8-sig")), path


def convert(frame, names, fields):
    out = frame.copy()
    for name in names:
        role = fields[name]["role"]
        if role in {"continuous", "sequence"}:
            out[name] = pd.to_numeric(out[name], errors="raise")
        elif role == "datetime" and not pd.api.types.is_datetime64_any_dtype(out[name]):
            out[name] = pd.to_datetime(out[name], format=fields[name].get("datetime_format"), errors="raise")
        elif role in {"category", "identifier"}:
            out[name] = out[name].map(lambda v: v if pd.isna(v) else str(v))
    return out


def field_names(figure):
    names = [figure.get(k) for k in ("x", "y", "group", "facet")]
    names.extend(figure.get("fields", []))
    names.extend(rule.get("field") for rule in figure.get("filters", []))
    return list(dict.fromkeys(n for n in names if n))


def filtered_source(root, spec, figure):
    source_name = figure.get("source", next(iter(spec["sources"])))
    source = spec["sources"][source_name]
    raw, path = load_frame(root, source)
    policy = spec["data_policy"]["duplicates"]
    duplicate_mask = raw.duplicated(keep="first")
    if policy == "fail" and duplicate_mask.any():
        raise ValueError("Duplicate-policy fail was bypassed")
    if policy == "exclude_exact":
        raw = raw.loc[~duplicate_mask].copy()
    # Source-row IDs always refer to the original pre-deduplication input.
    ids = pd.Series(raw.index.to_numpy(dtype=int), index=raw.index)
    raw = raw.copy()
    raw.insert(0, "__source_row__", ids)
    names = field_names(figure)
    raw = convert(raw, names, spec["fields"])
    for rule in figure.get("filters", []):
        series, op = raw[rule["field"]], rule["op"]
        if op in {"eq", "ne", "gt", "ge", "lt", "le"}:
            value = rule["value"]
            mask = {"eq": series == value, "ne": series != value, "gt": series > value,
                    "ge": series >= value, "lt": series < value, "le": series <= value}[op]
        elif op == "in":
            mask = series.isin(rule["values"])
        elif op == "between":
            mask = series.between(rule["values"][0], rule["values"][1], inclusive=rule.get("inclusive", "both"))
        elif op == "is_null":
            mask = series.isna()
        elif op == "not_null":
            mask = series.notna()
        else:
            raise ValueError(f"Unknown filter {op}")
        raw = raw.loc[mask.fillna(False)].copy()
    missing = figure.get("missing", spec["data_policy"]["missing"])
    bad = raw[names].isna().any(axis=1)
    if missing == "exclude":
        raw = raw.loc[~bad].copy()
    elif bad.any():
        raise ValueError("Missing fail policy was bypassed")
    return raw, source_name, path


def values_equal(a, b, role):
    if a is None or b is None:
        return a is None and b is None
    if role == "datetime":
        return pd.Timestamp(a) == pd.Timestamp(b)
    if role in {"continuous", "sequence"}:
        return close(a, b, tol=1e-10)
    return str(a) == str(b)


def category_values(frame, field, figure):
    if field is None:
        return ["__all__"]
    present = list(dict.fromkeys(frame[field].tolist()))
    declared = figure.get("category_orders", {}).get(field)
    if declared is not None:
        if set(declared) != set(present) or len(declared) != len(present):
            raise ValueError("Category declaration mismatch")
        return declared
    return present


def panel_subset(work, figure, panel):
    if panel.get("facet") is None:
        return work
    f = panel["facet"]
    return work.loc[work[figure["facet"]] == f["value"]].copy()


def series_subset(sub, figure, series_value):
    if not figure.get("group"):
        return sub
    return sub.loc[sub[figure["group"]] == series_value].copy()


def svg_group_index(root):
    return {element.attrib.get("id"): element for element in root.iter() if element.attrib.get("id")}


def svg_path_numbers(element):
    paths = [e for e in element.iter() if e.tag.endswith("path")]
    if not paths:
        return []
    d = paths[-1].attrib.get("d", "")
    values = [float(v) for v in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", d)]
    return values


def rect_bounds(element):
    values = svg_path_numbers(element)
    if len(values) < 4:
        raise ValueError("SVG rectangle path has insufficient coordinates")
    xs, ys = values[0::2], values[1::2]
    return [min(xs), min(ys), max(xs), max(ys)]


def check_svg_geometry(svg_root, figure_map, errors):
    groups = svg_group_index(svg_root)
    for panel in figure_map["panels"]:
        points_by_collection = {}
        for point in panel["elements"].get("points", []):
            points_by_collection.setdefault(point["collection_id"], []).append(point)
        for gid, points in points_by_collection.items():
            element = groups.get(gid)
            if element is None:
                errors.append(f"{figure_map['id']}: missing SVG point collection {gid}")
                continue
            uses = [u for u in element.iter() if u.tag.endswith("use") and "x" in u.attrib and "y" in u.attrib]
            if len(uses) != len(points):
                errors.append(f"{figure_map['id']}: {gid} has {len(uses)} rendered markers, expected {len(points)}")
            for i, (use, point) in enumerate(zip(uses, points)):
                if not close(use.attrib["x"], point["x_svg"]) or not close(use.attrib["y"], point["y_svg"]):
                    errors.append(f"{figure_map['id']}: marker geometry mismatch {gid}[{i}] source_row={point['source_row']}")
        for key in ("bars", "histogram"):
            for bar in panel["elements"].get(key, []):
                element = groups.get(bar["id"])
                if element is None:
                    errors.append(f"{figure_map['id']}: missing SVG bar {bar['id']}")
                    continue
                actual = rect_bounds(element)
                if not all(close(a, b) for a, b in zip(actual, bar["rect_svg"])):
                    errors.append(f"{figure_map['id']}: SVG rectangle differs from source-derived value {bar['id']}")
                if bar.get("error_id"):
                    element = groups.get(bar["error_id"])
                    if element is None:
                        errors.append(f"{figure_map['id']}: missing error line {bar['error_id']}")
                    else:
                        values = svg_path_numbers(element)
                        if len(values) < 4 or not close(values[0], bar["error"]["x_svg"]) or not close(values[2], bar["error"]["x_svg"]) or not close(values[1], bar["error"]["low_svg"]) or not close(values[3], bar["error"]["high_svg"]):
                            errors.append(f"{figure_map['id']}: error-line geometry mismatch {bar['error_id']}")
        for line in panel["elements"].get("lines", []):
            element = groups.get(line["id"])
            if element is None:
                errors.append(f"{figure_map['id']}: missing SVG line {line['id']}")
                continue
            values = svg_path_numbers(element)
            pairs = list(zip(values[0::2], values[1::2]))
            if len(pairs) != len(line["points_svg"]):
                errors.append(f"{figure_map['id']}: line vertex count mismatch {line['id']}")
            for i, (actual, expected) in enumerate(zip(pairs, line["points_svg"])):
                if not close(actual[0], expected[0]) or not close(actual[1], expected[1]):
                    errors.append(f"{figure_map['id']}: line vertex mismatch {line['id']}[{i}]")
        for cell in panel["elements"].get("correlation_cells", []):
            element = groups.get(cell["id"])
            if element is None:
                errors.append(f"{figure_map['id']}: missing heatmap cell {cell['id']}")
                continue
            paths = [e for e in element.iter() if e.tag.endswith("path")]
            style = paths[-1].attrib.get("style", "") if paths else ""
            match = re.search(r"fill:\s*(#[0-9a-fA-F]{6})", style)
            expected = matplotlib.colors.to_hex(cell["fill_rgba"], keep_alpha=False)
            if not match or match.group(1).lower() != expected.lower():
                errors.append(f"{figure_map['id']}: heatmap rendered color mismatch {cell['id']}")


def verify_points(work, spec, figure, fm, errors):
    for panel in fm["panels"]:
        sub = panel_subset(work, figure, panel)
        points = panel["elements"].get("points")
        if points is None:
            continue
        by_id = sub.set_index("__source_row__", drop=False)
        if len(points) != len(sub):
            errors.append(f"{fm['id']} panel {panel['label']}: {len(points)} points for {len(sub)} retained rows")
        for point in points:
            row = point["source_row"]
            if row not in by_id.index:
                errors.append(f"{fm['id']}: point source_row {row} absent from retained input")
                continue
            source = by_id.loc[row]
            if isinstance(source, pd.DataFrame):
                errors.append(f"{fm['id']}: duplicate source-row binding {row}")
                continue
            if figure["type"] in {"scatter", "line"}:
                declaration = spec["fields"][figure["x"]]
                actual_x = source[figure["x"]]
                if not values_equal(actual_x, point["x"], declaration["role"]):
                    errors.append(f"{fm['id']}: x mismatch at source_row {row}")
                if not close(source[figure["y"]], point["y"], tol=1e-10):
                    errors.append(f"{fm['id']}: y mismatch at source_row {row}")
                expected_x = float(mdates.date2num(pd.Timestamp(actual_x).to_pydatetime())) if declaration["role"] == "datetime" else float(actual_x)
                if not close(expected_x, point["x_plot"], tol=1e-8):
                    errors.append(f"{fm['id']}: numeric x projection mismatch at source_row {row}")
            elif figure["type"] in {"box", "violin"}:
                if not close(source[figure["y"]], point["y"], tol=1e-10):
                    errors.append(f"{fm['id']}: raw box/violin point mismatch at source_row {row}")


def series_name(fm, index):
    return fm["series"][index]["value"]


def verify_bars(work, figure, fm, errors):
    definition = fm["panels"][0].get("error")
    for panel in fm["panels"]:
        sub = panel_subset(work, figure, panel)
        for bar in panel["elements"].get("bars", []):
            category, series_id = bar["category"], bar["series"]
            selection = sub.loc[sub[figure["x"]] == category]
            if figure.get("group"):
                selection = selection.loc[selection[figure["group"]] == series_name(fm, series_id)]
            vals = selection[figure["y"]].to_numpy(dtype=float)
            statistic = bar["statistic"]
            if statistic == "raw":
                if len(vals) <= bar["raw_index"] or not close(vals[bar["raw_index"]], bar["value"], tol=1e-10) or bar["n"] != 1:
                    errors.append(f"{fm['id']}: raw bar mismatch {bar['id']}")
                continue
            n = len(vals)
            if bar["n"] != n or set(bar["source_rows"]) != set(selection["__source_row__"].astype(int)):
                errors.append(f"{fm['id']}: n/source-row mismatch {bar['id']}")
            mean = float(np.mean(vals))
            if not close(mean, bar["value"], tol=1e-10):
                errors.append(f"{fm['id']}: mean mismatch {bar['id']}")
            sd = float(np.std(vals, ddof=1)) if n >= 2 else None
            sem = sd / math.sqrt(n) if sd is not None else None
            if not close(sd, bar["sd"], tol=1e-10) or not close(sem, bar["sem"], tol=1e-10):
                errors.append(f"{fm['id']}: SD/SEM mismatch {bar['id']}")
            kind = bar["error"]["kind"]
            low = high = None
            if n >= 2 and kind in {"sd", "sem"}:
                amount = sd if kind == "sd" else sem
                low, high = mean - amount, mean + amount
            elif n >= 2 and kind == "ci95":
                half = float(stats.t.ppf(0.975, n - 1)) * sem
                low, high = mean - half, mean + half
            if not close(low, bar["error"]["low"], tol=1e-10) or not close(high, bar["error"]["high"], tol=1e-10):
                errors.append(f"{fm['id']}: {kind} error semantics mismatch {bar['id']}")
            expected_definition = {"none": "none", "sd": "sample standard deviation, ddof=1", "sem": "standard error of the mean, SD/sqrt(n), ddof=1",
                                   "ci95": "two-sided 95% Student-t confidence interval of the mean"}[kind]
            if bar["error"]["definition"] != expected_definition:
                errors.append(f"{fm['id']}: error definition mismatch {bar['id']}")
        verify_comparisons(sub, figure, fm, panel, errors)


def verify_comparisons(sub, figure, fm, panel, errors):
    comparisons = panel["elements"].get("comparisons", [])
    if figure.get("p_adjust", "none") == "holm" and comparisons:
        valid = [(i, c["p_value"]) for i, c in enumerate(comparisons) if c["p_value"] is not None]
        ordered = sorted(valid, key=lambda z: z[1]); running = 0.0
        for rank, (idx, pval) in enumerate(ordered):
            running = max(running, min(1.0, (len(valid) - rank) * pval))
            if not close(comparisons[idx]["p_adjusted"], running, tol=1e-10):
                errors.append(f"{fm['id']}: Holm adjustment mismatch")
    for comp in comparisons:
        if figure.get("group"):
            base = sub.loc[sub[figure["x"]] == comp["x_category"]]
            av = base.loc[base[figure["group"]] == comp["groups"][0], figure["y"]].to_numpy(float)
            bv = base.loc[base[figure["group"]] == comp["groups"][1], figure["y"]].to_numpy(float)
        else:
            av = sub.loc[sub[figure["x"]] == comp["groups"][0], figure["y"]].to_numpy(float)
            bv = sub.loc[sub[figure["x"]] == comp["groups"][1], figure["y"]].to_numpy(float)
        if comp["n"] != [len(av), len(bv)]:
            errors.append(f"{fm['id']}: significance n mismatch")
            continue
        if min(len(av), len(bv)) < 2:
            continue
        if comp["test"] == "welch_ttest":
            result = stats.ttest_ind(av, bv, equal_var=False, alternative=comp["alternative"])
        else:
            result = stats.mannwhitneyu(av, bv, alternative=comp["alternative"])
        if not close(comp["statistic"], result.statistic, tol=1e-9) or not close(comp["p_value"], result.pvalue, tol=1e-9):
            errors.append(f"{fm['id']}: significance statistic/p mismatch")
        if figure.get("p_adjust", "none") == "none" and not close(comp["p_adjusted"], comp["p_value"], tol=1e-10):
            errors.append(f"{fm['id']}: unadjusted p mismatch")


def verify_histogram(work, figure, fm, errors):
    for panel in fm["panels"]:
        sub = panel_subset(work, figure, panel)
        edges = np.asarray(panel["bins"]["edges"], dtype=float)
        for bar in panel["elements"].get("histogram", []):
            selection = series_subset(sub, figure, series_name(fm, bar["series"]))
            vals = selection[figure["x"]].to_numpy(float)
            counts, expected_edges = np.histogram(vals, bins=edges)
            if not np.allclose(edges, expected_edges) or bar["count"] != int(counts[bar["bin"]]):
                errors.append(f"{fm['id']}: histogram count mismatch {bar['id']}")
            if not close(bar["left"], edges[bar["bin"]]) or not close(bar["right"], edges[bar["bin"] + 1]):
                errors.append(f"{fm['id']}: histogram edges mismatch {bar['id']}")
            if bar["n"] != len(vals):
                errors.append(f"{fm['id']}: histogram n mismatch {bar['id']}")


def verify_boxes(work, figure, fm, errors):
    for panel in fm["panels"]:
        sub = panel_subset(work, figure, panel)
        for box in panel["elements"].get("boxes", []):
            selection = sub.loc[sub[figure["x"]] == box["category"]]
            if figure.get("group"):
                selection = selection.loc[selection[figure["group"]] == series_name(fm, box["series"])]
            vals = selection[figure["y"]].to_numpy(float)
            if box["n"] != len(vals) or set(box["source_rows"]) != set(selection["__source_row__"].astype(int)):
                errors.append(f"{fm['id']}: box n/source rows mismatch {box['category']}")
            if len(vals) == 0:
                if any(box[key] is not None for key in ("q1", "median", "q3", "min", "max")):
                    errors.append(f"{fm['id']}: empty box contains invented statistics {box['category']}")
                continue
            expected = np.percentile(vals, [25, 50, 75], method=box["quartile_method"])
            if not all(close(a, b, tol=1e-10) for a, b in zip(expected, [box["q1"], box["median"], box["q3"]])):
                errors.append(f"{fm['id']}: quartile mismatch {box['category']}/{box['series']}")
            if not close(np.min(vals), box["min"], tol=1e-10) or not close(np.max(vals), box["max"], tol=1e-10):
                errors.append(f"{fm['id']}: min/max mismatch {box['category']}")


def verify_correlation(work, figure, fm, errors):
    panel = fm["panels"][0]
    sub = panel_subset(work, figure, panel)
    fields = figure["fields"]
    method = figure.get("method", "pearson")
    expected = sub[fields].astype(float).corr(method=method, min_periods=int(figure.get("min_periods", 2)))
    counts = sub[fields].notna().astype(int).T.dot(sub[fields].notna().astype(int))
    cmap = matplotlib.colormaps[figure.get("colormap", "viridis")]
    limits = figure.get("color_limits", [-1.0, 1.0])
    if panel["colorbar"]["limits"] != limits or figure.get("colormap", "viridis") != panel["colorbar"]["colormap"]:
        errors.append(f"{fm['id']}: colorbar declaration mismatch")
    for cell in panel["elements"].get("correlation_cells", []):
        value = expected.iloc[cell["row"], cell["column"]]
        value = float(value) if pd.notna(value) else None
        if not close(value, cell["value"], tol=1e-10) or cell["n"] != int(counts.iloc[cell["row"], cell["column"]]):
            errors.append(f"{fm['id']}: correlation/n mismatch {cell['id']}")
        normalized = 0.0 if value is None else (value - limits[0]) / (limits[1] - limits[0])
        expected_rgba = cmap(normalized)
        if not all(close(a, b, tol=1e-9) for a, b in zip(expected_rgba, cell["fill_rgba"])):
            errors.append(f"{fm['id']}: color normalization mismatch {cell['id']}")


def verify_png(path, artifact, errors):
    try:
        if path.read_bytes()[:8] != PNG_SIGNATURE:
            errors.append(f"Invalid PNG signature: {path.name}")
            return
        with Image.open(path) as image:
            image.load()
            dpi = image.info.get("dpi")
            expected = [artifact["width_mm"] / 25.4 * artifact["dpi"], artifact["height_mm"] / 25.4 * artifact["dpi"]]
            if any(abs(actual - target) > 1.01 for actual, target in zip(image.size, expected)):
                errors.append(f"PNG physical size mismatch {path.name}: {image.size} vs {expected}")
            if not dpi or any(abs(actual - artifact["dpi"]) > 0.02 for actual in dpi):
                errors.append(f"PNG DPI mismatch {path.name}: {dpi}")
    except Exception as exc:
        errors.append(f"Unreadable PNG {path.name}: {exc}")


def verify_pdf(path, artifact, errors):
    try:
        if not path.read_bytes().startswith(b"%PDF-"):
            errors.append(f"Invalid PDF signature: {path.name}")
            return
        import pymupdf
        doc = pymupdf.open(path)
        if len(doc) != 1:
            errors.append(f"PDF must contain exactly one figure page: {path.name}")
        page = doc[0]
        expected = [artifact["width_mm"] * 72 / 25.4, artifact["height_mm"] * 72 / 25.4]
        actual = [page.rect.width, page.rect.height]
        if any(abs(a - b) > 0.15 for a, b in zip(actual, expected)):
            errors.append(f"PDF physical dimensions mismatch {path.name}: {actual} vs {expected}")
        fonts = doc.get_page_fonts(0, full=True)
        if not fonts:
            errors.append(f"PDF has no declared text fonts: {path.name}")
        for font in fonts:
            xref = font[0]
            try:
                extracted = doc.extract_font(xref)
                if xref <= 0 or not extracted[3]:
                    errors.append(f"PDF font is not embedded: {font}")
            except Exception as exc:
                errors.append(f"PDF font embedding could not be confirmed: {font}: {exc}")
        doc.close()
    except Exception as exc:
        errors.append(f"Unreadable PDF {path.name}: {exc}")


def verify_text(svg_root, caption_text, fm, figure, errors):
    text = " ".join(svg_root.itertext())
    for panel in fm["panels"]:
        if panel["label"] not in text:
            errors.append(f"{fm['id']}: missing panel label {panel['label']}")
        for axis in ("x", "y"):
            label = panel.get(axis, {}).get("label", "")
            unit = panel.get(axis, {}).get("unit", "")
            if label and label not in text:
                errors.append(f"{fm['id']}: missing {axis}-axis label/unit {label!r}")
            if unit and unit not in label:
                errors.append(f"{fm['id']}: unit not included in axis label")
        if panel["elements"].get("comparisons"):
            if "p=" not in text:
                errors.append(f"{fm['id']}: declared significance missing rendered numeric p value")
    if figure.get("group"):
        for series in fm["series"]:
            if series["label"] not in text:
                errors.append(f"{fm['id']}: legend lacks series {series['label']!r}")
    if fm["type"] == "grouped_bar" and "n=" not in text:
        errors.append(f"{fm['id']}: sample sizes not rendered")
    if fm["type"] == "correlation_heatmap" and panel["colorbar"]["label"] not in text:
        errors.append(f"{fm['id']}: colorbar label missing")
    if fm["caption"] not in caption_text:
        errors.append(f"{fm['id']}: caption.md does not contain exact declared caption")
    if fm["type"] == "grouped_bar" and fm["panels"][0]["statistic"] == "mean":
        definition = fm["panels"][0]["error"]["definition"]
        if definition not in fm["caption"]:
            errors.append(f"{fm['id']}: caption lacks explicit error-bar semantics")
    if "Source SHA-256" not in fm["caption"] or "Missing policy" not in fm["caption"]:
        errors.append(f"{fm['id']}: caption lacks source hash/change policy")


def verify(output_dir):
    root = Path(output_dir).resolve()
    errors = []
    try:
        spec = json.loads((root / "viz_spec.json").read_text(encoding="utf-8-sig"))
        manifest = json.loads((root / "figure_map.json").read_text(encoding="utf-8-sig"))
        run = json.loads((root / "run.json").read_text(encoding="utf-8-sig"))
        caption_text = (root / "caption.md").read_text(encoding="utf-8-sig")
    except Exception as exc:
        return [f"Required artifact unreadable: {exc}"]
    if digest(root / "figure_map.json") != run.get("figure_map_sha256"):
        errors.append("figure_map.json hash mismatch with run.json; mapping was modified or replaced")
    if digest(root / "viz_spec.json") != run.get("spec_sha256") or manifest.get("spec_sha256") != run.get("spec_sha256"):
        errors.append("viz_spec hash chain mismatch")
    if manifest.get("case_id") != spec.get("case_id"):
        errors.append("case_id mismatch")
    code_path = root / "visualize.py"
    if not code_path.is_file() or digest(code_path) != manifest.get("code_sha256"):
        errors.append("Editable visualize.py source hash mismatch")
    by_id = {f.get("id"): f for f in spec.get("figures", [])}
    if len(manifest.get("figures", [])) != len(by_id):
        errors.append("Figure count differs between specification and map")
    for source in manifest.get("inputs", []):
        path = root / source["path"]
        if not path.is_file() or digest(path) != source["sha256"]:
            errors.append(f"Input snapshot hash mismatch: {source.get('name')}")
    for fm in manifest.get("figures", []):
        figure = by_id.get(fm.get("id"))
        if figure is None:
            errors.append(f"Undeclared figure in map: {fm.get('id')}")
            continue
        try:
            work, source_name, source_path = filtered_source(root, spec, figure)
            if source_name != fm["source"]["name"] or digest(source_path) != fm["source"]["sha256"]:
                errors.append(f"{fm['id']}: source binding/hash mismatch")
            csv_path = root / fm["data_csv"]["path"]
            exported = pd.read_csv(csv_path, dtype=object)
            expected_rows = work["__source_row__"].astype(int).tolist()
            if exported["__source_row__"].astype(int).tolist() != expected_rows:
                errors.append(f"{fm['id']}: exported source CSV row IDs/order differ from declared data policy")
            if digest(csv_path) != fm["data_csv"]["sha256"] or fm["data_csv"]["rows"] != len(work):
                errors.append(f"{fm['id']}: source CSV hash/row count mismatch")
            indexed_export = exported.set_index("__source_row__", drop=False)
            for name in field_names(figure):
                role = spec["fields"][name]["role"]
                for source_row, raw_value in zip(work["__source_row__"], work[name]):
                    if source_row not in indexed_export.index:
                        continue  # already reported above
                    exported_value = indexed_export.loc[source_row, name]
                    if pd.isna(raw_value) and pd.isna(exported_value):
                        continue
                    if not values_equal(raw_value, exported_value, role):
                        errors.append(f"{fm['id']}: exported CSV value mismatch {name} at source_row {source_row}")
                        break
            if fm["quality"]["plotted_rows"] != len(work):
                errors.append(f"{fm['id']}: declared plotted_rows differs from retained raw input")
            for panel in fm["panels"]:
                expected_panel = panel_subset(work, figure, panel)
                if panel["rows"] != len(expected_panel):
                    errors.append(f"{fm['id']}: panel n mismatch {panel['label']}")
            verify_points(work, spec, figure, fm, errors)
            if fm["type"] == "grouped_bar":
                verify_bars(work, figure, fm, errors)
            elif fm["type"] == "histogram":
                verify_histogram(work, figure, fm, errors)
            elif fm["type"] in {"box", "violin"}:
                verify_boxes(work, figure, fm, errors)
            elif fm["type"] == "correlation_heatmap":
                verify_correlation(work, figure, fm, errors)
            for fmt, artifact in fm["artifacts"].items():
                path = root / artifact["path"]
                if not path.is_file() or digest(path) != artifact["sha256"]:
                    errors.append(f"{fm['id']}: {fmt} artifact hash mismatch (tampering or stale map)")
            svg_path = root / fm["artifacts"]["svg"]["path"]
            try:
                svg_root = ET.parse(svg_path).getroot()
                expected_width, expected_height = f"{fm['export']['width_mm']}mm", f"{fm['export']['height_mm']}mm"
                if svg_root.attrib.get("width") != expected_width or svg_root.attrib.get("height") != expected_height:
                    errors.append(f"{fm['id']}: SVG physical dimensions mismatch")
                if not any(element.tag.endswith("text") for element in svg_root.iter()):
                    errors.append(f"{fm['id']}: SVG contains no editable text elements")
                check_svg_geometry(svg_root, fm, errors)
                verify_text(svg_root, caption_text, fm, figure, errors)
            except Exception as exc:
                errors.append(f"{fm['id']}: SVG parse/geometry failure: {exc}")
            verify_png(root / fm["artifacts"]["png"]["path"], fm["artifacts"]["png"], errors)
            verify_pdf(root / fm["artifacts"]["pdf"]["path"], fm["artifacts"]["pdf"], errors)
            # Independent source-to-SVG projection checks, not only stored map equality.
            for panel in fm["panels"]:
                left, top, right, bottom = panel["axes_bbox_svg"]
                for point in panel["elements"].get("points", []):
                    xval = point.get("x_plot", point.get("x_pos")); yval = point.get("y_plot", point.get("y"))
                    xp = xval; yp = yval
                    xl = panel["x"]["limits"]; yl = panel["y"]["limits"]
                    if panel["x"]["scale"] == "log":
                        if xval <= 0: errors.append(f"{fm['id']}: nonpositive log value"); continue
                        xp, xl = math.log10(xval), [math.log10(v) for v in xl]
                    if panel["y"]["scale"] == "log":
                        if yval <= 0: errors.append(f"{fm['id']}: nonpositive log value"); continue
                        yp, yl = math.log10(yval), [math.log10(v) for v in yl]
                    xexp = left + (xp - xl[0]) / (xl[1] - xl[0]) * (right - left)
                    yexp = bottom - (yp - yl[0]) / (yl[1] - yl[0]) * (bottom - top)
                    if not close(xexp, point["x_svg"]) or not close(yexp, point["y_svg"]):
                        errors.append(f"{fm['id']}: source-to-SVG affine projection mismatch at source_row {point['source_row']}")
        except Exception as exc:
            errors.append(f"{fm['id']}: independent recomputation failed: {exc}")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--report")
    args = parser.parse_args(argv)
    errors = verify(args.output_dir)
    report = {"status": "passed" if not errors else "failed", "output_dir": str(Path(args.output_dir).resolve()),
              "checks": ["input/source CSV/spec/map/artifact hashes", "raw point values and SVG marker coordinates", "bars/histogram counts/SD/SEM/CI/error geometry",
                         "box quartiles/series/n", "correlation coefficients/pairwise n/cell colors/colorbar", "unit/legend/panel/caption text",
                         "SVG/PDF/PNG signatures, physical dimensions and PNG DPI"], "errors": errors}
    report_path = Path(args.report) if args.report else Path(args.output_dir) / "verification.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "error_count": len(errors), "report": str(report_path)}, ensure_ascii=False))
    if errors:
        for error in errors:
            print("ERROR:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
