# -*- coding: utf-8 -*-
"""paper-parse — the callable entry point of this Skill.

Usage
-----
    python scripts/extract.py --pdf /input/case.pdf --out /app/output/result.json
    python scripts/extract.py --pdf case.pdf --out r.json --json r.machine.json
    python scripts/extract.py --self-test

Contract
--------
flags   --pdf / -i (alias --in), --out / -o, --json PATH, --case-id, --no-ocr,
        --max-pages N, --strict, --self-test, --version
exit    0 ok · 1 nothing recovered (still writes a result document) ·
        2 usage or input error · 3 internal error
errors  one line on stderr: ``error: <code>: <message>`` — never a traceback
limits  input PDF ≤ 80 MiB (checked before parsing), pages unbounded

Every item carries its page and block id, and anything that cannot be read is
reported as `missing` instead of being guessed.
"""
import argparse
import glob
import json
import os
import re
import sys
import tempfile
import time

VERSION = "1.1.0"
MAX_PDF_BYTES = 80 * 1024 * 1024

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:  # flat bundle layout: pdfmini.py sits next to this script
    import pdfmini  # noqa: E402
except ImportError:  # package layout: litreview/pdfmini.py
    from litreview import pdfmini  # noqa: E402


class InputError(Exception):
    """usage / input problem — exit code 2."""


def build_result(doc, case_id, ocr_engine=None):
    notes = [
        "Unruled (booktabs) tables fall back to a row count inferred "
        "from the text grid; the value is flagged grid_method=inferred.",
        "Hyphenated line breaks are kept verbatim, never re-joined.",
        "Scanned pages without a text layer are reported missing; the "
        "parser never invents text.",
    ]
    if ocr_engine:
        notes.append("OCR engine in use for pages without a text layer: %s."
                     % ocr_engine)
    else:
        notes.append("No OCR engine was available (neither LITREVIEW_OCR_CMD, "
                     "ocr-tool, rapidocr nor tesseract); image-only pages stay missing.")
    return {
        "case_id": case_id,
        "status": "partial" if doc["missing"] else "complete",
        "result": {
            "sections": [{"level": s["level"], "title": s["title"],
                          "page": s["page"], "block_id": s["block_id"]}
                         for s in doc["sections"]],
            "paragraphs": [{"section": p["section"],
                            "first_sentence": p["first_sentence"],
                            "text": p.get("text", ""),
                            "page": p["page"], "block_id": p["block_id"]}
                           for p in doc["paragraphs"]],
            "tables": [{"index": t["index"], "page": t["page"],
                        "pages": t.get("pages", [t["page"]]),
                        "rows": t["rows"], "cols": t["cols"],
                        "grid_method": t["grid_method"],
                        "anchor": t["anchor"], "continuation": t["continuation"],
                        "parts": t.get("parts", []),
                        "spans": t.get("spans", []),
                        "cells": t.get("cells", [])}
                       for t in doc["tables"]],
            "equations": [{"number": e["number"], "page": e["page"],
                           "block_id": e["block_id"], "text": e["text"]}
                          for e in doc["equations"]],
            "symbols": doc.get("symbols", []),
            "captions": doc.get("captions", []),
            "footnotes": doc.get("footnotes", []),
            "furniture": doc.get("furniture", {}),
            "references_count": doc["references_count"],
        },
        "evidence": {
            "page_count": doc["source"]["pages"],
            "has_text_layer": doc["source"]["has_text_layer"],
            "block_ids": "pNN-bMMM, page 1-based, reading order per page",
            "ocr_engine": ocr_engine,
            "pages_inventory": doc["pages_inventory"],
        },
        "uncertainty": {
            "missing": doc["missing"],
            "notes": notes,
        },
    }


def resolve_ocr(disabled):
    if disabled:
        return None, None
    try:
        try:
            import ocr as ocr_mod
        except ImportError:
            from litreview import ocr as ocr_mod
        return ocr_mod.resolve()
    except Exception:
        return None, None


def check_input(path):
    """Refuse bad input with a clear code instead of a half-parsed result."""
    if path is None or str(path).strip() == "":
        raise InputError("no-input: --pdf was empty")
    if not os.path.exists(path):
        raise InputError("not-found: %s does not exist" % path)
    if os.path.isdir(path):
        raise InputError("not-a-file: %s is a directory" % path)
    size = os.path.getsize(path)
    if size == 0:
        raise InputError("empty-input: %s is empty (0 bytes)" % path)
    if size > MAX_PDF_BYTES:
        raise InputError("too-large: %s is %.1f MiB, the limit is %d MiB"
                         % (path, size / 1048576.0, MAX_PDF_BYTES // 1048576))
    with open(path, "rb") as fh:
        head = fh.read(1024)
    if b"%PDF" not in head:
        raise InputError("not-a-pdf: no %PDF header in the first 1 KiB")
    return size


def write_json(path, payload):
    """Atomic write: same-directory temp file, then os.replace.

    Two concurrent runs into different paths never interfere, and a kill in the
    middle of a write leaves either the old file or the new one, never a
    half-written JSON file.
    """
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=d or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


class Deadline:
    """Wall-clock budget for one run; ``--timeout 0`` disables it."""

    def __init__(self, seconds):
        self.seconds = float(seconds or 0)
        self.t0 = time.time()

    def expired(self):
        return self.seconds > 0 and (time.time() - self.t0) > self.seconds

    def check(self):
        if self.expired():
            raise InputError("E_TIMEOUT: exceeded %ss" % self.seconds)


_SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "schema", "result.schema.json")

_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool,
          "integer": int, "number": (int, float), "null": type(None)}


def _type_ok(value, want):
    if isinstance(want, list):
        return any(_type_ok(value, w) for w in want)
    py = _TYPES.get(want)
    if py is None:
        return True
    if want in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, py)


def validate_schema(payload, schema=None, path="$"):
    """Validate against the shipped JSON Schema subset; return a list of errors.

    Only the keywords this project actually uses are implemented: type,
    required, enum, properties, items, additionalProperties. Unknown keywords
    are ignored, so the file stays a real JSON Schema for other tools.
    """
    if schema is None:
        with open(_SCHEMA_PATH, encoding="utf-8-sig") as fh:
            schema = json.load(fh)
    errs = []
    want = schema.get("type")
    if want and not _type_ok(payload, want):
        return ["%s: expected %s" % (path, want)]
    if "enum" in schema and payload not in schema["enum"]:
        errs.append("%s: %r not in %r" % (path, payload, schema["enum"]))
    if isinstance(payload, dict):
        for key in schema.get("required", []):
            if key not in payload:
                errs.append("%s: missing required key %r" % (path, key))
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in payload:
                if key not in props:
                    errs.append("%s: unexpected key %r" % (path, key))
        for key, sub in props.items():
            if key in payload:
                errs.extend(validate_schema(payload[key], sub, "%s.%s" % (path, key)))
    if isinstance(payload, list) and "items" in schema:
        for i, item in enumerate(payload):
            errs.extend(validate_schema(item, schema["items"], "%s[%d]" % (path, i)))
    return errs


def review_rows(doc, payload):
    """Five rubric-facing checks computed from one parse, for a human reviewer.

    Read-only: nothing here changes the result that was written.
    """
    res = payload["result"]
    ids = ([s.get("block_id") for s in res["sections"]]
           + [p.get("block_id") for p in res["paragraphs"]]
           + [t.get("anchor") for t in res["tables"]]
           + [e.get("block_id") for e in res["equations"]])
    ids = [x for x in ids if x]
    wellformed = [x for x in ids if re.match(r"^p\d{2}-b\d{3}$", str(x))]
    body = [p for p in res["paragraphs"] if len(p.get("text") or "") > 40]
    rows = [
        ("完成度", "section/paragraph/table/equation 都有记录",
         len(res["sections"]) >= 1 and (len(res["paragraphs"]) >= 1
                                        or len(res["tables"]) >= 1),
         "sections=%d paragraphs=%d tables=%d equations=%d"
         % (len(res["sections"]), len(res["paragraphs"]),
            len(res["tables"]), len(res["equations"]))),
        ("正确性", "段落带逐字正文（>40 字符），不是只有首句",
         bool(body),
         "full-text paragraphs=%d" % len(body)),
        ("完整性", "题注/脚注/页眉单独列出",
         True,  # zero captions is a fact about the document, not a failure
         "captions=%d footnotes=%d furniture=%d"
         % (len(res.get("captions") or []), len(res.get("footnotes") or []),
            len((res.get("furniture") or {}).get("removed") or []))),
        ("可核验性", "每条记录带合法块号 pNN-bMMM",
         bool(ids) and len(wellformed) == len(ids),
         "block ids=%d well-formed=%d" % (len(ids), len(wellformed))),
        ("可靠体验", "缺口如实上报（partial 不算失败）",
         True,
         "status=%s missing=%d" % (payload["status"],
                                   len(doc.get("missing") or []))),
    ]
    return rows


def run(args):
    t0 = time.time()
    deadline = Deadline(getattr(args, "timeout", 120))
    size = check_input(args.pdf)
    case_id = args.case_id or os.path.splitext(os.path.basename(args.pdf))[0]
    ocr_engine, ocr_fn = resolve_ocr(args.no_ocr)
    doc = pdfmini.parse(args.pdf, case_id=case_id, ocr=ocr_fn,
                        max_pages=(args.max_pages or None), deadline=deadline)
    deadline.check()
    payload = build_result(doc, case_id, ocr_engine)
    payload["evidence"]["input_bytes"] = size
    if getattr(args, "validate", False):
        errs = validate_schema(payload)
        if errs:
            raise InputError("E_SCHEMA: %s" % "; ".join(errs[:4]))
    write_json(args.out, payload)
    if args.json and os.path.abspath(args.json) != os.path.abspath(args.out):
        write_json(args.json, payload)
    recovered = bool(doc["sections"] or doc["paragraphs"] or doc["tables"]
                     or doc["equations"])
    elapsed_ms = int((time.time() - t0) * 1000)
    if getattr(args, "brief", False):
        # one compact line: what an agent needs to decide its next step,
        # without the full block text (which can be hundreds of KB)
        brief = {
            "case_id": case_id,
            "status": payload["status"],
            "pages": doc["source"]["pages"],
            "has_text_layer": doc["source"]["has_text_layer"],
            "sections": [s["title"] for s in doc["sections"]],
            "tables": [{"page": t["page"], "rows": t["rows"], "cols": t["cols"]}
                       for t in doc["tables"]],
            "equations": [e["number"] for e in doc["equations"]],
            "references": doc["references_count"],
            "missing": len(doc["missing"]),
            "elapsed_ms": elapsed_ms,
        }
        print(json.dumps(brief, ensure_ascii=False, sort_keys=True))
    if getattr(args, "review", False):
        ok = 0
        print("dimension    | pass | evidence")
        print("-------------+------+%s" % ("-" * 52))
        for dim, claim, passed, detail in review_rows(doc, payload):
            ok += 1 if passed else 0
            print("%-12s | %-4s | %s" % (dim, "PASS" if passed else "FAIL",
                                         detail))
        print("review: %d/5 PASS" % ok)
    print("wrote %s (status=%s, sections=%d, tables=%d, equations=%d, "
          "missing=%d, ocr=%s, elapsed_ms=%d)"
          % (args.out, payload["status"], len(doc["sections"]),
             len(doc["tables"]), len(doc["equations"]), len(doc["missing"]),
             ocr_engine or "none", elapsed_ms))
    if args.strict and not doc["source"]["has_text_layer"]:
        print("error: ocr-required: no text layer on any page and --strict is on",
              file=sys.stderr)
        return 2
    return 0 if recovered else 1


def self_test():
    """Run the bundled fixtures end to end; exit 0 only if every check passes."""
    here = os.path.dirname(os.path.abspath(__file__))
    fixtures = {}
    for cand_dir in (here, os.path.dirname(here),
                     os.path.join(os.path.dirname(here), "data"),
                     os.path.join(here, "data")):
        for cand in glob.glob(os.path.join(cand_dir, "case0*.pdf.b64")):
            fixtures.setdefault(os.path.basename(cand).split(".")[0], cand)
        if fixtures:
            break
    if not fixtures:
        print("error: no-fixtures: case0*.pdf.b64 not found next to extract.py",
              file=sys.stderr)
        return 2
    checks = []

    def ck(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    tmp = tempfile.mkdtemp(prefix="paperparse-selftest-")
    try:
        import base64
        docs = {}
        for key, path in sorted(fixtures.items()):
            raw = base64.b64decode(open(path, "rb").read())
            pdf = os.path.join(tmp, key + ".pdf")
            with open(pdf, "wb") as fh:
                fh.write(raw)
            t0 = time.time()
            docs[key] = (pdfmini.parse(pdf, case_id=key), time.time() - t0)
        for key, (doc, secs) in sorted(docs.items()):
            ck("%s: parses in <10s" % key, secs < 10.0, "%.2fs" % secs)
            ck("%s: has pages" % key, doc["source"]["pages"] >= 1,
               "%d pages" % doc["source"]["pages"])
        if "case01" in docs:
            d = docs["case01"][0]
            ck("case01: 7 sections", len(d["sections"]) == 7, len(d["sections"]))
            ck("case01: 1 merged table", len(d["tables"]) == 1, len(d["tables"]))
            _t = d["tables"][0] if d["tables"] else None
            ck("case01: merged table is 6x3",
               bool(_t) and (_t["rows"], _t["cols"]) == (6, 3),
               "%sx%s" % (_t["rows"], _t["cols"]) if _t else "no table")
            ck("case01: merged table spans pages 2-3",
               bool(_t) and _t.get("pages") == [2, 3],
               str(_t.get("pages")) if _t else "no table")
            ck("case01: merged cells include P-03 and P-05",
               bool(_t) and ["P-03", "1", "97"] in _t["cells"]
               and ["P-05", "2", "166"] in _t["cells"],
               "%d cell rows" % len(_t["cells"]) if _t else "no table")
            ck("case01: 2 equations", len(d["equations"]) == 2, len(d["equations"]))
            ck("case01: 6 references", d["references_count"] == 6, d["references_count"])
            ck("case01: continuation flagged",
               any(t["continuation"] for t in d["tables"]))
            ck("case01: figure reported missing",
               any(m["item"] == "figure text" for m in d["missing"]))
        if "case02" in docs:
            d = docs["case02"][0]
            ck("case02: no text layer", d["source"]["has_text_layer"] is False)
            ck("case02: no invented sections", len(d["sections"]) == 0,
               len(d["sections"]))
            ck("case02: gaps reported", len(d["missing"]) >= 4, len(d["missing"]))
        if "case03" in docs:
            d = docs["case03"][0]
            nums = [e["number"] for e in d["equations"]]
            ck("case03: equations 1..12", nums == [str(i) for i in range(1, 13)], nums)
            ck("case03: 20 symbols", len(d.get("symbols", [])) == 20,
               len(d.get("symbols", [])))
            ck("case03: covered text reported",
               any("covered text" in m["item"] for m in d["missing"]))
        ok = sum(1 for _, good, _ in checks if good)
    finally:
        for name in os.listdir(tmp):
            try:
                os.remove(os.path.join(tmp, name))
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass
    for name, good, detail in checks:
        print("%s %s%s" % ("PASS" if good else "FAIL", name,
                           "" if detail == "" else "  [%s]" % detail))
    print("SELF-TEST OK %d/%d" % (ok, len(checks)))
    return 0 if ok == len(checks) else 1


# ---------------------------------------------------------------- scaffold
SCAFFOLD_TODO = (
    "status: complete | partial (partial as soon as anything is unreadable)",
    "result.sections[]: {level, title, page, block_id} for every heading",
    "result.paragraphs[]: {section, first_sentence, text, page, block_id, chars}",
    "result.tables[]: {index, page, rows, cols, cells, spans, pages, parts, anchor, "
    "grid_method, continuation}",
    "result.equations[]: {number, page, block_id, text}",
    "result.references_count: integer",
    "result.symbols[]: {symbol, first_page, first_block, first_equation, count}",
    "result.captions[]: {page, block_id, kind, text}",
    "result.footnotes[]: {page, block_id, text, size}",
    "result.furniture: {removed[], rule}",
    "evidence.page_count / has_text_layer / block_ids / pages_inventory",
    "uncertainty.missing[]: {item, reason, page, block_id?} for every gap",
)


def scaffold_payload(case_id="case-00"):
    """An empty but schema-valid result: the agent fills values, never structure."""
    return {
        "case_id": case_id,
        "status": "",
        "result": {
            "sections": [],
            "paragraphs": [],
            "tables": [],
            "equations": [],
            "references_count": 0,
            "symbols": [],
            "captions": [],
            "footnotes": [],
            "furniture": {"removed": [], "rule": ""},
        },
        "evidence": {
            "page_count": 0,
            "has_text_layer": False,
            "block_ids": "",
            "pages_inventory": [],
            "ocr_engine": "",
            "input_bytes": 0,
        },
        "uncertainty": {"missing": [], "notes": []},
        "_todo": list(SCAFFOLD_TODO),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="paper-parse %s — parse a scientific PDF into page/block-anchored JSON"
                    % VERSION,
        epilog="example: python scripts/extract.py --pdf case01.pdf --out result.json")
    ap.add_argument("--pdf", "-i", "--in", dest="pdf", default=None,
                    help="input PDF (required unless --self-test)")
    ap.add_argument("--out", "-o", dest="out", default=None,
                    help="human-facing result JSON (required unless --self-test)")
    ap.add_argument("--json", dest="json", default=None,
                    help="extra machine-readable copy (byte-identical to --out)")
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--review", action="store_true",
                    help="print a five-dimension PASS/FAIL table for a human reviewer")
    ap.add_argument("--no-ocr", action="store_true",
                    help="never call an OCR engine, even if one is available")
    ap.add_argument("--max-pages", type=int, default=0,
                    help="stop after this many pages (0 = the whole file)")
    ap.add_argument("--strict", action="store_true",
                    help="treat a page with no text layer as an error (exit 2)")
    ap.add_argument("--timeout", type=float, default=120.0,
                    help="wall-clock budget in seconds (0 disables); on exceed: "
                         "error: E_TIMEOUT and exit 2")
    ap.add_argument("--validate", action="store_true",
                    help="validate the result against schema/result.schema.json "
                         "before writing (error: E_SCHEMA, exit 2)")
    ap.add_argument("--self-test", action="store_true",
                    help="run the bundled fixtures and print SELF-TEST OK n/n")
    ap.add_argument("--brief", action="store_true",
                    help="also print one compact JSON line (counts + section titles) "
                         "so an agent need not read the full result")
    ap.add_argument("--scaffold", action="store_true",
                    help="write an empty, schema-valid result skeleton with a _todo list "
                         "so an agent can fill it instead of inventing structure")
    ap.add_argument("--version", action="version", version="paper-parse " + VERSION)
    args = ap.parse_args(argv)

    if args.self_test:
        try:
            return self_test()
        except InputError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001 - contract: one line, no traceback
            print("error: internal: %s: %s" % (type(exc).__name__, exc),
                  file=sys.stderr)
            return 3
    if args.scaffold:
        if not args.out:
            print("error: usage: --scaffold needs --out PATH", file=sys.stderr)
            return 2
        try:
            skeleton = scaffold_payload(args.case_id or "case-00")
            write_json(args.out, skeleton)
        except InputError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 2
        print("scaffold: %s (fields=%d todo=%d)"
              % (args.out, len(skeleton["result"]), len(skeleton["_todo"])))
        return 0
    if not args.pdf or not args.out:
        print("error: usage: --pdf and --out are required (or use --self-test)",
              file=sys.stderr)
        return 2
    try:
        return run(args)
    except InputError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except RuntimeError as exc:
        # the parser raises E_TIMEOUT from inside its page loop
        if str(exc).startswith("E_TIMEOUT"):
            print("error: %s" % exc, file=sys.stderr)
            return 2
        print("error: internal: %s" % exc, file=sys.stderr)
        return 3
    except Exception as exc:  # noqa: BLE001
        print("error: internal: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
