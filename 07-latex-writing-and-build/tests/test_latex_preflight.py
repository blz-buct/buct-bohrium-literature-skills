# -*- coding: utf-8 -*-
"""latex-preflight 回归测试（标准库 unittest，离线）。

覆盖：正常夹具、空输入、GBK 字节输入、坏文档（记录级缺陷）、5 MiB 体积上限。
在包根目录执行：python -m unittest discover -s tests -q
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

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
sys.path.insert(0, str(DATA))

import latex_lint  # noqa: E402

FIX = Path(latex_lint.__file__).resolve().parent / "fixtures"


def run_cli(argv):
    """调用 CLI 入口，返回 (exit_code, stderr)；stdout 丢弃以保持测试输出干净。"""
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        code = latex_lint.main(argv)
    return code, err.getvalue()


class LatexPreflightTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_normal_fixture(self):
        out = self.tmp / "report.json"
        code, err = run_cli(["--in", str(FIX / "minimal.tex"),
                             "--bib", str(FIX / "refs.bib"),
                             "--json", str(out)])
        self.assertEqual(code, 0, err)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["skill"], "latex-preflight")
        self.assertEqual(payload["counts"]["errors"], 0)
        self.assertTrue(payload["static_compile_ready"])
        self.assertEqual(payload["exit_code"], 0)

    def test_empty_input(self):
        empty = self.tmp / "empty.tex"
        empty.write_bytes(b"")
        code, err = run_cli(["--in", str(empty)])
        self.assertEqual(code, 2)
        self.assertIn("error: E_EMPTY:", err)
        self.assertNotIn("Traceback", err)

    def test_gbk_bytes(self):
        source = (FIX / "minimal.tex").read_text(encoding="utf-8")
        gbk = self.tmp / "gbk.tex"
        gbk.write_bytes(source.encode("gbk"))
        out = self.tmp / "gbk.json"
        code, err = run_cli(["--in", str(gbk), "--bib", str(FIX / "refs.bib"),
                             "--json", str(out)])
        self.assertEqual(code, 0, err)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["input"]["encoding"], "gb18030")
        self.assertEqual(payload["counts"]["errors"], 0)

    def test_malformed_document_exits_1(self):
        bad = self.tmp / "mangled.tex"
        bad.write_text("\\documentclass{article}\n\\begin{document}\n"
                       "只有正文，缺少收尾环境标记\n", encoding="utf-8")
        code, err = run_cli(["--in", str(bad), "--json",
                             str(self.tmp / "mangled.json")])
        self.assertEqual(code, 1, err)
        self.assertNotIn("Traceback", err)

    def test_size_guard(self):
        big = self.tmp / "big.tex"
        with open(big, "wb") as handle:
            handle.write(b"x")
            handle.truncate(latex_lint.MAX_INPUT_BYTES + 1)
        code, err = run_cli(["--in", str(big)])
        self.assertEqual(code, 2)
        self.assertIn("error: E_TOO_LARGE:", err)

    def test_directory_path(self):
        code, err = run_cli(["--in", str(self.tmp)])
        self.assertEqual(code, 2)
        self.assertIn("error: E_PATH_TYPE:", err)
        self.assertNotIn("Traceback", err)

    def test_missing_file(self):
        code, err = run_cli(["--in", str(self.tmp / "absent.tex")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_MISSING:", err)

    def test_undecodable_bytes(self):
        bad = self.tmp / "bad.tex"
        bad.write_bytes(b"\xff\xff\xff\xff")
        code, err = run_cli(["--in", str(bad)])
        self.assertEqual(code, 2)
        self.assertIn("error: E_DECODE:", err)

    def test_utf8_bom(self):
        source = (FIX / "minimal.tex").read_text(encoding="utf-8")
        bom = self.tmp / "bom.tex"
        bom.write_bytes(b"\xef\xbb\xbf" + source.encode("utf-8"))
        out = self.tmp / "bom.json"
        code, err = run_cli(["--in", str(bom), "--bib", str(FIX / "refs.bib"),
                             "--json", str(out)])
        self.assertEqual(code, 0, err)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["input"]["encoding"], "utf-8-sig")

    def test_crlf_line_endings(self):
        source = (FIX / "minimal.tex").read_text(encoding="utf-8")
        crlf = self.tmp / "crlf.tex"
        crlf.write_bytes(source.replace("\n", "\r\n").encode("utf-8"))
        out = self.tmp / "crlf.json"
        code, err = run_cli(["--in", str(crlf), "--bib", str(FIX / "refs.bib"),
                             "--json", str(out)])
        self.assertEqual(code, 0, err)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["counts"]["equations"], 1)

    def test_strict_promotes_warnings(self):
        code, err = run_cli(["--in", str(FIX / "broken_paper.tex"),
                             "--bib", str(FIX / "refs.bib"),
                             "--strict", "--json", str(self.tmp / "strict.json")])
        self.assertEqual(code, 2, err)
        payload = json.loads((self.tmp / "strict.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["status"], "strict-fail")

    def test_json_identical_across_two_runs(self):
        first = self.tmp / "a.json"
        second = self.tmp / "b.json"
        argv = ["--in", str(FIX / "broken_paper.tex"),
                "--bib", str(FIX / "refs.bib")]
        code, err = run_cli(argv + ["--json", str(first)])
        self.assertEqual(code, 1, err)
        code, err = run_cli(argv + ["--json", str(second)])
        self.assertEqual(code, 1, err)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertNotIn("elapsed", first.read_text(encoding="utf-8"))

    def test_broken_fixture_counts(self):
        code, err = run_cli(["--in", str(FIX / "broken_paper.tex"),
                             "--bib", str(FIX / "refs.bib"),
                             "--json", str(self.tmp / "broken.json")])
        self.assertEqual(code, 1, err)
        payload = json.loads((self.tmp / "broken.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["counts"]["errors"], 18)
        self.assertEqual(payload["counts"]["undefined_refs"], 8)
        self.assertEqual(payload["counts"]["equations"], 5)

    def test_missing_required_flag(self):
        code, err = run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("error: E_USAGE:", err)

    def test_version_and_self_test(self):
        self.assertRegex(latex_lint.VERSION, r"^\d+\.\d+\.\d+$")
        passed, total, failures = latex_lint.self_test()
        self.assertEqual(passed, total, failures)
        self.assertGreaterEqual(total, 15)
        code, err = run_cli(["--version"])
        self.assertEqual(code, 0, err)

    def test_help_contains_example(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                latex_lint.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("EXAMPLE", buf.getvalue())

    def test_timeout_enforced(self):
        big = self.tmp / "big.tex"
        big.write_bytes(b"\\section{s}\n" * 260000)  # ~3.1 MB, under the 5 MB cap
        started = time.perf_counter()
        code, err = run_cli(["--in", str(big), "--json", str(self.tmp / "t.json"),
                             "--timeout", "0.05"])
        self.assertEqual(code, 2, err)
        self.assertIn("error: E_TIMEOUT: exceeded 0.05s", err)
        self.assertLess(time.perf_counter() - started, 10)

    def test_timeout_zero_disables_budget(self):
        code, err = run_cli(["--in", str(FIX / "minimal.tex"),
                             "--bib", str(FIX / "refs.bib"), "--timeout", "0",
                             "--json", str(self.tmp / "ok.json")])
        self.assertEqual(code, 0, err)

    def test_concurrent_runs_are_isolated(self):
        cli = str(Path(latex_lint.__file__).resolve())
        jobs = []
        for index in (1, 2):
            argv = [sys.executable, cli,
                    "--in", str(FIX / "broken_paper.tex"),
                    "--bib", str(FIX / "refs.bib"),
                    "--json", str(self.tmp / ("c%d.json" % index)),
                    "--fixed-out", str(self.tmp / ("c%d.tex" % index))]
            jobs.append(subprocess.Popen(argv, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE))
        for job in jobs:
            job.communicate(timeout=120)
        self.assertEqual([job.returncode for job in jobs], [1, 1])
        self.assertEqual((self.tmp / "c1.json").read_bytes(),
                         (self.tmp / "c2.json").read_bytes())
        self.assertEqual((self.tmp / "c1.tex").read_bytes(),
                         (self.tmp / "c2.tex").read_bytes())
        self.assertEqual(list(self.tmp.glob(".*.tmp-*")), [])

    def test_validate_and_scaffold_contracts(self):
        """`--validate` accepts the real payload; `--scaffold` is a total skeleton."""
        env = self.tmp / "env.json"
        code, err = run_cli(["--in", str(FIX / "minimal.tex"),
                             "--bib", str(FIX / "refs.bib"), "--json", str(env)])
        self.assertEqual(code, 0, err)
        code, err = run_cli(["--json", str(env), "--validate"])
        self.assertEqual(code, 0, err)
        case = self.tmp / "case.json"
        case.write_text(json.dumps({"case_id": "c-1",
                                    "output_contract": {"fields": ["status",
                                                                   "counts"]}}),
                        encoding="utf-8")
        draft = self.tmp / "draft.json"
        code, err = run_cli(["--scaffold", "--out", str(draft),
                             "--case", str(case)])
        self.assertEqual(code, 0, err)
        skeleton = json.loads(draft.read_text(encoding="utf-8"))
        missing = [key for key in latex_lint.SCAFFOLD_REQUIRED
                   if key not in skeleton]
        self.assertEqual(missing, [])
        self.assertTrue(skeleton["_todo"], "scaffold must list what to fill")
        self.assertTrue(all(isinstance(item, str) and item
                            for item in skeleton["_todo"]))
        self.assertEqual(skeleton["_case"]["output_contract_fields"],
                         ["status", "counts"])
        self.assertEqual(skeleton["status"], "")
        self.assertEqual(skeleton["counts"]["errors"], 0)
        self.assertEqual(skeleton["defects"], [])
        self.assertIn("compile", skeleton)
        self.assertEqual(skeleton["compile"]["status"], "")
        before = draft.read_bytes()
        run_cli(["--scaffold", "--out", str(draft), "--case", str(case)])
        self.assertEqual(draft.read_bytes(), before, "scaffold is not idempotent")
        code, err = run_cli(["--scaffold"])
        self.assertEqual(code, 2, "--scaffold without --out must be a usage error")
        self.assertIn("E_USAGE", err)

    def test_validate_rejects_doctored_payload(self):
        env = self.tmp / "env.json"
        run_cli(["--in", str(FIX / "minimal.tex"), "--bib", str(FIX / "refs.bib"),
                 "--json", str(env)])
        payload = json.loads(env.read_text(encoding="utf-8"))
        payload.pop("status")
        doctored = self.tmp / "doctored.json"
        doctored.write_text(json.dumps(payload, ensure_ascii=False),
                            encoding="utf-8")
        code, err = run_cli(["--json", str(doctored), "--validate"])
        self.assertEqual(code, 2, err)
        self.assertIn("error: E_SCHEMA:", err)

    def test_brief_emits_one_json_line(self):
        out = self.tmp / "brief.json"
        stdout, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(err):
            code = latex_lint.main(["--in", str(FIX / "minimal.tex"),
                                    "--bib", str(FIX / "refs.bib"),
                                    "--json", str(out), "--brief"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("elapsed_ms=", stdout.getvalue())
        lines = [line for line in stdout.getvalue().splitlines()
                 if line.strip().startswith("{")]
        self.assertEqual(len(lines), 1, lines)
        doc = json.loads(lines[0])
        self.assertEqual(doc["input"], "minimal.tex")
        self.assertEqual(doc["status"], "ok")
        self.assertEqual(doc["counts"], {"errors": 0, "warnings": 0})
        self.assertIsInstance(doc["elapsed_ms"], int)

    def test_review_is_read_only_and_reports_five_of_five(self):
        """`--review` exits 0, names all five dimensions, and changes nothing."""
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = latex_lint.main(["--review"])
        self.assertEqual(code, 0, "bare --review must exit 0")
        self.assertIn("review: 5/5 PASS", stdout.getvalue())
        for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
            self.assertIn(dim, stdout.getvalue())
        out = self.tmp / "review.json"
        argv = ["--in", str(FIX / "broken_paper.tex"), "--bib",
                str(FIX / "refs.bib"), "--json", str(out)]
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            baseline = latex_lint.main(argv)
        written = out.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = latex_lint.main(argv + ["--review"])
        self.assertEqual(code, baseline, "review changed the exit code")
        self.assertEqual(out.read_bytes(), written, "review rewrote the JSON")

    def test_self_test_covers_new_guards(self):
        passed, total, failures = latex_lint.self_test()
        self.assertEqual(passed, total, failures)
        self.assertGreaterEqual(total, 20)


if __name__ == "__main__":
    unittest.main()
