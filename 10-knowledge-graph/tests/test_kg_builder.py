# -*- coding: utf-8 -*-
"""lit-kg-builder 回归测试（标准库 unittest，离线）。

覆盖：正常夹具、空输入、GBK 字节输入、坏语料记录（重复段落 id）、5 MiB 体积上限。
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

import kg  # noqa: E402

FIX = Path(kg.__file__).resolve().parent / "fixtures"


def run_cli(argv):
    """调用 CLI 入口，返回 (exit_code, stderr, stdout)。"""
    err, out = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
        code = kg.main(argv)
    return code, err.getvalue(), out.getvalue()


class LitKgBuilderTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _paths(self):
        return {"--out": str(self.tmp / "graph.json"),
                "--graphml": str(self.tmp / "graph.graphml"),
                "--cypher": str(self.tmp / "graph.cypher")}

    def test_normal_fixture(self):
        envelope = self.tmp / "envelope.json"
        argv = ["--in", str(FIX / "corpus.json"),
                "--aliases", str(FIX / "aliases.json"),
                "--json", str(envelope)]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err + out)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["skill"], "lit-kg-builder")
        stats = payload["stats"]
        self.assertEqual(stats["edges"], 10)
        self.assertEqual(stats["nodes"], 8)
        self.assertEqual(stats["dangling_entities"], 1)
        self.assertEqual(stats["conflicts"], 2)
        self.assertEqual(payload["counts"]["errors"], 0)
        self.assertEqual(payload["exit_code"], 0)
        self.assertIn("elapsed_ms=", out)

    def test_empty_input(self):
        empty = self.tmp / "empty.json"
        empty.write_bytes(b"")
        argv = ["--in", str(empty), "--aliases", str(FIX / "aliases.json")]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, _out = run_cli(argv)
        self.assertEqual(code, 2)
        self.assertIn("error: E_EMPTY:", err)
        self.assertNotIn("Traceback", err)

    def test_gbk_bytes(self):
        corpus_raw = (FIX / "corpus.json").read_text(encoding="utf-8")
        aliases_raw = (FIX / "aliases.json").read_text(encoding="utf-8")
        corpus = self.tmp / "corpus_gbk.json"
        aliases = self.tmp / "aliases_gbk.json"
        corpus.write_bytes(corpus_raw.encode("gb18030"))
        aliases.write_bytes(aliases_raw.encode("gb18030"))
        envelope = self.tmp / "envelope.json"
        argv = ["--in", str(corpus), "--aliases", str(aliases),
                "--json", str(envelope)]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err + out)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["inputs"]["corpus"]["encoding"], "gb18030")
        self.assertEqual(payload["stats"]["edges"], 10)

    def test_malformed_record_exit_1(self):
        corpus = json.loads((FIX / "corpus.json").read_text(encoding="utf-8"))
        corpus["papers"][0]["paragraphs"].append(
            dict(corpus["papers"][0]["paragraphs"][0]))
        bad = self.tmp / "corpus_dup.json"
        bad.write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")
        envelope = self.tmp / "envelope.json"
        argv = ["--in", str(bad), "--aliases", str(FIX / "aliases.json"),
                "--json", str(envelope)]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 1, err + out)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["status"], "findings")
        self.assertEqual([e["code"] for e in payload["issues"]["errors"]],
                         ["E_DUP_PARAGRAPH"])

    def test_size_guard(self):
        big = self.tmp / "big.json"
        with open(big, "wb") as handle:
            handle.write(b"{}")
            handle.truncate(kg.MAX_INPUT_BYTES + 1)
        argv = ["--in", str(big), "--aliases", str(FIX / "aliases.json")]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, _out = run_cli(argv)
        self.assertEqual(code, 2)
        self.assertIn("error: E_TOO_LARGE:", err)

    def test_directory_path(self):
        code, err, _out = run_cli(["--in", str(self.tmp),
                                   "--aliases", str(FIX / "aliases.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_PATH_TYPE:", err)

    def test_missing_file(self):
        code, err, _out = run_cli(["--in", str(self.tmp / "absent.json"),
                                   "--aliases", str(FIX / "aliases.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_MISSING:", err)

    def test_undecodable_bytes(self):
        bad = self.tmp / "bad.json"
        bad.write_bytes(b"\xff\xfe\x00\x00 not text")
        code, err, _out = run_cli(["--in", str(bad),
                                   "--aliases", str(FIX / "aliases.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_DECODE:", err)
        self.assertNotIn("Traceback", err)

    def test_invalid_json_syntax(self):
        broken = self.tmp / "broken.json"
        broken.write_text('{"papers": [}', encoding="utf-8")
        code, err, _out = run_cli(["--in", str(broken),
                                   "--aliases", str(FIX / "aliases.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_JSON:", err)

    def test_utf8_bom(self):
        raw = (FIX / "corpus.json").read_bytes()
        bom = self.tmp / "corpus_bom.json"
        bom.write_bytes(b"\xef\xbb\xbf" + raw)
        envelope = self.tmp / "envelope.json"
        argv = ["--in", str(bom), "--aliases", str(FIX / "aliases.json"),
                "--json", str(envelope)]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err + out)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["inputs"]["corpus"]["encoding"], "utf-8-sig")

    def test_crlf_line_endings(self):
        raw = (FIX / "corpus.json").read_text(encoding="utf-8")
        crlf = self.tmp / "corpus_crlf.json"
        crlf.write_bytes(raw.replace("\n", "\r\n").encode("utf-8"))
        argv = ["--in", str(crlf), "--aliases", str(FIX / "aliases.json")]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err + out)

    def test_strict_promotes_warnings(self):
        argv = ["--in", str(FIX / "corpus.json"),
                "--aliases", str(FIX / "aliases.json")]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err + out)
        code, err, out = run_cli(argv + ["--strict"])
        self.assertEqual(code, 2, "conflict/dangling warning 在 strict 下必须退出 2")
        self.assertNotIn("Traceback", err)

    def test_json_identical_across_two_runs(self):
        outs = []
        for index in (1, 2):
            envelope = self.tmp / ("envelope%d.json" % index)
            argv = ["--in", str(FIX / "corpus.json"),
                    "--aliases", str(FIX / "aliases.json"),
                    "--json", str(envelope)]
            sub = {"--out": str(self.tmp / ("g%d.json" % index)),
                   "--graphml": str(self.tmp / ("g%d.graphml" % index)),
                   "--cypher": str(self.tmp / ("g%d.cypher" % index))}
            for key, value in sub.items():
                argv += [key, value]
            code, err, out = run_cli(argv)
            self.assertEqual(code, 0, err + out)
            outs.append(envelope.read_bytes())
        self.assertEqual(outs[0], outs[1], "--json 两次运行必须逐字节相同")
        self.assertNotIn(b"elapsed", outs[0])

    def test_stats_and_coverage(self):
        envelope = self.tmp / "envelope.json"
        argv = ["--in", str(FIX / "corpus.json"),
                "--aliases", str(FIX / "aliases.json"),
                "--json", str(envelope)]
        for key, value in self._paths().items():
            argv += [key, value]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err + out)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        self.assertEqual(payload["stats"]["raw_triples"], 12)
        self.assertEqual(payload["stats"]["duplicates_removed"], 2)
        self.assertEqual(payload["stats"]["covered_sentences"], 12)
        self.assertEqual(payload["coverage"]["covered"], 12)

    def test_query_primitives(self):
        corpus = json.loads((FIX / "corpus.json").read_text(encoding="utf-8"))
        registry = json.loads((FIX / "aliases.json").read_text(encoding="utf-8"))
        triples, dangling, sentences = kg.extract(corpus, registry)
        graph = kg.build_graph(triples, dangling, sentences, corpus, registry)
        self.assertEqual(len(kg.query_graph(graph, "by_relation", relation="验证")), 2)
        self.assertEqual(len(kg.query_graph(graph, "neighbors", entity="MethodX")), 8)
        path = kg.query_graph(graph, "path", **{"from": "MethodW",
                                                "to": "SupervisedLearning"})
        self.assertEqual(len(path), 2)

    def test_version_and_self_test(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(kg.main(["--version"]), 0)
        self.assertRegex(out.getvalue().strip(), r"^lit-kg-builder \d+\.\d+\.\d+$")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(kg.main(["--self-test"]), 0)
        line = out.getvalue().strip()
        self.assertRegex(line, r"^SELF-TEST OK (\d+)/\1$")
        self.assertGreaterEqual(int(line.split()[2].split("/")[1]), 15)

    def test_help_contains_example(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            kg.main(["--help"])
        self.assertIn("EXAMPLE", out.getvalue())

    def test_alias_discovery_and_usage_error(self):
        """同目录 aliases.json 自动发现；没有别名表时如实报 E_USAGE。"""
        code, err, _out = run_cli([
            "--in", str(FIX / "corpus.json"),
            "--out", str(self.tmp / "a.json"),
            "--graphml", str(self.tmp / "a.graphml"),
            "--cypher", str(self.tmp / "a.cypher")])
        self.assertEqual(code, 0, err)
        solo = self.tmp / "solo"
        solo.mkdir()
        (solo / "corpus.json").write_bytes((FIX / "corpus.json").read_bytes())
        code, err, _out = run_cli(["--in", str(solo / "corpus.json")])
        self.assertEqual(code, 2)
        self.assertIn("error: E_USAGE:", err)

    def test_timeout_enforced(self):
        """--timeout 必须在墙钟耗尽时给出 E_TIMEOUT 与退出码 2。"""
        paragraphs = [{"paragraph_id": "P%d" % i,
                       "text": "MethodX 使用 MethodW。"} for i in range(9000)]
        corpus = self.tmp / "big_corpus.json"
        corpus.write_text(json.dumps({"papers": [
            {"source_id": "big", "paragraphs": paragraphs}]},
            ensure_ascii=False), encoding="utf-8")
        code, err, _out = run_cli([
            "--in", str(corpus), "--aliases", str(FIX / "aliases.json"),
            "--out", str(self.tmp / "g.json"),
            "--graphml", str(self.tmp / "g.graphml"),
            "--cypher", str(self.tmp / "g.cypher"),
            "--timeout", "0.05"])
        self.assertEqual(code, 2, err)
        self.assertIn("error: E_TIMEOUT:", err)
        self.assertNotIn("Traceback", err)

    def test_timeout_zero_disables(self):
        code, err, _out = run_cli([
            "--in", str(FIX / "corpus.json"),
            "--aliases", str(FIX / "aliases.json"),
            "--out", str(self.tmp / "g.json"),
            "--graphml", str(self.tmp / "g.graphml"),
            "--cypher", str(self.tmp / "g.cypher"),
            "--timeout", "0"])
        self.assertEqual(code, 0, err)

    def test_concurrent_runs_are_isolated(self):
        """两个子进程并发写不同路径：都完整、逐字节相同、无临时文件残留。"""
        corpus, aliases = self.tmp / "corpus.json", self.tmp / "aliases.json"
        corpus.write_bytes((FIX / "corpus.json").read_bytes())
        aliases.write_bytes((FIX / "aliases.json").read_bytes())
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        script = str(Path(kg.__file__).resolve())
        procs = []
        for index in (1, 2):
            procs.append(subprocess.Popen(
                [sys.executable, script, "--in", str(corpus),
                 "--aliases", str(aliases),
                 "--out", str(self.tmp / ("g%d.json" % index)),
                 "--graphml", str(self.tmp / ("g%d.graphml" % index)),
                 "--cypher", str(self.tmp / ("g%d.cypher" % index)),
                 "--json", str(self.tmp / ("e%d.json" % index))],
                cwd=str(self.tmp), stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env=env))
        for proc in procs:
            proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0)
        for suffix in ("g1.json", "g1.graphml", "g1.cypher", "e1.json"):
            other = suffix.replace("1", "2")
            self.assertEqual((self.tmp / suffix).read_bytes(),
                             (self.tmp / other).read_bytes())
        leftovers = [p.name for p in self.tmp.iterdir() if p.name.startswith(".")]
        self.assertEqual(leftovers, [])

    def test_brief_emits_one_json_line(self):
        argv = ["--in", str(FIX / "corpus.json"),
                "--aliases", str(FIX / "aliases.json"),
                "--out", str(self.tmp / "brief.json"), "--brief"]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err)
        self.assertIn("elapsed_ms=", out)
        lines = [line for line in out.splitlines() if line.startswith("{")]
        self.assertEqual(len(lines), 1, lines)
        doc = json.loads(lines[0])
        self.assertEqual(doc["input"], "corpus.json")
        self.assertEqual(doc["status"], "ok")
        self.assertEqual(doc["counts"], {"nodes": 8, "edges": 10, "triples": 12})
        self.assertIsInstance(doc["elapsed_ms"], int)

    def test_review_is_read_only_and_reports_five_of_five(self):
        """`--review` exits 0, names all five dimensions, and rewrites nothing."""
        code, err, out = run_cli(["--review"])
        self.assertEqual(code, 0, err)
        self.assertIn("review: 5/5 PASS", out)
        for dim in ("完成度", "正确性", "完整性", "可核验性", "可靠体验"):
            self.assertIn(dim, out)
        out_path = self.tmp / "review.json"
        argv = ["--in", str(FIX / "corpus.json"),
                "--aliases", str(FIX / "aliases.json"),
                "--out", str(out_path),
                "--graphml", str(self.tmp / "r.graphml"),
                "--cypher", str(self.tmp / "r.cypher")]
        code, err, _out = run_cli(argv)
        self.assertEqual(code, 0, err)
        written = out_path.read_bytes()
        code, err, _out = run_cli(argv + ["--review"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out_path.read_bytes(), written,
                         "review rewrote the graph JSON")

    def test_validate_and_scaffold_contracts(self):
        envelope = self.tmp / "envelope.json"
        code, err, _out = run_cli([
            "--in", str(FIX / "corpus.json"),
            "--aliases", str(FIX / "aliases.json"),
            "--out", str(self.tmp / "g.json"),
            "--graphml", str(self.tmp / "g.graphml"),
            "--cypher", str(self.tmp / "g.cypher"),
            "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        code, err, out = run_cli(["--json", str(envelope), "--validate"])
        self.assertEqual(code, 0, err)
        self.assertIn("SCHEMA OK", out)
        # --scaffold：字段齐全、_todo 非空、白名单预填、--case 生效、重复写一致
        case = self.tmp / "case.json"
        case.write_text(json.dumps({"case_id": "scaffold-case",
                                    "output_contract": {"fields": ["status",
                                                                   "stats"]}},
                                   ensure_ascii=False), encoding="utf-8")
        draft = self.tmp / "draft.json"
        argv = ["--scaffold", "--out", str(draft), "--case", str(case)]
        code, err, out = run_cli(argv)
        self.assertEqual(code, 0, err)
        self.assertIn("scaffold: ", out)
        skeleton = json.loads(draft.read_text(encoding="utf-8"))
        for key in kg.SCAFFOLD_REQUIRED:
            self.assertIn(key, skeleton)
        self.assertTrue(skeleton["_todo"], "scaffold 的 _todo 为空")
        self.assertTrue(all(isinstance(s, str) and s for s in skeleton["_todo"]))
        want = "fields=%d todo=%d" % (kg._count_leaves(kg._scaffold_tree()),
                                      len(skeleton["_todo"]))
        self.assertIn(want, out)
        self.assertEqual(skeleton["_case"]["output_contract_fields"],
                         ["status", "stats"])
        self.assertEqual(skeleton["policy"]["relations"], list(kg.RELATIONS))
        self.assertEqual(skeleton["_graph"]["edges"], [])
        first = draft.read_bytes()
        code, err, _out = run_cli(argv)
        self.assertEqual(code, 0, err)
        self.assertEqual(draft.read_bytes(), first, "scaffold 两次写出的字节不一致")
        code, err, _out = run_cli(["--scaffold"])
        self.assertEqual(code, 2, "--scaffold 必须显式给 --out")
        self.assertIn("E_USAGE", err)

    def test_validate_rejects_doctored_envelope(self):
        envelope = self.tmp / "envelope.json"
        code, err, _out = run_cli([
            "--in", str(FIX / "corpus.json"),
            "--aliases", str(FIX / "aliases.json"),
            "--out", str(self.tmp / "g.json"),
            "--graphml", str(self.tmp / "g.graphml"),
            "--cypher", str(self.tmp / "g.cypher"),
            "--json", str(envelope)])
        self.assertEqual(code, 0, err)
        payload = json.loads(envelope.read_text(encoding="utf-8"))
        del payload["issues"]
        doctored = self.tmp / "doctored.json"
        doctored.write_text(json.dumps(payload, ensure_ascii=False),
                            encoding="utf-8")
        code, err, _out = run_cli(["--json", str(doctored), "--validate"])
        self.assertEqual(code, 2, err)
        self.assertIn("error: E_SCHEMA:", err)


if __name__ == "__main__":
    unittest.main()
