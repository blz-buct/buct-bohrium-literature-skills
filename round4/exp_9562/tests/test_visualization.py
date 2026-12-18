#!/usr/bin/env python3
"""End-to-end synthetic tests; no downloaded or formal benchmark data."""
from __future__ import annotations

import copy
import difflib
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "resources"))
import visualize
import verify_visualization

PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#000000"]


class SyntheticVisualizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="viz-synthetic-")
        self.root = Path(self.temp.name)
        self.counter = 0
        self.data = pd.DataFrame({
            "xcat": ["A"] * 6 + ["B"] * 6,
            "grp": ["g1", "g2"] * 6,
            "y": [1., 2., 2., 4., 3., 5., 3., 4., 5., 6., 7., 9.],
            "seq": [0., 0., 1., 1., 2., 2., 3., 3., 4., 4., 5., 5.],
            "time": ["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02", "2024-01-03", "2024-01-03"] * 2,
            "x": [1., 1.5, 2., 2.5, 3., 3.5, 4., 4.5, 5., 5.5, 6., 6.5],
            "a": [1., 2., 2., 4., 3., 5., 3., 4., 5., 6., 7., 9.],
            "b": [2., 3., 1., 5., 4., 4., 6., 3., 8., 5., 9., 8.],
            "c": [4., 1., 3., 2., 6., 2., 5., 3., 7., 4., 8., 5.],
        })

    def tearDown(self):
        self.temp.cleanup()

    def spec(self):
        return {
            "spec_version": "1.0", "case_id": "synthetic-tests",
            "task": "Synthetic regression tests only; not a formal benchmark answer.",
            "sources": {"main": {"path": "data.csv", "format": "csv"}},
            "fields": {
                "xcat": {"role": "category", "label": "Treatment", "unit": ""},
                "grp": {"role": "category", "label": "Series", "unit": ""},
                "y": {"role": "continuous", "label": "Response", "unit": "MPa"},
                "seq": {"role": "sequence", "label": "Sequence", "unit": "index"},
                "time": {"role": "datetime", "label": "Time", "unit": "date", "datetime_format": "%Y-%m-%d"},
                "x": {"role": "continuous", "label": "Concentration", "unit": "mg/L"},
                "a": {"role": "continuous", "label": "Alpha", "unit": "MPa"},
                "b": {"role": "continuous", "label": "Beta", "unit": "mm"},
                "c": {"role": "continuous", "label": "Gamma", "unit": "%"},
            },
            "data_policy": {"missing": "fail", "duplicates": "keep", "max_categories": 8, "max_facets": 4},
            "palette": {"name": "Okabe-Ito", "colors": PALETTE},
            "font": {"family": ["DejaVu Sans"], "size_pt": 8},
            "export": {"width_mm": 120, "height_mm": 82, "dpi": 300}, "figures": [],
        }

    def write_case(self, spec, data=None):
        if data is None:
            data = self.data
        data.to_csv(self.root / "data.csv", index=False)
        path = self.root / "spec.json"
        path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        return path

    def render(self, figure, data=None, mutate=None, expect_errors=False):
        spec = self.spec()
        spec["figures"] = [figure]
        if mutate:
            mutate(spec)
        path = self.write_case(spec, data)
        self.counter += 1
        out = self.root / f"out_{self.counter:02d}"
        summary = visualize.run_spec(path, out)
        errors = verify_visualization.verify(out)
        if not expect_errors:
            self.assertEqual([], errors, msg="\n".join(errors))
        return out, summary, errors

    def test_01_scatter_exact_values_and_signatures(self):
        fig = {"id": "scatter", "type": "scatter", "x": "x", "y": "y", "group": "grp", "n_labels": True}
        out, summary, _ = self.render(fig)
        manifest = json.loads((out / "figure_map.json").read_text())
        points = manifest["figures"][0]["panels"][0]["elements"]["points"]
        by_row = {p["source_row"]: p for p in points}
        self.assertEqual(1.0, by_row[0]["x"]); self.assertEqual(1.0, by_row[0]["y"])
        self.assertEqual(6.5, by_row[11]["x"]); self.assertEqual(9.0, by_row[11]["y"])
        self.assertTrue((out / manifest["figures"][0]["artifacts"]["svg"]["path"]).read_bytes().lstrip().startswith(b"<?xml"))
        self.assertTrue((out / manifest["figures"][0]["artifacts"]["pdf"]["path"]).read_bytes().startswith(b"%PDF-"))
        self.assertTrue((out / manifest["figures"][0]["artifacts"]["png"]["path"]).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_02_histogram_bin_counts(self):
        fig = {"id": "hist", "type": "histogram", "x": "y", "bins": {"edges": [0, 2, 4, 6, 10]}}
        out, _, _ = self.render(fig)
        m = json.loads((out / "figure_map.json").read_text())
        bars = m["figures"][0]["panels"][0]["elements"]["histogram"]
        self.assertEqual([1, 4, 4, 3], [b["count"] for b in bars])

    def test_03_box_group_series_and_sample_sizes(self):
        fig = {"id": "box", "type": "box", "x": "xcat", "y": "y", "group": "grp", "show_points": True}
        out, _, _ = self.render(fig)
        m = json.loads((out / "figure_map.json").read_text())
        boxes = m["figures"][0]["panels"][0]["elements"]["boxes"]
        self.assertEqual([3] * 4, [b["n"] for b in boxes])
        self.assertEqual(2.0, boxes[0]["median"])
        self.assertTrue(all(b["source_rows"] for b in boxes))

    def test_04_violin_and_small_sample_honesty(self):
        fig = {"id": "violin", "type": "violin", "x": "xcat", "y": "y", "group": "grp", "show_points": True}
        out, summary, _ = self.render(fig)
        self.assertEqual("passed", summary["status"])
        single = self.data.iloc[:1].copy()
        out2, summary2, _ = self.render(fig, data=single)
        self.assertEqual("partial", summary2["status"])
        self.assertTrue(any(w["code"] == "insufficient_violin" for w in summary2["warnings"]))

    def test_05_error_bar_semantics_sd_sem_ci95(self):
        for kind in ("sd", "sem", "ci95"):
            with self.subTest(kind=kind):
                fig = {"id": f"bar_{kind}", "type": "grouped_bar", "x": "xcat", "y": "y", "group": "grp",
                       "statistic": "mean", "error": {"kind": kind, "ddof": 1}}
                out, _, _ = self.render(fig)
                m = json.loads((out / "figure_map.json").read_text())
                first = m["figures"][0]["panels"][0]["elements"]["bars"][0]
                values = np.array([1., 2., 3.]); sd = values.std(ddof=1); sem = sd / np.sqrt(3)
                expected = sd if kind == "sd" else sem if kind == "sem" else 4.302652729911275 * sem
                self.assertAlmostEqual(first["error"]["high"] - first["value"], expected, places=9)
                self.assertEqual(kind, first["error"]["kind"])
                caption = (out / "caption.md").read_text()
                self.assertIn(first["error"]["definition"], caption)

    def test_06_raw_bars_no_fabricated_error(self):
        fig = {"id": "raw", "type": "grouped_bar", "x": "xcat", "y": "y", "statistic": "raw", "error": {"kind": "none"}}
        out, _, _ = self.render(fig)
        m = json.loads((out / "figure_map.json").read_text())
        bars = m["figures"][0]["panels"][0]["elements"]["bars"]
        self.assertEqual(12, len(bars)); self.assertTrue(all(b["n"] == 1 and b["error"]["low"] is None for b in bars))

    def test_07_grouped_bar_significance(self):
        fig = {"id": "sig", "type": "grouped_bar", "x": "xcat", "y": "y", "group": "grp", "statistic": "mean",
               "error": {"kind": "sem", "ddof": 1},
               "significance": [{"x_category": "A", "groups": ["g1", "g2"], "test": "welch_ttest", "alternative": "two-sided"}]}
        out, _, _ = self.render(fig)
        m = json.loads((out / "figure_map.json").read_text())
        comp = m["figures"][0]["panels"][0]["elements"]["comparisons"][0]
        self.assertEqual([3, 3], comp["n"]); self.assertIsNotNone(comp["p_value"])

    def test_08_correlation_heatmap_values_n_and_colors(self):
        fig = {"id": "corr", "type": "correlation_heatmap", "fields": ["a", "b", "c"], "method": "pearson", "color_limits": [-1, 1]}
        out, _, _ = self.render(fig)
        m = json.loads((out / "figure_map.json").read_text())
        cells = m["figures"][0]["panels"][0]["elements"]["correlation_cells"]
        self.assertEqual(9, len(cells)); self.assertTrue(all(c["n"] == 12 for c in cells))
        self.assertAlmostEqual(1.0, cells[0]["value"], places=12)
        self.assertAlmostEqual(float(self.data[["a", "b"]].corr().iloc[0, 1]), cells[1]["value"], places=12)

    def test_09_line_datetime_and_declared_sort(self):
        shuffled = self.data.iloc[[4, 0, 2, 5, 1, 3, 10, 6, 8, 11, 7, 9]].copy()
        fig = {"id": "line", "type": "line", "x": "time", "y": "y", "group": "grp", "line_order": "sort_x"}
        out, _, _ = self.render(fig, data=shuffled)
        m = json.loads((out / "figure_map.json").read_text())
        self.assertEqual("date", m["figures"][0]["panels"][0]["x"]["unit"])

    def test_10_line_rejects_unsorted_without_declaration(self):
        fig = {"id": "line_bad", "type": "line", "x": "seq", "y": "y", "group": "grp", "line_order": "input"}
        spec = self.spec(); spec["figures"] = [fig]
        path = self.write_case(spec, self.data.iloc[::-1])
        with self.assertRaisesRegex(visualize.VizError, "not monotonic"):
            visualize.run_spec(path, self.root / "bad_line")

    def test_11_positive_log_axis(self):
        fig = {"id": "log", "type": "scatter", "x": "x", "y": "y", "y_scale": "log"}
        out, _, _ = self.render(fig)
        m = json.loads((out / "figure_map.json").read_text())
        self.assertEqual("log", m["figures"][0]["panels"][0]["y"]["scale"])

    def test_12_log_rejects_nonpositive_without_filtering(self):
        data = self.data.copy(); data.loc[2, "y"] = 0
        fig = {"id": "log_bad", "type": "scatter", "x": "x", "y": "y", "y_scale": "log"}
        spec = self.spec(); spec["figures"] = [fig]; path = self.write_case(spec, data)
        with self.assertRaisesRegex(visualize.VizError, "strictly positive"):
            visualize.run_spec(path, self.root / "bad_log")

    def test_13_category_overflow_rejected(self):
        data = self.data.copy(); data["grp"] = [f"category_{i}" for i in range(len(data))]
        fig = {"id": "many", "type": "scatter", "x": "x", "y": "y", "group": "grp"}
        spec = self.spec(); spec["data_policy"]["max_categories"] = 5; spec["figures"] = [fig]
        with self.assertRaisesRegex(visualize.VizError, "exceed declared max_categories"):
            visualize.run_spec(self.write_case(spec, data), self.root / "many_categories")

    def test_14_missing_exclusion_is_audited_not_zeroed(self):
        data = self.data.copy(); data.loc[0, "y"] = np.nan
        fig = {"id": "missing", "type": "scatter", "x": "x", "y": "y"}
        def mutate(spec): spec["data_policy"]["missing"] = "exclude"
        out, _, _ = self.render(fig, data=data, mutate=mutate)
        exported = pd.read_csv(next((out / "data").glob("*.csv")))
        self.assertEqual(11, len(exported)); self.assertNotIn(0, exported["__source_row__"].tolist())
        m = json.loads((out / "figure_map.json").read_text())
        self.assertEqual(1, m["figures"][0]["quality"]["rows_excluded_for_missing"])

    def test_15_undeclared_missing_or_duplicate_policy_rejected(self):
        fig = {"id": "policy", "type": "scatter", "x": "x", "y": "y"}
        spec = self.spec(); spec["figures"] = [fig]; del spec["data_policy"]["missing"]
        with self.assertRaisesRegex(visualize.VizError, "explicitly declare"):
            visualize.run_spec(self.write_case(spec), self.root / "bad_policy")

    def test_16_duplicate_keep_and_explicit_exclude(self):
        data = pd.concat([self.data, self.data.iloc[[0]]], ignore_index=True)
        fig = {"id": "dupes", "type": "scatter", "x": "x", "y": "y"}
        out, _, _ = self.render(fig, data=data)
        self.assertEqual(13, len(pd.read_csv(next((out / "data").glob("*.csv")))))
        def mutate(spec): spec["data_policy"]["duplicates"] = "exclude_exact"
        out2, _, _ = self.render(fig, data=data, mutate=mutate)
        self.assertEqual(12, len(pd.read_csv(next((out2 / "data").glob("*.csv")))))

    def test_17_png_dpi_pixels_and_physical_dimensions(self):
        fig = {"id": "size", "type": "scatter", "x": "x", "y": "y"}
        out, _, _ = self.render(fig)
        m = json.loads((out / "figure_map.json").read_text())["figures"][0]
        artifact = m["artifacts"]["png"]
        with Image.open(out / artifact["path"]) as image:
            self.assertAlmostEqual(300, image.info["dpi"][0], places=2)
            expected = (round(120 / 25.4 * 300), round(82 / 25.4 * 300))
            self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(image.size, expected)))

    def test_18_font_missing_and_chinese_glyph_partial(self):
        fig = {"id": "font", "type": "scatter", "x": "x", "y": "y", "title": "中文缺字与超长标签 synthetic"}
        def mutate(spec): spec["font"] = {"family": ["Definitely_Not_A_Real_Font_98765"], "size_pt": 8}
        out, summary, _ = self.render(fig, mutate=mutate)
        self.assertEqual("partial", summary["status"])
        self.assertTrue(any("not installed" in w["message"] for w in summary["warnings"]))
        self.assertTrue(any("Missing glyphs" in w["message"] for w in summary["warnings"]))

    def test_19_sqlite_select_is_read_only(self):
        db = self.root / "samples.db"
        con = sqlite3.connect(db); self.data.to_sql("samples", con, index=False); con.close()
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        fig = {"id": "sqlite", "type": "scatter", "x": "x", "y": "y", "source": "main"}
        def mutate(spec): spec["sources"]["main"] = {"path": "samples.db", "format": "sqlite", "table": "samples"}
        out, _, _ = self.render(fig, mutate=mutate)
        self.assertEqual(before, hashlib.sha256(db.read_bytes()).hexdigest())
        self.assertTrue((out / "figure_map.json").is_file())

    def test_20_sqlite_write_and_multiple_statements_rejected(self):
        db = self.root / "samples.db"; con = sqlite3.connect(db); self.data.to_sql("samples", con, index=False); con.close()
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        for query in ("DELETE FROM samples", "SELECT * FROM samples; DROP TABLE samples"):
            spec = self.spec(); spec["sources"]["main"] = {"path": "samples.db", "format": "sqlite", "query": query}
            spec["figures"] = [{"id": "sql_bad", "type": "scatter", "x": "x", "y": "y"}]
            with self.assertRaises(visualize.VizError):
                visualize.run_spec(self.write_case(spec), self.root / "sql_bad")
        self.assertEqual(before, hashlib.sha256(db.read_bytes()).hexdigest())

    def test_21_png_pixel_tampering_rejected(self):
        out, _, _ = self.render({"id": "tamper_png", "type": "scatter", "x": "x", "y": "y"})
        m = json.loads((out / "figure_map.json").read_text())
        path = out / m["figures"][0]["artifacts"]["png"]["path"]
        with Image.open(path) as image:
            info = image.info
            image = image.convert("RGB"); image.putpixel((0, 0), (255, 0, 255))
            image.save(path, dpi=info.get("dpi", (300, 300)))
        errors = verify_visualization.verify(out)
        self.assertTrue(any("png artifact hash mismatch" in e for e in errors))

    def test_22_figure_map_tampering_rejected(self):
        out, _, _ = self.render({"id": "tamper_map", "type": "scatter", "x": "x", "y": "y"})
        path = out / "figure_map.json"; m = json.loads(path.read_text())
        m["figures"][0]["panels"][0]["elements"]["points"][0]["y"] = 9999
        path.write_text(json.dumps(m), encoding="utf-8")
        errors = verify_visualization.verify(out)
        self.assertTrue(any("figure_map.json hash mismatch" in e for e in errors))
        self.assertTrue(any("y mismatch" in e for e in errors))

    def test_23_source_csv_and_caption_tampering_rejected(self):
        out, _, _ = self.render({"id": "tamper_evidence", "type": "scatter", "x": "x", "y": "y"})
        m = json.loads((out / "figure_map.json").read_text())
        csv_path = out / m["figures"][0]["data_csv"]["path"]
        frame = pd.read_csv(csv_path); frame.loc[0, "y"] = 1000; frame.to_csv(csv_path, index=False)
        errors = verify_visualization.verify(out)
        self.assertTrue(any("source CSV hash" in e for e in errors))
        # A fresh valid run isolates caption tampering from the CSV failure above.
        out2, _, _ = self.render({"id": "tamper_caption", "type": "scatter", "x": "x", "y": "y"})
        with (out2 / "caption.md").open("a", encoding="utf-8") as handle: handle.write("unauthorized conclusion")
        errors2 = verify_visualization.verify(out2)
        self.assertFalse(errors2, "Appended commentary is allowed; now replace the scientific caption")
        text = (out2 / "caption.md").read_text(encoding="utf-8")
        m2 = json.loads((out2 / "figure_map.json").read_text())
        (out2 / "caption.md").write_text(text.replace(m2["figures"][0]["caption"], "invented error semantics"), encoding="utf-8")
        self.assertTrue(any("caption.md" in e for e in verify_visualization.verify(out2)))

    def test_24_vector_signature_tampering_rejected(self):
        out, _, _ = self.render({"id": "tamper_vector", "type": "scatter", "x": "x", "y": "y"})
        m = json.loads((out / "figure_map.json").read_text())
        pdf = out / m["figures"][0]["artifacts"]["pdf"]["path"]; pdf.write_bytes(b"not a PDF")
        svg = out / m["figures"][0]["artifacts"]["svg"]["path"]; svg.write_text("not svg", encoding="utf-8")
        errors = verify_visualization.verify(out)
        self.assertTrue(any("pdf artifact hash mismatch" in e for e in errors))
        self.assertTrue(any("SVG parse/geometry failure" in e for e in errors) or any("svg artifact hash" in e for e in errors))

    def test_25_scale_dual_axis_pie_and_unordered_line_guards(self):
        bad_figures = [
            {"id": "scale", "type": "scatter", "x": "x", "y": "y", "scale_bar": {"length": 1, "unit": "mm"}},
            {"id": "dual", "type": "scatter", "x": "x", "y": "y", "secondary_y": {"field": "a"}},
            {"id": "pie", "type": "pie", "x": "xcat", "y": "y"},
            {"id": "catline", "type": "line", "x": "xcat", "y": "y"},
        ]
        for fig in bad_figures:
            spec = self.spec(); spec["figures"] = [fig]
            with self.subTest(fig=fig["id"]), self.assertRaises(visualize.VizError):
                visualize.run_spec(self.write_case(spec), self.root / f"bad_{fig['id']}")

    def test_26_harbor_adapter_contract_partial(self):
        result = subprocess.run([sys.executable, str(ROOT / "resources" / "harbor_case.py"), "selftest"], capture_output=True, text=True)
        self.assertEqual(0, result.returncode, msg=result.stdout + result.stderr)
        self.assertIn("SELFTEST PASS", result.stdout)

    def test_27_reproduce_is_byte_stable_and_verified(self):
        out, _, _ = self.render({"id": "stable", "type": "scatter", "x": "x", "y": "y", "group": "grp"})
        reproduced = self.root / "reproduced"
        result = subprocess.run([sys.executable, str(out / "reproduce.py"), str(reproduced)], capture_output=True, text=True)
        self.assertEqual(0, result.returncode, msg=result.stdout + result.stderr)
        self.assertEqual([], verify_visualization.verify(reproduced))
        manifest = json.loads((out / "figure_map.json").read_text())
        reproduced_manifest = json.loads((reproduced / "figure_map.json").read_text())
        if manifest != reproduced_manifest:
            difference = "\n".join(difflib.unified_diff(json.dumps(manifest, indent=2).splitlines(),
                                                       json.dumps(reproduced_manifest, indent=2).splitlines(), lineterm=""))
            self.fail("Reproduced map differs:\n" + difference[:6000])
        relative = ["figure_map.json", manifest["figures"][0]["data_csv"]["path"]]
        relative.extend(manifest["figures"][0]["artifacts"][fmt]["path"] for fmt in ("svg", "pdf", "png"))
        for name in relative:
            self.assertEqual(hashlib.sha256((out / name).read_bytes()).hexdigest(),
                             hashlib.sha256((reproduced / name).read_bytes()).hexdigest(), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
