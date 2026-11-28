# -*- coding: utf-8 -*-
"""Regression tests for the method-repro CLI (stdlib unittest, no network).

Run from the bundle root:  python -m unittest discover -s tests -q
"""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "data" / "repro.py"
MATERIALS = REPO / "data" / "materials"


def run(argv, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + list(argv),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=str(cwd or REPO))


class ReproCliTest(unittest.TestCase):
    def test_normal_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            res = run(["--in", str(MATERIALS / "case_full"), "--out", td,
                       "--json", str(Path(td) / "result.json")])
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("elapsed_ms=", res.stdout)
            self.assertTrue((Path(td) / "checklist_case_full.json").exists())
            self.assertTrue((Path(td) / "methods_case_full.md").exists())
            payload = json.loads((Path(td) / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["coverage"]["categories"], 1.0)
            self.assertEqual(payload["exit_code"], 0)
            self.assertEqual(payload["counts"]["conflicts"], 0)

    def test_brief_and_scaffold_contract(self):
        with tempfile.TemporaryDirectory() as td:
            res = run(["--in", str(MATERIALS / "case_full"), "--out", td,
                       "--json", str(Path(td) / "result.json"), "--brief", "--quiet"])
            self.assertEqual(res.returncode, 0, res.stderr)
            lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1, res.stdout)
            brief = json.loads(lines[0])
            self.assertEqual(brief["case_id"], "case_full")
            self.assertEqual(brief["status"], "ok")
            self.assertEqual(brief["missing"], 0)
            self.assertEqual(brief["counts"]["categories_total"], 5)
            self.assertGreaterEqual(brief["elapsed_ms"], 0)

            # --scaffold: the empty draft an agent fills before running the skill
            mod = load_module()
            shape_names = [row[0] for row in mod.scaffold_shape()]
            must_fill = [row[0] for row in mod.scaffold_shape() if row[3]]
            draft_a = Path(td) / "draft.json"
            draft_b = Path(td) / "draft_b.json"
            sc = run(["--scaffold", "--out", str(draft_a)])
            self.assertEqual(sc.returncode, 0, sc.stderr)
            self.assertEqual(len(sc.stdout.strip().splitlines()), 1, sc.stdout)
            self.assertTrue(sc.stdout.startswith("scaffold: "), sc.stdout)
            draft = json.loads(draft_a.read_text(encoding="utf-8"))
            self.assertEqual(sorted(k for k in draft if k != "_todo"), sorted(shape_names))
            self.assertEqual(draft["skill"], "method-repro")
            self.assertEqual(draft["version"], mod.VERSION)
            self.assertEqual(len(draft["_todo"]), len(must_fill))
            self.assertTrue(all(isinstance(t, str) and t.strip() for t in draft["_todo"]))
            self.assertIn("(fields=%d todo=%d)" % (len(shape_names), len(must_fill)),
                          sc.stdout)
            run(["--scaffold", "--out", str(draft_b)])
            self.assertEqual(draft_a.read_bytes(), draft_b.read_bytes())

            # --case: the draft keys are exactly the fields the evaluator reads back
            case_json = Path(td) / "case.json"
            case_json.write_text(json.dumps({"case_id": "case-01", "output_contract": {
                "fields": ["status", "coverage", "counts"]}}), encoding="utf-8")
            sc2 = run(["--scaffold", "--case", str(case_json), "--out", str(Path(td) / "d2.json")])
            self.assertEqual(sc2.returncode, 0, sc2.stderr)
            d2 = json.loads((Path(td) / "d2.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(k for k in d2 if k != "_todo"),
                             ["counts", "coverage", "status"])
            self.assertIn("fields=3 todo=3", sc2.stdout)

            # without an explicit --out it is a usage error, not a stray write
            bare = run(["--scaffold"])
            self.assertEqual(bare.returncode, 2)
            self.assertIn("error: usage_error:", bare.stderr)
            self.assertNotIn("Traceback", bare.stderr)

    def test_missing_materials_directory(self):
        res = run(["--in", str(REPO / "data" / "nope"), "--out", str(REPO / "data" / "out")])
        self.assertEqual(res.returncode, 2)
        self.assertIn("error: missing_input:", res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def test_empty_material_file(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "protocol.md").write_bytes(b"")
            res = run(["--in", td, "--out", str(Path(td) / "out")])
            self.assertEqual(res.returncode, 2)
            self.assertIn("error: empty_input:", res.stderr)

    def test_gbk_bytes_decode(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "case_full"
            src.mkdir()
            for p in (MATERIALS / "case_full").iterdir():
                (src / p.name).write_bytes(p.read_text(encoding="utf-8").encode("gbk"))
            gbk = run(["--in", str(src), "--out", str(Path(td) / "g"),
                       "--json", str(Path(td) / "g.json")])
            self.assertEqual(gbk.returncode, 0, gbk.stderr)
            utf8 = run(["--in", str(MATERIALS / "case_full"), "--out", str(Path(td) / "u"),
                        "--json", str(Path(td) / "u.json")])
            self.assertEqual(utf8.returncode, 0, utf8.stderr)
            a = json.loads((Path(td) / "g.json").read_text(encoding="utf-8"))
            b = json.loads((Path(td) / "u.json").read_text(encoding="utf-8"))
            self.assertEqual(a["input_sha256"], b["input_sha256"])
            self.assertEqual(a["coverage"], b["coverage"])

    def test_malformed_undecodable_record(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "protocol.md").write_bytes(b"\xff\xff\xff\xff")
            res = run(["--in", td, "--out", str(Path(td) / "out")])
            self.assertEqual(res.returncode, 2)
            self.assertIn("error: undecodable_input:", res.stderr)

    def test_size_guard(self):
        with tempfile.TemporaryDirectory() as td:
            big = Path(td) / "protocol.md"
            with open(big, "wb") as fh:
                fh.truncate(5 * 1024 * 1024 + 1)
            res = run(["--in", td, "--out", str(Path(td) / "out")])
            self.assertEqual(res.returncode, 2)
            self.assertIn("error: input_too_large:", res.stderr)
            self.assertIn("refused before parsing", res.stderr)

    def test_wrong_path_type(self):
        res = run(["--in", str(MATERIALS / "case_full" / "protocol.md"),
                   "--out", str(REPO / "data" / "out")])
        self.assertEqual(res.returncode, 2)
        self.assertIn("error: wrong_path_type:", res.stderr)

    def test_json_is_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "a.json"
            p2 = Path(td) / "b.json"
            r1 = run(["--in", str(MATERIALS / "case_conflict"), "--out", str(Path(td) / "o1"),
                      "--json", str(p1), "--quiet"])
            r2 = run(["--in", str(MATERIALS / "case_conflict"), "--out", str(Path(td) / "o2"),
                      "--json", str(p2), "--quiet"])
            self.assertEqual(r1.returncode, 1)
            self.assertEqual(r2.returncode, 1)
            self.assertEqual(p1.read_bytes(), p2.read_bytes())
            payload = json.loads(p1.read_text(encoding="utf-8"))
            self.assertEqual(payload["exit_code"], 1)
            self.assertEqual([c["key"] for c in payload["conflicts"]], ["batch_size", "seed"])

    def test_self_test_contract(self):
        res = run(["--self-test"])
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, res.stdout)
        self.assertRegex(lines[0], r"^SELF-TEST OK (\d+)/\1$")

    def test_strict_gate_and_version(self):
        with tempfile.TemporaryDirectory() as td:
            res = run(["--in", str(MATERIALS / "case_partial"), "--out", td, "--strict", "--quiet"])
            self.assertEqual(res.returncode, 2)
        ver = run(["--version"])
        self.assertEqual(ver.returncode, 0)
        self.assertRegex(ver.stdout.strip(), r"^method-repro \d+\.\d+\.\d+$")
        helptext = run(["--help"]).stdout
        self.assertIn("EXAMPLES:", helptext)

    # 11. --timeout ---------------------------------------------------------
    def test_timeout_stops_the_run(self):
        with tempfile.TemporaryDirectory() as td:
            big = Path(td) / "bigmat"
            big.mkdir()
            (big / "protocol.md").write_text(
                "# protocol\n" + "the dataset has 10 samples. " * 40000, encoding="utf-8")
            (big / "params.cfg").write_text("lr = 0.1\n" * 24000, encoding="utf-8")
            (big / "run.log").write_text("epoch 1 loss 0.5\n" * 24000, encoding="utf-8")
            out = Path(td) / "out"
            res = run(["--in", str(big), "--out", str(out), "--timeout", "0.001", "--quiet"])
            self.assertEqual(res.returncode, 2, res.stderr)
            self.assertEqual([ln for ln in res.stderr.splitlines() if ln],
                             ["error: E_TIMEOUT: exceeded 0.001s"])
            self.assertNotIn("Traceback", res.stderr)
            self.assertFalse(out.exists())

    def test_timeout_zero_disables_the_guard(self):
        with tempfile.TemporaryDirectory() as td:
            res = run(["--in", str(MATERIALS / "case_full"), "--out", td,
                       "--timeout", "0", "--quiet"])
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("E_TIMEOUT", res.stderr)

    # 12. schema ------------------------------------------------------------
    def test_schema_accepts_the_real_payload(self):
        with tempfile.TemporaryDirectory() as td:
            js = Path(td) / "result.json"
            res = run(["--in", str(MATERIALS / "case_conflict"), "--out", str(Path(td) / "out"),
                       "--json", str(js), "--validate"])
            self.assertEqual(res.returncode, 1, res.stderr)
            self.assertIn("schema: ok", res.stdout)
            payload = json.loads(js.read_text(encoding="utf-8"))
            mod = load_module()
            self.assertIs(mod.validate_payload(payload), payload)
            self.assertTrue((REPO / "data" / "schema" / "result.schema.json").is_file())

    def test_schema_rejects_a_doctored_payload(self):
        with tempfile.TemporaryDirectory() as td:
            js = Path(td) / "real.json"
            self.assertEqual(run(["--in", str(MATERIALS / "case_full"), "--out",
                                  str(Path(td) / "out"), "--json", str(js), "--quiet"]).returncode, 0)
            mod = load_module()
            payload = json.loads(js.read_text(encoding="utf-8"))
            doctored = dict(payload)
            doctored["coverage"] = {"categories": "high"}
            with self.assertRaises(mod.CliError) as ctx:
                mod.validate_payload(doctored)
            self.assertEqual(ctx.exception.code, "E_SCHEMA")
            original = mod.json_payload
            mod.json_payload = lambda *a, **k: doctored
            try:
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    rc = mod.main(["--in", str(MATERIALS / "case_full"), "--out",
                                   str(Path(td) / "gate"), "--json", str(Path(td) / "gate.json"),
                                   "--validate", "--quiet"])
            finally:
                mod.json_payload = original
            self.assertEqual(rc, 2)
            self.assertIn("error: E_SCHEMA:", err.getvalue())
            self.assertFalse((Path(td) / "gate.json").exists())

    # 13. concurrency -------------------------------------------------------
    def test_concurrent_runs_do_not_interfere(self):
        with tempfile.TemporaryDirectory() as td:
            outs = [Path(td) / "c1", Path(td) / "c2"]
            jsons = [Path(td) / "c1.json", Path(td) / "c2.json"]
            procs = [subprocess.Popen(
                [sys.executable, str(SCRIPT), "--in", str(MATERIALS / "case_conflict"),
                 "--out", str(out), "--json", str(js), "--quiet"],
                cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace")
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
                self.assertEqual(sorted(p.name for p in out.iterdir()),
                                 ["checklist_case_conflict.json", "methods_case_conflict.md"])
            self.assertFalse([p.name for p in Path(td).rglob("*") if p.name.endswith(".tmp")])
            self.assertEqual(json.loads(first.decode("utf-8"))["materials"], "case_conflict")


    # 14. review mode --------------------------------------------------------
    def test_review_is_read_only_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            res = run(["--review", "--out", str(out)])
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("review: 5/5 PASS", res.stdout)
            for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
                self.assertIn(dim, res.stdout)
            self.assertFalse(out.exists())


def load_module():
    """Import data/repro.py as a module without touching sys.path."""
    spec = importlib.util.spec_from_file_location("method_repro_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


if __name__ == "__main__":
    unittest.main()
