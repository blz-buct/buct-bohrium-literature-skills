# -*- coding: utf-8 -*-
"""Contract tests for the cite-loom CLI.

Run from the bundle root:

    python -m unittest discover -s tests -q

Covers: the normal fixtures, empty input, GBK bytes, malformed records, missing
and directory paths, the 5 MB size guard, CRLF input, --strict, the --self-test
contract, byte-identical --json across runs and a >1 MB performance probe.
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
import refs  # noqa: E402

FIX = DATA / "fixtures"


def run(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = refs.main(argv)
    return rc, err.getvalue()


def self_test_line():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            refs.main(["--self-test"])
        except SystemExit as exc:
            return exc.code, out.getvalue().strip()
    return None, out.getvalue().strip()


class RefsContractTest(unittest.TestCase):
    def test_normal_fixtures_and_deterministic_json(self):
        with tempfile.TemporaryDirectory() as td:
            one = Path(td) / "one.json"
            two = Path(td) / "two.json"
            rc1, _ = run(["check", "--entries", str(FIX / "entries_a.json"),
                          "--body", str(FIX / "body_a.json"), "--out", str(one),
                          "--json", str(one)])
            rc2, _ = run(["check", "--in", str(FIX / "entries_a.json"),
                          "--body", str(FIX / "body_a.json"), "--out", str(two),
                          "--json", str(two)])
            self.assertEqual((rc1, rc2), (0, 0))
            self.assertEqual(one.read_bytes(), two.read_bytes())
            report = json.loads(one.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["entries"]["total"], 8)
            parsed = Path(td) / "parsed.json"
            rc, _ = run(["parse", "--entries", str(FIX / "entries_a.json"),
                         "--out", str(parsed)])
            self.assertEqual(rc, 0)
            self.assertEqual(len(json.loads(parsed.read_text(encoding="utf-8"))["entries"]), 8)

    def test_self_test_contract(self):
        code, line = self_test_line()
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("SELF-TEST OK "), line)
        passed, total = line.split()[-1].split("/")
        self.assertEqual(passed, total)

    def test_self_test_covers_at_least_fifteen_assertions(self):
        code, line = self_test_line()
        self.assertEqual(code, 0)
        passed, total = line.split()[-1].split("/")
        self.assertEqual(passed, total)
        self.assertGreaterEqual(int(total), 15)

    def test_findings_level_failure_is_exit_one(self):
        with tempfile.TemporaryDirectory() as td:
            rc, _ = run(["check", "--entries", str(FIX / "entries_b.json"),
                         "--body", str(FIX / "body_b.json"),
                         "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 1)
            rc, _ = run(["check", "--entries", str(FIX / "entries_b.json"),
                         "--body", str(FIX / "body_b.json"),
                         "--out", str(Path(td) / "o.json"), "--allow-fail"])
            self.assertEqual(rc, 0)

    def test_json_and_out_payloads_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.json"
            js = Path(td) / "copy.json"
            rc, err = run(["check", "--entries", str(FIX / "entries_a.json"),
                           "--body", str(FIX / "body_a.json"),
                           "--out", str(out), "--json", str(js)])
            self.assertEqual(rc, 0, err)
            self.assertEqual(out.read_bytes(), js.read_bytes())

    def test_missing_required_argument_is_exit_two(self):
        rc, err = run(["check", "--body", str(FIX / "body_a.json")])
        self.assertEqual(rc, 2)
        self.assertIn("error: missing_argument:", err)

    def test_version_and_help_contract(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                refs.main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("cite-loom 1.1.0", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                refs.main(["--help"])
        self.assertIn("EXAMPLE", buf.getvalue())

    def test_empty_input_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            empty = Path(td) / "empty.json"
            empty.write_bytes(b"")
            rc, err = run(["check", "--entries", str(empty),
                           "--body", str(FIX / "body_a.json"),
                           "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: empty_input:", err)

    def test_gbk_bytes_are_decoded(self):
        with tempfile.TemporaryDirectory() as td:
            raw = (FIX / "entries_a.json").read_text(encoding="utf-8")
            gbk = Path(td) / "entries_gbk.json"
            gbk.write_bytes(raw.encode("gb18030"))
            out = Path(td) / "out.json"
            rc, err = run(["check", "--entries", str(gbk),
                           "--body", str(FIX / "body_a.json"),
                           "--out", str(out), "--json", str(out)])
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))
                             ["entries"]["total"], 8)

    def test_malformed_records_report_invalid_input(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.json"
            bad.write_text(json.dumps({"entries": [{"id": "X"}]}), encoding="utf-8")
            rc, err = run(["check", "--entries", str(bad),
                           "--body", str(FIX / "body_a.json"),
                           "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: invalid_entries:", err)
            bad_body = Path(td) / "badbody.json"
            bad_body.write_text(json.dumps({"blocks": [{"id": 1}]}), encoding="utf-8")
            rc, err = run(["check", "--entries", str(FIX / "entries_a.json"),
                           "--body", str(bad_body), "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: invalid_body:", err)
            broken = Path(td) / "broken.json"
            broken.write_text('{"entries": [}', encoding="utf-8")
            rc, err = run(["parse", "--entries", str(broken),
                           "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: bad_json:", err)

    def test_size_guard_refuses_oversized_input(self):
        with tempfile.TemporaryDirectory() as td:
            big = Path(td) / "big.json"
            big.write_bytes(b" " * (5 * 1024 * 1024 + 1))
            started = time.perf_counter()
            rc, err = run(["parse", "--entries", str(big), "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: input_too_large:", err)
            self.assertLess(time.perf_counter() - started, 2.0)

    def test_missing_path_and_directory_are_input_errors(self):
        with tempfile.TemporaryDirectory() as td:
            rc, err = run(["parse", "--entries", str(Path(td) / "nope.json"),
                           "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: missing_input:", err)
            rc, err = run(["parse", "--entries", td, "--out", str(Path(td) / "o.json")])
            self.assertEqual(rc, 2)
            self.assertIn("error: path_is_dir:", err)

    def test_strict_escalates_warnings(self):
        rc, err = run(["check", "--entries", str(FIX / "entries_c.json"),
                       "--body", str(FIX / "body_c.json"),
                       "--out", str(Path(tempfile.mkdtemp()) / "o.json"), "--strict"])
        self.assertEqual(rc, 2)
        self.assertIn("error: strict:", err)

    def test_crlf_and_one_megabyte_stay_fast(self):
        with tempfile.TemporaryDirectory() as td:
            body = json.loads((FIX / "body_a.json").read_text(encoding="utf-8"))
            crlf = Path(td) / "body_crlf.json"
            crlf.write_text(json.dumps(body, ensure_ascii=False, indent=1)
                            .replace("\n", "\r\n"), encoding="utf-8")
            out = Path(td) / "o.json"
            rc, err = run(["check", "--entries", str(FIX / "entries_a.json"),
                           "--body", str(crlf), "--out", str(out)])
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["status"], "pass")

            sent = "在污水处理系统中，曝气控制与膜污染的关系已有大量研究[%d]，本文进一步讨论。"
            chunks, i, total_chars = [], 1, 0
            while total_chars < 1024 * 1024:
                piece = sent % (i % 300 + 1)
                chunks.append(piece)
                total_chars += len(piece)
                i += 1
            big_body = Path(td) / "bigbody.json"
            big_body.write_text(json.dumps(
                {"blocks": [{"id": "p1", "kind": "body", "text": "".join(chunks)}]},
                ensure_ascii=False), encoding="utf-8")
            self.assertGreater(big_body.stat().st_size, 1024 * 1024)
            started = time.perf_counter()
            rc, err = run(["check", "--entries", str(FIX / "entries_a.json"),
                           "--body", str(big_body), "--out", str(Path(td) / "b.json"),
                           "--allow-fail"])
            elapsed = time.perf_counter() - started
            self.assertIn(rc, (0, 1), err)
            self.assertLess(elapsed, 5.0)

    def test_validate_flag_accepts_a_real_payload(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "validated.json"
            rc, err = run(["check", "--entries", str(FIX / "entries_a.json"),
                           "--body", str(FIX / "body_a.json"), "--out", str(out),
                           "--validate"])
            self.assertEqual(rc, 0, err)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["entries"]["total"], 8)

    def test_validate_rejects_a_doctored_payload_with_schema_error(self):
        real = refs.check

        def doctored(entries, body):
            report = real(entries, body)
            report.pop("status")
            return report

        refs.check = doctored
        try:
            with tempfile.TemporaryDirectory() as td:
                out = Path(td) / "doctored.json"
                rc, err = run(["check", "--entries", str(FIX / "entries_a.json"),
                               "--body", str(FIX / "body_a.json"), "--out", str(out),
                               "--validate"])
        finally:
            refs.check = real
        self.assertEqual(rc, 2)
        self.assertIn("error: E_SCHEMA:", err)
        self.assertIn("missing required key 'status'", err)
        self.assertFalse(out.exists())

    def test_timeout_is_exit_two_on_a_big_input(self):
        with tempfile.TemporaryDirectory() as td:
            sent = "曝气控制与膜污染的关系已有研究[%d]，本文继续讨论。"
            blocks, i, total = [], 1, 0
            while total < 1024 * 1024:
                piece = sent % (i % 250 + 1)
                blocks.append({"id": "p%d" % i, "kind": "body", "text": piece})
                total += len(piece)
                i += 1
            big = Path(td) / "bigbody.json"
            big.write_text(json.dumps({"blocks": blocks}, ensure_ascii=False),
                           encoding="utf-8")
            out = Path(td) / "out.json"
            started = time.perf_counter()
            rc, err = run(["check", "--entries", str(FIX / "entries_a.json"),
                           "--body", str(big), "--out", str(out),
                           "--timeout", "0.001", "--allow-fail"])
            self.assertEqual(rc, 2, err)
            self.assertEqual(err.strip(), "error: E_TIMEOUT: exceeded 0.001s")
            self.assertLess(time.perf_counter() - started, 5.0)
            self.assertFalse(out.exists())

    def test_two_concurrent_processes_write_two_valid_outputs(self):
        script = str(DATA / "refs.py")
        with tempfile.TemporaryDirectory() as td:
            procs = []
            for tag in ("one", "two"):
                out = Path(td) / tag / "report.json"
                out.parent.mkdir(parents=True, exist_ok=True)
                procs.append((out, subprocess.Popen(
                    [sys.executable, script, "check",
                     "--entries", str(FIX / "entries_a.json"),
                     "--body", str(FIX / "body_a.json"),
                     "--out", str(out), "--json", str(out), "--validate"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)))
            for out, proc in procs:
                _, err = proc.communicate(timeout=60)
                self.assertEqual(proc.returncode, 0, err.decode("utf-8", "replace"))
                payload = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(payload["status"], "pass")
                self.assertEqual(payload["entries"]["total"], 8)
                self.assertEqual(sorted(p.name for p in out.parent.iterdir()),
                                 ["report.json"])
            left = sorted(p.name for p in Path(td).rglob("*.tmp"))
            self.assertEqual(left, [])
            self.assertEqual(procs[0][0].read_bytes(), procs[1][0].read_bytes())


    def test_brief_prints_exactly_one_json_line(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "r.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = refs.main(["check", "--in", str(FIX / "entries_a.json"),
                                "--out", str(out), "--json", str(out),
                                "--brief"])
            self.assertEqual(rc, 0)
            parsed = []
            for line in buf.getvalue().splitlines():
                try:
                    parsed.append(json.loads(line))
                except ValueError:
                    pass
            self.assertEqual(len(parsed), 1)
            brief = parsed[0]
            self.assertEqual(brief["case_id"], "entries_a.json")
            self.assertEqual(brief["status"], "pass")
            self.assertEqual(brief["counts"],
                             {"duplicates": 0, "entries": 8, "errors": 0, "markers": 8})
            self.assertEqual(brief["missing"], 0)
            self.assertIsInstance(brief["elapsed_ms"], int)


    def test_review_prints_five_dimension_pass_table(self):
        with tempfile.TemporaryDirectory() as td:
            plain = Path(td) / "plain.json"
            reviewed = Path(td) / "reviewed.json"
            rc_plain = refs.main(["check", "--in", str(FIX / "entries_a.json"),
                                  "--out", str(plain)])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_review = refs.main(["check", "--in", str(FIX / "entries_a.json"),
                                       "--out", str(reviewed), "--review"])
            self.assertEqual((rc_plain, rc_review), (0, 0))
            self.assertEqual(plain.read_bytes(), reviewed.read_bytes())
            out = buf.getvalue()
            for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
                self.assertIn(dim, out)
            self.assertIn("review: 5/5 PASS", out)


class ScaffoldContract(unittest.TestCase):
    """The --scaffold start-here call an agent makes before filling the report."""

    def test_scaffold_writes_a_complete_empty_skeleton(self):
        with tempfile.TemporaryDirectory() as td:
            one = Path(td) / "one.json"
            two = Path(td) / "two.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc1 = refs.main(["--scaffold", "--out", str(one)])
            with contextlib.redirect_stdout(io.StringIO()):
                rc2 = refs.main(["--scaffold", "--out", str(two)])
            self.assertEqual((rc1, rc2), (0, 0))
            lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1)
            self.assertRegex(lines[0], r"^scaffold: .+ \(fields=\d+ todo=\d+\)$")
            payload = json.loads(one.read_text(encoding="utf-8"))
            for key in ("status", "entries", "duplicates", "numbering",
                        "placement", "marks", "needs_review", "verification",
                        "errors", "_todo"):
                self.assertIn(key, payload)
            self.assertEqual(payload["status"], "")
            self.assertEqual(payload["entries"]["total"], 0)
            self.assertEqual(payload["entries"]["parsed"][0]["id"], "")
            self.assertEqual(payload["duplicates"]["count"], 0)
            self.assertEqual(payload["marks"][0]["raw"], "")
            self.assertEqual(payload["errors"], [])
            self.assertGreaterEqual(len(payload["_todo"]), 8)
            self.assertTrue(all(isinstance(x, str) and x.strip()
                                for x in payload["_todo"]))
            self.assertEqual(one.read_bytes(), two.read_bytes())

    def test_scaffold_echoes_output_contract_names(self):
        case = {"case_id": "hidden-7",
                "output_contract": {"fields": ["status", "numbering", "marks"]}}
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "case.json"
            cp.write_text(json.dumps(case), encoding="utf-8")
            out = Path(td) / "draft.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = refs.main(["--scaffold", "--case", str(cp), "--out", str(out)])
            self.assertEqual(rc, 0)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(sorted(payload["contract"]),
                             ["marks", "numbering", "status"])
            self.assertTrue(all(v == "" for v in payload["contract"].values()))
            self.assertIn("contract.status:", "\n".join(payload["_todo"]))
            self.assertEqual(payload["status"], "")
            self.assertNotIn("hidden-7", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
