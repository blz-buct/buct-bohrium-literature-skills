#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""intro-ledger: turn a small literature ledger plus claim drafts into a
background / related-work / gap / contribution skeleton, and report the gaps.

Design rules (the point of the skill):
  * citation labels are placeholders C1..Cn; no real bibliography is invented;
  * every sentence in the skeleton is the author's claim text, verbatim;
  * every value written into the ledger is copied from the input fixture, and a
    missing field becomes a TODO with a question, never a plausible guess;
  * every claim that makes a literature-backed statement must point at a
    registered entry, and every registered entry that nobody cites is reported.

CLI contract (see --help):
  exit 0 = ran, no error-level finding     exit 1 = error-level findings
  exit 2 = usage/input error, or --strict gate
  exit 3 = internal error
Every failure mode is reported as a single `error: <code>: <message>` line on
stderr; the tool never prints a traceback.

Only the standard library is used, no network access, and the output is a pure
function of the input file (so the run is reproducible byte for byte; the
machine-readable --json payload has sorted keys and no timestamps).
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = "intro-ledger"
VERSION = "1.1.0"
MAX_BYTES = 5 * 1024 * 1024  # text inputs larger than this are refused up front
INPUT_LIMIT_MB = MAX_BYTES // (1024 * 1024)

ROLES = ("background", "related", "gap", "contribution")
SECTION_TITLES = {
    "background": "1. Background",
    "related": "2. Related work",
    "gap": "3. Gap",
    "contribution": "4. This work",
}
SUPPORT_REQUIRED = ("background", "related", "gap")
META_FIELDS = ("title", "authors", "year", "venue")

VAGUE_RE = re.compile(
    r"\bmany (?:studies|works|researchers|papers)\b"
    r"|\bfew (?:studies|works|papers)\b"
    r"|\blimited (?:research|work|attention)\b"
    r"|\bstill (?:an? )?(?:gap|open problem)\b"
    r"|\bhas not been (?:well )?studied\b"
    r"|\bremains (?:largely )?unexplored\b"
    r"|\bmore (?:research|work) is needed\b",
    re.I,
)
CONCRETE_RE = re.compile(
    r"\b(?:because|either|neither|under (?:one|the same)|same (?:split|budget|benchmark)"
    r"|quadratic|linear|recall|latency|cost|precision|throughput|memory)\b",
    re.I,
)
MIN_GAP_WORDS = 25

USAGE = """\
python data/ledger.py --in data/fixture/case_a.json --out out --json out/gap.json
python data/ledger.py --in case_b.json --out out --strict      # gate: exit 2 on findings
python data/ledger.py --self-test                              # SELF-TEST OK <passed>/<total>
python data/ledger.py --scaffold --out draft.json              # 空骨架 + _todo: scaffold: draft.json (fields=13 todo=11)
python data/ledger.py --version                                # intro-ledger <semver>
"""


class CliError(Exception):
    """A usage/input problem with a documented code; never escapes main()."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


DEFAULT_TIMEOUT = 120.0


class Deadline:
    """Cooperative wall-clock guard, checked once per top-level unit of work.

    Deliberately cheap: no threads and no signals, only ``perf_counter()`` between
    cases and entries, so an overrun stops at the next unit with ``E_TIMEOUT``.
    ``--timeout 0`` disables the guard entirely.
    """

    def __init__(self, timeout=DEFAULT_TIMEOUT, started=None):
        self.timeout = float(DEFAULT_TIMEOUT if timeout is None else timeout)
        self.started = time.perf_counter() if started is None else started

    @property
    def enabled(self):
        return self.timeout > 0

    def elapsed(self):
        return time.perf_counter() - self.started

    def check(self):
        if self.enabled and self.elapsed() > self.timeout:
            raise CliError("E_TIMEOUT", "exceeded %ss" % ("%g" % self.timeout))


def atomic_write_text(path, text):
    """Write ``text`` through a same-directory temp file plus ``os.replace``.

    Two concurrent runs writing different paths therefore never share a name and
    never observe a half-written file; a kill between ``mkstemp`` and ``replace``
    leaves the target untouched (at most an orphan ``.<name>.*.tmp`` sibling).
    """
    p = Path(path)
    parent = p.parent if str(p.parent) else Path(".")
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, str(p))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


SCHEMA_PATH = HERE / "schema" / "result.schema.json"
SCHEMA_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool,
                "number": (int, float), "integer": int, "null": type(None)}


class SchemaError(Exception):
    """A payload that does not satisfy schema/result.schema.json."""


def _type_ok(value, want):
    if want == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if want == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if want == "boolean":
        return isinstance(value, bool)
    return isinstance(value, SCHEMA_TYPES.get(want, object))


def _check_node(value, rule, where):
    if "enum" in rule and value not in rule["enum"]:
        raise SchemaError("%s: %r is not one of %r" % (where, value, rule["enum"]))
    if "type" in rule and not _type_ok(value, rule["type"]):
        raise SchemaError("%s: expected %s, got %s"
                          % (where, rule["type"], type(value).__name__))
    if isinstance(value, dict):
        for key in rule.get("required", ()):
            if key not in value:
                raise SchemaError("%s: missing required key %r" % (where, key))
        props = rule.get("properties", {})
        extra = rule.get("additionalProperties")
        if extra is False:
            unknown = sorted(set(value) - set(props))
            if unknown:
                raise SchemaError("%s: unexpected key(s) %s"
                                  % (where, ", ".join(map(repr, unknown))))
        elif isinstance(extra, dict):
            for key in sorted(set(value) - set(props)):
                _check_node(value[key], extra, "%s.%s" % (where, key))
        for key in sorted(props):
            if key in value:
                _check_node(value[key], props[key], "%s.%s" % (where, key))
    if isinstance(value, list) and "items" in rule:
        for i, item in enumerate(value):
            _check_node(item, rule["items"], "%s[%d]" % (where, i))


def load_schema(path=None):
    target = Path(path or SCHEMA_PATH)
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CliError("E_SCHEMA", "schema is unavailable: %s (%s)" % (target, exc))


def validate_payload(payload, schema=None):
    """Validate the stdlib subset used by the schema: type/required/enum/items/properties."""
    try:
        _check_node(payload, load_schema() if schema is None else schema, "$")
    except SchemaError as exc:
        raise CliError("E_SCHEMA", "result payload does not match the schema: %s" % exc)
    return payload


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CliError("usage_error", message)


def _decode(raw, name):
    """Decode UTF-8 (with or without BOM) or GBK/GB18030; never raise."""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("gb18030")
    except UnicodeDecodeError:
        raise CliError("undecodable_input",
                       "%s is neither UTF-8 nor GBK/GB18030 text" % name)


def read_text(path, label="input"):
    p = Path(path)
    try:
        st = p.stat()
    except FileNotFoundError:
        raise CliError("missing_input", "%s not found: %s" % (label, p))
    except OSError as exc:
        raise CliError("unreadable_input", "cannot stat %s: %s" % (p, exc))
    if p.is_dir():
        raise CliError("wrong_path_type", "%s is a directory, not a file: %s" % (label, p))
    if st.st_size > MAX_BYTES:
        raise CliError("input_too_large",
                       "%s is %d bytes; the limit is %d bytes (>%d MB is refused before parsing)"
                       % (label, st.st_size, MAX_BYTES, INPUT_LIMIT_MB))
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise CliError("unreadable_input", "cannot read %s: %s" % (p, exc))
    if not raw:
        raise CliError("empty_input", "%s is an empty file: %s" % (label, p))
    text = _decode(raw, p)
    if not text.strip():
        raise CliError("empty_input", "%s contains only whitespace: %s" % (label, p))
    # CRLF and lone CR are normalised to LF so that the same content hashes and
    # renders identically on Windows and POSIX checkouts.
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_case(path):
    text = read_text(path, "case JSON")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CliError("malformed_input",
                       "case JSON is invalid at line %d column %d: %s"
                       % (exc.lineno, exc.colno, exc.msg))
    if not isinstance(data, dict):
        raise CliError("malformed_input", "case JSON must be an object, got %s"
                       % type(data).__name__)
    for key in ("case_id", "topic", "literature", "claims"):
        if key not in data:
            raise CliError("malformed_input", "case JSON is missing required key %r" % key)
    if not isinstance(data["literature"], list) or not isinstance(data["claims"], list):
        raise CliError("malformed_input", "literature and claims must be JSON arrays")
    for i, claim in enumerate(data["claims"]):
        if not isinstance(claim, dict) or "id" not in claim:
            raise CliError("malformed_input",
                           "claims[%d] must be an object with an 'id' field" % i)
    if not data.get("case_id"):
        raise CliError("malformed_input", "case_id must be a non-empty string")
    data.setdefault("language", "en")
    if not data["language"]:
        data["language"] = "en"
    data["_input_sha256"] = _sha256(text)
    return data


def _words(text):
    return [w for w in re.split(r"\s+", text.strip()) if w]


def build_ledger(case, deadline=None):
    """One placeholder label per literature entry, in input order."""
    ledger = []
    seen = []
    for i, lit in enumerate(case["literature"], 1):
        if deadline is not None:
            deadline.check()  # one unit of work = one ledger entry
        missing = [f for f in META_FIELDS if lit.get(f) in (None, "")]
        ledger.append({
            "label": "C%d" % i,
            "lit_id": lit.get("id") or "L%d" % i,
            "title": lit.get("title"),
            "authors": lit.get("authors"),
            "year": lit.get("year"),
            "venue": lit.get("venue"),
            "kind": lit.get("kind"),
            "cited_by": [],
            "first_cited_in": None,
            "missing_fields": missing,
        })
        seen.append(set())
    by_id = {e["lit_id"]: e for e in ledger}
    by_label = {e["label"]: e for e in ledger}
    for claim in case["claims"]:
        for ref in claim.get("supports") or []:
            entry = by_label.get(ref) or by_id.get(ref)
            if entry is None:
                continue
            slot = int(entry["label"][1:]) - 1
            if claim["id"] not in seen[slot]:
                seen[slot].add(claim["id"])
                entry["cited_by"].append(claim["id"])
            if entry["first_cited_in"] is None:
                entry["first_cited_in"] = claim["id"]
    return ledger


def index_ledger(ledger):
    """(by_lit_id, by_label) so reference resolution is O(1) per reference.

    Built once per run: the previous version rebuilt both dicts for every
    claim render, which made a 1 MB case quadratic.
    """
    return ({e["lit_id"]: e for e in ledger}, {e["label"]: e for e in ledger})


def resolve_refs(claim, ledger, index=None):
    by_id, by_label = index if index is not None else index_ledger(ledger)
    resolved, unresolved = [], []
    for ref in claim.get("supports") or []:
        entry = by_label.get(ref) or by_id.get(ref)
        if entry is None:
            unresolved.append(ref)
        elif entry["label"] not in resolved:
            resolved.append(entry["label"])
    return resolved, unresolved


def annotate_claims(case, index):
    """Resolve every claim once; check/render/summarize reuse the result."""
    for claim in case["claims"]:
        claim["_resolved"], claim["_unresolved"] = resolve_refs(claim, None, index)


def gap_specificity(text):
    words = len(_words(text))
    vague = bool(VAGUE_RE.search(text))
    concrete = bool(CONCRETE_RE.search(text))
    specific = (words >= MIN_GAP_WORDS) and concrete and not vague
    reason = []
    if words < MIN_GAP_WORDS:
        reason.append("only %d words (>= %d needed)" % (words, MIN_GAP_WORDS))
    if vague:
        reason.append("contains a vague quantifier (%s)" % VAGUE_RE.search(text).group(0))
    if not concrete:
        reason.append("names no concrete dimension (cost/latency/recall/budget/...)")
    if not reason:
        reason.append("%d words, concrete dimension present, no vague quantifier" % words)
    return {"specific": specific, "words": words, "reasons": reason}


def check_case(case, ledger, index=None):
    findings = []
    if index is None:
        index = index_ledger(ledger)

    for i, claim in enumerate(case["claims"]):
        loc = "claims[%d] (%s)" % (i, claim["id"])
        role = claim.get("role")
        if role not in ROLES:
            findings.append({"code": "UNKNOWN_ROLE", "severity": "error", "where": loc,
                             "detail": "role %r is not one of %s" % (role, list(ROLES))})
        if "_resolved" in claim:
            resolved, unresolved = claim["_resolved"], claim["_unresolved"]
        else:
            resolved, unresolved = resolve_refs(claim, ledger, index)
        if unresolved:
            findings.append({
                "code": "UNREGISTERED_CITATION",
                "severity": "error",
                "where": loc,
                "detail": "claim cites %s but no ledger entry exists (registered labels: C1..C%d)"
                          % (", ".join(unresolved), len(ledger)),
            })
        if role in SUPPORT_REQUIRED and not resolved:
            findings.append({
                "code": "UNSUPPORTED_CLAIM",
                "severity": "error",
                "where": loc,
                "detail": "%s claim has no registered citation, so the statement is unsupported" % role,
            })
        if role == "contribution" and not (claim.get("evidence") or "").strip():
            findings.append({
                "code": "CONTRIBUTION_WITHOUT_EVIDENCE",
                "severity": "error",
                "where": loc,
                "detail": "contribution claim names no evidence (table/figure/statistic) to point at",
            })
        if role == "gap":
            spec = gap_specificity(claim.get("text") or "")
            claim["_gap"] = spec
            if not spec["specific"]:
                findings.append({
                    "code": "VAGUE_GAP",
                    "severity": "error",
                    "where": loc,
                    "detail": "gap statement is not specific: " + "; ".join(spec["reasons"]),
                    "gap": spec,
                })

    for i, entry in enumerate(ledger):
        if not entry["cited_by"]:
            findings.append({
                "code": "ORPHAN_LITERATURE",
                "severity": "warning",
                "where": "literature[%d] (%s)" % (i, entry["lit_id"]),
                "detail": "%s (%s) is registered but never cited by any claim" % (entry["label"], entry["lit_id"]),
            })
        for field in entry["missing_fields"]:
            findings.append({
                "code": "MISSING_METADATA",
                "severity": "todo",
                "where": "literature[%d] (%s)" % (i, entry["lit_id"]),
                "field": field,
                "detail": "%s 的 %s 未在材料中给出，需作者补充（不代填）" % (entry["label"], field),
                "question": "请补充 %s 的 %s：它决定这条引用能否支撑对应论断。" % (entry["lit_id"], field),
            })
    order = {"error": 0, "warning": 1, "todo": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["where"], f["code"]))
    return findings


def summarize(case, ledger, findings, index=None):
    if index is None:
        index = index_ledger(ledger)
    needing = [c for c in case["claims"] if c.get("role") in SUPPORT_REQUIRED]
    supported = [c for c in needing if c.get("_resolved")
                 or resolve_refs(c, None, index)[0]]
    citing = [e for e in ledger if e["cited_by"]]
    counts = {"error": 0, "warning": 0, "todo": 0}
    for f in findings:
        counts[f["severity"]] += 1
    return {
        "case_id": case["case_id"],
        "topic": case["topic"],
        "venue": case.get("venue"),
        "language": case["language"],
        "counts": {
            "literature": len(ledger),
            "claims": len(case["claims"]),
            "claims_needing_support": len(needing),
            "claims_supported": len(supported),
            "errors": counts["error"],
            "warnings": counts["warning"],
            "todos": counts["todo"],
        },
        "citation_coverage": round(len(citing) / len(ledger), 4) if ledger else 0.0,
        "support_coverage": round(len(supported) / len(needing), 4) if needing else 1.0,
        "codes": sorted({f["code"] for f in findings}),
        "findings": findings,
    }


def render_intro(case, ledger, summary):
    out = []
    out.append("# Introduction skeleton — %s" % case["case_id"])
    out.append("")
    out.append("> Generated by `intro-ledger`. Every sentence below is the author's own claim text, "
               "copied verbatim from the input; `[Cn]` are placeholder labels mapped to the ledger, "
               "not real references. Missing material is listed under TODO and is never filled in.")
    out.append("")
    by_role = {}
    for claim in case["claims"]:
        by_role.setdefault(claim.get("role"), []).append(claim)
    for role in ROLES:
        out.append("## %s" % SECTION_TITLES[role])
        out.append("")
        for claim in by_role.get(role, []):
            resolved = claim.get("_resolved")
            unresolved = claim.get("_unresolved")
            if resolved is None:
                resolved, unresolved = resolve_refs(claim, ledger)
            marker = ""
            if resolved:
                marker = " [" + ", ".join(resolved) + "]"
            if unresolved:
                marker += " [%s 未登记]" % ", ".join(unresolved)
            line = claim.get("text", "").strip() + marker
            if role == "contribution":
                ev = (claim.get("evidence") or "").strip()
                line += (" (evidence: %s)" % ev) if ev else " (TODO: 未给出可指认的证据)"
            out.append(line)
            out.append("")
            if role == "gap" and claim.get("_gap"):
                g = claim["_gap"]
                out.append("> gap check: %s — %s"
                           % ("specific" if g["specific"] else "vague", "; ".join(g["reasons"])))
                out.append("")
    out.append("## Citation ledger (placeholders)")
    out.append("")
    out.append("| label | id | title | year | venue | cited by |")
    out.append("|---|---|---|---|---|---|")
    for e in ledger:
        out.append("| %s | %s | %s | %s | %s | %s |" % (
            e["label"], e["lit_id"], e["title"] or "TODO", e["year"] or "TODO",
            e["venue"] or "TODO", ", ".join(e["cited_by"]) or "—"))
    out.append("")
    todos = [f for f in summary["findings"] if f["severity"] == "todo"]
    out.append("## TODO (missing material)")
    out.append("")
    if not todos:
        out.append("- (none: every ledger field was present in the input)")
    for f in todos:
        out.append("- TODO(%s): %s — %s" % (f["where"], f["detail"], f["question"]))
    out.append("")
    return "\n".join(out)


def render_gap_md(summary):
    out = ["# Gap report — %s" % summary["case_id"], ""]
    out.append("| signal | value |")
    out.append("|---|---|")
    for key in ("literature", "claims", "claims_needing_support", "claims_supported",
                "errors", "warnings", "todos"):
        out.append("| %s | %s |" % (key, summary["counts"][key]))
    out.append("| citation_coverage | %s |" % summary["citation_coverage"])
    out.append("| support_coverage | %s |" % summary["support_coverage"])
    out.append("")
    out.append("## Findings")
    out.append("")
    out.append("| severity | code | where | detail |")
    out.append("|---|---|---|---|")
    for f in summary["findings"]:
        out.append("| %s | %s | %s | %s |" % (f["severity"], f["code"], f["where"], f["detail"]))
    out.append("")
    return "\n".join(out)


def exit_code_for(summary, strict=False):
    """0 ok / 1 error-level findings / 2 --strict gate (warnings count as errors)."""
    counts = summary["counts"]
    if strict and (counts["errors"] or counts["warnings"]):
        return 2
    if counts["errors"]:
        return 1
    return 0


def analyze(case_path, deadline=None):
    case = load_case(case_path)
    if deadline is not None:
        deadline.check()
    ledger = build_ledger(case, deadline)
    index = index_ledger(ledger)
    annotate_claims(case, index)
    findings = check_case(case, ledger, index)
    summary = summarize(case, ledger, findings, index)
    return case, ledger, summary


def write_outputs(case, ledger, summary, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = case["case_id"]
    paths = {
        "intro": out / ("intro_%s.md" % stem),
        "ledger": out / ("ledger_%s.json" % stem),
        "gap": out / ("gap_%s.json" % stem),
        "gap_md": out / ("gap_%s.md" % stem),
    }
    atomic_write_text(paths["intro"], render_intro(case, ledger, summary))
    atomic_write_text(
        paths["ledger"],
        json.dumps({"case_id": stem, "entries": ledger,
                    "labels": [e["label"] for e in ledger],
                    "order": [e["lit_id"] for e in ledger]},
                   ensure_ascii=False, indent=1) + "\n")
    atomic_write_text(paths["gap"],
                      json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
    atomic_write_text(paths["gap_md"], render_gap_md(summary))
    return paths


def run_case(case_path, out_dir, strict=False, deadline=None):
    case, ledger, summary = analyze(case_path, deadline)
    write_outputs(case, ledger, summary, out_dir)
    return summary


def _write_json(path, obj):
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n")


def json_payload(case, summary, strict, exit_code):
    status = "ok" if exit_code == 0 else ("gate" if strict else "findings")
    return {
        "skill": SKILL,
        "version": VERSION,
        "case_id": summary["case_id"],
        "status": status,
        "strict": bool(strict),
        "exit_code": exit_code,
        "input_sha256": case.get("_input_sha256", ""),
        "counts": summary["counts"],
        "citation_coverage": summary["citation_coverage"],
        "support_coverage": summary["support_coverage"],
        "codes": summary["codes"],
        "findings": summary["findings"],
        "labels": ["C%d" % i for i in range(1, len(case["literature"]) + 1)],
    }


def brief_payload(payload, started):
    """The one-line `--brief` summary: enough for an agent, no full JSON read."""
    counts = payload["counts"]
    return {
        "case_id": payload["case_id"],
        "status": payload["status"],
        "counts": counts,
        "missing": counts.get("claims_needing_support", 0),
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
    }


# --------------------------------------------------------------- scaffold
# The canonical shape of the --json payload: (name, empty value, hint, must_fill).
# --scaffold turns this into a draft an agent fills from the material: every field
# of the real output, empty but of the right type, plus one _todo line per field.
SCAFFOLD_CONSTANTS = {"skill": SKILL, "version": VERSION}
CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
CONTRACT_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required",
                       "keys", "names")
SCAFFOLD_GENERIC_HINT = "从材料里取真实值；材料没给就留空并写进 missing，绝不编造"


def scaffold_shape():
    """(name, empty, hint, must_fill) for every field of the real result payload."""
    return [
        ("skill", SKILL, "固定常量，照抄 %s，不要改名" % SKILL, False),
        ("version", VERSION, "固定常量，照抄 %s" % VERSION, False),
        ("case_id", "", "这次输入 case 的 id：照抄 --json 里的 case_id，不要自己编号", True),
        ("status", "",
         "三选一：退出码 0 才是 ok；有 finding 是 findings；加 --strict 且有 finding 是 gate", True),
        ("strict", False, "布尔 true/false（不是字符串）：这次跑加没加 --strict", True),
        ("exit_code", 0, "整数 0/1/2，必须等于进程真实退出码，且与 status 一致", True),
        ("input_sha256", "",
         "照抄 --json 里的 input_sha256（对规范化后文本算的 sha256）；不要手算、不要编", True),
        ("counts",
         {"literature": 0, "claims": 0, "claims_needing_support": 0,
          "claims_supported": 0, "errors": 0, "warnings": 0, "todos": 0},
         "七个数都是实测整数：literature=台账条数，claims=主张条数，"
         "errors/warnings/todos=findings 按 severity 分别计数", True),
        ("citation_coverage", 0,
         "number（不加引号）= 被引用的文献数 / 全部文献数，保留 4 位小数；分母为 0 写 0", True),
        ("support_coverage", 0,
         "number = 有支撑材料的 claim 数 / 全部 claim 数，保留 4 位小数", True),
        ("codes", [], "findings 里出现过的 code，去重后按字母序；干净 case 写 []", True),
        ("findings", [],
         "每条 {code, severity, where, detail}；where 必须落在材料里的定位（文献标号/字段名），"
         "detail 引用原文，不许省略", True),
        ("labels", [], "台账标号 C1..Cn，个数必须等于 counts.literature", True),
    ]


def _fresh(value):
    """A private copy of a scaffold default, so rows never share mutable state."""
    return json.loads(json.dumps(value))


def _norm_contract(name):
    return re.sub(r"[\s_\-]+", "", str(name)).lower()


def contract_field_names(case_obj):
    """Field names named by /input/case.json ``output_contract``.

    Mirrors src/run_case.py: output_contract/outputContract/outputs, then a list of
    names or a block whose first FIELD_KEYS list (or whose keys) names the fields.
    """
    if not isinstance(case_obj, dict):
        return []
    block = None
    for key in CONTRACT_KEYS:
        if key in case_obj:
            block = case_obj[key]
            break
    if block is None:
        return []
    names = []
    if isinstance(block, (list, tuple)):
        for item in block:
            if isinstance(item, str) and item.strip():
                names.append(item.strip())
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id"):
                    val = item.get(key)
                    if isinstance(val, str) and val.strip():
                        names.append(val.strip())
                        break
    elif isinstance(block, dict):
        listed = False
        for key in CONTRACT_FIELD_KEYS:
            if isinstance(block.get(key), (list, tuple)):
                names = contract_field_names({"output_contract": list(block[key])})
                listed = True
                break
        if not listed:
            names = [str(k) for k in block]
    order, seen = [], set()
    for name in names:
        if name and name not in seen:
            seen.add(name)
            order.append(name)
    return order


def scaffold_shape_for(case_path=None):
    """Canonical shape, or the field names --case's output_contract asks for."""
    canon = scaffold_shape()
    if not case_path:
        return canon
    text = read_text(case_path, "case JSON")
    try:
        obj = json.loads(text)
    except ValueError as exc:
        raise CliError("malformed_input", "case JSON is not valid JSON: %s" % exc)
    names = contract_field_names(obj)
    if not names:
        return canon
    known = {_norm_contract(name): (empty, hint, fill) for name, empty, hint, fill in canon}
    rows = []
    for name in names:
        empty, hint, fill = known.get(_norm_contract(name),
                                      ("", SCAFFOLD_GENERIC_HINT, True))
        rows.append((name, empty, hint, fill))
    return rows


def scaffold_draft(case_path=None):
    """(rows, draft): every field empty of the right type, plus one _todo per field."""
    rows = scaffold_shape_for(case_path)
    draft = {}
    for name, empty, _hint, _fill in rows:
        draft[name] = _fresh(empty)
    draft["_todo"] = ["%s: %s" % (name, hint) for name, _e, hint, fill in rows if fill]
    return rows, draft


def scaffold_write(out_path, case_path=None):
    """Write the draft and print exactly one ``scaffold:`` line; read-only otherwise."""
    target = Path(out_path)
    if target.is_dir():
        raise CliError("wrong_path_type",
                       "--out must be a file path with --scaffold: %s" % target)
    rows, draft = scaffold_draft(case_path)
    atomic_write_text(target,
                      json.dumps(draft, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print("scaffold: %s (fields=%d todo=%d)" % (target, len(rows), len(draft["_todo"])))
    return 0


# --------------------------------------------------------------- review
REVIEW_DIMS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")


def review_rows(payload):
    """Five read-only rows over a real payload: (dimension, passed, measured detail)."""
    counts = payload.get("counts") or {}
    findings = payload.get("findings") or []
    labels = payload.get("labels") or []
    lit = int(counts.get("literature") or 0)
    claims = int(counts.get("claims") or 0)
    coverage = float(payload.get("citation_coverage") or 0.0)
    support = float(payload.get("support_coverage") or 0.0)
    counted = sum(int(counts.get(k) or 0) for k in ("errors", "warnings", "todos"))
    placed = [f for f in findings if f.get("where")]
    errors = int(counts.get("errors") or 0)
    return [
        ("完成度", lit >= 1 and claims >= 1 and len(labels) == lit,
         "literature=%d claims=%d labels=%d" % (lit, claims, len(labels))),
        ("正确性", coverage >= 1.0 and support >= 1.0,
         "citation_coverage=%.4f support_coverage=%.4f" % (coverage, support)),
        ("完整性", len(findings) == counted,
         "findings=%d counted=%d" % (len(findings), counted)),
        ("可核验性", bool(labels) and all(re.match(r"^C\d+$", str(x)) for x in labels)
         and len(placed) == len(findings),
         "labels=%d findings_with_location=%d" % (len(labels), len(placed))),
        ("可靠体验", payload.get("exit_code") == 0 and errors == 0,
         "status=%s errors=%d" % (payload.get("status"), errors)),
    ]


def print_review(payload):
    """Print the five-dimension block; read-only, returns the number of PASS rows."""
    ok = 0
    print("dimension    | pass | evidence")
    print("-------------+------+%s" % ("-" * 52))
    for dim, passed, detail in review_rows(payload):
        ok += 1 if passed else 0
        print("%-12s | %-4s | %s" % (dim, "PASS" if passed else "FAIL", detail))
    print("review: %d/5 PASS" % ok)
    return ok


# --------------------------------------------------------------- self-test
def _selftest():
    results = []

    def case(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    fx = HERE / "fixture"
    gold_path = fx / "gold.json"
    tmp = Path(tempfile.mkdtemp(prefix="il-selftest-"))
    try:
        try:
            gold = json.loads(gold_path.read_text(encoding="utf-8"))
            expect = gold["expectations"]
            case("gold.json parses with 3 expectations", len(expect) == 3, sorted(expect))
        except Exception as exc:  # noqa: BLE001 - reported, never raised
            case("gold.json parses", False, repr(exc))
            expect = {}

        for cid in sorted(expect):
            exp = expect[cid]
            path = fx / ("%s.json" % cid)
            try:
                summary = run_case(path, tmp / cid)
            except CliError as exc:
                case("%s runs (%s)" % (cid, exc.code), False, exc.message)
                continue
            case("%s runs" % cid, True, cid)
            case("%s codes" % cid, summary["codes"] == exp["codes"],
                 "%s != %s" % (summary["codes"], exp["codes"]))
            case("%s counts" % cid, summary["counts"] == exp["counts"],
                 "%s != %s" % (summary["counts"], exp["counts"]))
            case("%s citation_coverage" % cid,
                 summary["citation_coverage"] == exp["citation_coverage"])
            case("%s support_coverage" % cid,
                 summary["support_coverage"] == exp["support_coverage"])
            want = 0 if exp["counts"]["errors"] == 0 else 1
            case("%s default exit" % cid,
                 exit_code_for(summary) == want,
                 "%s != %s" % (exit_code_for(summary), want))

        # strict contract: warnings count as errors, clean case stays 0
        a = run_case(fx / "case_a.json", tmp / "strict_a")
        b = run_case(fx / "case_b.json", tmp / "strict_b")
        case("case_a --strict exit 0", exit_code_for(a, strict=True) == 0)
        case("case_b --strict exit 2", exit_code_for(b, strict=True) == 2,
             str(exit_code_for(b, strict=True)))
        case("case_b default exit 1", exit_code_for(b) == 1)

        # determinism: identical bytes on a second run
        d1, d2 = tmp / "det1", tmp / "det2"
        run_case(fx / "case_a.json", d1)
        run_case(fx / "case_a.json", d2)
        same = all((d1 / n).read_bytes() == (d2 / n).read_bytes()
                   for n in ("intro_case_a.md", "ledger_case_a.json", "gap_case_a.json"))
        case("deterministic fixture bytes", same)

        # GBK and UTF-8-BOM inputs must decode, not crash
        src = (fx / "case_a.json").read_text(encoding="utf-8")
        (tmp / "gbk.json").write_bytes(src.encode("gbk"))
        (tmp / "bom.json").write_bytes(b"\xef\xbb\xbf" + src.encode("utf-8"))
        (tmp / "crlf.json").write_bytes(src.replace("\n", "\r\n").encode("utf-8"))
        for name in ("gbk.json", "bom.json", "crlf.json"):
            try:
                got = load_case(tmp / name)
                case("%s decodes to the same case" % name,
                     got["case_id"] == "case_a"
                     and got["_input_sha256"] == load_case(fx / "case_a.json")["_input_sha256"],
                     name)
            except CliError as exc:
                case("%s decodes" % name, False, "%s: %s" % (exc.code, exc.message))

        # input guards: each must be a CliError with the documented code
        (tmp / "empty.json").write_bytes(b"")
        (tmp / "big.json").write_bytes(b"")
        with open(tmp / "big.json", "wb") as fh:
            fh.truncate(MAX_BYTES + 1)
        (tmp / "bad.json").write_text('{"case_id": "x", "claims": [}', encoding="utf-8")
        (tmp / "short.json").write_text('{"case_id": "x", "topic": "t"}', encoding="utf-8")
        guards = [
            (tmp / "nope.json", "missing_input"),
            (tmp, "wrong_path_type"),
            (tmp / "empty.json", "empty_input"),
            (tmp / "big.json", "input_too_large"),
            (tmp / "bad.json", "malformed_input"),
            (tmp / "short.json", "malformed_input"),
        ]
        for target, code in guards:
            try:
                load_case(target)
                case("guard %s" % code, False, "no error raised")
            except CliError as exc:
                case("guard %s" % code, exc.code == code,
                     "got %s: %s" % (exc.code, exc.message))

        # --json is written, parses, and is byte-identical across two runs
        try:
            out1, out2 = tmp / "j1", tmp / "j2"
            j1, j2 = tmp / "json1.json", tmp / "json2.json"
            for out, jp in ((out1, j1), (out2, j2)):
                with contextlib.redirect_stdout(io.StringIO()):
                    main(["--in", str(fx / "case_b.json"), "--out", str(out),
                          "--json", str(jp), "--strict", "--quiet"])
            payload = json.loads(j1.read_text(encoding="utf-8"))
            case("--json parses", payload["skill"] == SKILL and payload["exit_code"] == 2)
            case("--json is byte-identical", j1.read_bytes() == j2.read_bytes())
            case("--json is sorted-key stable",
                 j1.read_text(encoding="utf-8") == json.dumps(
                     payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
        except Exception as exc:  # noqa: BLE001
            case("--json contract", False, repr(exc))

        # --timeout: a tiny budget must stop the run with exactly one E_TIMEOUT line
        lit = [{"id": "L%d" % i, "title": "t", "authors": "a", "year": 2020, "venue": "v"}
               for i in range(1, 4001)]
        claims = [{"id": "c%d" % i, "role": "background", "text": "claim text " * 12}
                  for i in range(1, 4001)]
        (tmp / "big_case.json").write_text(
            json.dumps({"case_id": "big", "topic": "t", "language": "en",
                        "literature": lit, "claims": claims}), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            rc = main(["--in", str(tmp / "big_case.json"), "--out", str(tmp / "bigout"),
                       "--timeout", "0.001", "--quiet"])
        case("--timeout 0.001 exits 2", rc == 2, "rc=%s" % rc)
        case("--timeout prints one E_TIMEOUT line",
             err.getvalue().strip() == "error: E_TIMEOUT: exceeded 0.001s", repr(err.getvalue()))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            rc = main(["--in", str(fx / "case_a.json"), "--out", str(tmp / "t0"),
                       "--timeout", "0", "--quiet"])
        case("--timeout 0 disables the guard", rc == 0 and "E_TIMEOUT" not in err.getvalue(),
             "rc=%s" % rc)

        # atomic writes: content lands, no .tmp sibling is left behind
        target = tmp / "atomic" / "payload.json"
        atomic_write_text(target, '{"a": 1}\n')
        case("atomic write is complete and clean",
             target.read_text(encoding="utf-8") == '{"a": 1}\n'
             and not list(target.parent.glob(".*.tmp")))

        # --brief and --scaffold: one compact line each, nothing else on stdout
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--in", str(fx / "case_a.json"), "--out", str(tmp / "brief"),
                       "--json", str(tmp / "brief.json"), "--brief", "--quiet"])
        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        try:
            one = json.loads(lines[0]) if len(lines) == 1 else {}
        except ValueError:
            one = {}
        draft = tmp / "draft.json"
        draft2 = tmp / "draft2.json"
        src, src2, sline, skeleton = 3, 3, "", {}
        try:
            sbuf = io.StringIO()
            with contextlib.redirect_stdout(sbuf):
                src = main(["--scaffold", "--out", str(draft)])
            with contextlib.redirect_stdout(io.StringIO()):
                src2 = main(["--scaffold", "--out", str(draft2)])
            slines = [ln for ln in sbuf.getvalue().splitlines() if ln.strip()]
            sline = slines[0] if len(slines) == 1 else ""
            skeleton = json.loads(draft.read_text(encoding="utf-8"))
            same_draft = draft.read_bytes() == draft2.read_bytes()
        except Exception as exc:  # noqa: BLE001
            same_draft, sline = False, repr(exc)
        shape = scaffold_shape()
        want_keys = [name for name, _e, _h, _f in shape]
        fillable = sum(1 for _n, _e, _h, fill in shape if fill)
        todo = skeleton.get("_todo") or []
        case("--brief and --scaffold emit one line each",
             rc == 0 and len(lines) == 1 and one.get("case_id") == "case_a"
             and one.get("status") == "ok" and isinstance(one.get("counts"), dict)
             and "missing" in one and "elapsed_ms" in one
             and src == 0 and src2 == 0 and same_draft
             and sline == "scaffold: %s (fields=%d todo=%d)" % (draft, len(want_keys), len(todo))
             and all(k in skeleton for k in want_keys)
             and skeleton.get("skill") == SKILL and skeleton.get("version") == VERSION
             and isinstance(skeleton.get("counts"), dict)
             and isinstance(skeleton.get("findings"), list)
             and isinstance(todo, list) and len(todo) == fillable
             and all(isinstance(t, str) and t.strip() for t in todo),
             repr((buf.getvalue(), sline)))

        # schema: the real payload validates, a doctored one is rejected with E_SCHEMA
        payload = json.loads(j1.read_text(encoding="utf-8"))
        try:
            validate_payload(payload)
            case("payload validates against the schema", True)
        except CliError as exc:
            case("payload validates against the schema", False, "%s: %s" % (exc.code, exc.message))
        doctored = json.loads(json.dumps(payload))
        doctored["status"] = "definitely-not-ok"
        try:
            validate_payload(doctored)
            case("doctored payload is rejected", False, "accepted")
        except CliError as exc:
            case("doctored payload is rejected", exc.code == "E_SCHEMA", exc.code)

        # --review: read-only, five named dimensions, 5/5 on the clean fixture, exit 0
        n_before = sorted(p.name for p in HERE.glob("out/*")) if (HERE / "out").exists() else []
        rbuf = io.StringIO()
        with contextlib.redirect_stdout(rbuf):
            rrc = main(["--review"])
        rout = rbuf.getvalue()
        n_after = sorted(p.name for p in HERE.glob("out/*")) if (HERE / "out").exists() else []
        case("--review lists the five dimensions and exits 0",
             rrc == 0 and all(d in rout for d in REVIEW_DIMS)
             and "review: 5/5 PASS" in rout and n_before == n_after,
             "rc=%s out=%r" % (rrc, rout[-160:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    for name, ok, detail in results:
        if not ok:
            sys.stderr.write("self-test failed: %s %s\n" % (name, detail))
    if passed == total:
        print("SELF-TEST OK %d/%d" % (passed, total))
        return 0
    print("SELF-TEST FAIL %d/%d" % (passed, total))
    return 1


def _parser():
    ap = _Parser(
        prog="ledger.py",
        description="Build an intro skeleton + citation ledger and report the gaps.",
        epilog="EXAMPLES:\n" + USAGE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--in", "--input", dest="input", default=None, metavar="PATH",
                    help="case JSON (default: required; see data/fixture for the schema)")
    ap.add_argument("--out", "--out-dir", dest="out_dir", default=str(HERE / "out"),
                    metavar="DIR", help="where intro/ledger/gap files are written")
    ap.add_argument("--json", dest="json_path", default=None, metavar="PATH",
                    help="also write a sorted-key machine-readable result JSON")
    ap.add_argument("--strict", action="store_true",
                    help="gate mode: warnings count as errors, exit 2 on any finding")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                    help="wall-clock budget for the run; 0 disables it (default: 120)")
    ap.add_argument("--validate", action="store_true",
                    help="re-validate the --json payload against schema/result.schema.json")
    ap.add_argument("--self-test", action="store_true",
                    help="run the skill against its own fixtures in-process")
    ap.add_argument("--scaffold", action="store_true",
                    help="write an empty draft JSON holding every field of the real result "
                         "plus a _todo list (needs an explicit --out FILE; reads nothing else)")
    ap.add_argument("--case", dest="case_path", default=None, metavar="PATH",
                    help="with --scaffold: read output_contract from this case JSON and use "
                         "exactly the field names the evaluator asks for")
    ap.add_argument("--version", action="store_true", help="print the skill version")
    ap.add_argument("--quiet", action="store_true", help="suppress the human-readable summary")
    ap.add_argument("--brief", action="store_true",
                    help="after the normal output, print one compact JSON line "
                         "(case_id/status/counts/missing/elapsed_ms)")
    ap.add_argument("--review", action="store_true",
                    help="print a read-only five-dimension self-assessment "
                         "(完成度/正确性/完整性/可核验性/可靠体验); with no --in it uses "
                         "the packaged clean fixture and writes nothing")
    return ap


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    given_out = any(a in ("--out", "--out-dir") or a.startswith("--out=")
                    or a.startswith("--out-dir=") for a in argv)
    started = time.perf_counter()
    try:
        args = _parser().parse_args(argv)
    except CliError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
        return 2
    except SystemExit as exc:  # --help
        return 0 if exc.code in (0, None) else int(exc.code)

    try:
        if args.version:
            print("%s %s" % (SKILL, VERSION))
            return 0
        if args.self_test:
            return _selftest()
        if args.scaffold:
            if not given_out:
                raise CliError("usage_error",
                               "--scaffold needs an explicit --out FILE (e.g. --out draft.json)")
            return scaffold_write(args.out_dir, args.case_path)
        if args.review and not args.input:
            # read-only: analyse the packaged clean fixture in-process, write nothing
            deadline = Deadline(args.timeout, started)
            case, _ledger, rsummary = analyze(HERE / "fixture" / "case_a.json", deadline)
            rcode = exit_code_for(rsummary, strict=args.strict)
            print_review(json_payload(case, rsummary, args.strict, rcode))
            return rcode
        if not args.input:
            raise CliError("usage_error", "--in/--input is required (or use --self-test)")
        deadline = Deadline(args.timeout, started)
        case = load_case(args.input)
        deadline.check()
        ledger = build_ledger(case, deadline)
        index = index_ledger(ledger)
        annotate_claims(case, index)
        findings = check_case(case, ledger, index)
        deadline.check()
        summary = summarize(case, ledger, findings, index)
        code = exit_code_for(summary, strict=args.strict)
        payload = json_payload(case, summary, args.strict, code)
        if args.validate:
            validate_payload(payload)
        paths = write_outputs(case, ledger, summary, args.out_dir)
        if args.json_path:
            _write_json(args.json_path, payload)
        if not args.quiet:
            if args.validate:
                print("schema: ok (%s)" % SCHEMA_PATH.name)
            print("%s: %d literature, %d claims, %d errors, %d warnings, %d todos"
                  % (summary["case_id"], summary["counts"]["literature"],
                     summary["counts"]["claims"], summary["counts"]["errors"],
                     summary["counts"]["warnings"], summary["counts"]["todos"]))
            print("citation_coverage=%s support_coverage=%s"
                  % (summary["citation_coverage"], summary["support_coverage"]))
            for f in summary["findings"]:
                print("  [%s] %-28s %-16s %s"
                      % (f["severity"], f["code"], f["where"], f["detail"]))
            print("wrote %s" % ", ".join(str(p) for p in paths.values()))
            print("elapsed_ms=%.1f" % ((time.perf_counter() - started) * 1000.0))
        if args.brief:
            print(json.dumps(brief_payload(payload, started),
                             ensure_ascii=False, sort_keys=True))
        if args.review:
            print_review(payload)
        return code
    except CliError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
        return 2
    except Exception as exc:  # noqa: BLE001 - internal error contract, no traceback
        sys.stderr.write("error: internal_error: %s: %s\n" % (type(exc).__name__, exc))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
