"""Regression tests for the note-anchor CLI (data/notes.py).

Run from the bundle root:  python -m unittest discover -s tests -q
Every test drives the real CLI in a subprocess, because what we are pinning down
is the process contract (exit codes, stderr codes, deterministic --json), not
internal helpers.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_PARENT = HERE.parent
DATA = _PARENT / "data" if (_PARENT / "data" / "notes.py").exists() else _PARENT
SKILL = DATA / "notes.py"
FX = DATA / "fixtures"
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")


def run(*argv, timeout=120):
    return subprocess.run([sys.executable, str(SKILL)] + [str(a) for a in argv],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=ENV, timeout=timeout)


class NoteAnchorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="note-anchor-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def out(self, name):
        return self.tmp / name

    def test_build_outline(self):
        o = self.out("outline.json")
        proc = run("build", "--paper", FX / "paper_a.json", "--out", o)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertRegex(proc.stdout, r"elapsed_ms=\d+\.\d+")
        outline = json.loads(o.read_text(encoding="utf-8"))
        self.assertEqual(outline["stats"]["sections"], 5)
        self.assertEqual(outline["stats"]["paragraphs"], 9)
        self.assertEqual(outline["figures"], ["fig:1", "fig:2"])
        self.assertEqual(outline["tables"], ["tab:1"])

    def test_clean_notes_pass(self):
        o = self.out("report.json")
        proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_a.json",
                   "--out", o, "--md", self.out("notes.md"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(o.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["anchors"]["coverage"], 1.0)
        self.assertEqual(report["numbers"]["rate"], 1.0)
        self.assertIn("5.1（第 6 页）", self.out("notes.md").read_text(encoding="utf-8"))

    def test_fail_exit_code_is_one(self):
        o = self.out("bad.json")
        proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_b.json",
                   "--out", o)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        report = json.loads(o.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "fail")
        self.assertIn("number-not-in-source", report["errors"])

    def test_allow_fail_zero(self):
        o = self.out("bad.json")
        proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_b.json",
                   "--out", o, "--allow-fail")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(o.read_text(encoding="utf-8"))["status"], "fail")

    def test_strict_gate(self):
        proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_b.json",
                   "--out", self.out("b.json"), "--strict")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        proc = run("check", "--paper", FX / "paper_c.json", "--notes", FX / "notes_c.json",
                   "--out", self.out("c.json"), "--strict")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_a.json",
                   "--out", self.out("a.json"), "--strict")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_empty_input(self):
        empty = self.out("empty.json")
        empty.write_bytes(b"")
        proc = run("check", "--paper", empty, "--notes", FX / "notes_a.json",
                   "--out", self.out("r.json"))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertTrue(proc.stderr.startswith("error: empty_input:"), proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_gbk_bytes_are_decoded(self):
        text = (FX / "paper_a.json").read_text(encoding="utf-8")
        gbk = self.out("paper_a.json")
        gbk.write_bytes(text.encode("gb18030"))
        o1, o2 = self.out("utf8.json"), self.out("gbk.json")
        p1 = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_a.json",
                 "--out", self.out("a1.json"), "--json", o1)
        p2 = run("check", "--paper", gbk, "--notes", FX / "notes_a.json",
                 "--out", self.out("a2.json"), "--json", o2)
        self.assertEqual(p1.returncode, 0, p1.stderr)
        self.assertEqual(p2.returncode, 0, p2.stderr)
        self.assertEqual(json.loads(o1.read_text(encoding="utf-8"))["input_sha256"],
                         json.loads(o2.read_text(encoding="utf-8"))["input_sha256"])

    def test_bom_and_crlf(self):
        paper = (FX / "paper_a.json").read_text(encoding="utf-8")
        bom = self.out("bom.json")
        bom.write_bytes(b"\xef\xbb\xbf" + paper.replace("\n", "\r\n").encode("utf-8"))
        proc = run("build", "--paper", bom, "--out", self.out("o.json"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(self.out("o.json").read_text(encoding="utf-8"))["stats"]["paragraphs"], 9)

    def test_malformed_record(self):
        bad = self.out("broken.json")
        bad.write_text("{not json", encoding="utf-8")
        proc = run("check", "--paper", bad, "--notes", FX / "notes_a.json", "--out", self.out("r.json"))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertTrue(proc.stderr.startswith("error: malformed_input:"), proc.stderr)
        missing_sections = self.out("nosections.json")
        missing_sections.write_text('{"paper_id": "x"}', encoding="utf-8")
        proc = run("build", "--paper", missing_sections, "--out", self.out("o.json"))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("sections", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_size_guard(self):
        big = self.out("big.json")
        with open(big, "wb") as fh:
            fh.truncate(5 * 1024 * 1024 + 1)
        proc = run("build", "--paper", big, "--out", self.out("o.json"), timeout=30)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertTrue(proc.stderr.startswith("error: input_too_large:"), proc.stderr)

    def test_missing_and_directory(self):
        proc = run("build", "--paper", self.out("nope.json"), "--out", self.out("o.json"))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertTrue(proc.stderr.startswith("error: missing_input:"), proc.stderr)
        proc = run("build", "--paper", self.tmp, "--out", self.out("o.json"))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertTrue(proc.stderr.startswith("error: wrong_path_type:"), proc.stderr)

    def test_json_is_deterministic(self):
        outs = []
        for i in (1, 2):
            j = self.out("run%d.json" % i)
            proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_b.json",
                       "--out", self.out("r%d.json" % i), "--json", j, "--strict")
            self.assertEqual(proc.returncode, 2, proc.stderr)
            outs.append(j.read_bytes())
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(json.loads(outs[0])["exit_code"], 2)
        self.assertNotIn(b"elapsed", outs[0])

    def test_self_test_single_line(self):
        proc = run("--self-test", timeout=180)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [l for l in proc.stdout.splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r"^SELF-TEST OK (\d+)/(\d+)$")

    def test_version_and_help(self):
        proc = run("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "note-anchor 1.1.0")
        proc = run("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("EXAMPLES:", proc.stdout)
        self.assertIn("--strict", proc.stdout)

    # --timeout -------------------------------------------------------------
    def _big_fixture(self):
        paper = {"paper_id": "big", "sections": []}
        for si in range(5):
            paper["sections"].append({
                "id": str(si + 1), "title": "section %d" % (si + 1),
                "paragraphs": [{"id": "p%d-%d" % (si, pi), "page": si + 1,
                                "text": "paragraph %d of section %d reports 0.5 with 10 samples."
                                        % (pi, si)} for pi in range(120)],
            })
        notes = {"paper_id": "big", "blocks": []}
        for key in ("question", "method", "results", "limitations", "extension"):
            notes["blocks"].append({
                "key": key, "from_sections": ["1"],
                "claims": [{"text": "block %s claim %d reports 0.5 with 10 samples" % (key, i),
                            "anchors": ["p0-%d" % i], "tags": ["precondition"]}
                           for i in range(3)],
            })
        p = self.out("big_paper.json")
        n = self.out("big_notes.json")
        p.write_text(json.dumps(paper), encoding="utf-8")
        n.write_text(json.dumps(notes), encoding="utf-8")
        return p, n

    def test_timeout_stops_the_run(self):
        paper, notes = self._big_fixture()
        dest = self.out("out.json")
        proc = run("check", "--paper", paper, "--notes", notes, "--out", dest,
                   "--timeout", "0.001", "--quiet")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual([l for l in proc.stderr.splitlines() if l],
                         ["error: E_TIMEOUT: exceeded 0.001s"])
        self.assertNotIn("Traceback", proc.stderr)
        self.assertFalse(dest.exists())

    def test_timeout_zero_disables_the_guard(self):
        proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_a.json",
                   "--out", self.out("r.json"), "--timeout", "0", "--quiet")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("E_TIMEOUT", proc.stderr)

    # schema -----------------------------------------------------------------
    def test_schema_accepts_the_real_payload(self):
        j = self.out("result.json")
        proc = run("check", "--paper", FX / "paper_a.json", "--notes", FX / "notes_a.json",
                   "--out", self.out("r.json"), "--json", j, "--validate")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("schema: ok", proc.stdout)
        payload = json.loads(j.read_text(encoding="utf-8"))
        self.assertEqual(payload["status"], "pass")
        sys.path.insert(0, str(DATA))
        try:
            import notes as mod
        finally:
            sys.path.remove(str(DATA))
        self.assertIs(mod.validate_payload(payload), payload)
        self.assertTrue((DATA / "schema" / "result.schema.json").is_file())

    def test_schema_rejects_a_doctored_payload(self):
        j = self.out("build.json")
        proc = run("build", "--paper", FX / "paper_a.json", "--out", self.out("o.json"),
                   "--json", j, "--quiet")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(j.read_text(encoding="utf-8"))
        sys.path.insert(0, str(DATA))
        try:
            import notes as mod
        finally:
            sys.path.remove(str(DATA))
        doctored = dict(payload)
        doctored["mode"] = "semantic"
        with self.assertRaises(mod.CliError) as ctx:
            mod.validate_payload(doctored)
        self.assertEqual(ctx.exception.code, "E_SCHEMA")
        original = mod.build_payload
        mod.build_payload = lambda *a, **k: doctored
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(buf):
                rc = mod.main(["build", "--paper", str(FX / "paper_a.json"),
                               "--out", str(self.out("gate.json")),
                               "--json", str(self.out("gate_payload.json")),
                               "--validate", "--quiet"])
        finally:
            mod.build_payload = original
        self.assertEqual(rc, 2)
        self.assertIn("error: E_SCHEMA:", buf.getvalue())
        self.assertFalse(self.out("gate_payload.json").exists())

    # concurrency ------------------------------------------------------------
    def test_brief_and_scaffold_contract(self):
        proc = run("build", "--paper", FX / "paper_a.json", "--out", self.out("brief.json"),
                   "--json", self.out("brief_payload.json"), "--brief", "--quiet")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, proc.stdout)
        brief = json.loads(lines[0])
        self.assertEqual(brief["case_id"], "demo-ozone-svi")
        self.assertEqual(brief["status"], "ok")
        self.assertEqual(brief["missing"], 0)
        self.assertEqual(brief["counts"]["sections"], 5)
        self.assertGreaterEqual(brief["elapsed_ms"], 0)

        # --scaffold: one line, every payload field, a non-empty _todo, deterministic.
        sys.path.insert(0, str(DATA))
        try:
            import notes as mod
        finally:
            sys.path.remove(str(DATA))
        shape_names = [row[0] for row in mod.scaffold_shape()]
        must_fill = [row[0] for row in mod.scaffold_shape() if row[3]]
        a, b = self.out("draft_a.json"), self.out("draft_b.json")
        proc = run("--scaffold", "--out", a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, proc.stdout)
        self.assertEqual(lines[0], "scaffold: %s (fields=%d todo=%d)"
                         % (a, len(shape_names), len(must_fill)))
        draft = json.loads(a.read_text(encoding="utf-8"))
        self.assertEqual(sorted(k for k in draft if k != "_todo"), sorted(shape_names))
        self.assertEqual(draft["skill"], mod.SKILL)
        self.assertEqual(draft["version"], mod.VERSION)
        self.assertEqual(draft["strict"], False)
        self.assertEqual(draft["exit_code"], 0)
        self.assertEqual(draft["mode"], "")
        self.assertEqual(draft["stats"], {"sections": 0, "paragraphs": 0, "chars": 0,
                                          "figures": 0, "tables": 0})
        self.assertEqual(draft["counts"], {"claims": 0, "missing": 0, "duplicates": 0,
                                           "review": 0, "errors": 0})
        todo = draft["_todo"]
        self.assertEqual(len(todo), len(must_fill))
        self.assertTrue(all(isinstance(t, str) and t.strip() for t in todo), todo)
        self.assertEqual([t.split(":", 1)[0] for t in todo], must_fill)
        self.assertEqual(run("--scaffold", "--out", b).returncode, 0)
        self.assertEqual(a.read_bytes(), b.read_bytes())

        # the flat evaluator shim (data/case_entry.py) delegates to the same code
        shim = DATA / "case_entry.py"
        c = self.out("draft_shim.json")
        proc = subprocess.run([sys.executable, str(shim), "--scaffold", "--out", str(c)],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=ENV, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "scaffold: %s (fields=%d todo=%d)"
                         % (c, len(shape_names), len(must_fill)))
        self.assertEqual(a.read_bytes(), c.read_bytes())

        # --case: the skeleton keys are exactly the evaluator's output_contract fields
        case = self.out("case.json")
        case.write_text(json.dumps({"case_id": "case-01", "input": "paper_a.json",
                                    "output_contract": {"fields": ["status", "mode",
                                                                   "paper_id", "stats"]}}),
                        encoding="utf-8")
        d = self.out("draft_contract.json")
        proc = run("--scaffold", "--case", case, "--out", d)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("(fields=4 todo=4)", proc.stdout)
        contract = json.loads(d.read_text(encoding="utf-8"))
        self.assertEqual(sorted(k for k in contract if k != "_todo"),
                         ["mode", "paper_id", "stats", "status"])
        self.assertEqual(len(contract["_todo"]), 4)

        proc = run("--scaffold")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("error: usage_error:", proc.stderr)
        self.assertIn("--scaffold needs an explicit --out", proc.stderr)

    def test_concurrent_runs_do_not_interfere(self):
        outs = [self.out("c1.json"), self.out("c2.json")]
        marks = [self.out("m1.md"), self.out("m2.md")]
        procs = [subprocess.Popen(
            [sys.executable, str(SKILL), "check", "--paper", str(FX / "paper_a.json"),
             "--notes", str(FX / "notes_a.json"), "--out", str(o), "--md", str(m), "--quiet"],
            cwd=str(DATA), env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace")
            for o, m in zip(outs, marks)]
        codes = []
        for p in procs:
            _, err = p.communicate(timeout=120)
            codes.append(p.returncode)
            self.assertEqual(err, "", err)
        self.assertEqual(codes, [0, 0])
        self.assertEqual(outs[0].read_bytes(), outs[1].read_bytes())
        self.assertEqual(marks[0].read_bytes(), marks[1].read_bytes())
        leftovers = [p.name for p in self.tmp.rglob("*") if p.name.endswith(".tmp")]
        self.assertFalse(leftovers)
        self.assertEqual(json.loads(outs[0].read_text(encoding="utf-8"))["status"], "pass")


    def test_review_is_read_only_and_exits_zero(self):
        out = self.out("review_out")
        proc = run("--review", "--out", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("review: 5/5 PASS", proc.stdout)
        for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
            self.assertIn(dim, proc.stdout)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
