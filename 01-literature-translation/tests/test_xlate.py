# -*- coding: utf-8 -*-
"""Contract tests for the xlate-term-lock CLI.

Run from the bundle root:

    python -m unittest discover -s tests -q

Covers: the normal fixture, empty input, GBK bytes, a malformed record, the
5 MB size guard, missing/directory paths, CRLF input and a 1 MB performance
probe. Every test asserts an exit code and the `error: <code>:` stderr shape.
"""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data" if (ROOT / "data").is_dir() else ROOT
sys.path.insert(0, str(DATA))
import xlate  # noqa: E402

FIX = DATA / "fixtures"


def run(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = xlate.main(argv)
    return rc, err.getvalue()


class XlateContractTest(unittest.TestCase):
    def test_brief_prints_exactly_one_json_line(self):
        """--brief adds one compact JSON line and leaves the report untouched."""
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "brief.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc, _ = run(["check", "--in", str(FIX / "xlate_case_a.json"),
                             "--out", str(out), "--json", str(out), "--brief"])
            self.assertEqual(rc, 0)
            lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
            parsed = []
            for line in lines:
                try:
                    parsed.append(json.loads(line))
                except ValueError:
                    pass
            self.assertEqual(len(parsed), 1, lines)
            compact = parsed[0]
            self.assertEqual(compact["case_id"], "A-normal")
            self.assertEqual(compact["status"], "pass")
            self.assertEqual(compact["missing"], 0)
            self.assertGreaterEqual(compact["elapsed_ms"], 0)
            self.assertEqual(compact["counts"], {"numbers": 22, "segments": 8,
                                                 "terms": 20})
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["status"],
                             "pass")

    def test_normal_fixture_passes_and_json_is_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            one = Path(td) / "one.json"
            two = Path(td) / "two.json"
            rc1, _ = run(["check", "--case", str(FIX / "xlate_case_a.json"),
                          "--out", str(one), "--json", str(one)])
            rc2, _ = run(["check", "--in", str(FIX / "xlate_case_a.json"),
                          "--out", str(two), "--json", str(two)])
            self.assertEqual((rc1, rc2), (0, 0))
            first = one.read_bytes()
            self.assertEqual(first, two.read_bytes())
            report = json.loads(first)
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["terms"]["required_checks"], 20)
            self.assertEqual(report["terms"]["satisfied"], 20)

    def test_empty_input_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            empty = Path(td) / "empty.json"
            empty.write_bytes(b"")
            rc, err = run(["check", "--case", str(empty), "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: empty_input:", err)

    def test_gbk_bytes_are_decoded_not_crashed(self):
        with tempfile.TemporaryDirectory() as td:
            text = (FIX / "xlate_case_a.json").read_text(encoding="utf-8")
            gbk = Path(td) / "gbk_case.json"
            gbk.write_bytes(text.encode("gb18030"))
            out = Path(td) / "out.json"
            rc, err = run(["check", "--case", str(gbk), "--out", str(out)])
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["status"], "pass")

    def test_malformed_record_reports_invalid_case(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.json"
            bad.write_text(json.dumps({"case_id": "x", "source_segments": []},
                                      ensure_ascii=False), encoding="utf-8")
            rc, err = run(["check", "--case", str(bad), "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: invalid_case:", err)

    def test_broken_json_reports_bad_json(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            rc, err = run(["check", "--case", str(bad), "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: bad_json:", err)

    def test_size_guard_refuses_oversized_input(self):
        with tempfile.TemporaryDirectory() as td:
            big = Path(td) / "big.json"
            big.write_bytes(b"{" + b" " * (5 * 1024 * 1024 + 1))
            started = time.perf_counter()
            rc, err = run(["check", "--case", str(big), "--out", str(Path(td) / "o.json")])
            elapsed = time.perf_counter() - started
            self.assertEqual(rc, 2)
            self.assertIn("error: input_too_large:", err)
            self.assertLess(elapsed, 2.0)

    def test_missing_path_and_directory_are_input_errors(self):
        with tempfile.TemporaryDirectory() as td:
            rc, err = run(["check", "--case", str(Path(td) / "nope.json"),
                           "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: missing_input:", err)
            rc, err = run(["check", "--case", td, "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: path_is_dir:", err)

    def test_strict_escalates_partial_warnings(self):
        with tempfile.TemporaryDirectory() as td:
            rc, err = run(["check", "--case", str(FIX / "xlate_case_c.json"),
                           "--out", str(Path(td) / "o.json"), "--strict"])
            self.assertEqual(rc, 2)
            self.assertIn("error: strict:", err)

    def test_findings_level_failure_is_exit_one(self):
        with tempfile.TemporaryDirectory() as td:
            rc, _ = run(["check", "--case", str(FIX / "xlate_case_b.json"),
                         "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 1)
            rc, _ = run(["check", "--case", str(FIX / "xlate_case_b.json"),
                         "--out", str(Path(td) / "o.json"), "--allow-fail"])
            self.assertEqual(rc, 0)

    def test_json_and_out_payloads_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.json"
            js = Path(td) / "copy.json"
            rc, err = run(["check", "--case", str(FIX / "xlate_case_a.json"),
                           "--out", str(out), "--json", str(js)])
            self.assertEqual(rc, 0, err)
            self.assertEqual(out.read_bytes(), js.read_bytes())

    def test_missing_required_argument_is_exit_two(self):
        rc, err = run(["check", "--out", "x.json"])
        self.assertEqual(rc, 2)
        self.assertIn("error: missing_argument:", err)

    def test_version_and_help_contract(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                xlate.main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("xlate-term-lock 1.1.0", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                xlate.main(["--help"])
        self.assertIn("EXAMPLE", buf.getvalue())

    def test_crlf_input_and_one_megabyte_stay_fast(self):
        with tempfile.TemporaryDirectory() as td:
            text = (FIX / "xlate_case_a.json").read_text(encoding="utf-8")
            crlf = Path(td) / "crlf.json"
            crlf.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
            rc, err = run(["check", "--case", str(crlf), "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 0, err)

            blocks = []
            for i in range(2100):
                body = ("source segment %d reports a statistically significant "
                        "improvement in membrane fouling control at 12.5 mg/L "
                        "with 2000 observations and threefold lower resistance; "
                        "the attention mechanism keeps the citation [%d]." % (i, i % 9 + 3))
                blocks.append({"id": "S%d" % (i + 1), "section": "3.%d" % (i % 9 + 1),
                               "page": i // 9 + 1, "text": body})
            case = {"case_id": "perf-1mb", "glossary": [],
                    "source_segments": blocks,
                    "draft_segments": [{"id": b["id"], "text": b["text"]}
                                       for b in blocks]}
            big = Path(td) / "perf.json"
            payload = json.dumps(case, ensure_ascii=False)
            self.assertGreater(len(payload.encode("utf-8")), 1024 * 1024)
            big.write_text(payload, encoding="utf-8")
            started = time.perf_counter()
            rc, err = run(["check", "--case", str(big), "--out", str(Path(td) / "p.json")])
            elapsed = time.perf_counter() - started
            self.assertEqual(rc, 0, err)
            self.assertLess(elapsed, 5.0)

    # --- the three hardening requirements -----------------------------------
    def test_validate_flag_accepts_a_real_payload(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.json"
            rc, err = run(["check", "--case", str(FIX / "xlate_case_a.json"),
                           "--out", str(out), "--validate"])
            self.assertEqual(rc, 0, err)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["skill"], "xlate-term-lock")
            self.assertIs(xlate.validate_payload(report), report)

    def test_validate_rejects_a_doctored_payload_with_schema_error(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.json"
            original = xlate.check_case

            def doctored(case, entries):
                return {k: v for k, v in original(case, entries).items() if k != "status"}

            xlate.check_case = doctored
            try:
                rc, err = run(["check", "--case", str(FIX / "xlate_case_a.json"),
                               "--out", str(out), "--validate"])
            finally:
                xlate.check_case = original
            self.assertEqual(rc, 2)
            self.assertIn("error: E_SCHEMA:", err)
            self.assertIn("missing required key 'status'", err)
            self.assertFalse(out.exists(), "a rejected payload must not be written")

    def test_timeout_is_exit_two_on_a_big_input(self):
        with tempfile.TemporaryDirectory() as td:
            blocks = [{"id": "S%d" % (i + 1), "section": "3.%d" % (i % 9 + 1),
                       "page": i // 9 + 1,
                       "text": "segment %d keeps 12.5 mg/L and cites [%d]."
                       % (i, i % 9 + 3)} for i in range(400)]
            case = {"case_id": "timeout-probe", "glossary": [],
                    "source_segments": blocks,
                    "draft_segments": [{"id": b["id"], "text": b["text"]} for b in blocks]}
            big = Path(td) / "big.json"
            big.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            rc, err = run(["check", "--case", str(big), "--out", str(Path(td) / "o.json"),
                           "--timeout", "0.001"])
            self.assertEqual(rc, 2)
            self.assertIn("error: E_TIMEOUT: exceeded 0.001s", err)

    def test_two_concurrent_processes_write_two_valid_outputs(self):
        script = str(DATA / "xlate.py")
        with tempfile.TemporaryDirectory() as td:
            dirs = [Path(td) / "one", Path(td) / "two"]
            procs = []
            for directory in dirs:
                directory.mkdir()
                out = directory / "report.json"
                procs.append((out, subprocess.Popen(
                    [sys.executable, script, "check",
                     "--case", str(FIX / "xlate_case_a.json"),
                     "--out", str(out), "--json", str(out), "--validate"],
                    cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE)))
            payloads = []
            for out, proc in procs:
                _, err = proc.communicate(timeout=120)
                self.assertEqual(proc.returncode, 0, err.decode("utf-8", "replace"))
                payloads.append(out.read_bytes())
            self.assertEqual(payloads[0], payloads[1])
            self.assertEqual(json.loads(payloads[0])["status"], "pass")
            for directory in dirs:
                self.assertEqual(sorted(p.name for p in directory.iterdir()),
                                 ["report.json"])


    def test_scaffold_writes_a_complete_empty_skeleton(self):
        """--scaffold exits 0, writes every report key empty plus a non-empty _todo."""
        with tempfile.TemporaryDirectory() as td:
            one = Path(td) / "s1.json"
            two = Path(td) / "s2.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc1, err1 = run(["--scaffold", "--out", str(one)])
                rc2, _ = run(["--scaffold", "--out", str(two)])
            self.assertEqual((rc1, rc2), (0, 0), err1)
            lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2, lines)
            self.assertRegex(lines[0], r"^scaffold: .+ \(fields=\d+ todo=\d+\)$")
            payload = json.loads(one.read_text(encoding="utf-8"))
            for key in ("case_id", "status", "alignment", "coverage", "terms",
                        "numbers", "citations", "formulas", "relations",
                        "evidence", "uncertainty", "glossary_used", "_todo"):
                self.assertIn(key, payload)
            self.assertEqual(payload["status"], "")
            self.assertEqual(payload["alignment"]["missing"], [])
            self.assertEqual(payload["evidence"], [{"chars": 0, "page": 0,
                                                    "section": "", "segment": ""}])
            self.assertGreaterEqual(len(payload["_todo"]), 8)
            self.assertTrue(all(isinstance(t, str) and t.strip()
                                for t in payload["_todo"]))
            self.assertEqual(one.read_bytes(), two.read_bytes())

    def test_scaffold_echoes_output_contract_names(self):
        """--scaffold --case reads output_contract and lists those keys to fill."""
        with tempfile.TemporaryDirectory() as td:
            case = Path(td) / "case.json"
            case.write_text(json.dumps({
                "case_id": "hidden-01",
                "output_contract": {"fields": ["status", "terms", "evidence"]},
                "source_segments": [{"id": "S1", "page": 1, "text": "attention mechanism."}],
                "draft_segments": [{"id": "S1", "text": "注意力机制。"}],
            }, ensure_ascii=False), encoding="utf-8")
            out = Path(td) / "s.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc, err = run(["--scaffold", "--case", str(case), "--out", str(out)])
            self.assertEqual(rc, 0, err)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(sorted(payload["contract"]), ["evidence", "status", "terms"])
            self.assertTrue(any(t.startswith("contract.status:") for t in payload["_todo"]))
            self.assertFalse(any("hidden-01" in t for t in payload["_todo"]))
            self.assertEqual(payload["case_id"], "")

    def test_review_prints_five_dimension_pass_table(self):
        """--review is read-only: same JSON, same exit code, plus one table."""
        with tempfile.TemporaryDirectory() as td:
            plain = Path(td) / "plain.json"
            reviewed = Path(td) / "reviewed.json"
            rc_plain, _ = run(["check", "--in", str(FIX / "xlate_case_a.json"),
                               "--out", str(plain), "--json", str(plain)])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_review, _ = run(["check", "--in", str(FIX / "xlate_case_a.json"),
                                    "--out", str(reviewed), "--json", str(reviewed),
                                    "--review"])
            text = buf.getvalue()
            self.assertEqual(rc_review, 0, text)
            self.assertEqual(rc_plain, rc_review)
            self.assertEqual(plain.read_bytes(), reviewed.read_bytes())
            for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
                self.assertIn(dim, text)
            self.assertIn("review: 5/5 PASS", text)


if __name__ == "__main__":
    unittest.main()
