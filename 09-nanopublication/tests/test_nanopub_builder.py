# -*- coding: utf-8 -*-
"""nanopub-builder 回归测试（标准库 unittest，离线）。

覆盖：正常夹具、空输入、GBK 字节输入、非法 claims（记录级缺陷）、5 MiB 体积上限。
在包根目录执行：python -m unittest discover -s tests -q
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
sys.path.insert(0, str(DATA))

import nanopub  # noqa: E402

FIX = Path(nanopub.__file__).resolve().parent / "fixtures"


def run_cli(argv):
    """调用 CLI 入口，返回 (exit_code, stderr)。"""
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        code = nanopub.main(argv)
    return code, err.getvalue()


class NanopubBuilderTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_normal_fixture(self):
        out = self.tmp / "nanopub.json"
        envelope = self.tmp / "envelope.json"
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(out), "--md-out", str(self.tmp / "n.md"),
                             "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["skill"], "nanopub-builder")
        self.assertEqual(payload["counts"]["assertions"], 4)
        self.assertEqual(payload["counts"]["errors"], 0)
        self.assertTrue(payload["validation"]["valid"])
        self.assertEqual(payload["exit_code"], 0)

    def test_empty_input(self):
        empty = self.tmp / "empty.json"
        empty.write_bytes(b"")
        code, err = run_cli(["--in", str(empty),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_EMPTY:", err)
        self.assertNotIn("Traceback", err)

    def test_gbk_bytes(self):
        paper_raw = (FIX / "paper_excerpt.json").read_text(encoding="utf-8")
        claims_raw = (FIX / "claims_valid.json").read_text(encoding="utf-8")
        paper = self.tmp / "paper_gbk.json"
        claims = self.tmp / "claims_gbk.json"
        paper.write_bytes(paper_raw.encode("gb18030"))
        claims.write_bytes(claims_raw.encode("gb18030"))
        envelope = self.tmp / "envelope.json"
        code, err = run_cli(["--in", str(paper), "--claims", str(claims),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md"),
                             "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["inputs"]["paper"]["encoding"], "gb18030")
        self.assertEqual(payload["counts"]["errors"], 0)

    def test_malformed_claims_exit_1(self):
        envelope = self.tmp / "envelope.json"
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_invalid.json"),
                             "--out", str(self.tmp / "bad.json"),
                             "--md-out", str(self.tmp / "bad.md"),
                             "--json", str(envelope)])
        self.assertEqual(code, 1, err)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertFalse(payload["validation"]["valid"])
        self.assertGreaterEqual(payload["validation"]["error_count"], 8)
        self.assertEqual(payload["status"], "findings")

    def test_size_guard(self):
        big = self.tmp / "big.json"
        with open(big, "wb") as handle:
            handle.write(b"{}")
            handle.truncate(nanopub.MAX_INPUT_BYTES + 1)
        code, err = run_cli(["--in", str(big),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_TOO_LARGE:", err)

    def test_directory_path(self):
        code, err = run_cli(["--in", str(self.tmp),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_PATH_TYPE:", err)

    def test_missing_file(self):
        code, err = run_cli(["--in", str(self.tmp / "absent.json"),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_MISSING:", err)

    def test_undecodable_bytes(self):
        bad = self.tmp / "bad.json"
        bad.write_bytes(b"\xff\xfe\x00\x00 not text")
        code, err = run_cli(["--in", str(bad),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_DECODE:", err)
        self.assertNotIn("Traceback", err)

    def test_utf8_bom(self):
        raw = (FIX / "paper_excerpt.json").read_bytes()
        bom = self.tmp / "paper_bom.json"
        bom.write_bytes(b"\xef\xbb\xbf" + raw)
        envelope = self.tmp / "envelope.json"
        code, err = run_cli(["--in", str(bom),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md"),
                             "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["inputs"]["paper"]["encoding"], "utf-8-sig")

    def test_crlf_line_endings(self):
        raw = (FIX / "claims_valid.json").read_text(encoding="utf-8")
        crlf = self.tmp / "claims_crlf.json"
        crlf.write_bytes(raw.replace("\n", "\r\n").encode("utf-8"))
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(crlf),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md")])
        self.assertEqual(code, 0, err)

    def test_invalid_json_syntax(self):
        broken = self.tmp / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        code, err = run_cli(["--in", str(broken),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_JSON:", err)

    def test_strict_promotes_warnings(self):
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md"),
                             "--strict"])
        self.assertEqual(code, 0, err)
        # 非法夹具在 strict 下必须从 1 升级为 2
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_invalid.json"),
                             "--out", str(self.tmp / "bad.json"),
                             "--md-out", str(self.tmp / "bad.md"),
                             "--strict"])
        self.assertEqual(code, 2, "strict 下 error 必须退出 2")

    def test_json_identical_across_two_runs(self):
        # 两次运行放在不同目录、但用同名输出文件：--json 里记录的是相对路径，
        # 同名才能证明“同样的输入产出同样的字节”，而不是被路径差异污染。
        outs = []
        for index in (1, 2):
            run_dir = self.tmp / ("det%d" % index)
            run_dir.mkdir()
            envelope = run_dir / "envelope.json"
            code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                                 "--claims", str(FIX / "claims_valid.json"),
                                 "--out", str(run_dir / "n.json"),
                                 "--md-out", str(run_dir / "n.md"),
                                 "--json", str(envelope)])
            self.assertEqual(code, 0, err)
            outs.append(envelope.read_bytes())
        self.assertEqual(outs[0], outs[1], "--json 两次运行必须逐字节相同")
        self.assertNotIn(b"elapsed", outs[0])

    def test_coverage_numbers(self):
        envelope = self.tmp / "envelope.json"
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md"),
                             "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        cov = json.loads(envelope.read_text(encoding="utf-8"))["validation"]["coverage"]
        self.assertEqual(cov["paragraphs_total"], 4)
        self.assertEqual(cov["paragraphs_with_evidence"], 3)
        self.assertEqual(cov["uncovered_paragraphs"], ["P2"])

    def test_version_and_self_test(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(nanopub.main(["--version"]), 0)
        self.assertRegex(out.getvalue().strip(), r"^nanopub-builder \d+\.\d+\.\d+$")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(nanopub.main(["--self-test"]), 0)
        line = out.getvalue().strip()
        self.assertRegex(line, r"^SELF-TEST OK (\d+)/\1$")
        self.assertGreaterEqual(int(line.split()[2].split("/")[1]), 15)

    def test_help_contains_example(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            nanopub.main(["--help"])
        self.assertIn("EXAMPLE", out.getvalue())

    def test_usage_error_without_claims(self):
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_USAGE:", err)

    def _script(self):
        return str(Path(nanopub.__file__).resolve())

    def test_timeout_enforced(self):
        """--timeout 必须在墙钟耗尽时给出 E_TIMEOUT 与退出码 2。"""
        assertions = []
        for i in range(11000):
            text = "方法 M%d 在数据集 D 上的准确率为 50%%" % i
            assertions.append({
                "assertion_id": "assertion:%d" % i, "text": text,
                "confidence": 0.5, "confidence_reason": "synthetic",
                "paragraph_id": "P0", "evidence_quote": text,
                "method": {"description": "synthetic"}})
        claims = self.tmp / "claims_big.json"
        claims.write_text(json.dumps({"paragraphs": [], "assertions": assertions},
                                     ensure_ascii=False), encoding="utf-8")
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(claims),
                             "--out", str(self.tmp / "n.json"),
                             "--timeout", "0.05"])
        self.assertEqual(code, 2, err)
        self.assertIn("error: E_TIMEOUT:", err)
        self.assertNotIn("Traceback", err)

    def test_timeout_zero_disables(self):
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md"),
                             "--timeout", "0"])
        self.assertEqual(code, 0, err)

    def test_concurrent_runs_are_isolated(self):
        """两个子进程并发写不同目录：都完整、逐字节相同、无临时文件残留。"""
        paper = self.tmp / "paper.json"
        claims = self.tmp / "claims.json"
        paper.write_bytes((FIX / "paper_excerpt.json").read_bytes())
        claims.write_bytes((FIX / "claims_valid.json").read_bytes())
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        run_dirs = [self.tmp / "conc1", self.tmp / "conc2"]
        for run_dir in run_dirs:
            run_dir.mkdir()
        procs = []
        for run_dir in run_dirs:
            procs.append(subprocess.Popen(
                [sys.executable, self._script(), "--in", str(paper),
                 "--claims", str(claims),
                 "--out", str(run_dir / "r.json"),
                 "--md-out", str(run_dir / "r.md"),
                 "--json", str(run_dir / "e.json")],
                cwd=str(run_dir), stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env=env))
        for proc in procs:
            proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0)
        self.assertEqual((run_dirs[0] / "r.json").read_bytes(),
                         (run_dirs[1] / "r.json").read_bytes())
        self.assertEqual((run_dirs[0] / "e.json").read_bytes(),
                         (run_dirs[1] / "e.json").read_bytes())
        self.assertEqual((run_dirs[0] / "r.trig").read_bytes(),
                         (run_dirs[1] / "r.trig").read_bytes())
        leftovers = [p.name for d in run_dirs for p in d.iterdir()
                     if p.name.startswith(".")]
        self.assertEqual(leftovers, [])

    def test_brief_emits_one_json_line(self):
        out = self.tmp / "brief.json"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(io.StringIO()):
            code = nanopub.main(["--in", str(FIX / "paper_excerpt.json"),
                                 "--claims", str(FIX / "claims_valid.json"),
                                 "--out", str(out),
                                 "--md-out", str(self.tmp / "b.md"),
                                 "--brief"])
        self.assertEqual(code, 0)
        self.assertIn("elapsed_ms=", stdout.getvalue())
        lines = [line for line in stdout.getvalue().splitlines()
                 if line.startswith("{")]
        self.assertEqual(len(lines), 1, lines)
        doc = json.loads(lines[0])
        self.assertEqual(doc["input"], "paper_excerpt.json")
        self.assertEqual(doc["status"], "ok")
        self.assertEqual(doc["counts"], {"assertions": 4, "evidence": 4})
        self.assertIsInstance(doc["elapsed_ms"], int)

    def test_review_is_read_only_and_reports_five_of_five(self):
        """`--review` exits 0, names all five dimensions, and changes nothing."""
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(io.StringIO()):
            code = nanopub.main(["--review"])
        self.assertEqual(code, 0, "bare --review must exit 0")
        self.assertIn("review: 5/5 PASS", stdout.getvalue())
        for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
            self.assertIn(dim, stdout.getvalue())
        out = self.tmp / "review.json"
        argv = ["--in", str(FIX / "paper_excerpt.json"),
                "--claims", str(FIX / "claims_valid.json"),
                "--out", str(out), "--md-out", str(self.tmp / "r.md")]
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            baseline = nanopub.main(argv)
        written = out.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = nanopub.main(argv + ["--review"])
        self.assertEqual(code, baseline, "review changed the exit code")
        self.assertEqual(out.read_bytes(), written, "review rewrote the JSON")

    def test_validate_and_scaffold_contracts(self):
        envelope = self.tmp / "envelope.json"
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md"),
                             "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        code, err = run_cli(["--json", str(envelope), "--validate"])
        self.assertEqual(code, 0, err)
        # --scaffold：字段齐全、_todo 非空、--case 生效、重复写字节一致
        case = self.tmp / "case.json"
        case.write_text(json.dumps({"case_id": "scaffold-case",
                                    "output_contract": {"fields": ["status",
                                                                   "counts"]}},
                                   ensure_ascii=False), encoding="utf-8")
        draft = self.tmp / "draft.json"
        argv = ["--scaffold", "--out", str(draft), "--case", str(case)]
        code, err = run_cli(argv)
        self.assertEqual(code, 0, err)
        skeleton = json.loads(draft.read_text(encoding="utf-8"))
        for key in nanopub.SCAFFOLD_REQUIRED:
            self.assertIn(key, skeleton)
        self.assertTrue(skeleton["_todo"], "scaffold 的 _todo 为空")
        self.assertTrue(all(isinstance(s, str) and s for s in skeleton["_todo"]))
        self.assertEqual(skeleton["_case"]["output_contract_fields"],
                         ["status", "counts"])
        self.assertEqual(skeleton["counts"]["assertions"], 0)
        self.assertEqual(skeleton["nanopub"]["assertion"], [])
        self.assertEqual(skeleton["_trig"]["named_graphs"],
                         list(nanopub.TRIG_GRAPHS))
        first = draft.read_bytes()
        code, err = run_cli(argv)
        self.assertEqual(code, 0, err)
        self.assertEqual(draft.read_bytes(), first, "scaffold 两次写出的字节不一致")
        code, err = run_cli(["--scaffold"])
        self.assertEqual(code, 2, "--scaffold 必须显式给 --out")
        self.assertIn("E_USAGE", err)

    def test_validate_rejects_doctored_envelope(self):
        envelope = self.tmp / "envelope.json"
        code, err = run_cli(["--in", str(FIX / "paper_excerpt.json"),
                             "--claims", str(FIX / "claims_valid.json"),
                             "--out", str(self.tmp / "n.json"),
                             "--md-out", str(self.tmp / "n.md"),
                             "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        del payload["validation"]
        doctored = self.tmp / "doctored.json"
        doctored.write_text(json.dumps(payload, ensure_ascii=False),
                            encoding="utf-8")
        code, err = run_cli(["--json", str(doctored), "--validate"])
        self.assertEqual(code, 2)
        self.assertIn("error: E_SCHEMA:", err)


if __name__ == "__main__":
    unittest.main()
