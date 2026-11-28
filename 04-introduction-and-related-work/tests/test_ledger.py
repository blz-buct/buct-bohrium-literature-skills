# -*- coding: utf-8 -*-
"""Stdlib unit tests for the intro-ledger skill.

Run from the bundle root (the directory that contains data/ and tests/):

    python -m unittest discover -s tests -q

The tests drive the real CLI as a subprocess, so they also cover the exit-code
contract and the `error: <code>: <message>` stderr format.
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "data" / "ledger.py"
FIXTURE = ROOT / "data" / "fixture"
GOLD = json.loads((FIXTURE / "gold.json").read_text(encoding="utf-8"))["expectations"]
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}


def run(*args, timeout=120):
    return subprocess.run([sys.executable, str(LEDGER)] + [str(a) for a in args],
                          cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=ENV,
                          timeout=timeout)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="il-test-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    # 1. normal fixture -----------------------------------------------------
    def test_normal_fixture(self):
        out = self.tmp / "out"
        js = self.tmp / "result.json"
        proc = run("--in", FIXTURE / "case_a.json", "--out", out, "--json", js)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(elapsed_line(proc), proc.stdout)
        payload = json.loads(js.read_text(encoding="utf-8"))
        self.assertEqual(payload["skill"], "intro-ledger")
        self.assertEqual(payload["version"], "1.1.0")
        self.assertEqual(payload["exit_code"], 0)
        self.assertEqual(payload["codes"], GOLD["case_a"]["codes"])
        self.assertEqual(payload["counts"], GOLD["case_a"]["counts"])
        for name in ("intro_case_a.md", "ledger_case_a.json",
                     "gap_case_a.json", "gap_case_a.md"):
            self.assertTrue((out / name).is_file(), name)

    # 2. empty input --------------------------------------------------------
    def test_empty_input(self):
        empty = self.tmp / "empty.json"
        empty.write_bytes(b"")
        proc = run("--in", empty, "--out", self.tmp / "out")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: empty_input:", proc.stderr)

    # 3. GBK bytes ----------------------------------------------------------
    def test_gbk_bytes(self):
        gbk = self.tmp / "case_b_gbk.json"
        gbk.write_bytes((FIXTURE / "case_b.json").read_text(encoding="utf-8").encode("gbk"))
        out = self.tmp / "out"
        proc = run("--in", gbk, "--out", out, "--json", self.tmp / "result.json")
        # case_b has error-level findings: exit 1, but the run still succeeds
        self.assertEqual(proc.returncode, 1, proc.stderr)
        payload = json.loads((self.tmp / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["codes"], GOLD["case_b"]["codes"])
        self.assertTrue((out / "gap_case_b.json").is_file())

    # 4. malformed record --------------------------------------------------
    def test_malformed_record(self):
        bad = self.tmp / "bad.json"
        bad.write_text('{"case_id": "x", "claims": [}', encoding="utf-8")
        proc = run("--in", bad, "--out", self.tmp / "out")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: malformed_input:", proc.stderr)
        short = self.tmp / "short.json"
        short.write_text('{"case_id": "x", "topic": "t"}', encoding="utf-8")
        proc = run("--in", short, "--out", self.tmp / "out")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: malformed_input:", proc.stderr)

    # 5. size guard ---------------------------------------------------------
    def test_size_guard(self):
        big = self.tmp / "big.json"
        with open(big, "wb") as fh:
            fh.truncate(5 * 1024 * 1024 + 1)
        proc = run("--in", big, "--out", self.tmp / "out")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: input_too_large:", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    # extras: guards, determinism, self-test, strict gate ------------------
    def test_missing_and_directory_guards(self):
        proc = run("--in", self.tmp / "nope.json", "--out", self.tmp / "out")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: missing_input:", proc.stderr)
        proc = run("--in", FIXTURE, "--out", self.tmp / "out")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: wrong_path_type:", proc.stderr)
        proc = run("--in", FIXTURE / "case_a.json", "--out", self.tmp / "out", "--nope")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: usage_error:", proc.stderr)

    def test_json_is_deterministic(self):
        args = ("--in", FIXTURE / "case_b.json", "--out", self.tmp / "out", "--quiet")
        first, second = self.tmp / "a.json", self.tmp / "b.json"
        self.assertEqual(run(*args, "--json", first).returncode, 1)
        self.assertEqual(run(*args, "--json", second).returncode, 1)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_self_test(self):
        proc = run("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("SELF-TEST")]
        self.assertEqual(len(lines), 1, proc.stdout)
        self.assertRegex(lines[0], r"^SELF-TEST OK (\d+)/(\d+)$")

    def test_brief_and_scaffold_contract(self):
        proc = run("--in", FIXTURE / "case_a.json", "--out", self.tmp / "out",
                   "--json", self.tmp / "result.json", "--brief", "--quiet")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, proc.stdout)
        brief = json.loads(lines[0])
        self.assertEqual(brief["case_id"], "case_a")
        self.assertEqual(brief["status"], "ok")
        self.assertIn("claims", brief["counts"])
        self.assertIsInstance(brief["elapsed_ms"], float)

        # --scaffold: exit 0, exactly one line, every field of the real output, a real _todo
        mod = load_module()
        want = [row[0] for row in mod.scaffold_shape()]
        draft = self.tmp / "draft.json"
        proc = run("--scaffold", "--out", draft)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, proc.stdout)
        skeleton = json.loads(draft.read_text(encoding="utf-8"))
        self.assertEqual(sorted(k for k in skeleton if k != "_todo"), sorted(want))
        self.assertEqual(skeleton["skill"], "intro-ledger")
        self.assertEqual(skeleton["version"], "1.1.0")
        self.assertEqual(skeleton["findings"], [])
        self.assertEqual(skeleton["exit_code"], 0)
        self.assertTrue(all(skeleton[k] == "" for k in
                            ("case_id", "status", "input_sha256")))
        self.assertEqual(skeleton["codes"], [])
        self.assertEqual(skeleton["labels"], [])
        todo = skeleton["_todo"]
        self.assertTrue(todo, "the scaffold must carry a non-empty _todo list")
        self.assertTrue(all(isinstance(t, str) and t.strip() for t in todo))
        self.assertEqual(lines[0],
                         "scaffold: %s (fields=%d todo=%d)" % (draft, len(want), len(todo)))

        # --case: the evaluator's output_contract decides which field names appear
        case = self.tmp / "case.json"
        contract = ["status", "counts", "citation_coverage", "support_coverage", "exit_code"]
        case.write_text(json.dumps({"case_id": "case-01", "input": "case_a.json",
                                    "output_contract": {"fields": contract}}),
                        encoding="utf-8")
        draft2 = self.tmp / "draft2.json"
        proc = run("--scaffold", "--out", draft2, "--case", case)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        picked = json.loads(draft2.read_text(encoding="utf-8"))
        self.assertEqual(sorted(k for k in picked if k != "_todo"), sorted(contract))
        self.assertEqual(picked["counts"],
                         {k: 0 for k in ("literature", "claims", "claims_needing_support",
                                         "claims_supported", "errors", "warnings", "todos")})
        self.assertEqual(len(picked["_todo"]), len(contract))
        self.assertIn("fields=%d todo=%d" % (len(contract), len(contract)), proc.stdout)

        # --scaffold without --out is a usage error, never a silent write
        proc = run("--scaffold")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error: usage_error:", proc.stderr)

    def test_strict_gate_and_version(self):
        self.assertEqual(run("--in", FIXTURE / "case_a.json", "--out",
                             self.tmp / "out", "--quiet", "--strict").returncode, 0)
        self.assertEqual(run("--in", FIXTURE / "case_b.json", "--out",
                             self.tmp / "out", "--quiet", "--strict").returncode, 2)
        proc = run("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "intro-ledger 1.1.0")

    # 6. --timeout ----------------------------------------------------------
    def test_timeout_stops_the_run(self):
        big = self.tmp / "big.json"
        lit = [{"id": "L%d" % i, "title": "t", "authors": "a", "year": 2020, "venue": "v"}
               for i in range(1, 4001)]
        claims = [{"id": "c%d" % i, "role": "background", "text": "claim text " * 12}
                  for i in range(1, 4001)]
        big.write_text(json.dumps({"case_id": "big", "topic": "t", "language": "en",
                                   "literature": lit, "claims": claims}), encoding="utf-8")
        proc = run("--in", big, "--out", self.tmp / "out", "--timeout", "0.001", "--quiet")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual([ln for ln in proc.stderr.splitlines() if ln],
                         ["error: E_TIMEOUT: exceeded 0.001s"])
        self.assertNotIn("Traceback", proc.stderr)
        self.assertFalse((self.tmp / "out").exists())

    def test_timeout_zero_disables_the_guard(self):
        proc = run("--in", FIXTURE / "case_a.json", "--out", self.tmp / "out",
                   "--timeout", "0", "--quiet")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("E_TIMEOUT", proc.stderr)

    # 7. schema -------------------------------------------------------------
    def test_schema_accepts_the_real_payload(self):
        js = self.tmp / "result.json"
        proc = run("--in", FIXTURE / "case_b.json", "--out", self.tmp / "out",
                   "--json", js, "--validate")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("schema: ok", proc.stdout)
        payload = json.loads(js.read_text(encoding="utf-8"))
        mod = load_module()
        self.assertIs(mod.validate_payload(payload), payload)
        self.assertTrue((ROOT / "data" / "schema" / "result.schema.json").is_file())

    def test_schema_rejects_a_doctored_payload(self):
        js = self.tmp / "result.json"
        self.assertEqual(run("--in", FIXTURE / "case_a.json", "--out",
                             self.tmp / "out", "--json", js, "--quiet").returncode, 0)
        mod = load_module()
        payload = json.loads(js.read_text(encoding="utf-8"))
        doctored = {k: v for k, v in payload.items() if k != "counts"}
        with self.assertRaises(mod.CliError) as ctx:
            mod.validate_payload(doctored)
        self.assertEqual(ctx.exception.code, "E_SCHEMA")
        # and through main(): E_SCHEMA is reported as one stderr line, exit 2
        original = mod.json_payload
        mod.json_payload = lambda *a, **k: doctored
        try:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = mod.main(["--in", str(FIXTURE / "case_a.json"), "--out",
                               str(self.tmp / "gate"), "--json", str(self.tmp / "gate.json"),
                               "--validate", "--quiet"])
        finally:
            mod.json_payload = original
        self.assertEqual(rc, 2)
        self.assertIn("error: E_SCHEMA:", err.getvalue())
        self.assertFalse((self.tmp / "gate.json").exists())

    # 8. concurrency --------------------------------------------------------
    def test_concurrent_runs_do_not_interfere(self):
        outs = [self.tmp / "c1", self.tmp / "c2"]
        jsons = [self.tmp / "c1.json", self.tmp / "c2.json"]
        procs = [subprocess.Popen(
            [sys.executable, str(LEDGER), "--in", str(FIXTURE / "case_b.json"),
             "--out", str(out), "--json", str(js), "--quiet"],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=ENV, text=True, encoding="utf-8", errors="replace")
            for out, js in zip(outs, jsons)]
        codes = []
        for p in procs:
            _, err = p.communicate(timeout=120)
            codes.append(p.returncode)
            self.assertEqual(err, "", err)
        self.assertEqual(codes, [1, 1])
        first, second = [js.read_bytes() for js in jsons]
        self.assertEqual(first, second)
        for out in outs:
            names = sorted(p.name for p in out.iterdir())
            self.assertEqual(names, ["gap_case_b.json", "gap_case_b.md",
                                     "intro_case_b.md", "ledger_case_b.json"])
        self.assertFalse([p.name for p in self.tmp.rglob("*") if p.name.endswith(".tmp")])
        self.assertEqual(json.loads(first.decode("utf-8"))["case_id"], "case_b")

    # 9. --review -----------------------------------------------------------
    def test_review_is_read_only_and_exits_zero(self):
        out = self.tmp / "out"
        proc = run("--review", "--out", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("review: 5/5 PASS", proc.stdout)
        for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
            self.assertIn(dim, proc.stdout)
        self.assertFalse(out.exists(), "--review must not write result files")


def load_module():
    """Import data/ledger.py as a module without touching sys.path."""
    spec = importlib.util.spec_from_file_location("il_ledger_under_test", LEDGER)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def elapsed_line(proc):
    """The main run must print exactly one `elapsed_ms=<float>` line."""
    hits = [ln for ln in proc.stdout.splitlines() if ln.startswith("elapsed_ms=")]
    if not hits:
        raise AssertionError("no elapsed_ms line in stdout: %r" % proc.stdout)
    float(hits[-1].split("=", 1)[1])
    return hits[-1]


if __name__ == "__main__":
    unittest.main()
