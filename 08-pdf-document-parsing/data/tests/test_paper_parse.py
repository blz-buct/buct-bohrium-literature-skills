# -*- coding: utf-8 -*-
"""paper-parse regression tests — stdlib unittest, no network, no invented fixtures.

Run inside the bundle:  python -m unittest discover -s tests -q
Works in both layouts used by this bundle:
  bundle : data/extract.py + data/case0N.pdf.b64 + tests/test_paper_parse.py
  source : scripts/extract.py + ../case0N.pdf.b64 + tests/test_paper_parse.py
"""
import base64
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
if not os.path.isdir(DATA):
    DATA = os.path.join(ROOT, "scripts")
sys.path.insert(0, DATA)

import extract  # noqa: E402  (the Skill's CLI module)


def _fixture_path(name):
    for cand in (os.path.join(DATA, name + ".pdf.b64"),
                 os.path.join(ROOT, name + ".pdf.b64")):
        if os.path.isfile(cand):
            return cand
    raise FileNotFoundError(name + ".pdf.b64")


def fixture(name):
    """Materialise case0N.pdf.b64 into a temp file and return its path."""
    with open(_fixture_path(name), "rb") as fh:
        raw = base64.b64decode(fh.read())
    fd, path = tempfile.mkstemp(suffix=".pdf")
    with os.fdopen(fd, "wb") as fh:
        fh.write(raw)
    return path


class TestPaperParse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="paperparse-tests-")
        cls.pdf = fixture("case01")

    @classmethod
    def tearDownClass(cls):
        for name in os.listdir(cls.tmp):
            try:
                os.remove(os.path.join(cls.tmp, name))
            except OSError:
                pass
        os.rmdir(cls.tmp)
        if os.path.isfile(cls.pdf):
            os.remove(cls.pdf)

    def out(self, name):
        return os.path.join(self.tmp, name)

    # --- normal path -------------------------------------------------------
    def test_case01_structure(self):
        out = self.out("case01.json")
        rc = extract.main(["--pdf", self.pdf, "--out", out, "--no-ocr",
                           "--case-id", "case01"])
        self.assertEqual(rc, 0)
        with open(out, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(doc["case_id"], "case01")
        self.assertEqual(len(doc["result"]["sections"]), 7)
        # the fixture's table starts on page 2 and continues on page 3: the
        # parser must fold both fragments into ONE logical 6x3 table
        self.assertEqual(len(doc["result"]["tables"]), 1)
        table = doc["result"]["tables"][0]
        self.assertEqual((table["rows"], table["cols"]), (6, 3))
        self.assertEqual(table["pages"], [2, 3])
        self.assertTrue(table["continuation"])
        self.assertIn(["P-03", "1", "97"], table["cells"])
        self.assertIn(["P-05", "2", "166"], table["cells"])
        self.assertEqual(len(doc["result"]["equations"]), 2)
        self.assertEqual(doc["result"]["references_count"], 6)
        self.assertTrue(all(s["block_id"] for s in doc["result"]["sections"]))
        self.assertTrue(any(m["item"] == "figure text"
                            for m in doc["uncertainty"]["missing"]))

    def test_deterministic_output(self):
        a, b = self.out("det_a.json"), self.out("det_b.json")
        self.assertEqual(extract.main(["--pdf", self.pdf, "--out", a, "--no-ocr"]), 0)
        self.assertEqual(extract.main(["--pdf", self.pdf, "--out", b, "--no-ocr"]), 0)
        with open(a, "rb") as fa, open(b, "rb") as fb:
            self.assertEqual(fa.read(), fb.read(), "two runs must be byte-identical")

    def test_json_copy_matches_out(self):
        out, js = self.out("copy_out.json"), self.out("copy_json.json")
        self.assertEqual(extract.main(["--pdf", self.pdf, "--out", out,
                                       "--json", js, "--no-ocr"]), 0)
        with open(out, "rb") as fa, open(js, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())

    # --- input errors: exit 2, one line, no traceback ----------------------
    def test_empty_file(self):
        empty = self.out("empty.pdf")
        open(empty, "wb").close()
        self.assertEqual(extract.main(["--pdf", empty,
                                       "--out", self.out("x.json")]), 2)

    def test_missing_file(self):
        self.assertEqual(extract.main(["--pdf", self.out("nope.pdf"),
                                       "--out", self.out("x.json")]), 2)

    def test_directory_as_input(self):
        self.assertEqual(extract.main(["--pdf", self.tmp,
                                       "--out", self.out("x.json")]), 2)

    def test_not_a_pdf(self):
        junk = self.out("junk.pdf")
        with open(junk, "w", encoding="utf-8") as fh:
            fh.write("这不是 PDF\n")
        self.assertEqual(extract.main(["--pdf", junk, "--out", self.out("x.json")]), 2)

    def test_size_guard(self):
        keep = extract.MAX_PDF_BYTES
        try:
            extract.MAX_PDF_BYTES = 512  # any real fixture is bigger than this
            self.assertEqual(extract.main(["--pdf", self.pdf,
                                           "--out", self.out("x.json")]), 2)
        finally:
            extract.MAX_PDF_BYTES = keep

    def test_missing_args(self):
        self.assertEqual(extract.main([]), 2)

    # --- strict mode + honest degradation ---------------------------------
    def test_strict_on_scanned_page(self):
        pdf = fixture("case02")
        try:
            self.assertEqual(extract.main(["--pdf", pdf, "--out", self.out("s.json"),
                                           "--strict", "--no-ocr"]), 2)
        finally:
            os.remove(pdf)

    def test_nonstrict_on_scanned_page_writes_result(self):
        pdf = fixture("case02")
        out = self.out("scanned.json")
        try:
            self.assertEqual(extract.main(["--pdf", pdf, "--out", out, "--no-ocr"]), 1)
            with open(out, encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertEqual(doc["status"], "partial")
            self.assertEqual(doc["result"]["sections"], [])
        finally:
            os.remove(pdf)


if __name__ == "__main__":
    unittest.main()
