#!/usr/bin/env python3
"""paper-note-anchor: structured reading notes whose every claim carries an anchor.

The tool does not write the notes. It makes a human/agent draft notes
mechanically checkable against the paper itself:

  build --paper P --out outline.json [--json result.json]
        paper -> outline (sections, paragraph anchors, numbers, figures/tables)
  check --paper P --notes N --out report.json [--md notes.md] [--json result.json]
        [--strict] [--allow-fail]
        draft notes -> report.json (+ human-readable markdown)

Exit codes
  0  pass / partial (no hard error), or --allow-fail
  1  status = fail (hard errors found)
  2  usage or input error (missing/unreadable/too large/non-JSON/--strict gate)
  3  internal error (never expected; still no traceback)

Robustness: UTF-8, UTF-8 BOM and GBK/GB18030 inputs are decoded, CRLF is
normalised, files over 5 MB are refused before parsing, and every failure is
one `error: <code>: <message>` line on stderr. --json output is deterministic
(sorted keys, no timestamps).

What is checked, and what is deliberately not:
  * every claim has >=1 anchor, each anchor exists in the paper, and the anchor
    lies inside the sections the block says it draws from  (find it again)
  * blocks follow the paper's own chapter order, every section is either used
    or explicitly skipped with a reason                       (match the paper)
  * numbers inside a claim must occur in an anchored paragraph (no invented
    figures), limitations must be tagged as preconditions      (keep it)
  * duplicate claims, unresolved figure/table references, missing tags
Semantic equivalence of a claim and its paragraph is NOT judged here; that stays
human work and is listed as a known limitation.

Stdlib only, no network, deterministic output.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

SKILL = "note-anchor"
VERSION = "1.1.0"
MAX_BYTES = 5 * 1024 * 1024

BLOCK_KEYS = ("question", "method", "results", "limitations", "extension")
BLOCK_TITLES = {
    "question": "研究问题",
    "method": "数据与方法",
    "results": "主要发现",
    "limitations": "局限与前提",
    "extension": "延伸与待验证",
}
# a number, not glued to an identifier (O3, SVI-2) and not part of a word
NUM = re.compile(r"(?<![\w.\-])(\d+(?:\.\d+)?)(?![\w.])")
REF = re.compile(r"(图|表|Fig\.?|Figure|Table)\s*(\d+)")

USAGE_EXAMPLES = """EXAMPLES:
  python3 notes.py build --paper fixtures/paper_a.json --out outline.json
  python3 notes.py check --in fixtures/notes_a.json --paper fixtures/paper_a.json --out report.json --md notes.md
  python3 notes.py check --paper fixtures/paper_a.json --notes fixtures/notes_b.json --out report.json --strict
  python3 notes.py --self-test
  python3 notes.py --scaffold --out draft.json
"""


class CliError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


DEFAULT_TIMEOUT = 120.0


class Deadline:
    """Cooperative wall-clock guard, checked once per top-level unit of work.

    Deliberately cheap: no threads and no signals, only ``perf_counter()`` between
    paragraphs and claims, so an overrun stops at the next unit with ``E_TIMEOUT``.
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


SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "result.schema.json"
SCHEMA_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool,
                "number": (int, float), "integer": int, "null": type(None)}


class SchemaError(Exception):
    """A payload that does not satisfy schema/result.schema.json."""


def _type_ok(value, want):
    if isinstance(want, list):
        return any(_type_ok(value, w) for w in want)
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


def _decode(raw, path):
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise CliError("undecodable_input",
                   "%s cannot be decoded as UTF-8 or GBK/GB18030" % path)


def _normalise(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_text(path, what="input file"):
    p = Path(path)
    try:
        st = p.stat()
    except FileNotFoundError:
        raise CliError("missing_input", "%s not found: %s" % (what, p))
    except OSError as exc:
        raise CliError("missing_input", "%s is not readable: %s (%s)" % (what, p, exc))
    if p.is_dir():
        raise CliError("wrong_path_type", "%s is a directory, not a file: %s" % (what, p))
    if st.st_size > MAX_BYTES:
        raise CliError("input_too_large",
                       "%s is %d bytes; the limit is %d bytes (>5 MB is refused before parsing)"
                       % (what, st.st_size, MAX_BYTES))
    raw = p.read_bytes()
    if not raw.strip():
        raise CliError("empty_input", "%s is empty: %s" % (what, p))
    return _normalise(_decode(raw, p))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_json(path, what="input file"):
    text = read_text(path, what)
    try:
        return json.loads(text), text
    except json.JSONDecodeError as exc:
        raise CliError("malformed_input",
                       "%s is not valid JSON at line %d column %d: %s"
                       % (what, exc.lineno, exc.colno, exc.msg))


def load(path):
    return load_json(path, "input file")[0]


def dump(obj, path):
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def canon(token):
    return "%g" % float(token)


def numbers_in(text):
    """Numbers a reader would quote, with figure/table references removed."""
    stripped = REF.sub(" ", text)
    return sorted({canon(m) for m in NUM.findall(stripped)}, key=float)


def refs_in(text):
    out = []
    for kind, num in REF.findall(text):
        out.append(("fig" if kind in ("图", "Fig", "Fig.", "Figure") else "tab") + ":" + num)
    return out


def validate_paper(paper, where="paper JSON"):
    if not isinstance(paper, dict):
        raise CliError("malformed_input", "%s must be a JSON object" % where)
    sections = paper.get("sections")
    if not isinstance(sections, list) or not sections:
        raise CliError("malformed_input", "%s has no non-empty sections[] array" % where)
    for si, sec in enumerate(sections):
        if not isinstance(sec, dict) or "id" not in sec or "title" not in sec:
            raise CliError("malformed_input",
                           "%s: sections[%d] needs id/title" % (where, si))
        pars = sec.get("paragraphs")
        if not isinstance(pars, list):
            raise CliError("malformed_input",
                           "%s: sections[%d].paragraphs must be an array" % (where, si))
        for pi, par in enumerate(pars):
            if not isinstance(par, dict) or "id" not in par or "text" not in par:
                raise CliError("malformed_input",
                               "%s: sections[%d].paragraphs[%d] needs id/text"
                               % (where, si, pi))
    return paper


def validate_notes(notes, where="notes JSON"):
    if not isinstance(notes, dict):
        raise CliError("malformed_input", "%s must be a JSON object" % where)
    blocks = notes.get("blocks")
    if not isinstance(blocks, list):
        raise CliError("malformed_input", "%s has no blocks[] array" % where)
    for bi, block in enumerate(blocks):
        if not isinstance(block, dict):
            raise CliError("malformed_input", "%s: blocks[%d] must be an object" % (where, bi))
        if not isinstance(block.get("claims", []), list):
            raise CliError("malformed_input",
                           "%s: blocks[%d].claims must be an array" % (where, bi))
        for ci, claim in enumerate(block.get("claims", [])):
            if not isinstance(claim, dict):
                raise CliError("malformed_input",
                               "%s: blocks[%d].claims[%d] must be an object"
                               % (where, bi, ci))
    if not isinstance(notes.get("skipped", []), list):
        raise CliError("malformed_input", "%s: skipped must be an array" % where)
    return notes


def paper_index(paper):
    """paragraph id -> section/page/text, plus the paper's figure and table ids."""
    idx = {}
    order = []
    for sec in paper["sections"]:
        for par in sec["paragraphs"]:
            idx[par["id"]] = {
                "section": sec["id"],
                "section_title": sec["title"],
                "page": par.get("page"),
                "text": par["text"],
            }
            order.append(par["id"])
    figs = set()
    for par in idx.values():
        figs.update(refs_in(par["text"]))
    return idx, order, figs


def build_outline(paper, deadline=None):
    idx, order, refs = paper_index(paper)
    if deadline is not None:
        deadline.check()
    sections = []
    for sec in paper["sections"]:
        pages = [p.get("page") for p in sec["paragraphs"] if p.get("page") is not None]
        sections.append({
            "id": sec["id"],
            "title": sec["title"],
            "paragraphs": [p["id"] for p in sec["paragraphs"]],
            "pages": [min(pages), max(pages)] if pages else [],
        })
    paragraphs = []
    for pid in order:
        if deadline is not None:
            deadline.check()  # one unit of work = one paragraph
        info = idx[pid]
        paragraphs.append({
            "id": pid,
            "section": info["section"],
            "page": info["page"],
            "chars": len(info["text"]),
            "numbers": numbers_in(info["text"]),
            "refs": refs_in(info["text"]),
        })
    return {
        "paper_id": paper["paper_id"],
        "title": paper.get("title", ""),
        "sections": sections,
        "paragraphs": paragraphs,
        "figures": sorted(r for r in refs if r.startswith("fig:")),
        "tables": sorted(r for r in refs if r.startswith("tab:")),
        "stats": {
            "sections": len(sections),
            "paragraphs": len(paragraphs),
            "chars": sum(p["chars"] for p in paragraphs),
            "figures": len([r for r in refs if r.startswith("fig:")]),
            "tables": len([r for r in refs if r.startswith("tab:")]),
        },
    }


def build_payload(outline, text, strict=False, code=0):
    """The --json document of ``build`` (validated against schema/result.schema.json)."""
    return {"skill": SKILL, "version": VERSION, "mode": "build", "strict": bool(strict),
            "exit_code": code, "status": "ok", "paper_id": outline["paper_id"],
            "input_sha256": _sha(text), "stats": outline["stats"]}


def check_payload(report, paper_text, notes_text, strict=False, allow_fail=False, code=0):
    """The --json document of ``check``; ``status`` mirrors the report verdict."""
    return {"skill": SKILL, "version": VERSION, "mode": "check", "strict": bool(strict),
            "allow_fail": bool(allow_fail), "exit_code": code, "status": report["status"],
            "paper_id": report["paper_id"],
            "input_sha256": _sha(paper_text + "\n" + notes_text),
            "counts": {"claims": report["anchors"]["claims"],
                       "missing": len(report["missing"]),
                       "duplicates": len(report["duplicates"]),
                       "review": len(report["needs_review"]),
                       "errors": len(report["errors"])}}


def cmd_build(args):
    started = time.perf_counter()
    deadline = Deadline(args.timeout, started)
    paper, text = load_json(args.paper, "paper JSON")
    deadline.check()
    validate_paper(paper)
    outline = build_outline(paper, deadline)
    code = 0
    payload = build_payload(outline, text, strict=args.strict, code=code)
    if args.validate:
        validate_payload(payload)
    dump(outline, args.out)
    if args.json_path:
        dump(payload, args.json_path)
    if not args.quiet:
        if args.validate:
            print("schema: ok (%s)" % SCHEMA_PATH.name)
        print("outline %s: %d sections / %d paragraphs -> %s"
              % (outline["paper_id"], outline["stats"]["sections"],
                 outline["stats"]["paragraphs"], args.out))
    if args.brief:
        print(json.dumps(brief_payload(payload, started), ensure_ascii=False, sort_keys=True))
    else:
        print("elapsed_ms=%.1f" % ((time.perf_counter() - started) * 1000.0))
    return code


def check_notes(paper, notes, deadline=None):
    idx, _order, paper_refs = paper_index(paper)
    if deadline is not None:
        deadline.check()
    sec_ids = [s["id"] for s in paper["sections"]]
    sec_pos = {sid: i for i, sid in enumerate(sec_ids)}
    sec_title = {s["id"]: s["title"] for s in paper["sections"]}

    hard = []        # things that make the notes wrong
    review = []      # things a human has to look at
    missing = []     # claims that cannot be traced back at all
    blocks_out = {}
    anchors_by_claim = {}
    all_claims = []
    dup_seen = {}
    duplicates = []
    invalid_anchors = []
    outside_block = []
    number_mismatch = []
    unresolved_refs = []
    unknown_sections = []
    empty_blocks = []
    missing_blocks = []

    blocks = notes.get("blocks", [])
    keys = [b.get("key") for b in blocks]
    for key in BLOCK_KEYS:
        if key not in keys:
            missing_blocks.append(key)
            hard.append("missing-block:%s" % key)
    for key in keys:
        if key not in BLOCK_KEYS:
            hard.append("unknown-block:%s" % key)
    if len(keys) != len(set(keys)):
        hard.append("duplicate-block")

    order_positions = []
    covered = set()
    for block in blocks:
        key = block.get("key", "?")
        title = block.get("title") or BLOCK_TITLES.get(key, key)
        from_secs = [str(s) for s in block.get("from_sections", [])]
        for sid in from_secs:
            if sid not in sec_pos:
                unknown_sections.append(sid)
                hard.append("unknown-section:%s" % sid)
            else:
                covered.add(sid)
        positions = [sec_pos[s] for s in from_secs if s in sec_pos]
        if positions:
            order_positions.append((min(positions), key))
        else:
            hard.append("block-without-section:%s" % key)
        claims = block.get("claims", [])
        if not claims:
            empty_blocks.append(key)
            hard.append("empty-block:%s" % key)
        rendered = []
        for claim in claims:
            if deadline is not None:
                deadline.check()  # one unit of work = one claim
            text = " ".join(str(claim.get("text", "")).split())
            anchors = [str(a) for a in claim.get("anchors", [])]
            tags = [str(t) for t in claim.get("tags", [])]
            all_claims.append(text)
            norm = text.lower()
            if norm in dup_seen:
                duplicates.append({"block": key, "claim": text, "first_block": dup_seen[norm]})
                hard.append("duplicate-claim")
            else:
                dup_seen[norm] = key
            valid = []
            for anchor in anchors:
                if anchor not in idx:
                    invalid_anchors.append({"block": key, "claim": text, "anchor": anchor})
                    hard.append("invalid-anchor:%s" % anchor)
                    continue
                if from_secs and idx[anchor]["section"] not in from_secs:
                    outside_block.append({
                        "block": key, "claim": text, "anchor": anchor,
                        "anchor_section": idx[anchor]["section"], "from_sections": from_secs,
                    })
                    hard.append("anchor-outside-block:%s" % anchor)
                    continue
                valid.append(anchor)
            if not anchors:
                missing.append({"block": key, "claim": text, "reason": "no-anchor"})
                hard.append("claim-without-anchor")
            if not tags:
                review.append({"block": key, "claim": text, "reason": "no-tags"})
            wanted = set(numbers_in(text)) if valid else set()
            pool = set()
            for anchor in valid:
                pool.update(numbers_in(idx[anchor]["text"]))
            stray = sorted(wanted - pool, key=float)
            if valid and stray:
                number_mismatch.append({
                    "block": key, "claim": text, "numbers": stray, "anchors": valid,
                })
                hard.append("number-not-in-source")
            for ref in refs_in(text):
                if ref not in paper_refs:
                    unresolved_refs.append({"block": key, "claim": text, "ref": ref})
                    review.append({"block": key, "claim": text, "reason": "unresolved-ref:%s" % ref})
            anchors_by_claim[text] = valid
            rendered.append({
                "claim": text,
                "anchors": valid,
                "pages": [idx[a]["page"] for a in valid],
                "sections": [idx[a]["section"] for a in valid],
                "tags": tags,
                "numbers": sorted(wanted, key=float) if valid else sorted(numbers_in(text), key=float),
            })
        blocks_out[key] = {
            "title": title,
            "from_sections": from_secs,
            "section_titles": [sec_title.get(s, s) for s in from_secs],
            "claims": rendered,
            "count": len(rendered),
        }

    skipped = []
    for item in notes.get("skipped", []):
        sid = str(item.get("section"))
        reason = " ".join(str(item.get("reason", "")).split())
        if sid not in sec_pos:
            unknown_sections.append(sid)
            hard.append("unknown-skipped-section:%s" % sid)
            continue
        if not reason:
            review.append({"section": sid, "reason": "skipped-without-reason"})
        skipped.append({"section": sid, "title": sec_title.get(sid, ""), "reason": reason})

    missing_sections = [s for s in sec_ids
                        if s not in covered and s not in {d["section"] for d in skipped}]
    for sid in missing_sections:
        hard.append("section-not-covered:%s" % sid)

    # notes must never walk backwards through the paper; two blocks may share a
    # section (e.g. a finding and a caveat both from the discussion)
    order_ok = True
    order_violations = []
    for i in range(1, len(order_positions)):
        if order_positions[i][0] < order_positions[i - 1][0]:
            order_ok = False
            order_violations.append({"after": order_positions[i - 1][1],
                                     "before": order_positions[i][1]})
            hard.append("order-violation")

    lim = blocks_out.get("limitations")
    if lim and lim["claims"] and not any("precondition" in c["tags"] for c in lim["claims"]):
        review.append({"block": "limitations", "reason": "no-precondition-tag"})

    claims_n = len(all_claims)
    with_anchor = sum(1 for t, a in anchors_by_claim.items() if a)
    numeric = [t for t in all_claims if numbers_in(t)]
    bad = {m["claim"] for m in number_mismatch}
    numeric_ok = [t for t in numeric if anchors_by_claim.get(t) and t not in bad]

    if hard:
        status = "fail"
    elif review:
        status = "partial"
    else:
        status = "pass"

    return {
        "paper_id": paper["paper_id"],
        "title": paper.get("title", ""),
        "status": status,
        "blocks": blocks_out,
        "structure": {
            "paper_sections": [{"id": s, "title": sec_title[s]} for s in sec_ids],
            "covered": [s for s in sec_ids if s in covered],
            "skipped": skipped,
            "missing_sections": missing_sections,
            "unknown_sections": sorted(set(unknown_sections)),
            "order_ok": order_ok,
            "order": [k for _, k in order_positions],
            "order_violations": order_violations,
            "empty_blocks": empty_blocks,
            "missing_blocks": missing_blocks,
        },
        "anchors": {
            "claims": claims_n,
            "with_anchor": with_anchor,
            "valid": sum(len(a) for a in anchors_by_claim.values()),
            "coverage": round(with_anchor / claims_n, 4) if claims_n else 0.0,
            "invalid": invalid_anchors,
            "outside_block": outside_block,
        },
        "numbers": {
            "claims": len(numeric),
            "verified": len(numeric_ok),
            "rate": round(len(numeric_ok) / len(numeric), 4) if numeric else 1.0,
            "mismatches": number_mismatch,
        },
        "figures": {
            "paper_refs": sorted(paper_refs),
            "unresolved": unresolved_refs,
        },
        "duplicates": duplicates,
        "needs_review": review,
        "missing": missing,
        "errors": hard,
    }


def render_md(report):
    lines = ["# 结构化笔记：%s" % (report["title"] or report["paper_id"]), ""]
    lines.append("- 论文标识：`%s`" % report["paper_id"])
    lines.append("- 运行状态：**%s**（锚点覆盖 %.2f，数字可核验 %.2f）"
                 % (report["status"], report["anchors"]["coverage"], report["numbers"]["rate"]))
    lines.append("- 结构顺序：%s" % ("与论文章节顺序一致" if report["structure"]["order_ok"]
                                else "与论文章节顺序不一致"))
    lines.append("")
    lines.append("| 笔记块 | 来源章节 | 条目数 |")
    lines.append("| --- | --- | --- |")
    for key in BLOCK_KEYS:
        blk = report["blocks"].get(key)
        if not blk:
            lines.append("| %s | （缺） | 0 |" % BLOCK_TITLES[key])
            continue
        lines.append("| %s | %s | %d |" % (blk["title"], "、".join(blk["section_titles"]), blk["count"]))
    lines.append("")
    for key in BLOCK_KEYS:
        blk = report["blocks"].get(key)
        if not blk:
            continue
        lines.append("## %s" % blk["title"])
        lines.append("")
        for item in blk["claims"]:
            anchors = "、".join("%s（第 %s 页）" % (a, p) for a, p in zip(item["anchors"], item["pages"]))
            lines.append("- %s" % item["claim"])
            lines.append("  - 证据定位：%s；标签：%s" % (anchors or "（无锚点）", "、".join(item["tags"]) or "（无）"))
        lines.append("")
    if report["missing"] or report["needs_review"]:
        lines.append("## 缺口与待复核")
        lines.append("")
        for item in report["missing"]:
            lines.append("- [缺锚点] %s：%s（%s）" % (item["block"], item["claim"], item["reason"]))
        for item in report["needs_review"]:
            lines.append("- [待复核] %s" % json.dumps(item, ensure_ascii=False, sort_keys=True))
        lines.append("")
    return "\n".join(lines) + "\n"


def exit_code_for(report, strict=False):
    if report["status"] == "fail":
        return 2 if strict else 1
    if report["status"] == "partial":
        return 2 if strict else 0
    return 0


def brief_payload(payload, started):
    """The one-line `--brief` summary: enough for an agent, no full JSON read."""
    counts = payload.get("counts") or payload.get("stats") or {}
    return {
        "case_id": payload["paper_id"],
        "status": payload["status"],
        "counts": counts,
        "missing": counts.get("missing", 0),
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
    }


def cmd_check(args):
    started = time.perf_counter()
    deadline = Deadline(args.timeout, started)
    paper, paper_text = load_json(args.paper, "paper JSON")
    deadline.check()
    validate_paper(paper)
    notes, notes_text = load_json(args.notes, "notes JSON")
    deadline.check()
    validate_notes(notes)
    report = check_notes(paper, notes, deadline)
    code = exit_code_for(report, strict=args.strict)
    if args.allow_fail and report["status"] == "fail":
        code = 0
    payload = check_payload(report, paper_text, notes_text,
                            strict=args.strict, allow_fail=args.allow_fail, code=code)
    if args.validate:
        validate_payload(payload)
    dump(report, args.out)
    if args.md:
        atomic_write_text(args.md, render_md(report))
    if args.json_path:
        dump(payload, args.json_path)
    if not args.quiet:
        if args.validate:
            print("schema: ok (%s)" % SCHEMA_PATH.name)
        print("check %s: status=%s coverage=%.2f numbers=%.3f missing=%d dup=%d review=%d errors=%d"
              % (report["paper_id"], report["status"], report["anchors"]["coverage"],
                 report["numbers"]["rate"], len(report["missing"]), len(report["duplicates"]),
                 len(report["needs_review"]), len(report["errors"])))
    if args.brief:
        print(json.dumps(brief_payload(payload, started), ensure_ascii=False, sort_keys=True))
    else:
        print("elapsed_ms=%.1f" % ((time.perf_counter() - started) * 1000.0))
    if getattr(args, "review", False):
        print_review(payload, report)
    return code


# ------------------------------------------------------------------ scaffold
# The empty draft an agent fills *before* it runs the skill: every field of the
# real --json payload, at the right type, plus one `_todo` string per field the
# agent must fill from the material. Read-only, no network, byte-deterministic.
CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
CONTRACT_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required", "keys", "names")

SCAFFOLD_GENERIC_HINT = ("该字段不在 note-anchor 的 payload 里：照 case.json 的 "
                         "output_contract 原样填，材料里没有就留空并写进 missing_fields")


def scaffold_shape():
    """(name, empty value, hint, must_fill) for every top-level payload field."""
    return [
        ("skill", SKILL, "", False),
        ("version", VERSION, "", False),
        ("mode", "", "build（只有 paper）或 check（paper + notes）", True),
        ("strict", False, "", False),
        ("allow_fail", False, "check 模式回显 --allow-fail；build 模式写 false", True),
        ("exit_code", 0, "0 ok / 1 fail / 2 用法或 --strict 拦下 / 3 internal，与这次运行的真实退出码一致", True),
        ("status", "", "build=ok；check=pass|partial|fail，与 report.status 逐字一致", True),
        ("paper_id", "", "paper JSON 的 id，逐字照抄", True),
        ("input_sha256", "", "payload 里的 input_sha256，照抄不要重算", True),
        ("stats", {"sections": 0, "paragraphs": 0, "chars": 0, "figures": 0, "tables": 0},
         "build 模式的统计，与 outline.json 的 stats 一致", True),
        ("counts", {"claims": 0, "missing": 0, "duplicates": 0, "review": 0, "errors": 0},
         "check 模式的五个计数，必须等于 report 里对应列表的长度", True),
    ]


def _fresh(value):
    """A deep, independent copy of a skeleton value (no shared list/dict)."""
    return json.loads(json.dumps(value, ensure_ascii=False))


def _norm_contract(name):
    return re.sub(r"[\s_\-]+", "", str(name)).lower()


def contract_field_names(case_obj):
    """The field names the evaluator reads out of result.json (mirrors src/run_case.py)."""
    block = None
    for key in CONTRACT_KEYS:
        if isinstance(case_obj, dict) and isinstance(case_obj.get(key), (dict, list)):
            block = case_obj[key]
            break
    if isinstance(block, list):
        names = []
        for item in block:
            if isinstance(item, str) and item.strip():
                names.append(item.strip())
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "id"):
                    if isinstance(item.get(k), str) and item[k].strip():
                        names.append(item[k].strip())
                        break
        return names
    if isinstance(block, dict):
        for key in CONTRACT_FIELD_KEYS:
            val = block.get(key)
            if isinstance(val, list) and val and all(isinstance(x, str) for x in val):
                return [x.strip() for x in val if x.strip()]
        return [str(k) for k in block]
    return []


def scaffold_draft(case_path=None):
    """(rows, draft): rows drives the printed counts, draft is written to --out."""
    shape = scaffold_shape()
    if case_path:
        case_obj = json.loads(read_text(case_path, "case file"))
        names = contract_field_names(case_obj)
        index = {_norm_contract(r[0]): r for r in shape}
        rows = []
        for name in (names or [r[0] for r in shape]):
            rows.append(index.get(_norm_contract(name))
                        or (name, "", SCAFFOLD_GENERIC_HINT, True))
    else:
        rows = list(shape)
    draft, todo = {}, []
    for name, empty, hint, must_fill in rows:
        draft[name] = _fresh(empty)
        if must_fill:
            todo.append("%s: %s" % (name, hint))
    draft["_todo"] = todo
    return rows, draft


def scaffold_write(out_path, case_path=None):
    """Write the skeleton to exactly `out_path`, print exactly one line, return 0."""
    out = Path(out_path).expanduser()
    if out.exists() and out.is_dir():
        raise CliError("wrong_path_type",
                       "--out must be a file path, not a directory: %s" % out)
    rows, draft = scaffold_draft(case_path)
    atomic_write_text(out, json.dumps(draft, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print("scaffold: %s (fields=%d todo=%d)" % (out_path, len(rows), len(draft["_todo"])))
    return 0


def scaffold_cli(argv):
    """`python3 data/notes.py --scaffold --out draft.json [--case case.json]`."""
    ap = _Parser(prog="notes.py --scaffold",
                 description="Write an empty result skeleton with every payload field "
                             "plus a _todo list; read-only, no network.")
    ap.add_argument("--scaffold", action="store_true")
    ap.add_argument("--out", "--out-dir", dest="out", default="")
    ap.add_argument("--json", dest="json_path", default="")
    ap.add_argument("--case", dest="case_path", default="")
    args = ap.parse_args(argv)
    target = args.out or args.json_path
    if not target:
        raise CliError("usage_error",
                       "--scaffold needs an explicit --out FILE (e.g. --out draft.json)")
    return scaffold_write(target, args.case_path or None)


# --------------------------------------------------------------------- review
REVIEW_DIMS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")


def review_rows(payload, report):
    """Five read-only rows: (dimension, passed, measured detail)."""
    counts = payload["counts"]
    anchors = report["anchors"]
    numbers = report["numbers"]
    return [
        ("完成度", counts["claims"] >= 1 and payload["status"] in ("pass", "partial"),
         "claims=%d status=%s" % (counts["claims"], payload["status"])),
        ("正确性", numbers["rate"] >= 1.0 and not report["errors"],
         "numbers=%d/%d rate=%.2f errors=%d"
         % (numbers["verified"], numbers["claims"], numbers["rate"], len(report["errors"]))),
        ("完整性", counts["missing"] == 0 and counts["duplicates"] == 0,
         "missing=%d duplicates=%d" % (counts["missing"], counts["duplicates"])),
        ("可核验性", anchors["coverage"] >= 1.0 and not anchors["invalid"]
         and not anchors["outside_block"],
         "anchors=%d/%d coverage=%.2f invalid=%d"
         % (anchors["valid"], anchors["claims"], anchors["coverage"],
            len(anchors["invalid"]))),
        ("可靠体验", payload["status"] == "pass" and payload["exit_code"] == 0,
         "status=%s exit=%d" % (payload["status"], payload["exit_code"])),
    ]


def print_review(payload, report):
    """Print the five-dimension block; read-only, returns the number of PASS rows."""
    ok = 0
    print("dimension    | pass | evidence")
    print("-------------+------+%s" % ("-" * 52))
    for dim, passed, detail in review_rows(payload, report):
        ok += 1 if passed else 0
        print("%-12s | %-4s | %s" % (dim, "PASS" if passed else "FAIL", detail))
    print("review: %d/5 PASS" % ok)
    return ok


def review_fixture():
    """`--review` with no input: run the packaged clean pair in-process, write nothing."""
    here = Path(__file__).resolve().parent
    paper, paper_text = load_json(here / "fixtures" / "paper_a.json", "paper JSON")
    notes_doc, notes_text = load_json(here / "fixtures" / "notes_a.json", "notes JSON")
    report = check_notes(paper, notes_doc)
    code = exit_code_for(report)
    payload = check_payload(report, paper_text, notes_text, False, False, code)
    print_review(payload, report)
    return code


# --------------------------------------------------------------------- tests
def _selftest():
    here = Path(__file__).resolve().parent
    fx = here / "fixtures"
    ok = [0]
    total = [0]
    bad = []

    def check(cond, label):
        total[0] += 1
        if cond:
            ok[0] += 1
        else:
            bad.append(label)

    tmp = Path(tempfile.mkdtemp(prefix="note-anchor-selftest-"))
    try:
        paper_a = load_json(fx / "paper_a.json", "paper JSON")[0]
        validate_paper(paper_a)
        outline = build_outline(paper_a)
        check(outline["stats"]["sections"] == 5, "outline sections")
        check(outline["stats"]["paragraphs"] == 9, "outline paragraphs")
        check(outline["figures"] == ["fig:1", "fig:2"], "outline figures")
        check(outline["tables"] == ["tab:1"], "outline tables")
        chars = sum(len(p["text"]) for s in paper_a["sections"] for p in s["paragraphs"])
        check(outline["stats"]["chars"] == chars, "outline chars")
        n22 = [p for p in outline["paragraphs"] if p["id"] == "2.2"][0]
        check(n22["numbers"] == ["0", "5", "10", "20"], "2.2 numbers")
        check(n22["refs"] == ["tab:1"], "2.2 refs")

        notes_a = load_json(fx / "notes_a.json", "notes JSON")[0]
        validate_notes(notes_a)
        A = check_notes(paper_a, notes_a)
        check(A["status"] == "pass", "A status")
        check(A["anchors"]["claims"] == 10 and A["anchors"]["with_anchor"] == 10, "A claims")
        check(A["anchors"]["coverage"] == 1.0, "A coverage")
        check(A["numbers"]["claims"] == 5 and A["numbers"]["verified"] == 5, "A numbers")
        check(A["structure"]["order"] == ["question", "method", "results", "extension", "limitations"],
              "A order")
        check(A["errors"] == [] and A["needs_review"] == [], "A clean")
        md = render_md(A)
        check("证据定位" in md and "5.1（第 6 页）" in md, "A markdown anchors")
        check(A["blocks"]["method"]["claims"][0]["pages"] == [2], "A page anchor")

        paper_b, _ = load_json(fx / "paper_a.json", "paper JSON")
        notes_b = load_json(fx / "notes_b.json", "notes JSON")[0]
        B = check_notes(paper_b, notes_b)
        check(B["status"] == "fail", "B status")
        check(len(B["missing"]) == 1 and B["missing"][0]["reason"] == "no-anchor", "B missing")
        check(len(B["duplicates"]) == 1, "B duplicates")
        check(B["structure"]["missing_sections"] == ["4"], "B missing sections")
        check(B["structure"]["unknown_sections"] == ["7"], "B unknown sections")
        check(B["structure"]["empty_blocks"] == ["limitations"], "B empty blocks")
        check(B["structure"]["missing_blocks"] == ["extension"], "B missing blocks")
        check(B["structure"]["order_ok"] is False, "B order")
        check([i["anchor"] for i in B["anchors"]["invalid"]] == ["9.9"], "B invalid anchor")
        check([m["numbers"] for m in B["numbers"]["mismatches"]] == [["0.93"], ["0.93"]],
              "B number mismatch")
        check([u["ref"] for u in B["figures"]["unresolved"]] == ["fig:5"], "B unresolved ref")
        check(len(B["errors"]) >= 10, "B error count")
        for code in ("missing-block:extension", "unknown-skipped-section:7",
                     "section-not-covered:4", "duplicate-claim", "order-violation",
                     "claim-without-anchor", "number-not-in-source"):
            check(code in B["errors"], "B error %s" % code)
        check(exit_code_for(B) == 1 and exit_code_for(B, strict=True) == 2, "B exit codes")

        paper_c = load_json(fx / "paper_c.json", "paper JSON")[0]
        notes_c = load_json(fx / "notes_c.json", "notes JSON")[0]
        C = check_notes(paper_c, notes_c)
        check(C["status"] == "partial", "C status")
        check(C["errors"] == [], "C no hard errors")
        check(len(C["needs_review"]) == 3, "C review count")
        check(sorted(i["reason"] for i in C["needs_review"])
              == ["no-tags", "skipped-without-reason", "unresolved-ref:tab:3"], "C review reasons")
        check(exit_code_for(C) == 0 and exit_code_for(C, strict=True) == 2, "C exit codes")
        check(exit_code_for(A, strict=True) == 0, "A strict exit")

        # determinism: two in-process runs render identical bytes
        r1 = json.dumps(A, ensure_ascii=False, indent=2, sort_keys=True)
        r2 = json.dumps(check_notes(paper_a, notes_a), ensure_ascii=False, indent=2, sort_keys=True)
        check(r1 == r2, "report is not deterministic")
        check(render_md(A) == render_md(check_notes(paper_a, notes_a)), "markdown is not deterministic")

        # encodings: GBK / BOM / CRLF copies give the same sha and the same report
        base_paper = (fx / "paper_a.json").read_text(encoding="utf-8")
        base_notes = (fx / "notes_a.json").read_text(encoding="utf-8")
        for label, enc, transform in (
            ("gbk", "gb18030", lambda b: b.decode("utf-8").encode("gb18030")),
            ("bom", "utf-8", lambda b: b"\xef\xbb\xbf" + b),
            ("crlf", "utf-8", lambda b: b.replace(b"\r\n", b"\n").replace(b"\r", b"\n").replace(b"\n", b"\r\n")),
        ):
            d = tmp / label
            d.mkdir(parents=True)
            (d / "paper_a.json").write_bytes(transform(base_paper.encode("utf-8")))
            (d / "notes_a.json").write_bytes(transform(base_notes.encode("utf-8")))
            p2, t2 = load_json(d / "paper_a.json", "paper JSON")
            n2, _ = load_json(d / "notes_a.json", "notes JSON")
            r2_rep = check_notes(p2, n2)
            check(_sha(t2) == _sha(base_paper.replace("\r\n", "\n")), "%s paper sha" % label)
            check(json.dumps(r2_rep, ensure_ascii=False, sort_keys=True)
                  == json.dumps(A, ensure_ascii=False, sort_keys=True), "%s report" % label)

        # guards
        def want(code, fn):
            try:
                fn()
            except CliError as exc:
                check(exc.code == code, "guard %s: got %s" % (code, exc.code))
                return
            except Exception as exc:  # noqa: BLE001
                bad.append("guard %s raised %s" % (code, type(exc).__name__))
                total[0] += 1
                return
            bad.append("guard %s did not raise" % code)
            total[0] += 1

        want("missing_input", lambda: load_json(tmp / "nope.json", "paper JSON"))
        want("wrong_path_type", lambda: load_json(tmp, "paper JSON"))
        empty = tmp / "empty.json"
        empty.write_bytes(b"")
        want("empty_input", lambda: load_json(empty, "paper JSON"))
        big = tmp / "big.json"
        with open(big, "wb") as fh:
            fh.truncate(MAX_BYTES + 1)
        want("input_too_large", lambda: load_json(big, "paper JSON"))
        garbage = tmp / "garbage.json"
        garbage.write_bytes(b"\xff\xff\xff\xff")
        want("undecodable_input", lambda: load_json(garbage, "paper JSON"))
        broken = tmp / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        want("malformed_input", lambda: load_json(broken, "paper JSON"))
        no_sections = tmp / "nosections.json"
        no_sections.write_text('{"paper_id": "x"}', encoding="utf-8")
        want("malformed_input", lambda: validate_paper(load_json(no_sections, "paper JSON")[0]))
        no_blocks = tmp / "noblocks.json"
        no_blocks.write_text('{"paper_id": "x"}', encoding="utf-8")
        want("malformed_input", lambda: validate_notes(load_json(no_blocks, "notes JSON")[0]))

        # --timeout / --validate / atomic writes ---------------------------
        def call(argv):
            buf_out, buf_err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                rc = main(argv)
            return rc, buf_out.getvalue(), buf_err.getvalue()

        big_paper = {"paper_id": "big", "sections": []}
        for si in range(5):
            big_paper["sections"].append({
                "id": str(si + 1),
                "title": "section %d" % (si + 1),
                "paragraphs": [{"id": "p%d-%d" % (si, pi), "page": si + 1,
                                "text": "paragraph %d of section %d reports 0.5 with 10 samples."
                                        % (pi, si)} for pi in range(120)],
            })
        big_notes = {"paper_id": "big", "blocks": []}
        for key in BLOCK_KEYS:
            claims = [{"text": "block %s claim %d reports 0.5 with 10 samples" % (key, i),
                       "anchors": ["p0-%d" % i], "tags": ["precondition"]} for i in range(3)]
            big_notes["blocks"].append({"key": key, "from_sections": ["1"], "claims": claims})
        big_p = tmp / "big_paper.json"
        big_n = tmp / "big_notes.json"
        dump(big_paper, big_p)
        dump(big_notes, big_n)

        rc, _out, err = call(["check", "--paper", str(big_p), "--notes", str(big_n),
                              "--out", str(tmp / "bigout.json"), "--timeout", "0.001",
                              "--quiet"])
        check(rc == 2 and err == "error: E_TIMEOUT: exceeded 0.001s\n", "timeout stops the run")
        check(not (tmp / "bigout.json").exists(), "timeout leaves no output")
        rc, _out, err = call(["build", "--paper", str(big_p), "--out", str(tmp / "b0.json"),
                              "--timeout", "0.001", "--quiet"])
        check(rc == 2 and "error: E_TIMEOUT: exceeded 0.001s\n" == err, "timeout covers build")
        rc, _out, err = call(["build", "--paper", str(big_p), "--out", str(tmp / "b1.json"),
                              "--timeout", "0", "--quiet"])
        check(rc == 0 and "E_TIMEOUT" not in err, "--timeout 0 disables the guard")

        outline_text = load_json(fx / "paper_a.json", "paper JSON")[1]
        outline = build_outline(paper_a)
        payload = build_payload(outline, outline_text)
        check(validate_payload(payload) is payload, "schema accepts the real payload")
        doctored = dict(payload)
        doctored["status"] = "definitely-not-ok"
        try:
            validate_payload(doctored)
        except CliError as exc:
            check(exc.code == "E_SCHEMA", "schema rejects a doctored payload")
        else:
            check(False, "schema rejects a doctored payload")

        atomic_target = tmp / "atomic" / "payload.json"
        atomic_write_text(atomic_target, '{"ok": true}\n')
        leftovers = [p.name for p in atomic_target.parent.iterdir() if p.name.endswith(".tmp")]
        check(atomic_target.read_text(encoding="utf-8") == '{"ok": true}\n' and not leftovers,
              "atomic write leaves one complete file")
        check(SCHEMA_PATH.is_file(), "schema ships next to the CLI")

        # --brief: exactly one parseable JSON line, for both subcommands
        rc, out, err = call(["build", "--paper", str(fx / "paper_a.json"),
                             "--out", str(tmp / "brief_build.json"),
                             "--json", str(tmp / "brief_build_payload.json"),
                             "--brief", "--quiet"])
        lines = [ln for ln in out.splitlines() if ln.strip()]
        check(rc == 0 and len(lines) == 1, "--brief build prints one line (rc %s)" % rc)
        try:
            brief = json.loads(lines[0]) if lines else {}
        except ValueError:
            brief = {}
        check(brief.get("case_id") == "demo-ozone-svi" and brief.get("status") == "ok",
              "--brief build case_id/status %r" % brief)
        check(isinstance(brief.get("counts"), dict) and brief["counts"].get("sections") == 5
              and brief.get("missing") == 0
              and isinstance(brief.get("elapsed_ms"), (int, float)),
              "--brief build counts/missing/elapsed %r" % brief)
        rc, out, err = call(["check", "--paper", str(fx / "paper_a.json"),
                             "--notes", str(fx / "notes_a.json"),
                             "--out", str(tmp / "brief_check.json"),
                             "--json", str(tmp / "brief_check_payload.json"),
                             "--brief", "--quiet"])
        lines = [ln for ln in out.splitlines() if ln.strip()]
        check(rc == 0 and len(lines) == 1, "--brief check prints one line (rc %s)" % rc)
        try:
            brief = json.loads(lines[0]) if lines else {}
        except ValueError:
            brief = {}
        check(brief.get("status") == "pass" and brief.get("counts", {}).get("claims") == 10
              and brief.get("missing") == 0, "--brief check payload %r" % brief)

        # --scaffold: empty skeleton + _todo, byte-identical, contract mode, needs --out
        sfail = []
        sc1 = tmp / "sc_draft.json"
        sc2 = tmp / "sc_draft2.json"
        rc, out, err = call(["--scaffold", "--out", str(sc1)])
        sc_lines = [ln for ln in out.splitlines() if ln.strip()]
        if rc != 0 or len(sc_lines) != 1 or not sc_lines[0].startswith("scaffold: "):
            sfail.append("--scaffold printed %r (rc %s)" % (sc_lines, rc))
        shape = scaffold_shape()
        shape_names = [r[0] for r in shape]
        must_fill = [r[0] for r in shape if r[3]]
        try:
            draft = json.loads(sc1.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            draft = {}
        if sorted(k for k in draft if k != "_todo") != sorted(shape_names):
            sfail.append("scaffold keys %r" % (sorted(draft),))
        todo = draft.get("_todo") or []
        if len(todo) != len(must_fill) or not all(isinstance(t, str) and t.strip() for t in todo):
            sfail.append("scaffold _todo %r" % (todo[:3],))
        if draft.get("skill") != SKILL or draft.get("version") != VERSION:
            sfail.append("scaffold constants %r/%r" % (draft.get("skill"), draft.get("version")))
        if "(fields=%d todo=%d)" % (len(shape_names), len(todo)) not in sc_lines[0]:
            sfail.append("scaffold line %r" % (sc_lines[0],))
        call(["--scaffold", "--out", str(sc2)])
        if sc1.read_bytes() != sc2.read_bytes():
            sfail.append("two --scaffold runs differ")
        case_json = tmp / "sc_case.json"
        case_json.write_text(json.dumps({"case_id": "case-01", "output_contract": {
            "fields": ["status", "mode", "paper_id", "stats"]}}), encoding="utf-8")
        rc, out, err = call(["--scaffold", "--case", str(case_json),
                             "--out", str(tmp / "sc3.json")])
        try:
            c3 = json.loads((tmp / "sc3.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            c3 = {}
        if rc != 0 or sorted(k for k in c3 if k != "_todo") != ["mode", "paper_id", "stats", "status"]:
            sfail.append("contract scaffold %r (rc %s)" % (sorted(c3), rc))
        if "fields=4 todo=4" not in out:
            sfail.append("contract scaffold line %r" % (out,))
        rc, out, err = call(["--scaffold"])
        if rc != 2 or "--scaffold needs an explicit --out" not in err:
            sfail.append("bare --scaffold rc=%s stderr=%r" % (rc, err))
        check(not sfail, "scaffold: " + " | ".join(sfail))

        # --review: read-only five-dimension block, nothing written
        rc, out, err = call(["--review"])
        check(rc == 0 and "review: 5/5 PASS" in out
              and all(dim in out for dim in REVIEW_DIMS),
              "--review prints five dimensions and 5/5 (rc %s)" % rc)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    if bad:
        print("SELF-TEST FAIL %d/%d" % (ok[0], total[0]))
        for item in bad:
            sys.stderr.write("  - %s\n" % item)
        return 1
    print("SELF-TEST OK %d/%d" % (ok[0], total[0]))
    return 0


# ------------------------------------------------------------------------ cli
def _parser():
    ap = _Parser(prog="notes.py", description="structured paper notes with checked anchors",
                 epilog=USAGE_EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")

    b = sub.add_parser("build", help="paper json -> outline json", epilog=USAGE_EXAMPLES,
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    b.add_argument("--paper", "--in", dest="paper", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--json", dest="json_path", default="")
    b.add_argument("--strict", action="store_true")
    b.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="wall-clock budget for the run; 0 disables it (default: 120)")
    b.add_argument("--validate", action="store_true",
                   help="re-validate the --json payload against schema/result.schema.json")
    b.add_argument("--quiet", action="store_true")
    b.add_argument("--brief", action="store_true",
                   help="print one compact JSON summary line (case_id/status/counts/missing/elapsed_ms)")
    b.set_defaults(func=cmd_build)

    c = sub.add_parser("check", help="draft notes -> report json (+ markdown)",
                       epilog=USAGE_EXAMPLES,
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_argument("--paper", required=True)
    c.add_argument("--notes", "--in", dest="notes", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--md", default="")
    c.add_argument("--json", dest="json_path", default="")
    c.add_argument("--strict", action="store_true")
    c.add_argument("--allow-fail", action="store_true")
    c.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="wall-clock budget for the run; 0 disables it (default: 120)")
    c.add_argument("--validate", action="store_true",
                   help="re-validate the --json payload against schema/result.schema.json")
    c.add_argument("--quiet", action="store_true")
    c.add_argument("--brief", action="store_true",
                   help="print one compact JSON summary line (case_id/status/counts/missing/elapsed_ms)")
    c.add_argument("--review", action="store_true",
                   help="print a read-only five-dimension self-assessment "
                        "(完成度/正确性/完整性/可核验性/可靠体验); "
                        "`notes.py --review` alone uses the packaged clean fixture")
    c.set_defaults(func=cmd_check)

    ap.add_argument("--version", action="version", version="%s %s" % (SKILL, VERSION))
    return ap


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if "--self-test" in argv:
            return _selftest()
        if "--scaffold" in argv:
            return scaffold_cli(argv)
        if "--review" in argv and not any(a in ("build", "check") for a in argv):
            return review_fixture()
        ap = _parser()
        try:
            args = ap.parse_args(argv)
        except SystemExit as exc:
            return 0 if exc.code == 0 else 2
        if not getattr(args, "func", None):
            raise CliError("usage_error", "a subcommand is required: build or check")
        started = time.perf_counter()
        code = args.func(args)
        return code
    except CliError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.code, exc.message))
        return 2
    except Exception as exc:  # noqa: BLE001 - the CLI must never leak a traceback
        sys.stderr.write("error: internal_error: %s: %s\n" % (type(exc).__name__, exc))
        return 3


if __name__ == "__main__":
    sys.exit(main())
