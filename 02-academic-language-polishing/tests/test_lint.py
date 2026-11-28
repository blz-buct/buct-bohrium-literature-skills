# -*- coding: utf-8 -*-
"""Contract tests for the academic-lint CLI.

Run from the bundle root:

    python -m unittest discover -s tests -q

Covers: the normal fixture, empty input, GBK bytes, a malformed rules file, the
5 MB size guard, missing/directory paths, CRLF input, --strict escalation, the
--self-test contract and a 1 MB performance probe.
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
import lint  # noqa: E402

FIX = DATA / "fixture"


def run(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = lint.main(argv)
    return rc, err.getvalue()


def self_test_line():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            lint.main(["--self-test"])
        except SystemExit as exc:
            return exc.code, out.getvalue().strip()
    return None, out.getvalue().strip()


class LintContractTest(unittest.TestCase):
    def test_normal_fixture_and_deterministic_json(self):
        with tempfile.TemporaryDirectory() as td:
            first = Path(td) / "one.json"
            second = Path(td) / "two.json"
            fixed = str(Path(td) / "fixed.md")
            rc1, _ = run(["--input", str(FIX / "manuscript.md"), "--fixed-out", fixed,
                          "--out-json", str(first), "--json", str(first), "--quiet"])
            rc2, _ = run(["--in", str(FIX / "manuscript.md"), "--fixed-out", fixed,
                          "--out", str(second), "--json", str(second), "--quiet"])
            self.assertEqual((rc1, rc2), (0, 0))
            self.assertEqual(first.read_bytes(), second.read_bytes())
            report = json.loads(first.read_text(encoding="utf-8"))
            self.assertEqual(report["issue_count"], 18)
            self.assertEqual(report["paragraphs"], 5)
            self.assertEqual(len(report["autofix"]["applied"]), 8)

    def test_self_test_contract(self):
        code, line = self_test_line()
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("SELF-TEST OK "), line)
        passed, total = line.split()[-1].split("/")
        self.assertEqual(passed, total)

    def test_empty_input_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            empty = Path(td) / "empty.md"
            empty.write_bytes(b"")
            rc, err = run(["--input", str(empty), "--out-json", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: empty_input:", err)

    def test_gbk_bytes_are_decoded(self):
        with tempfile.TemporaryDirectory() as td:
            text = (FIX / "manuscript.md").read_text(encoding="utf-8")
            gbk = Path(td) / "gbk.md"
            gbk.write_bytes(text.encode("gb18030"))
            out = Path(td) / "out.json"
            rc, err = run(["--input", str(gbk), "--out-json", str(out), "--quiet"])
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["issue_count"], 18)

    def test_malformed_rules_report_bad_rules(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "rules.json"
            bad.write_text('{"rules": [}', encoding="utf-8")
            rc, err = run(["--input", str(FIX / "manuscript.md"), "--rules", str(bad),
                           "--out-json", str(Path(td) / "o.json"), "--quiet"])
            self.assertEqual(rc, 2)
            self.assertIn("error: bad_rules:", err)

    def test_size_guard_refuses_oversized_input(self):
        with tempfile.TemporaryDirectory() as td:
            big = Path(td) / "big.md"
            big.write_bytes(b"x" * (5 * 1024 * 1024 + 1))
            started = time.perf_counter()
            rc, err = run(["--input", str(big), "--out-json", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: input_too_large:", err)
            self.assertLess(time.perf_counter() - started, 2.0)

    def test_missing_path_and_directory_are_input_errors(self):
        with tempfile.TemporaryDirectory() as td:
            rc, err = run(["--input", str(Path(td) / "nope.md")])
            self.assertEqual(rc, 2)
            self.assertIn("error: missing_input:", err)
            rc, err = run(["--input", td])
            self.assertEqual(rc, 2)
            self.assertIn("error: path_is_dir:", err)

    def test_strict_escalates_findings(self):
        rc, err = run(["--input", str(FIX / "manuscript.md"), "--strict", "--quiet"])
        self.assertEqual(rc, 2)
        self.assertIn("error: strict:", err)
        rc, _ = run(["--input", str(FIX / "clean_reference.md"), "--strict", "--quiet"])
        self.assertEqual(rc, 0)

    def test_fail_on_returns_exit_one(self):
        rc, _ = run(["--input", str(FIX / "manuscript.md"), "--fail-on", "high", "--quiet"])
        self.assertEqual(rc, 1)
        rc, _ = run(["--input", str(FIX / "clean_reference.md"), "--fail-on", "high",
                     "--quiet"])
        self.assertEqual(rc, 0)

    def test_json_and_out_payloads_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.json"
            js = Path(td) / "copy.json"
            rc, err = run(["--input", str(FIX / "manuscript.md"), "--out-json", str(out),
                           "--json", str(js), "--quiet"])
            self.assertEqual(rc, 0, err)
            self.assertEqual(out.read_bytes(), js.read_bytes())

    def test_self_test_covers_at_least_fifteen_assertions(self):
        code, line = self_test_line()
        self.assertEqual(code, 0)
        passed, total = line.split()[-1].split("/")
        self.assertEqual(passed, total)
        self.assertGreaterEqual(int(total), 15)

    def test_version_and_help_contract(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                lint.main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("academic-lint 1.1.0", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                lint.main(["--help"])
        self.assertIn("EXAMPLE", buf.getvalue())

    def test_crlf_and_one_megabyte_stay_fast(self):
        with tempfile.TemporaryDirectory() as td:
            text = (FIX / "manuscript.md").read_text(encoding="utf-8")
            crlf = Path(td) / "crlf.md"
            crlf.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
            out = Path(td) / "o.json"
            rc, err = run(["--input", str(crlf), "--out-json", str(out), "--quiet"])
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["issue_count"], 18)

            para = ("In order to assess the performance of the proposed method, "
                    "a large number of experiments were conducted. It is worth "
                    "noting that the results are very significant, and the "
                    "method can be used in many applications. ")
            payload = "\n\n".join(para * 4 + "(%d)" % i for i in range(2400))
            big = Path(td) / "big.md"
            big.write_text(payload, encoding="utf-8")
            self.assertGreater(big.stat().st_size, 1024 * 1024)
            started = time.perf_counter()
            rc, err = run(["--input", str(big), "--out-json", str(Path(td) / "b.json"),
                           "--quiet"])
            elapsed = time.perf_counter() - started
            self.assertEqual(rc, 0, err)
            self.assertLess(elapsed, 5.0)

    # --- the three hardening requirements -----------------------------------
    def test_validate_flag_accepts_a_real_payload(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.json"
            rc, err = run(["--input", str(FIX / "manuscript.md"),
                           "--out-json", str(out), "--validate", "--quiet"])
            self.assertEqual(rc, 0, err)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "findings")
            self.assertIs(lint.validate_payload(report), report)

    def test_validate_rejects_a_doctored_payload_with_schema_error(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.json"
            original = lint.summarize

            def doctored(issues, rules, text):
                return {k: v for k, v in original(issues, rules, text).items()
                        if k != "issue_count"}

            lint.summarize = doctored
            try:
                rc, err = run(["--input", str(FIX / "manuscript.md"),
                               "--out-json", str(out), "--validate", "--quiet"])
            finally:
                lint.summarize = original
            self.assertEqual(rc, 2)
            self.assertIn("error: E_SCHEMA:", err)
            self.assertIn("missing required key 'issue_count'", err)
            self.assertFalse(out.exists(), "a rejected payload must not be written")

    def test_timeout_is_exit_two_on_a_big_input(self):
        with tempfile.TemporaryDirectory() as td:
            para = ("In order to assess the performance of the proposed method, "
                    "a large number of experiments were conducted. The results "
                    "are very significant, and the method can be used in many "
                    "applications. ")
            big = Path(td) / "big.md"
            big.write_text("\n\n".join(para * 3 + "(%d)" % i for i in range(400)),
                           encoding="utf-8")
            self.assertGreater(big.stat().st_size, 100 * 1024)
            rc, err = run(["--input", str(big), "--out-json", str(Path(td) / "o.json"),
                           "--timeout", "0.001", "--quiet"])
            self.assertEqual(rc, 2)
            self.assertIn("error: E_TIMEOUT: exceeded 0.001s", err)

    def test_two_concurrent_processes_write_two_valid_outputs(self):
        script = str(DATA / "lint.py")
        with tempfile.TemporaryDirectory() as td:
            dirs = [Path(td) / "one", Path(td) / "two"]
            procs = []
            for directory in dirs:
                directory.mkdir()
                out = directory / "report.json"
                procs.append((out, subprocess.Popen(
                    [sys.executable, script, "--input", str(FIX / "manuscript.md"),
                     "--out-json", str(out), "--out-md", str(directory / "report.md"),
                     "--validate", "--quiet"],
                    cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE)))
            payloads = []
            for out, proc in procs:
                _, err = proc.communicate(timeout=120)
                self.assertEqual(proc.returncode, 0, err.decode("utf-8", "replace"))
                payloads.append(out.read_bytes())
            self.assertEqual(payloads[0], payloads[1])
            self.assertEqual(json.loads(payloads[0])["issue_count"], 18)
            for directory in dirs:
                self.assertEqual(sorted(p.name for p in directory.iterdir()),
                                 ["report.json", "report.md"])


    def test_brief_prints_exactly_one_json_line(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "r.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = lint.main(["--in", str(FIX / "manuscript.md"),
                                "--out", str(out), "--json", str(out),
                                "--brief", "--quiet"])
            self.assertEqual(rc, 0)
            parsed = []
            for line in buf.getvalue().splitlines():
                try:
                    parsed.append(json.loads(line))
                except ValueError:
                    pass
            self.assertEqual(len(parsed), 1)
            brief = parsed[0]
            self.assertEqual(brief["case_id"], "manuscript.md")
            self.assertEqual(brief["status"], "findings")
            self.assertEqual(brief["counts"],
                             {"issues": 18, "paragraphs": 5, "sentences": 24})
            self.assertEqual(brief["missing"], 10)
            self.assertIsInstance(brief["elapsed_ms"], int)


    def test_scaffold_writes_a_complete_empty_skeleton(self):
        """--scaffold is the agent's first call: every report key, empty, plus _todo."""
        required = ("tool", "tool_version", "ruleset_version", "input", "status",
                    "paragraphs", "sentences", "issues", "issue_count", "by_rule",
                    "by_category", "by_severity", "protected_token_count",
                    "input_sha256", "autofix")
        with tempfile.TemporaryDirectory() as td:
            one = Path(td) / "one.json"
            two = Path(td) / "two.json"
            payloads = []
            for target in (one, two):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc, err = run(["--scaffold", "--out", str(target)])
                self.assertEqual(rc, 0, err)
                lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
                self.assertEqual(len(lines), 1, lines)
                self.assertRegex(lines[0], r"^scaffold: .+ \(fields=\d+ todo=\d+\)$")
                payloads.append(json.loads(target.read_text(encoding="utf-8")))
            self.assertEqual(one.read_bytes(), two.read_bytes())
            skeleton = payloads[0]
            for key in required:
                self.assertIn(key, skeleton)
            self.assertEqual(skeleton["status"], "")
            self.assertEqual(skeleton["issue_count"], 0)
            self.assertEqual(skeleton["by_rule"], {})
            self.assertEqual(skeleton["input_sha256"], "")
            self.assertEqual(skeleton["issues"][0]["rule_id"], "")
            self.assertIsInstance(skeleton["paragraphs"], int)
            todo = skeleton["_todo"]
            self.assertGreaterEqual(len(todo), 8)
            self.assertTrue(all(isinstance(t, str) and t.strip() for t in todo))

    def test_scaffold_echoes_output_contract_names(self):
        """--scaffold --case reads output_contract and lists those keys to fill."""
        with tempfile.TemporaryDirectory() as td:
            case = Path(td) / "case.json"
            case.write_text(json.dumps({
                "case_id": "hidden-01",
                "output_contract": {"fields": ["status", "issues", "by_severity"]},
            }, ensure_ascii=False), encoding="utf-8")
            out = Path(td) / "scaffold.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc, err = run(["--scaffold", "--case", str(case), "--out", str(out)])
            self.assertEqual(rc, 0, err)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(sorted(payload["contract"]),
                             ["by_severity", "issues", "status"])
            self.assertTrue(any(t.startswith("contract.status:") for t in payload["_todo"]))
            self.assertEqual(payload["status"], "")

    def test_review_prints_five_dimension_pass_table(self):
        with tempfile.TemporaryDirectory() as td:
            plain = Path(td) / "plain.json"
            reviewed = Path(td) / "reviewed.json"
            rc_plain, _ = run(["--input", str(FIX / "manuscript.md"),
                               "--out-json", str(plain), "--quiet"])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_review, _ = run(["--input", str(FIX / "manuscript.md"),
                                    "--out-json", str(reviewed), "--quiet", "--review"])
            self.assertEqual((rc_plain, rc_review), (0, 0))
            self.assertEqual(plain.read_bytes(), reviewed.read_bytes())
            out = buf.getvalue()
            for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
                self.assertIn(dim, out)
            self.assertIn("review: 5/5 PASS", out)


if __name__ == "__main__":
    unittest.main()
