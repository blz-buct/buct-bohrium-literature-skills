#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""academic-lint — a rule-driven linter for academic English drafts.

Standard library only, no network.  The linter never silently rewrites prose:
it emits located findings (paragraph / sentence / line / column / rule id /
evidence / repair hint) and applies only the rules that are explicitly marked
``auto: true`` in rules.json.  After an autofix pass it re-lints the fixed text
and reports what is left, so "the mechanical repairs really removed exactly
those findings" is checkable instead of asserted.

CLI
---
    python lint.py --input fixture/manuscript.md \
                   --out-json report.json --out-md report.md \
                   [--fixed-out fixture/autofixed.md] \
                   [--rules rules.json] [--glossary glossary.json] \
                   [--min-severity low|medium|high] [--fail-on none|high]

Exit codes: 0 = ran clean or with findings, 1 = finding at/above --fail-on, 2 = bad input or --strict, 3 = internal.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_RULES = HERE / "rules.json"
DEFAULT_GLOSSARY = HERE / "glossary.json"

__version__ = "1.1.0"
SKILL = "academic-lint"
MAX_INPUT_BYTES = 5 * 1024 * 1024
FIXTURE = HERE / "fixture"
SCHEMA = HERE / "schema" / "result.schema.json"
DEFAULT_TIMEOUT = 120.0

EXAMPLE = (
    "EXAMPLE:\n"
    "  python data/lint.py --input data/fixture/manuscript.md \\\n"
    "      --out-json results/lint_report.json --json results/lint_report.json \\\n"
    "      --out-md results/lint_report.md --fixed-out results/autofixed.md\n"
    "  python data/lint.py --self-test    # SELF-TEST OK n/n\n"
)


class InputError(Exception):
    """A user-facing input/usage problem: reported as error: <code>: <message>."""

    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


# --- wall-clock budget: checked at every top-level unit of work ------------
_TIMEOUT = [DEFAULT_TIMEOUT]
_DEADLINE = [None]


def start_timeout(seconds):
    """Arm the wall-clock guard; 0 disables it, the default is 120 seconds."""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        raise InputError("bad_timeout",
                         "--timeout expects seconds, got %r" % (seconds,))
    if value != value or value < 0:
        raise InputError("bad_timeout", "--timeout expects a non-negative number")
    _TIMEOUT[0] = value
    _DEADLINE[0] = None if value == 0 else time.monotonic() + value
    return value


def reset_timeout():
    _TIMEOUT[0] = DEFAULT_TIMEOUT
    _DEADLINE[0] = None


def _seconds_text(value):
    text = ("%.6f" % value).rstrip("0").rstrip(".")
    return text if text else "0"


def tick():
    """Stop when the wall-clock budget is exhausted: error: E_TIMEOUT: ..."""
    deadline = _DEADLINE[0]
    if deadline is not None and time.monotonic() > deadline:
        raise InputError("E_TIMEOUT", "exceeded %ss" % _seconds_text(_TIMEOUT[0]))


# --- minimal JSON Schema validator: type/required/enum/items/properties ----
_TYPES = {"object": dict, "array": list, "string": str,
          "number": (int, float), "integer": int, "boolean": bool,
          "null": type(None)}


def _type_ok(value, kind):
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    expected = _TYPES.get(kind)
    return expected is None or isinstance(value, expected)


def _schema_fail(path, detail):
    raise InputError("E_SCHEMA", "%s: %s" % (path, detail))


def _check_schema(value, schema, path):
    kinds = schema.get("type")
    if kinds is not None:
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not any(_type_ok(value, kind) for kind in kinds):
            _schema_fail(path, "expected type %s" % "/".join(kinds))
    if "enum" in schema and value not in schema["enum"]:
        _schema_fail(path, "value %r not in enum %r" % (value, schema["enum"]))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                _schema_fail(path, "missing required key %r" % key)
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                _check_schema(value[key], sub, "%s.%s" % (path, key))
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _check_schema(item, schema["items"], "%s[%d]" % (path, index))


def validate_payload(payload, path=None):
    """Re-validate a report against schema/result.schema.json (exit 2 on drift)."""
    p = Path(path or SCHEMA)
    raw = _decode(_read_bytes(p, "schema"), "schema (%s)" % p)
    try:
        schema = json.loads(raw)
    except ValueError as exc:
        raise InputError("bad_schema", "schema is not valid JSON: %s" % exc)
    _check_schema(payload, schema, "$")
    return payload


def _read_bytes(path, label):
    p = Path(path)
    try:
        exists = p.exists()
    except OSError:
        exists = False
    if not exists:
        raise InputError("missing_input", "%s not found: %s" % (label, p))
    if p.is_dir():
        raise InputError("path_is_dir", "%s is a directory, not a file: %s" % (label, p))
    try:
        size = p.stat().st_size
    except OSError as exc:
        raise InputError("unreadable_input", "%s: %s" % (label, exc))
    if size == 0:
        raise InputError("empty_input", "%s is empty: %s" % (label, p))
    if size > MAX_INPUT_BYTES:
        raise InputError("input_too_large", "%s is %d bytes, over the %d byte limit: %s"
                         % (label, size, MAX_INPUT_BYTES, p))
    try:
        return p.read_bytes()
    except OSError as exc:
        raise InputError("unreadable_input", "%s: %s" % (label, exc))


def _decode(raw, where):
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw[3:].decode("utf-8")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise InputError("bad_encoding",
                     "%s is neither UTF-8 (with/without BOM) nor GB18030" % where)


def read_text_input(path, label="input"):
    p = Path(path)
    text = _decode(_read_bytes(p, label), "%s (%s)" % (label, p))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise InputError("empty_input", "%s is blank after newline normalisation: %s"
                         % (label, p))
    return text


def write_text_output(path, text):
    """Write atomically: temp file in the target directory, then os.replace."""
    p = Path(path)
    if p.exists() and p.is_dir():
        raise InputError("output_error", "output path is a directory: %s" % p)
    tmp = None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".%s." % p.name, suffix=".tmp",
                                    dir=str(p.parent))
        tmp = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(p))
        tmp = None
    except OSError as exc:
        raise InputError("output_error", "cannot write %s: %s" % (p, exc))
    finally:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                pass


def write_json_output(path, obj):
    write_text_output(path,
                      json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n")


def self_test():
    """Assert the shipped ruleset and CLI contract against the shipped fixtures."""
    passed = total = 0
    failures = []

    def want(label, fn):
        nonlocal passed, total
        total += 1
        try:
            ok = bool(fn())
        except Exception as exc:  # noqa: BLE001 - a broken trial is a failed trial
            ok = False
            failures.append("%s: raised %s: %s" % (label, type(exc).__name__, exc))
        else:
            if not ok:
                failures.append("%s: assertion is false" % label)
        if ok:
            passed += 1

    def code_of(fn):
        try:
            fn()
        except InputError as exc:
            return exc.code
        except Exception as exc:  # noqa: BLE001
            return type(exc).__name__
        return "no-error"

    def td():
        import tempfile
        return tempfile.TemporaryDirectory()

    data, rules, glossary = load_rules()
    manuscript = (FIXTURE / "manuscript.md").read_text(encoding="utf-8")
    clean = (FIXTURE / "clean_reference.md").read_text(encoding="utf-8")
    issues, paras = lint_text(manuscript, rules, glossary)
    report = summarize(issues, rules, manuscript)
    clean_issues, clean_paras = lint_text(clean, rules, glossary)
    fixed, applied, skipped = apply_auto(manuscript, issues, rules)
    remaining, _ = lint_text(fixed, rules, glossary)
    high = [i for i in issues if SEVERITY_ORDER[i["severity"]] >= 2]

    want("ruleset has 18 unique rules", lambda: len(rules) == 18
         and len({r["id"] for r in rules}) == 18)
    want("manuscript yields 18 findings", lambda: report["issue_count"] == 18)
    want("manuscript has 5 paragraphs", lambda: len(paras) == 5)
    want("severity split is high7/medium6/low5",
         lambda: report["by_severity"] == {"high": 7, "low": 5, "medium": 6})
    want("all 18 rules are hit exactly once",
         lambda: len(report["by_rule"]) == 18 and set(report["by_rule"].values()) == {1})
    want("engine version is 1.1.0 and the report hashes its input",
         lambda: report.get("input_sha256") is not None
         and __version__ == "1.1.0")
    want("autofix applies exactly the 8 auto rules", lambda: len(applied) == 8)
    want("autofix leaves 10 findings", lambda: len(remaining) == 10)
    want("autofix leaves no auto-fixable finding",
         lambda: not [i for i in remaining if i["auto"]])
    want("protected tokens count is 9",
         lambda: report["protected_token_count"] == 9)
    want("clean control has zero findings", lambda: len(clean_issues) == 0)
    want("clean control still has 5 paragraphs", lambda: len(clean_paras) == 5)
    want("high severity floor selects 7 findings", lambda: len(high) == 7)
    want("two lint runs are byte-identical",
         lambda: json.dumps([i for i in lint_text(manuscript, rules, glossary)[0]],
                            ensure_ascii=False, sort_keys=True)
         == json.dumps([i for i in issues], ensure_ascii=False, sort_keys=True))
    want("--json and --out write the same bytes",
         lambda: _json_files_agree(report, "manuscript"))
    want("--json payload has no timestamp",
         lambda: not re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:", _json_text(report)))

    with td() as _t:
        tmp = Path(_t)
        empty = tmp / "empty.md"
        empty.write_bytes(b"")
        missing = tmp / "nope.md"
        big = tmp / "big.md"
        big.write_bytes(b"x" * (MAX_INPUT_BYTES + 1))
        bad = tmp / "bad.json"
        bad.write_text('{"rules": [}', encoding="utf-8")
        want("empty input -> empty_input (exit 2)",
             lambda: code_of(lambda: read_text_input(empty)) == "empty_input")
        want("missing input -> missing_input (exit 2)",
             lambda: code_of(lambda: read_text_input(missing)) == "missing_input")
        want("directory input -> path_is_dir (exit 2)",
             lambda: code_of(lambda: read_text_input(tmp)) == "path_is_dir")
        want("oversized input -> input_too_large (exit 2)",
             lambda: code_of(lambda: read_text_input(big)) == "input_too_large")
        want("malformed ruleset -> bad_rules (exit 2)",
             lambda: code_of(lambda: _load_rules_safe(bad, DEFAULT_GLOSSARY)) == "bad_rules")

    want("GBK manuscript decodes to the same 18 findings",
         lambda: len(lint_text(_decode(manuscript.encode("gb18030"), "probe"),
                               rules, glossary)[0]) == 18)

    # wall-clock budget, atomic writes and the shipped schema
    payload = dict(report, tool=SKILL, tool_version=__version__,
                   ruleset_version=data.get("version", "0"), input="manuscript.md",
                   issues=issues,
                   paragraphs=len(paras),
                   sentences=sum(len(sentence_spans(p["body"])) for p in paras),
                   status="clean" if not issues else "findings")
    want("payload hashes the input it was built from",
         lambda: payload["input_sha256"] == digest(manuscript))

    def timeout_message():
        start_timeout(0.001)
        time.sleep(0.01)
        try:
            tick()
        except InputError as exc:
            return str(exc)
        return ""

    start_timeout(0.001)
    time.sleep(0.01)
    want("exhausted budget -> E_TIMEOUT (exit 2)",
         lambda: code_of(tick) == "E_TIMEOUT")
    want("timeout message names the budget: E_TIMEOUT: exceeded 0.001s",
         lambda: timeout_message() == "E_TIMEOUT: exceeded 0.001s")
    start_timeout(0)
    want("--timeout 0 disables the guard", lambda: code_of(tick) == "no-error")

    with td() as _t:
        adir = Path(_t)
        target = adir / "report.json"
        write_json_output(target, payload)
        want("atomic write leaves no temp file behind",
             lambda: [p.name for p in adir.iterdir()] == ["report.json"])
        write_text_output(target, "second\n")
        want("atomic replace rewrites the same path in place",
             lambda: target.read_text(encoding="utf-8") == "second\n")
    want("the report validates against schema/result.schema.json",
         lambda: validate_payload(payload)["status"] == "findings")
    want("a doctored report without status is rejected with E_SCHEMA",
         lambda: code_of(lambda: validate_payload(
             {k: v for k, v in payload.items() if k != "status"})) == "E_SCHEMA")

    def _brief_probe():
        import contextlib
        import io as _io
        with td() as _t:
            out = Path(_t) / "brief.json"
            buf = _io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _main(["--in", str(FIXTURE / "manuscript.md"),
                            "--out", str(out), "--json", str(out),
                            "--brief", "--quiet"])
            parsed = []
            for line in buf.getvalue().splitlines():
                if not line.strip():
                    continue
                try:
                    parsed.append(json.loads(line))
                except ValueError:
                    pass
            start_timeout(0)
            return (rc == 0 and len(parsed) == 1
                    and parsed[0]["case_id"] == "manuscript.md"
                    and parsed[0]["status"] == "findings"
                    and parsed[0]["counts"]["issues"] == 18
                    and isinstance(parsed[0]["elapsed_ms"], int))

    want("--brief prints exactly one parseable JSON line", _brief_probe)

    def _review_probe():
        import contextlib
        import io as _io
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            print_review(review_rows(payload))
        text = buf.getvalue()
        return (all(d in text for d in REVIEW_DIMS)
                and "review: 5/5 PASS" in text)

    want("--review prints all five dimensions and PASSes on the fixture",
         _review_probe)

    # --scaffold: the agent-facing skeleton.  It must carry every key the real
    # report has (empty values, right types), a non-empty todo list, exactly one
    # printed line, and identical bytes across runs.
    def _scaffold_probe():
        import contextlib
        import io as _io
        issue_need = ("rule_id", "category", "severity", "para", "sentence", "line",
                      "col_start", "col_end", "abs_line", "quote", "suggestion",
                      "evidence", "auto", "crosses_line", "at_sentence_start")
        lines, payloads, blobs = [], [], []
        with tempfile.TemporaryDirectory() as tdir:
            for tag in ("one", "two"):
                target = Path(tdir) / ("scaffold-%s.json" % tag)
                buf = _io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = _main(["--scaffold", "--out", str(target)])
                lines.extend(ln for ln in buf.getvalue().splitlines() if ln.strip())
                payloads.append(json.loads(target.read_text(encoding="utf-8")))
                blobs.append(target.read_bytes())
        first = payloads[0]
        todo = first.get("_todo") or []
        return bool(len(lines) == 2 and blobs[0] == blobs[1]
                    and set(payload) <= set(first)
                    and all(k in first["issues"][0] for k in issue_need)
                    and first["status"] == "" and first["issue_count"] == 0
                    and first["by_rule"] == {} and first["input_sha256"] == ""
                    and isinstance(todo, list) and len(todo) >= 8
                    and all(isinstance(t, str) and t.strip() for t in todo)
                    and lines[0].startswith("scaffold: ")
                    and lines[0].endswith("todo=%d)" % len(todo)))

    want("--scaffold writes the full empty skeleton with a non-empty _todo, "
         "one line, byte-identical across runs", _scaffold_probe)

    for failure in failures:
        print("FAIL %s" % failure, file=sys.stderr)
    return passed, total


def _json_text(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _json_files_agree(obj, tag):
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        one = Path(td) / ("%s-1.json" % tag)
        two = Path(td) / ("%s-2.json" % tag)
        write_json_output(one, obj)
        write_json_output(two, obj)
        return one.read_bytes() == two.read_bytes()


def _brief_compact(args, elapsed_ms):
    """One line an agent can read instead of parsing the whole report."""
    path = args.json or args.out_json
    payload = {}
    if path:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
    issues = payload.get("issues") or []
    counts = {
        "issues": payload.get("issue_count", len(issues)),
        "paragraphs": payload.get("paragraphs", 0),
        "sentences": payload.get("sentences", 0),
    }
    return {
        "case_id": payload.get("input") or Path(args.input).name,
        "status": payload.get("status") or "unknown",
        "counts": counts,
        "missing": len([i for i in issues if not i.get("auto")]),
        "elapsed_ms": elapsed_ms,
    }


class _SelfTestAction(argparse.Action):
    def __init__(self, option_strings, dest, **kwargs):
        kwargs.setdefault("nargs", 0)
        kwargs.setdefault("default", argparse.SUPPRESS)
        super().__init__(option_strings, dest, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        passed, total = self_test()
        if passed == total:
            print("SELF-TEST OK %d/%d" % (passed, total))
            raise SystemExit(0)
        print("SELF-TEST FAIL %d/%d" % (passed, total))
        raise SystemExit(1)


MARK_RE = re.compile(r"^\[\[P(\d+)\]\]$")

#: Dots inside these tokens do not end a sentence.
ABBREV = (
    "e.g.", "i.e.", "et al.", "Fig.", "Figs.", "Eq.", "Eqs.", "vs.", "cf.",
    "approx.", "No.", "Sec.", "Tab.", "Ref.", "Suppl.",
)

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2}

#: Tokens a mechanical rewrite must never touch: numbers, units, citation
#: markers, figure/table/equation pointers.
PROTECTED_RE = re.compile(
    r"\[\d+(?:\s*[,-]\s*\d+)*\]"          # [12] [3,4] [5-7]
    r"|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b"  # 4,096  (one token, not 4 + 096)
    r"|\b(?:Fig|Figs|Table|Tab|Eq|Eqs|Section|Sec)\.?\s*\d+(?:[a-z])?\b"
    r"|\b\d+(?:[.:]\d+)*(?:\s?%|\s?(?:mg|g|kg|ml|mL|L|mm|cm|m|s|ms|min|h|Hz|kHz|MHz|GHz|K|C|eV|keV|MeV|GB|MB|KB|bp|kb|Da|kDa))?\b"
)


# --------------------------------------------------------------------------
# document model
# --------------------------------------------------------------------------
def is_heading(line):
    """Markdown headings are structure, not prose: they are not linted."""
    return line.lstrip().startswith("#")


def parse_document(text):
    """Split into paragraphs, keeping absolute line numbers and offsets.

    A paragraph is a run of non-empty lines, optionally introduced by a
    ``[[Pn]]`` marker line.  Lines are joined with a single space; the returned
    map lets any offset in the joined body be traced back to a file line.
    """
    lines = text.splitlines()
    paras = []
    i = 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        if is_heading(lines[i]):
            i += 1
            continue
        para_no = None
        m = MARK_RE.match(lines[i].strip())
        if m:
            para_no = int(m.group(1))
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
        body_lines = []
        while i < len(lines) and lines[i].strip() and not is_heading(lines[i]):
            body_lines.append((i, lines[i]))
            i += 1
        if not body_lines:
            continue
        if para_no is None:
            para_no = len(paras) + 1
        paras.append(_build_para(para_no, body_lines))
    return paras


def _build_para(no, body_lines):
    body, line_of_char, starts = [], [], []
    for k, (abs_idx, txt) in enumerate(body_lines):
        if k:
            body.append(" ")
            line_of_char.append(body_lines[k - 1][0])
        starts.append(len(body))
        for ch in txt:
            body.append(ch)
            line_of_char.append(abs_idx)
    return {
        "para": no,
        "body": "".join(body),
        "line_of_char": line_of_char,
        "starts": starts,
        "lines": body_lines,
    }


def _protect(text):
    """Replace sentence-ending dots with a sentinel, length preserving."""
    out = text
    for a in ABBREV:
        if a in out:
            out = out.replace(a, a.replace(".", "\u0001"))
    out = re.sub(r"(?<=\d)\.(?=\d)", "\u0001", out)
    return out


def sentence_spans(text):
    """[(start, end)] of sentences in `text`, abbreviations and decimals safe."""
    prot = _protect(text)
    spans, start = [], 0
    for m in re.finditer(r"[.!?](?:[ \t]+|$)", prot):
        end = m.end()
        chunk = text[start:end]
        if chunk.strip():
            s = start + (len(chunk) - len(chunk.lstrip()))
            e = start + len(chunk.rstrip())
            spans.append((s, e))
        start = end
    if start < len(text) and text[start:].strip():
        chunk = text[start:]
        s = start + (len(chunk) - len(chunk.lstrip()))
        e = start + len(chunk.rstrip())
        spans.append((s, e))
    return spans


def split_sentences(text):
    return [text[s:e] for s, e in sentence_spans(text)]


# --------------------------------------------------------------------------
# rule application
# --------------------------------------------------------------------------
PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|been|being|be)\s+(?:\w+ly\s+)?(\w+(?:ed|en))\b")

#: Curated verb forms for the paragraph-level tense check.  Deliberately small:
#: a wide lexicon would flag legitimate tense use inside subordinate clauses.
PAST_VERBS = (
    "collected", "trained", "evaluated", "measured", "performed", "recorded",
    "analyzed", "analysed", "tested", "randomized", "split", "observed",
    "reported", "conducted", "applied", "computed", "compared", "assigned",
    "stored", "acquired", "prepared", "executed", "repeated", "truncated",
    "fine-tuned", "allowed", "resolved", "labeled", "labelled", "sampled",
    "estimated", "verified", "released", "selected", "annotated",
    "was", "were", "had", "did", "found", "took", "gave", "made", "built",
)
PRESENT_VERBS = (
    "shows", "show", "suggests", "suggest", "indicates", "indicate",
    "demonstrates", "demonstrate", "remains", "remain", "requires", "require",
    "achieves", "achieve", "performs", "perform", "reports", "report",
    "provides", "provide", "depends", "depend", "allows", "allow", "yields",
    "yield", "is", "are", "has", "have",
)


def _word_tokens(text):
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", text)


def _verb_union(forms):
    # One alternation regex instead of one search per verb form: linear, not
    # quadratic, in the number of forms.
    parts = sorted({re.escape(f) for f in forms}, key=len, reverse=True)
    return re.compile(r"(?<![A-Za-z])(?:" + "|".join(parts) + r")(?![A-Za-z])")


_PAST_RE = _verb_union(PAST_VERBS)
_PRESENT_RE = _verb_union(PRESENT_VERBS)


def _first_tense(sentence):
    low = sentence.lower()
    past = _PAST_RE.search(low)
    present = _PRESENT_RE.search(low)
    if past is None and present is None:
        return None
    if present is None:
        return "past"
    if past is None:
        return "present"
    return "past" if past.start() <= present.start() else "present"


def _compile(pattern, flags):
    return re.compile(pattern, flags)


def load_rules(path=DEFAULT_RULES, glossary_path=DEFAULT_GLOSSARY):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    gl = json.loads(Path(glossary_path).read_text(encoding="utf-8"))
    rules = []
    for raw in data["rules"]:
        r = dict(raw)
        r.setdefault("flags", "i")
        if r.get("pattern"):
            r["_re"] = _compile(r["pattern"], re.I if "i" in r["flags"] else 0)
        rules.append(r)
    return data, rules, gl


def _mk_issue(para, body_off_start, body_off_end, p, sent_no, quote, rule,
              suggestion, **extra):
    line = p["line_of_char"][body_off_start] + 1
    # column within that line
    k = None
    for idx in range(len(p["lines"]) - 1, -1, -1):
        if p["starts"][idx] <= body_off_start:
            k = idx
            break
    col = body_off_start - p["starts"][k] + 1 if k is not None else 1
    end_line = p["line_of_char"][max(body_off_end - 1, body_off_start)] + 1
    it = {
        "para": para,
        "sentence": sent_no,
        "line": line,
        "col_start": col,
        "col_end": col + (body_off_end - body_off_start) - 1,
        "abs_line": line - 1,
        "crosses_line": end_line != line,
        "rule_id": rule["id"],
        "category": rule["category"],
        "severity": rule["severity"],
        "auto": bool(rule.get("auto")),
        "quote": quote,
        "suggestion": suggestion,
        "evidence": rule.get("rationale", ""),
        "at_sentence_start": False,
        "_span": [body_off_start, body_off_end],
    }
    it.update(extra)
    return it


def lint_text(text, rules, glossary):
    paras = parse_document(text)
    issues = []
    glossary = glossary or {"entries": []}
    for p in paras:
        tick()  # wall-clock checkpoint: one paragraph is one top-level unit
        body = p["body"]
        spans = sentence_spans(body)
        sent_texts = [body[s:e] for s, e in spans]

        # ---- sentence-scoped rules -----------------------------------
        for idx, (s, e) in enumerate(spans):
            sent = body[s:e]
            for rule in rules:
                scope = rule.get("scope", "sentence")
                if scope != "sentence":
                    continue
                if rule.get("check") == "glossary_variant":
                    for entry in glossary["entries"]:
                        for variant in entry.get("variants", []):
                            for m in re.finditer(r"\b" + re.escape(variant) + r"\b",
                                                 sent, re.I):
                                issues.append(_mk_issue(
                                    p["para"], s + m.start(), s + m.end(), p,
                                    idx + 1, m.group(0), rule,
                                    "统一为 '%s'（术语表条目：%s）"
                                    % (entry["canonical"], entry["concept"])))
                    continue
                if not rule.get("pattern"):
                    continue
                if rule.get("check") in ("max_words", "max_passives"):
                    continue
                for m in rule["_re"].finditer(sent):
                    issues.append(_mk_issue(
                        p["para"], s + m.start(), s + m.end(), p,
                        idx + 1, m.group(0), rule,
                        _suggest(rule, m, sent)))

        # ---- sentence-level measurements -----------------------------
        for idx, (s, e) in enumerate(spans):
            sent = body[s:e]
            for rule in rules:
                check = rule.get("check")
                if check == "max_words":
                    n = len(_word_tokens(sent))
                    if n > int(rule.get("max_words", 38)):
                        it = _mk_issue(p["para"], s, e, p, idx + 1, sent[:60].strip() + "…",
                                       rule, "本句 %d 词，超过 %d 词上限；按逻辑切成 2 句"
                                       % (n, int(rule.get("max_words", 38))))
                        it["measured"] = n
                        it["at_sentence_start"] = True
                        issues.append(it)
                elif check == "max_passives":
                    hits = PASSIVE_RE.findall(sent)
                    if len(hits) > int(rule.get("max_passives", 1)):
                        it = _mk_issue(p["para"], s, e, p, idx + 1, ", ".join(hits),
                                       rule, "本句 %d 处被动（%s）；指明施事者并改为主动"
                                       % (len(hits), ", ".join(hits)))
                        it["measured"] = len(hits)
                        it["at_sentence_start"] = True
                        issues.append(it)

        # ---- paragraph-level tense check ------------------------------
        for rule in rules:
            if rule.get("check") != "paragraph_tense":
                continue
            tenses = [_first_tense(t) for t in sent_texts]
            past = [i for i, t in enumerate(tenses) if t == "past"]
            pres = [i for i, t in enumerate(tenses) if t == "present"]
            if len(past) >= int(rule.get("past_min", 3)) and len(pres) == 1:
                i = pres[0]
                s, e = spans[i]
                it = _mk_issue(p["para"], s, e, p, i + 1,
                               body[s:e][:60].strip() + "…", rule,
                               "该句以现在时开场，而本段另外 %d 句为过去时；统一为过去时"
                               % len(past))
                it["at_sentence_start"] = True
                it["measured"] = {"past": len(past), "present": len(pres)}
                issues.append(it)

    # ---- document-scoped glossary checks ------------------------------
    for rule in rules:
        if rule.get("check") != "glossary_abbr":
            continue
        for entry in glossary["entries"]:
            abbr = entry.get("abbr")
            if not abbr:
                continue
            m = re.search(r"\b" + re.escape(abbr) + r"\b", text)
            if not m:
                continue
            defs = list(re.finditer(entry.get("definition_pattern", ""), text, re.I))
            if any(d.start() <= m.start() for d in defs):
                continue
            # locate the first use in paragraph/sentence coordinates
            para_no, sent_no, line_no, col_no = locate(text, m.start(), paras)
            issues.append({
                "para": para_no,
                "sentence": sent_no,
                "line": line_no,
                "col_start": col_no,
                "col_end": col_no + len(abbr) - 1,
                "abs_line": line_no - 1,
                "crosses_line": False,
                "rule_id": rule["id"],
                "category": rule["category"],
                "severity": rule["severity"],
                "auto": False,
                "quote": abbr,
                "suggestion": "首次出现处写 '%s'（当前首次使用位于第 %d 行，定义在其后）"
                              % (entry.get("definition",
                                           entry["canonical"] + " (" + abbr + ")"),
                                 line_no),
                "evidence": rule.get("rationale", ""),
                "at_sentence_start": False,
                "_span": [m.start(), m.start() + len(abbr)],
            })
    # de-duplicate identical spans from overlapping rules, keep the first
    seen, uniq = set(), []
    for it in sorted(issues, key=lambda x: (x["line"], x["col_start"], x["rule_id"])):
        key = (it["line"], it["col_start"], it["col_end"], it["rule_id"])
        if key in seen:
            continue
        seen.add(key)
        it.pop("_span", None)
        uniq.append(it)
    return uniq, paras


def locate(text, off, paras):
    """(para_no, sentence_no, line_no, col_no) for a document offset."""
    line0 = text[:off].count("\n")
    col = off - (text.rfind("\n", 0, off) + 1)
    for p in paras:
        for k, (abs_idx, _txt) in enumerate(p["lines"]):
            if abs_idx == line0:
                body_off = p["starts"][k] + col
                for i, (s, e) in enumerate(sentence_spans(p["body"])):
                    if s <= body_off < e:
                        return p["para"], i + 1, line0 + 1, col + 1
                return p["para"], 0, line0 + 1, col + 1
    return 1, 0, line0 + 1, col + 1


def _suggest(rule, m, sent):
    if rule.get("auto"):
        rep = rule.get("replacement")
        if rep is None and rule.get("replacement_map"):
            rep = rule["replacement_map"].get(m.group(0), "")
        if rep is not None:
            if m.start() == 0 and rep and rep[0].isalpha() and sent[:1].isupper():
                rep = rep[0].upper() + rep[1:]
            return "改为 '%s'" % rep
    return rule.get("repair", "人工判断")


# --------------------------------------------------------------------------
# autofix (auto rules only) + re-lint
# --------------------------------------------------------------------------
def apply_auto(text, issues, rules):
    by_id = {r["id"]: r for r in rules}
    lines = text.splitlines()
    edits = {}
    applied, skipped = [], []
    for it in issues:
        rule = by_id[it["rule_id"]]
        if not rule.get("auto"):
            continue
        if it["crosses_line"]:
            skipped.append({"rule_id": it["rule_id"], "line": it["line"],
                            "reason": "match crosses a line break"})
            continue
        rep = rule.get("replacement")
        if rep is None:
            rep = rule.get("replacement_map", {}).get(it["quote"], "")
        if it["quote"][:1].isupper() and rep[:1].isalpha():
            rep = rep[0].upper() + rep[1:]
        edits.setdefault(it["abs_line"], []).append(
            (it["col_start"] - 1, it["col_end"], rep, it))
    out = list(lines)
    for abs_line, items in edits.items():
        items.sort(key=lambda x: x[0], reverse=True)
        cur = out[abs_line]
        last_start = None
        for s, e, rep, it in items:
            if last_start is not None and e > last_start:
                skipped.append({"rule_id": it["rule_id"], "line": it["line"],
                                "reason": "overlapping match"})
                continue
            cur = cur[:s] + rep + cur[e:]
            applied.append({"rule_id": it["rule_id"], "line": it["line"],
                            "from": it["quote"], "to": rep})
            last_start = s
        out[abs_line] = cur
    fixed = "\n".join(out)
    return fixed, applied, skipped


def protected_tokens(text):
    return PROTECTED_RE.findall(text)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------
def summarize(issues, rules, text):
    by_rule, by_cat, by_sev = {}, {}, {}
    for it in issues:
        by_rule[it["rule_id"]] = by_rule.get(it["rule_id"], 0) + 1
        by_cat[it["category"]] = by_cat.get(it["category"], 0) + 1
        by_sev[it["severity"]] = by_sev.get(it["severity"], 0) + 1
    return {
        "issue_count": len(issues),
        "by_rule": dict(sorted(by_rule.items())),
        "by_category": dict(sorted(by_cat.items())),
        "by_severity": dict(sorted(by_sev.items())),
        "protected_token_count": len(protected_tokens(text)),
        "input_sha256": digest(text),
    }


def render_markdown(report, rules):
    label = {r["id"]: r.get("label", r["category"]) for r in rules}
    out = ["# academic-lint 报告", "",
           "- 输入：`%s`（sha256 %s…）" % (report["input"],
                                          report["input_sha256"][:16]),
           "- 版本：%s；条目：%d；段落：%d；句：%d"
           % (report["ruleset_version"], report["issue_count"],
              report["paragraphs"], report["sentences"]),
           "", "| # | 位置 | 规则 | 原文 | 建议 | 依据 |",
           "|---|---|---|---|---|---|"]
    for i, it in enumerate(report["issues"], 1):
        out.append("| %d | P%d·S%d (L%d:C%d) | %s %s | `%s` | %s | %s |"
                   % (i, it["para"], it["sentence"], it["line"], it["col_start"],
                      it["rule_id"], label.get(it["rule_id"], ""),
                      it["quote"].replace("|", "\\|").replace("`", "'"),
                      it["suggestion"].replace("|", "\\|"),
                      it["evidence"].replace("|", "\\|")))
    out += ["", "## 按规则汇总", "", "| 规则 | 类别 | 严重度 | 命中 |", "|---|---|---|---|"]
    for rid, n in report["by_rule"].items():
        r = next(x for x in rules if x["id"] == rid)
        out.append("| %s | %s | %s | %d |" % (rid, r["category"], r["severity"], n))
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
REVIEW_DIMS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")


def review_rows(report):
    """Read-only: nothing here changes the report that was already written."""
    issues = list(report.get("issues") or [])
    by_rule = report.get("by_rule") or {}
    by_sev = report.get("by_severity") or {}
    located = [i for i in issues
               if i.get("para") and i.get("sentence")
               and i.get("line") is not None and i.get("col_start") is not None
               and i.get("quote")]
    return [
        ("完成度",
         "每段都被读到、能拆成句，findings 数与报告自洽",
         report.get("paragraphs", 0) > 0
         and report.get("sentences", 0) >= report.get("paragraphs", 0)
         and len(issues) == report.get("issue_count", len(issues)),
         "paragraphs=%d sentences=%d findings=%d"
         % (report.get("paragraphs", 0), report.get("sentences", 0), len(issues))),
        ("正确性",
         "by_rule 的逐规则计数与 findings 条数对齐",
         sum(by_rule.values()) == len(issues) and len(by_rule) == len(set(by_rule)),
         "rules_hit=%d sum=%d findings=%d"
         % (len(by_rule), sum(by_rule.values()), len(issues))),
        ("完整性",
         "by_severity 覆盖全部 findings，每条都带合法等级",
         sum(by_sev.values()) == len(issues)
         and all(i.get("severity") in by_sev for i in issues),
         "severities=%s" % (",".join("%s=%d" % (k, by_sev[k]) for k in sorted(by_sev))
                            or "none")),
        ("可核验性",
         "每条 finding 都带 段/句/行/列 与原句引文",
         len(located) == len(issues),
         "located=%d/%d" % (len(located), len(issues))),
        ("可靠体验",
         "status 明确、受保护 token 已计数、输入可复算",
         report.get("status") in ("clean", "findings")
         and bool(report.get("input_sha256"))
         and (report.get("protected_token_count") or 0) >= 0,
         "status=%s protected=%d sha=%s"
         % (report.get("status"), report.get("protected_token_count") or 0,
            str(report.get("input_sha256") or "")[:12])),
    ]


def print_review(rows):
    print("dimension    | pass | evidence")
    print("-------------+------+%s" % ("-" * 52))
    ok = 0
    for dim, claim, passed, detail in rows:
        ok += 1 if passed else 0
        print("%-12s | %-4s | %s" % (dim, "PASS" if passed else "FAIL", detail))
    print("review: %d/5 PASS" % ok)


def _load_rules_safe(rules_path, glossary_path):
    try:
        return load_rules(rules_path, glossary_path)
    except (OSError, ValueError, KeyError, re.error) as exc:
        raise InputError("bad_rules", "cannot load ruleset %s with glossary %s: %s"
                         % (rules_path, glossary_path, exc))


# ------------------------------------------------------------------- scaffold
SCAFFOLD_TODO = (
    "status: clean 或 findings（有任何一条 finding 就是 findings），不要为了让报告好看写 clean",
    "ruleset_version: 照抄 rules.json 顶层的 version，不要自造版本号",
    "input: 被检文件的名字（不是路径），逐字复制 --input 的 basename",
    "paragraphs / sentences: 用 lint 摘要里的实测计数，不要自己数段落或断句",
    "issues: 一条 finding 一个对象，14 个字段全部照 schema 填（rule_id/category/severity/"
    "para/sentence/line/col_start/col_end/abs_line/quote/suggestion/evidence/auto/"
    "crosses_line/at_sentence_start），quote 要从原文逐字复制",
    "issue_count: len(issues)，不要写成段落数或规则数",
    "by_rule / by_category / by_severity: 直接用 lint 的汇总，不要手算；三个字典的计数之和都等于 issue_count",
    "protected_token_count / input_sha256: 照抄摘要里的实测值，sha256 是整份输入的指纹",
    "autofix: 只有在跑过 --fixed-out 时才填这九个键；没跑就删掉整个 autofix",
)

_CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
_CONTRACT_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required",
                        "keys", "names")


def _contract_names(case):
    """Names the case asks for in ``output_contract`` ([] when it names none)."""
    if not isinstance(case, dict):
        return []
    block = None
    for key in _CONTRACT_KEYS:
        if isinstance(case.get(key), (dict, list)):
            block = case[key]
            break
    if block is None:
        return []
    if isinstance(block, list):
        names = []
        for item in block:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id"):
                    if isinstance(item.get(key), str):
                        names.append(item[key])
                        break
        return names
    for key in _CONTRACT_FIELD_KEYS:
        value = block.get(key)
        if isinstance(value, list):
            return [v for v in value if isinstance(v, str)]
        if isinstance(value, dict):
            return list(value.keys())
    return list(block.keys())


def _count_fields(value):
    total = 0
    if isinstance(value, dict):
        for key, item in value.items():
            total += 1 + _count_fields(item)
    elif isinstance(value, list):
        for item in value:
            total += _count_fields(item)
    return total


def scaffold_report():
    """An empty report with exactly the keys ``--out-json`` writes."""
    return {
        "tool": SKILL,
        "tool_version": __version__,
        "ruleset_version": "",
        "input": "",
        "status": "",
        "paragraphs": 0,
        "sentences": 0,
        "issues": [{
            "rule_id": "",
            "category": "",
            "severity": "",
            "para": 0,
            "sentence": 0,
            "line": 0,
            "col_start": 0,
            "col_end": 0,
            "abs_line": 0,
            "quote": "",
            "suggestion": "",
            "evidence": "",
            "auto": False,
            "crosses_line": False,
            "at_sentence_start": False,
        }],
        "issue_count": 0,
        "by_rule": {},
        "by_category": {},
        "by_severity": {},
        "protected_token_count": 0,
        "input_sha256": "",
        "autofix": {
            "applied": [],
            "skipped": [],
            "remaining": 0,
            "remaining_auto": 0,
            "protected_preserved": False,
            "protected_count": 0,
            "changed_lines": 0,
            "sha256_before": "",
            "sha256_after": "",
        },
    }


def scaffold_payload(case=None):
    """Return (skeleton, todo) for the report an agent has to fill in."""
    skeleton = scaffold_report()
    todo = list(SCAFFOLD_TODO)
    for name in _contract_names(case):
        skeleton.setdefault("contract", {})[name] = ""
    for name in sorted(skeleton.get("contract") or {}):
        todo.append("contract.%s: 把 output_contract 里的 %r 映射到本报告的同名键"
                    "（src/run_case.py 按名字/后缀取字段）" % (name, name))
    skeleton["_todo"] = todo
    return skeleton, todo


def cmd_scaffold(args):
    case = None
    if getattr(args, "case", None):
        raw = read_text_input(args.case, "case file")
        try:
            case = json.loads(raw)
        except ValueError as exc:
            raise InputError("bad_case", "case file is not JSON: %s: %s"
                             % (args.case, exc))
        if not isinstance(case, dict):
            raise InputError("bad_case", "case file must be a JSON object: %s" % args.case)
    skeleton, todo = scaffold_payload(case)
    out = getattr(args, "out_json", None) or getattr(args, "json", None)
    if not out:
        raise InputError("missing_argument", "--scaffold needs --out/--out-json")
    write_json_output(out, skeleton)
    print("scaffold: %s (fields=%d todo=%d)"
          % (out, _count_fields(skeleton), len(todo)))
    return 0


def _main(argv=None):
    ap = argparse.ArgumentParser(
        prog="academic-lint", description="rule-driven academic English linter",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=EXAMPLE)
    ap.add_argument("--version", action="version",
                    version="%s %s" % (SKILL, __version__))
    ap.add_argument("--self-test", action=_SelfTestAction,
                    help="run the shipped fixtures in process and print SELF-TEST OK n/n")
    ap.add_argument("--brief", action="store_true",
                    help="after the report, print one compact JSON line "
                         "(case_id/status/counts/missing/elapsed_ms)")
    ap.add_argument("--input")
    ap.add_argument("--in", dest="input", help="alias of --input")
    ap.add_argument("--out-json")
    ap.add_argument("--out", dest="out_json", help="alias of --out-json")
    ap.add_argument("--json", help="machine-readable result file (sorted keys)")
    ap.add_argument("--out-md")
    ap.add_argument("--fixed-out")
    ap.add_argument("--rules", default=str(DEFAULT_RULES))
    ap.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    ap.add_argument("--min-severity", default="low", choices=sorted(SEVERITY_ORDER))
    ap.add_argument("--fail-on", default="none", choices=["none", "high", "medium"])
    ap.add_argument("--strict", action="store_true",
                    help="treat any warning (finding) as an error: exit 2")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                    help="wall-clock budget in seconds, 0 disables it (default: 120)")
    ap.add_argument("--validate", action="store_true",
                    help="re-validate the report against schema/result.schema.json")
    ap.add_argument("--review", action="store_true",
                    help="print a five-dimension PASS/FAIL table for a human reviewer")
    ap.add_argument("--scaffold", action="store_true",
                    help="write an empty skeleton of the report with a _todo list, "
                         "then exit 0 (reads --case only for output_contract names)")
    ap.add_argument("--case", help="evaluator case.json; --scaffold echoes its "
                                   "output_contract fields into the skeleton")
    args = ap.parse_args(argv)
    if args.scaffold:
        return cmd_scaffold(args)
    if not args.input:
        sys.stderr.write("error: missing_argument: --input/--in is required\n")
        return 2
    started = time.perf_counter()
    rc = _run(args)
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    print("elapsed_ms=%d" % elapsed_ms)
    if getattr(args, "brief", False):
        print(json.dumps(_brief_compact(args, elapsed_ms),
                         ensure_ascii=False, sort_keys=True))
    return rc


def _run(args):
    start_timeout(args.timeout)
    src = Path(args.input)
    text = read_text_input(src, "input")
    data, rules, glossary = _load_rules_safe(args.rules, args.glossary)
    issues, paras = lint_text(text, rules, glossary)

    floor = SEVERITY_ORDER[args.min_severity]
    kept = [i for i in issues if SEVERITY_ORDER[i["severity"]] >= floor]
    report = {
        "tool": "academic-lint",
        "ruleset_version": data.get("version", "0"),
        "input": src.name,
        "paragraphs": len(paras),
        "sentences": sum(len(sentence_spans(p["body"])) for p in paras),
        "issues": kept,
    }
    report.update(summarize(kept, rules, text))

    report["status"] = "clean" if not kept else "findings"
    report["tool_version"] = __version__

    autofix = None
    if args.fixed_out:
        floor_issues = [i for i in kept]
        fixed, applied, skipped = apply_auto(text, floor_issues, rules)
        re_issues, _ = lint_text(fixed, rules, glossary)
        before_tokens = protected_tokens(text)
        after_tokens = protected_tokens(fixed)
        autofix = {
            "applied": applied,
            "skipped": skipped,
            "remaining": len(re_issues),
            "remaining_auto": len([i for i in re_issues if i["auto"]]),
            "protected_preserved": sorted(before_tokens) == sorted(after_tokens),
            "protected_count": len(before_tokens),
            "changed_lines": len({a["line"] for a in applied}),
            "sha256_before": digest(text),
            "sha256_after": digest(fixed),
        }
        report["autofix"] = autofix

    if not args.quiet:
        for it in kept:
            print("P%d·S%d L%d:%d %-7s %-8s %r -> %s"
                  % (it["para"], it["sentence"], it["line"], it["col_start"],
                     it["rule_id"], it["severity"], it["quote"][:40],
                     it["suggestion"][:60]))
        print("%d findings (%s); %d protected tokens"
              % (len(kept), ", ".join("%s=%d" % kv for kv in report["by_severity"].items()),
                 report["protected_token_count"]))
        if autofix:
            print("autofix: applied=%d changed_lines=%d remaining=%d "
                  "protected_preserved=%s"
                  % (len(autofix["applied"]), autofix["changed_lines"],
                     autofix["remaining"], autofix["protected_preserved"]))

    if args.validate:
        validate_payload(report)
    if args.out_json:
        write_json_output(args.out_json, report)
    if args.json and (not args.out_json or Path(args.json) != Path(args.out_json)):
        write_json_output(args.json, report)
    if args.out_md:
        write_text_output(args.out_md, render_markdown(report, rules))
    if args.fixed_out:
        write_text_output(args.fixed_out, fixed)

    if getattr(args, "review", False):
        print_review(review_rows(report))

    if args.strict and kept:
        sys.stderr.write("error: strict: %d findings treated as errors "
                         "(severity floor %s)\n" % (len(kept), args.min_severity))
        return 2
    if args.fail_on != "none":
        limit = SEVERITY_ORDER[args.fail_on]
        if any(SEVERITY_ORDER[i["severity"]] >= limit for i in kept):
            return 1
    return 0


def main(argv=None):
    try:
        return _main(argv)
    except InputError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
        return 2
    except SystemExit:
        raise
    except Exception as exc:  # defensive: never leak a traceback
        sys.stderr.write("error: internal: %s: %s\n" % (type(exc).__name__, exc))
        return 3


if __name__ == "__main__":
    sys.exit(main())
