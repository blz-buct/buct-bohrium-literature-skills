# -*- coding: utf-8 -*-
"""xlate - term locking + paragraph alignment + translation self-check.

Standard library only, no network. Two subcommands:

    build-glossary   extract candidate source terms, merge with a confirmed glossary
    check            align source/draft paragraph ids, lock terms, compare numbers,
                     units, citation markers, formula numbers, relation cues and
                     language mixing; write a JSON report and a bilingual markdown

The tool never translates. A draft translation comes from a human or an agent;
this tool turns "was the glossary actually executed, do paragraph ids line up,
were the markers preserved" into machine-checkable numbers. Unconfirmed glossary
entries are never guessed: they land in ``uncertainty.manual_confirm``.
"""
import argparse
import collections
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import terms as termlib  # noqa: E402

__version__ = "1.1.0"
SKILL = "xlate-term-lock"
MAX_INPUT_BYTES = 5 * 1024 * 1024
FIXTURES = HERE / "fixtures"
SCHEMA = HERE / "schema" / "result.schema.json"
DEFAULT_TIMEOUT = 120.0

EXAMPLE = (
    "EXAMPLE:\n"
    "  python data/xlate.py check --case data/fixtures/xlate_case_a.json \\\n"
    "      --out results/report_a.json --json results/report_a.json \\\n"
    "      --md results/bilingual_a.md\n"
    "  python data/xlate.py --self-test    # SELF-TEST OK n/n\n"
)

CITE = re.compile(r"\[(\d+(?:\s*[,\-\u2013]\s*\d+)*)\]")
FORMULA = re.compile(r"(?:Eqs?\.?|Equations?)\s*\(?(\d+)\)?|[\uff08(]\s*\u5f0f\s*(\d+)\s*[)\uff09]")
_UNIT = (r"%|mg/L|mg/kg|mg|kg|mL|L|mm|cm|nm|\u00b5m|\u03bcm|\u03bcM|mM|mol|kDa|Da|GHz|MHz|"
         r"kHz|Hz|min|ms|h|s|K|\u00b0C")
_MULT = {"thousand": 1e3, "million": 1e6, "billion": 1e9,
         "\u4e07": 1e4, "\u4ebf": 1e8, "\u5343": 1e3, "\u767e": 1e2}
NUM = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)"
                 r"(?:\s?(thousand|million|billion|\u4e07|\u4ebf|\u5343|\u767e))?"
                 r"(?:\s?(" + _UNIT + r")(?![A-Za-z]))?")
CJK = re.compile(r"[\u4e00-\u9fff]")

# cue -> accepted Chinese renderings. Advisory, not a hard gate: the report says
# "this relation marker has no counterpart, confirm by hand" instead of failing.
CUE_GROUPS = {
    "because": ("\u56e0\u4e3a", "\u7531\u4e8e", "\u56e0"),
    "therefore": ("\u56e0\u6b64", "\u6240\u4ee5", "\u6545"),
    "whereas": ("\u800c", "\u7136\u800c", "\u4f46"),
    "however": ("\u7136\u800c", "\u4f46", "\u4e0d\u8fc7"),
    "although": ("\u867d\u7136", "\u5c3d\u7ba1"),
    "only": ("\u4ec5", "\u53ea", "\u552f\u4e00"),
    "whether": ("\u662f\u5426", "\u80fd\u5426", "\u4e0e\u5426"),
    "not": ("\u4e0d", "\u672a", "\u65e0", "\u975e"),
    "may": ("\u53ef\u80fd", "\u6216\u8bb8", "\u4e5f\u8bb8"),
    "threefold": ("\u4e09",),
    "twofold": ("\u4e24", "\u4e8c"),
}
CUE_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted(CUE_GROUPS, key=len, reverse=True)) +
                    r")(?![A-Za-z])", re.I)


def cjk_ratio(text):
    letters = [c for c in text if not c.isspace()]
    if not letters:
        return 0.0
    return len(CJK.findall(text)) / float(len(letters))


def term_pattern(source):
    words = [w for w in re.split(r"[\s\-\u2010-\u2015]+", source) if w]
    body = r"[\s\-]+".join(re.escape(w) for w in words)
    return re.compile(r"(?<![A-Za-z])" + body + r"(?:s|es)?(?![A-Za-z])", re.I)


def numbers(text):
    """Digit tokens as (normalised value, unit). Chinese 万/亿 and English
    million/billion are folded into the value so that 200 万 == 2 million."""
    t = FORMULA.sub(" ", CITE.sub(" ", text))
    out = []
    for m in NUM.finditer(t):
        raw = m.group(1).replace(",", "")
        mult = _MULT.get((m.group(2) or "").lower())
        if mult is not None:
            try:
                val = "%.10g" % (float(raw) * mult)
            except ValueError:
                val = raw
        else:
            val = raw
        out.append((val, m.group(3) or ""))
    return out


def fmt_num(pair):
    return pair[0] + pair[1]


def cites(text):
    got = set()
    for m in CITE.finditer(text):
        for part in m.group(1).split(","):
            part = part.strip()
            if re.match(r"^\d+\s*[-\u2013]\s*\d+$", part):
                a, b = re.split(r"[-\u2013]", part)
                lo, hi = int(a), int(b)
                got.update(range(lo, min(hi, lo + 50) + 1))
            elif part.isdigit():
                got.add(int(part))
    return got


def formulas(text):
    got = []
    for m in FORMULA.finditer(text):
        got.append(m.group(1) or m.group(2))
    return got


def align(src_ids, tgt_ids):
    dup = sorted({i for i in tgt_ids if tgt_ids.count(i) > 1})
    missing = [i for i in src_ids if i not in tgt_ids]
    extra = [i for i in tgt_ids if i not in set(src_ids)]
    seq = []
    for i in tgt_ids:
        if not seq or seq[-1] != i:
            seq.append(i)
    order_ok = seq == [i for i in src_ids if i in set(seq)]
    return {"source_segments": len(src_ids), "target_segments": len(tgt_ids),
            "missing": missing, "extra": extra, "duplicated": dup,
            "out_of_order": not order_ok, "order": seq, "ok": not (missing or extra or dup) and order_ok}


def check_case(case, glossary_entries):
    src = [dict(s) for s in case["source_segments"]]
    tgt = {}
    for d in case["draft_segments"]:
        tgt.setdefault(d["id"], []).append(d["text"])
    src_ids = [s["id"] for s in src]
    tgt_ids = [d["id"] for d in case["draft_segments"]]
    ali = align(src_ids, tgt_ids)
    tgt_text = {sid: " ".join(v) for sid, v in tgt.items()}

    # --- languages: what needs translating, what must pass through ----------
    tick()  # wall-clock checkpoint: one top-level unit (a whole report) is due
    passthrough, mixed = [], []
    for s in src:
        tick()  # per source segment
        r = cjk_ratio(s["text"])
        if r > 0.5:
            passthrough.append(s["id"])
        elif 0.05 < r <= 0.5:
            mixed.append(s["id"])
    need = [i for i in src_ids if i not in passthrough]

    # --- term lock ---------------------------------------------------------
    violations, forbidden_hits, used_todo, hit_terms, proposals = [], [], [], [], []
    required = satisfied = 0
    for e in glossary_entries:
        tick()  # per glossary entry
        if not e.get("source"):
            continue
        pat = term_pattern(e["source"])
        src_count = {}
        for s in src:
            n = len(pat.findall(s["text"]))
            if n:
                src_count[s["id"]] = n
        hit_ids = list(src_count)
        if not hit_ids:
            continue
        hit_terms.append({"source": e["source"], "target": e.get("target"),
                          "status": e.get("status"), "segments": hit_ids,
                          "count": sum(src_count.values())})
        if e.get("status") != "confirmed" or not e.get("target"):
            if e.get("required") is not False:
                used_todo.append({"source": e["source"], "status": e.get("status", "todo"),
                                  "segments": hit_ids,
                                  "reason": "glossary entry required but not confirmed"})
            else:
                proposals.append({"source": e["source"], "status": e.get("status", "todo"),
                                  "segments": hit_ids})
            continue
        for sid in hit_ids:
            if sid not in tgt_text:
                continue
            n_src = src_count[sid]
            n_tgt = tgt_text[sid].count(e["target"])
            required += n_src
            satisfied += min(n_src, n_tgt)
            if n_tgt < n_src:
                violations.append({"segment": sid, "term": e["source"],
                                   "expected": e["target"],
                                   "occurrences_source": n_src,
                                   "occurrences_target": n_tgt,
                                   "reason": "locked rendering absent or underrepresented"})
        for sid, text in tgt_text.items():
            for bad in (e.get("forbidden") or []):
                if bad and bad in text:
                    forbidden_hits.append({"segment": sid, "term": e["source"],
                                           "variant": bad, "reason": "forbidden variant"})
    consistency = (satisfied / float(required)) if required else 0.0

    # --- numbers and units -------------------------------------------------
    def num_counter(text):
        return collections.Counter(numbers(text))

    src_nums = {s["id"]: num_counter(s["text"]) for s in src}
    tgt_nums = {sid: num_counter(t) for sid, t in tgt_text.items()}
    num_missing, num_extra = [], []
    src_total = matched = 0
    for s in src:
        tick()  # per source segment
        sid = s["id"]
        sc = src_nums[sid]
        src_total += sum(sc.values())
        if sid not in tgt_nums:
            for tok, cnt in sc.items():
                num_missing.append({"segment": sid, "token": fmt_num(tok), "count": cnt,
                                    "reason": "segment missing"})
            continue
        tc = tgt_nums[sid]
        matched += sum((sc & tc).values())
        for tok, cnt in (sc - tc).items():
            num_missing.append({"segment": sid, "token": fmt_num(tok), "count": cnt,
                                "reason": "dropped in translation"})
        for tok, cnt in (tc - sc).items():
            num_extra.append({"segment": sid, "token": fmt_num(tok), "count": cnt,
                              "reason": "not in source"})
    preservation = (matched / float(src_total)) if src_total else 1.0

    # --- citation markers and formula numbers -----------------------------
    cite_missing, cite_extra = [], []
    src_cites = {s["id"]: cites(s["text"]) for s in src}
    all_src_cites = set().union(*src_cites.values()) if src_cites else set()
    all_tgt_cites = set().union(*[cites(t) for t in tgt_text.values()]) if tgt_text else set()
    for s in src:
        lost = src_cites[s["id"]] - (cites(tgt_text.get(s["id"], "")) if s["id"] in tgt_text
                                    else set())
        for n in sorted(lost):
            cite_missing.append({"segment": s["id"], "marker": "[%d]" % n,
                                 "reason": "segment missing" if s["id"] not in tgt_text
                                 else "marker dropped"})
    for n in sorted(all_tgt_cites - all_src_cites):
        cite_extra.append({"marker": "[%d]" % n, "reason": "not in source"})

    f_missing, f_extra = [], []
    src_f = {s["id"]: formulas(s["text"]) for s in src}
    all_src_f = set().union(*src_f.values()) if src_f else set()
    all_tgt_f = set().union(*[formulas(t) for t in tgt_text.values()]) if tgt_text else set()
    for s in src:
        have = set(formulas(tgt_text[s["id"]])) if s["id"] in tgt_text else set()
        for n in sorted(set(src_f[s["id"]]) - have):
            f_missing.append({"segment": s["id"], "number": n})
    for n in sorted(all_tgt_f - all_src_f):
        f_extra.append({"number": n})

    # --- relation cues (advisory) -----------------------------------------
    rel_missing = []
    for s in src:
        if s["id"] not in tgt_text:
            continue
        for m in CUE_RE.finditer(s["text"]):
            cue = m.group(1).lower()
            if not any(g in tgt_text[s["id"]] for g in CUE_GROUPS[cue]):
                rel_missing.append({"segment": s["id"], "cue": cue,
                                    "expected_any": list(CUE_GROUPS[cue])})

    # --- coverage / uncertainty ------------------------------------------
    covered = len([i for i in need if i in tgt_text])
    manual = []
    for u in used_todo:
        manual.append({"item": "term:" + u["source"], "segments": u["segments"],
                       "reason": "术语表未确认，未强制锁定，需人工确认译名"})
    verified_passthrough = []
    for sid in passthrough:
        same = tgt_text.get(sid, "").strip() == next(s["text"] for s in src if s["id"] == sid).strip()
        if same:
            verified_passthrough.append(sid)  # copied verbatim, nothing to confirm
        else:
            manual.append({"item": "passthrough:" + sid,
                           "reason": "源文已是中文，但草稿被改写，需人工确认"})
    for sid in mixed:
        manual.append({"item": "mixed-language:" + sid, "reason": "源段中英混排，按句切分后需人工确认"})
    for e in glossary_entries:
        if e.get("required") is False:
            continue  # extraction proposal, not a requirement, never blocks
        unconfirmed = e.get("status") != "confirmed" or not e.get("target")
        if unconfirmed and not any(x["source"] == e["source"] for x in used_todo):
            manual.append({"item": "unused-todo:" + e["source"], "reason": "术语表条目未确认且未在原文命中"})

    structure_ok = ali["ok"]
    content_ok = not (violations or forbidden_hits or num_missing or num_extra
                      or cite_missing or f_missing)
    if not structure_ok:
        status = "fail"
    elif content_ok and not manual:
        status = "pass"
    else:
        status = "partial"
    reasons = []
    if not structure_ok:
        reasons.append("段落结构不成立：漏译 %d 段、重复 %d 段、多出 %d 段"
                       % (len(ali["missing"]), len(ali["duplicated"]), len(ali["extra"])))
    if violations or forbidden_hits:
        reasons.append("术语锁定失败 %d 处、禁用变体 %d 处"
                       % (len(violations), len(forbidden_hits)))
    if num_missing or num_extra:
        reasons.append("数字/单位不一致：丢 %d 个、多 %d 个"
                       % (len(num_missing), len(num_extra)))
    if cite_missing:
        reasons.append("文献标记丢失 %d 个" % len(cite_missing))
    if manual:
        reasons.append("需人工确认 %d 项" % len(manual))

    return {
        "skill": "xlate",
        "skill_version": "1.0",
        "case_id": case.get("case_id"),
        "status": status,
        "status_reasons": reasons,
        "alignment": ali,
        "coverage": {"segments_total": len(src_ids),
                     "segments_need_translation": len(need),
                     "segments_translated": covered,
                     "passthrough": passthrough,
                     "passthrough_verified": verified_passthrough,
                     "mixed_language": mixed,
                     "coverage_rate": (covered / float(len(need))) if need else 1.0},
        "terms": {"entries": len(glossary_entries),
                  "confirmed": sum(1 for e in glossary_entries
                                   if e.get("status") == "confirmed" and e.get("target")),
                  "required_checks": required, "satisfied": satisfied,
                  "consistency_rate": round(consistency, 4),
                  "violations": violations, "forbidden_hits": forbidden_hits,
                  "terms_used": hit_terms,
                  "extraction_proposals": proposals},
        "numbers": {"source_tokens": src_total, "matched": matched,
                    "preservation_rate": round(preservation, 4),
                    "missing": num_missing, "extra": num_extra},
        "citations": {"source_markers": sorted(all_src_cites),
                      "target_markers": sorted(all_tgt_cites),
                      "missing": cite_missing, "extra": cite_extra},
        "formulas": {"source_numbers": sorted(all_src_f, key=lambda x: int(x)),
                     "target_numbers": sorted(all_tgt_f, key=lambda x: int(x)),
                     "missing": f_missing, "extra": f_extra},
        "relations": {"cues_checked": sum(1 for s in src if s["id"] in tgt_text
                                          for _ in CUE_RE.finditer(s["text"])),
                      "missing": rel_missing,
                      "note": "advisory: 关系词按等价组匹配，命中不代表语义正确，未命中必须人工确认"},
        "evidence": [{"segment": s["id"], "section": s.get("section"), "page": s.get("page"),
                      "chars": len(s["text"])} for s in src],
        "uncertainty": {"missing": [{"item": "segment:" + i, "reason": "目标稿缺该段"}
                                    for i in ali["missing"]],
                        "manual_confirm": manual},
        "glossary_used": [{"source": e["source"], "target": e.get("target"),
                           "status": e.get("status")} for e in glossary_entries
                          if e.get("status") == "confirmed"],
    }


def cell(text, limit=260):
    t = (text or "").replace("|", "\uff0f").replace("\n", " ")
    return t if len(t) <= limit else t[:limit] + "\u2026"


def render_md(report, case):
    tgt = {}
    for d in case["draft_segments"]:
        tgt.setdefault(d["id"], []).append(d["text"])
    lines = ["# \u53cc\u8bed\u5bf9\u7167\u4e0e\u8bd1\u6587\u81ea\u68c0\uff08%s\uff09" % report["case_id"],
             "",
             "- \u72b6\u6001\uff1a**%s**\uff08%s\uff09" % (report["status"],
                                                  "\uff1b".join(report["status_reasons"]) or "\u5168\u90e8\u673a\u68c0\u901a\u8fc7"),
             "- \u6bb5\u843d\uff1a%d/%d \u9700\u8bd1\u6bb5\u5df2\u8bd1\uff0c\u6f0f\u8bd1 %s\uff0c\u91cd\u590d %s"
             % (report["coverage"]["segments_translated"],
                report["coverage"]["segments_need_translation"],
                report["alignment"]["missing"] or "\u65e0",
                report["alignment"]["duplicated"] or "\u65e0"),
             "- \u672f\u8bed\u4e00\u81f4\u7387\uff1a%.4f\uff08%d/%d\uff09\uff1b\u6570\u5b57\u4fdd\u7559\u7387\uff1a%.4f"
             % (report["terms"]["consistency_rate"], report["terms"]["satisfied"],
                report["terms"]["required_checks"], report["numbers"]["preservation_rate"]),
             "",
             "| \u6bb5\u53f7 | \u9875 | \u7ae0\u8282 | \u539f\u6587 | \u8bd1\u6587 | \u6838\u9a8c |",
             "|---|---|---|---|---|---|"]
    for s in case["source_segments"]:
        sid = s["id"]
        t = " ".join(tgt.get(sid, []))
        flags = []
        if sid not in tgt:
            flags.append("\u6f0f\u8bd1")
        if sid in report["coverage"]["passthrough"]:
            flags.append("\u4e2d\u6587\u76f4\u901a")
        for v in report["terms"]["violations"] + report["terms"]["forbidden_hits"]:
            if v["segment"] == sid:
                flags.append("\u672f\u8bed")
        for v in report["numbers"]["missing"] + report["numbers"]["extra"]:
            if v["segment"] == sid:
                flags.append("\u6570\u5b57")
        for v in report["citations"]["missing"]:
            if v["segment"] == sid:
                flags.append("\u5f15\u7528")
        lines.append("| %s | %s | %s | %s | %s | %s |"
                     % (sid, s.get("page", ""), cell(s.get("section") or "", 24),
                        cell(s["text"]), cell(t) if t else "\u2014\u2014\uff08\u6f0f\u8bd1\uff09",
                        "\u3001".join(flags) or "ok"))
    lines += ["", "## \u672f\u8bed\u8868\u9501\u5b9a\u60c5\u51b5", "", "| \u672f\u8bed | \u8bd1\u540d | \u72b6\u6001 | \u547d\u4e2d\u6bb5 |", "|---|---|---|---|"]
    for t in report["terms"]["terms_used"]:
        lines.append("| %s | %s | %s | %s |"
                     % (cell(t["source"], 60), t.get("target") or "TODO",
                        t.get("status"), ",".join(t["segments"])))
    issues = (report["terms"]["violations"] + report["terms"]["forbidden_hits"]
              + report["numbers"]["missing"] + report["numbers"]["extra"]
              + report["citations"]["missing"] + report["formulas"]["missing"]
              + report["relations"]["missing"])
    lines += ["", "## \u9700\u5904\u7406\u9879\uff08%d\uff09" % len(issues), ""]
    for i in issues:
        lines.append("- `%s` %s" % (i.get("segment") or "-",
                                    json.dumps(i, ensure_ascii=False)))
    if report["uncertainty"]["manual_confirm"]:
        lines += ["", "## \u9700\u4eba\u5de5\u786e\u8ba4\uff08%d\uff09" % len(report["uncertainty"]["manual_confirm"]), ""]
        for i in report["uncertainty"]["manual_confirm"]:
            lines.append("- %s\uff1a%s" % (i["item"], i["reason"]))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------- robust IO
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
    schema = load_json_input(path or SCHEMA, "schema")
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


def load_json_input(path, label="input"):
    p = Path(path)
    text = read_text_input(p, label)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise InputError("bad_json", "%s is not valid JSON: %s" % (label, exc))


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


def validate_case(case, where):
    if not isinstance(case, dict):
        raise InputError("invalid_case", "case file %s must hold a JSON object" % where)
    for key in ("case_id", "source_segments", "draft_segments"):
        if key not in case:
            raise InputError("invalid_case", "case file %s lacks %r" % (where, key))
    if not isinstance(case["case_id"], str) or not case["case_id"].strip():
        raise InputError("invalid_case", "case_id must be a non-empty string: %s" % where)
    for name in ("source_segments", "draft_segments"):
        segs = case[name]
        if not isinstance(segs, list) or not segs:
            raise InputError("invalid_case", "%s must be a non-empty list: %s"
                             % (name, where))
        for i, seg in enumerate(segs):
            if not isinstance(seg, dict):
                raise InputError("invalid_case", "%s[%d] is not an object: %s"
                                 % (name, i, where))
            if not isinstance(seg.get("id"), str) or not seg["id"]:
                raise InputError("invalid_case", "%s[%d].id must be a non-empty string: %s"
                                 % (name, i, where))
            if not isinstance(seg.get("text"), str):
                raise InputError("invalid_case", "%s[%d].text must be a string: %s"
                                 % (name, i, where))
    return case


def load_case(path):
    return validate_case(load_json_input(path, "case file"), path)


def segments_of(case):
    return [(s["id"], s["text"]) for s in case["source_segments"]]


# --------------------------------------------------------------------- scaffold
# The skeleton of the deliverable an agent has to fill in.  It is derived from one
# real report so the shape can never drift from the tool's own output; every value
# is emptied and every decision the agent must make is listed once in ``_todo``.
# Read-only, offline, byte-deterministic: same input -> same bytes, always.
SCAFFOLD_TODO = (
    "case_id: 原样回显 /input/case.json 的 case_id，不要自造",
    "status: pass / partial / fail 三选一，按 findings 如实选（有未确认项就 partial）",
    "status_reasons: 每条一句话说明为什么不是 pass；status=pass 时留 []",
    "alignment.missing/duplicated/extra/out_of_order: 填真实段号（如 \"S4\"），全对时留 []",
    "coverage.segments_translated/segments_need_translation/coverage_rate: 数字来自实测，"
    "不要凭段落数估算",
    "terms.required_checks/satisfied/consistency_rate/violations/forbidden_hits: 违反项必须带 "
    "segment + term + occurrences_source/occurrences_target",
    "numbers.missing/extra/preservation_rate: 数字逐字照抄原文（如 \"0.61\"），不要四舍五入",
    "citations.missing: 保留方括号原样（如 \"[7]\"），不要只写数字",
    "formulas.missing: 公式编号写字符串（如 \"2\"），不要写 \"式 2\"",
    "relations.missing: 每条带 cue 与 segment；关系词只作提示，不判语义",
    "evidence: 每段一行，segment/section/page 必填——任何结论都要能指回这一行",
    "uncertainty.manual_confirm: 未确认的术语写 term:<原文>，绝不猜译名",
)

_CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
_CONTRACT_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required",
                        "keys", "names")


def _contract_names(case):
    """Field names the case asks for in ``output_contract`` ([] when absent).

    The evaluator's case.json may name the fields it wants back; reading them here
    means ``--scaffold --case case.json`` shows exactly the keys to fill instead of
    the skill's whole canonical list.
    """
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


def _empty_like(value):
    """Same JSON shape, empty values of the right type (str/num/bool/list/dict)."""
    if isinstance(value, dict):
        return {key: _empty_like(item) for key, item in value.items()}
    if isinstance(value, list):
        exemplar = next((item for item in value if isinstance(item, (dict, list))), None)
        return [_empty_like(exemplar)] if exemplar is not None else []
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return type(value)()
    if isinstance(value, str):
        return ""
    return None


def _count_fields(value):
    total = 0
    if isinstance(value, dict):
        for key, item in value.items():
            total += 1 + _count_fields(item)
    elif isinstance(value, list):
        for item in value:
            total += _count_fields(item)
    return total


def scaffold_payload(case=None):
    """Return (skeleton, todo) for the report an agent has to produce."""
    base = case if case is not None else load_case(FIXTURES / "xlate_case_a.json")
    report = check_case(base, list(base.get("glossary") or []))
    report["skill"] = SKILL
    report["skill_version"] = __version__
    skeleton = _empty_like(report)
    todo = list(SCAFFOLD_TODO)
    contract = _contract_names(case)
    if contract:
        skeleton["contract"] = {name: "" for name in contract}
        todo.extend("contract.%s: 把 output_contract 里的 %r 映射到本报告的键"
                    "（src/run_case.py 按名字/后缀匹配）" % (name, name)
                    for name in contract)
    skeleton["_todo"] = todo
    return skeleton, todo


# --------------------------------------------------------------------- self-test
def self_test():
    """Run the engine over the bundled fixtures and the error paths, in process.

    Every trial is a real assertion over a real return value; a failed trial makes
    the CLI exit non-zero, so ``--self-test`` can never report OK while broken.
    """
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

    loaded = {}
    for name in ("xlate_case_a.json", "xlate_case_b.json", "xlate_case_c.json"):
        case = load_case(FIXTURES / name)
        loaded[name] = (case, check_case(case, list(case.get("glossary") or [])))
    (case_a, ra) = loaded["xlate_case_a.json"]
    rb = loaded["xlate_case_b.json"][1]
    rc = loaded["xlate_case_c.json"][1]
    glossary_in = list(case_a.get("glossary") or [])
    stats = termlib.build_glossary(segments_of(case_a), glossary_in, min_freq=2)["stats"]

    # case A: the healthy fixture, one assertion per quality dimension
    want("A status is pass", lambda: ra["status"] == "pass")
    want("A alignment has no missing/duplicated/extra segments",
         lambda: (ra["alignment"]["missing"] == [] and
                  ra["alignment"]["duplicated"] == [] and
                  ra["alignment"]["extra"] == [] and ra["alignment"]["ok"] is True))
    want("A term checks are 20/20 with consistency 1.0",
         lambda: (ra["terms"]["required_checks"] == 20 and
                  ra["terms"]["satisfied"] == 20 and
                  ra["terms"]["consistency_rate"] == 1.0))
    want("A coverage is 8/9 translated with S8 passthrough",
         lambda: (ra["coverage"]["segments_translated"] == 8 and
                  ra["coverage"]["coverage_rate"] == 1.0 and
                  ra["coverage"]["passthrough"] == ["S8"]))
    want("A numeric tokens 22/22 preserved",
         lambda: (ra["numbers"]["source_tokens"] == 22 and
                  ra["numbers"]["matched"] == 22 and ra["numbers"]["preservation_rate"] == 1.0))
    want("A citation markers survive as [3, 7, 8, 11]",
         lambda: ra["citations"]["target_markers"] == [3, 7, 8, 11])
    want("A formula number 2 survives", lambda: ra["formulas"]["target_numbers"] == ["2"])
    want("A relation cues 12/12 checked", lambda: ra["relations"]["cues_checked"] == 12)
    want("A evidence has 9 segment rows", lambda: len(ra["evidence"]) == 9)

    # case B: every defect the checker claims to catch must show up here
    want("B status is fail", lambda: rb["status"] == "fail")
    want("B reports missing S4 and duplicated S3",
         lambda: rb["alignment"]["missing"] == ["S4"] and
         rb["alignment"]["duplicated"] == ["S3"])
    want("B reports 2 term violations and 3 forbidden hits",
         lambda: (len(rb["terms"]["violations"]) == 2 and
                  len(rb["terms"]["forbidden_hits"]) == 3 and
                  rb["terms"]["satisfied"] == 16 and
                  rb["terms"]["required_checks"] == 18))
    want("B reports 3 lost citations",
         lambda: [m["marker"] for m in rb["citations"]["missing"]] == ["[3]", "[7]", "[8]"])
    want("B reports missing 1000 and 0.61 plus extra 15%/3100000",
         lambda: ([(m["segment"], m["token"]) for m in rb["numbers"]["missing"]]
                  == [("S4", "1000"), ("S4", "0.61")] and
                  [(m["segment"], m["token"]) for m in rb["numbers"]["extra"]]
                  == [("S2", "15%"), ("S3", "3100000")]))
    want("B coverage drops to 0.875",
         lambda: rb["coverage"]["coverage_rate"] == 0.875)
    want("B loses the 'threefold' relation cue",
         lambda: any("threefold" in (c.get("cue", "") or "")
                     for c in rb["relations"].get("missing", [])))

    # case C: uncertainty must be surfaced, never silently guessed
    want("C status is partial", lambda: rc["status"] == "partial")
    want("C lists term:kernel estimator for manual confirmation",
         lambda: [i["item"] for i in rc["uncertainty"]["manual_confirm"]]
         == ["term:kernel estimator"])
    want("C keeps numbers 22/22", lambda: rc["numbers"]["matched"] == 22)

    # glossary extraction contract
    want("glossary candidates is 9",
         lambda: stats["candidates"] == 9)
    want("glossary confirmed_with_target 7 and required_todo 0",
         lambda: (stats["confirmed_with_target"] == 7 and stats["required_todo"] == 0))
    want("glossary build is deterministic across two runs",
         lambda: (json.dumps(termlib.build_glossary(segments_of(case_a), glossary_in,
                                                    min_freq=2), sort_keys=True)
                  == json.dumps(termlib.build_glossary(segments_of(case_a), glossary_in,
                                                       min_freq=2), sort_keys=True)))

    # determinism and --json / --out equivalence
    want("two check runs give byte-identical JSON",
         lambda: (json.dumps(ra, ensure_ascii=False, sort_keys=True)
                  == json.dumps(check_case(case_a, glossary_in), ensure_ascii=False,
                                sort_keys=True)))
    want("--json and --out write the same bytes",
         lambda: _json_files_agree(ra, "case-a"))
    want("--json output carries no timestamp",
         lambda: not re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:", _json_text(ra)))

    # --brief: exactly one machine-readable line, so an agent need not read the report
    def _brief_probe():
        import contextlib as _ctx
        import io as _io
        with _tempdir() as td:
            out = Path(td) / "brief.json"
            buf = _io.StringIO()
            with _ctx.redirect_stdout(buf):
                rc = _main(["check", "--case", str(FIXTURES / "xlate_case_a.json"),
                            "--out", str(out), "--json", str(out), "--brief"])
            lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        parsed = []
        for line in lines:
            try:
                parsed.append(json.loads(line))
            except ValueError:
                pass
        return bool(rc == 0 and len(parsed) == 1
                    and parsed[0].get("case_id") == "A-normal"
                    and parsed[0].get("status") == "pass"
                    and isinstance(parsed[0].get("counts"), dict)
                    and isinstance(parsed[0].get("elapsed_ms"), int))

    want("--brief prints exactly one parseable JSON line", _brief_probe)

    # --scaffold: the agent-facing skeleton.  Same bytes twice, every report key
    # present with an empty value, a non-empty _todo, and exactly one printed line.
    def _scaffold_probe():
        import contextlib as _ctx
        import io as _io
        need = ("case_id", "status", "status_reasons", "alignment", "coverage",
                "terms", "numbers", "citations", "formulas", "relations",
                "evidence", "uncertainty", "glossary_used")
        lines = []
        payloads = []
        blobs = []
        with _tempdir() as td:
            for tag in ("one", "two"):
                target = Path(td) / ("scaffold-%s.json" % tag)
                buf = _io.StringIO()
                with _ctx.redirect_stdout(buf):
                    rc = _main(["--scaffold", "--out", str(target)])
                lines.extend(ln for ln in buf.getvalue().splitlines() if ln.strip())
                payloads.append(json.loads(target.read_text(encoding="utf-8")))
                blobs.append(target.read_bytes())
        first = payloads[0]
        todo = first.get("_todo") or []
        return bool(len(lines) == 2 and blobs[0] == blobs[1]
                    and all(k in first for k in need)
                    and first["status"] == "" and first["case_id"] == ""
                    and first["alignment"]["missing"] == []
                    and first["terms"]["violations"] == []
                    and isinstance(todo, list) and len(todo) >= 8
                    and all(isinstance(t, str) and t.strip() for t in todo)
                    and lines[0].startswith("scaffold: ")
                    and lines[0].endswith("todo=%d)" % len(todo)))

    want("--scaffold writes the full empty skeleton, non-empty _todo, one line, "
         "byte-identical across runs", _scaffold_probe)

    # wall-clock budget, atomic writes and the shipped schema
    def _timeout_message():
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
         lambda: _timeout_message() == "E_TIMEOUT: exceeded 0.001s")
    start_timeout(0)
    want("--timeout 0 disables the guard", lambda: code_of(tick) == "no-error")

    with _tempdir() as _td:
        atd = Path(_td)
        target = atd / "out.json"
        write_json_output(target, ra)
        want("atomic write leaves no temp file behind",
             lambda: [p.name for p in atd.iterdir()] == ["out.json"])
        write_text_output(target, "second\n")
        want("atomic replace rewrites the same path in place",
             lambda: target.read_text(encoding="utf-8") == "second\n"
             and json.loads(_json_text(ra))["status"] == "pass")
    want("the report validates against schema/result.schema.json",
         lambda: validate_payload(
             dict(ra, skill=SKILL, skill_version=__version__))["status"] == "pass")
    want("a doctored report without status is rejected with E_SCHEMA",
         lambda: code_of(lambda: validate_payload(
             {k: v for k, v in ra.items() if k != "status"})) == "E_SCHEMA")
    def _review_text():
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            print_review(review_rows(ra))
        return buf.getvalue()

    want("--review prints all five dimensions and PASSes on case A",
         lambda: all(d in _review_text() for d in REVIEW_DIMS)
         and "review: 5/5 PASS" in _review_text())

    # error paths: the contract advertised in --help must hold
    with _tempdir() as _td:
        td = Path(_td)
        empty = td / "empty.json"
        empty.write_bytes(b"")
        missing = td / "does-not-exist.json"
        big = td / "big.json"
        big.write_bytes(b"x" * (MAX_INPUT_BYTES + 1))
        want("empty input -> empty_input (exit 2)",
             lambda: code_of(lambda: read_text_input(empty, "case file")) == "empty_input")
        want("missing input -> missing_input (exit 2)",
             lambda: code_of(lambda: read_text_input(missing, "case file")) == "missing_input")
        want("directory input -> path_is_dir (exit 2)",
             lambda: code_of(lambda: read_text_input(td, "case file")) == "path_is_dir")
        want("oversized input -> input_too_large (exit 2)",
             lambda: code_of(lambda: read_text_input(big, "case file")) == "input_too_large")

    want("GBK/GB18030 bytes decode to the same text",
         lambda: _decode("术语锁定与译文核对".encode("gb18030"), "probe")
         == "术语锁定与译文核对")
    for failure in failures:
        print("FAIL %s" % failure, file=sys.stderr)
    return passed, total


def _json_text(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _brief_compact(args, elapsed_ms):
    """One machine-readable line for an agent, derived from the report just written.

    It is read back from ``--json`` (or ``--out``) instead of being recomputed, so
    it can never disagree with the full report.  It deliberately carries counts and
    a missing tally only -- no paragraphs, no advice.
    """
    path = getattr(args, "json", None) or getattr(args, "out", None)
    payload = {}
    if path:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
    cov = payload.get("coverage") or {}
    terms = payload.get("terms") or {}
    nums = payload.get("numbers") or {}
    cits = payload.get("citations") or {}
    stats = payload.get("stats") or {}
    counts = {}
    if "segments_translated" in cov:
        counts["segments"] = cov["segments_translated"]
    if "required_checks" in terms:
        counts["terms"] = terms["required_checks"]
    if "matched" in nums:
        counts["numbers"] = nums["matched"]
    if "confirmed_with_target" in stats:
        counts["terms"] = stats["confirmed_with_target"]
    missing = 0
    missing += len(nums.get("missing") or [])
    missing += len(cits.get("missing") or [])
    missing += int(stats.get("required_todo") or 0)
    case = payload.get("case_id") or ""
    if not case:
        raw = str(getattr(args, "case", "") or "")
        case = Path(raw).name
    return {"case_id": case, "status": payload.get("status") or "ok",
            "counts": counts, "missing": missing, "elapsed_ms": elapsed_ms}


def _tempdir():
    import tempfile
    return tempfile.TemporaryDirectory()


def _json_files_agree(obj, tag):
    with _tempdir() as td:
        one = Path(td) / ("%s-1.json" % tag)
        two = Path(td) / ("%s-2.json" % tag)
        write_json_output(one, obj)
        write_json_output(two, obj)
        if one.read_bytes() != two.read_bytes():
            return False
        back = json.loads(one.read_text(encoding="utf-8"))
        return back["status"] == obj["status"] and back["case_id"] == obj["case_id"]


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


# --------------------------------------------------------------------- commands
def cmd_build_glossary(args):
    start_timeout(args.timeout)
    case = load_case(args.case)
    confirmed = list(case.get("glossary") or [])
    if args.merge:
        try:
            confirmed = termlib.load_glossary(args.merge) + confirmed
        except (OSError, ValueError) as exc:
            raise InputError("bad_glossary", "cannot load glossary %s: %s"
                             % (args.merge, exc))
    segs = segments_of(case)
    if case.get("title"):
        segs = [("TITLE", case["title"])] + segs
    out = termlib.build_glossary(segs, confirmed, min_freq=args.min_freq)
    out["case_id"] = case.get("case_id")
    out["skill"] = SKILL
    out["skill_version"] = __version__
    out["note"] = ("candidates come from the source text only; entries without a "
                   "confirmed target stay status=todo and are never guessed")
    write_json_output(args.out, out)
    if args.json:
        write_json_output(args.json, out)
    print("glossary: %d entries (%d confirmed, %d todo) -> %s"
          % (out["stats"]["candidates"], out["stats"]["confirmed_with_target"],
             out["stats"]["todo"], args.out))
    return 0


REVIEW_DIMS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")


def review_rows(report):
    """Read-only five-dimension PASS/FAIL view of one check report.

    Nothing here changes the report: the caller still writes the same JSON and
    returns the same exit code; this only feeds a table for a human reviewer.
    """
    ali = report.get("alignment") or {}
    cov = report.get("coverage") or {}
    terms = report.get("terms") or {}
    nums = report.get("numbers") or {}
    evidence = report.get("evidence") or []
    manual = (report.get("uncertainty") or {}).get("manual_confirm") or []
    violations = (terms.get("violations") or []) + (terms.get("forbidden_hits") or [])
    return [
        ("完成度", "每段译文都在，且逐段留痕",
         cov.get("coverage_rate", 0.0) >= 1.0 and not ali.get("missing"),
         "segments=%d/%d evidence=%d"
         % (cov.get("segments_translated", 0),
            cov.get("segments_need_translation", 0), len(evidence))),
        ("正确性", "术语一致率与数字保留率满分",
         terms.get("consistency_rate", 0.0) >= 1.0
         and nums.get("preservation_rate", 0.0) >= 1.0,
         "terms=%.3f numbers=%.3f violations=%d"
         % (terms.get("consistency_rate", 0.0),
            nums.get("preservation_rate", 0.0), len(violations))),
        ("完整性", "漏段/多段/重复段为零",
         not ali.get("missing") and not ali.get("extra")
         and not ali.get("duplicated"),
         "missing=%d extra=%d duplicated=%d"
         % (len(ali.get("missing") or []), len(ali.get("extra") or []),
            len(ali.get("duplicated") or []))),
        ("可核验性", "每条记录都能回落到段号与页码",
         bool(evidence) and all(e.get("segment") for e in evidence),
         "rows=%d sections=%d"
         % (len(evidence), len({e.get("section") for e in evidence
                                if e.get("section")}))),
        ("可靠体验", "status 与人工确认项可解释",
         report.get("status") in ("pass", "partial") and not violations,
         "status=%s manual=%d reasons=%d"
         % (report.get("status"), len(manual),
            len(report.get("status_reasons") or []))),
    ]


def print_review(rows):
    print("dimension    | pass | evidence")
    print("-------------+------+%s" % ("-" * 52))
    ok = 0
    for dim, _claim, passed, detail in rows:
        if passed:
            ok += 1
        print("%-12s | %-4s | %s" % (dim, "PASS" if passed else "FAIL", detail))
    print("review: %d/5 PASS" % ok)


def cmd_scaffold(args):
    """Write the empty-but-complete skeleton of the deliverable; print one line."""
    case = load_case(args.case) if args.case else None
    skeleton, todo = scaffold_payload(case)
    write_json_output(args.out, skeleton)
    print("scaffold: %s (fields=%d todo=%d)"
          % (args.out, _count_fields(skeleton), len(todo)))
    return 0


def cmd_check(args):
    start_timeout(args.timeout)
    if getattr(args, "scaffold", False):
        return cmd_scaffold(args)
    case = load_case(args.case)
    if args.glossary:
        try:
            glossary = termlib.load_glossary(args.glossary)
        except (OSError, ValueError) as exc:
            raise InputError("bad_glossary", "cannot load glossary %s: %s"
                             % (args.glossary, exc))
    else:
        glossary = list(case.get("glossary") or [])
    report = check_case(case, glossary)
    report["skill"] = SKILL
    report["skill_version"] = __version__
    if args.validate:
        validate_payload(report)
    write_json_output(args.out, report)
    if args.json:
        write_json_output(args.json, report)
    if args.md:
        write_text_output(args.md, render_md(report, case))
    print("check %s: status=%s coverage=%.2f terms=%.3f numbers=%.3f "
          "missing=%d dup=%d violations=%d manual=%d"
          % (report["case_id"], report["status"], report["coverage"]["coverage_rate"],
             report["terms"]["consistency_rate"], report["numbers"]["preservation_rate"],
             len(report["alignment"]["missing"]), len(report["alignment"]["duplicated"]),
             len(report["terms"]["violations"]) + len(report["terms"]["forbidden_hits"]),
             len(report["uncertainty"]["manual_confirm"])))
    if getattr(args, "review", False):
        print_review(review_rows(report))
    if report["status"] == "fail":
        return 0 if args.allow_fail else 1
    if args.strict and (report["status"] != "pass"
                        or report["uncertainty"]["manual_confirm"]):
        sys.stderr.write("error: strict: warnings treated as errors (status=%s, "
                         "manual_confirm=%d)\n"
                         % (report["status"],
                            len(report["uncertainty"]["manual_confirm"])))
        return 2
    return 0


VERBS = ("build-glossary", "check")


def _normalise_argv(argv):
    """``check`` is the default verb, so a bare flag call is a valid check.

    The evaluator entry (``src/run_case.py``) and the bundle-level SKILL.md
    call this CLI as ``xlate.py --in CASE --out RESULT --json RESULT --timeout N``
    with no subcommand; a bare invocation therefore means ``check``.  Anything
    that already names a verb, or asks for ``--self-test`` / ``--version`` /
    ``-h``, is passed through untouched.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(tok in VERBS for tok in argv):
        return argv
    if any(tok in ("-h", "--help", "--version", "--self-test") for tok in argv):
        return argv
    return ["check"] + argv


def _main(argv=None):
    ap = argparse.ArgumentParser(
        prog="xlate", description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=EXAMPLE)
    ap.add_argument("--version", action="version",
                    version="%s %s" % (SKILL, __version__))
    ap.add_argument("--self-test", action=_SelfTestAction,
                    help="run the bundled fixtures in process and print SELF-TEST OK n/n")
    ap.add_argument("--brief", action="store_true",
                    help="after the result, print one compact JSON line "
                         "(case_id/status/counts/missing/elapsed_ms)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("build-glossary", formatter_class=argparse.RawDescriptionHelpFormatter,
                       help="extract candidates and merge confirmed entries",
                       epilog=EXAMPLE)
    g.add_argument("--case")
    g.add_argument("--in", dest="case", help="alias of --case")
    g.add_argument("--out", required=True)
    g.add_argument("--json", help="machine-readable result file (sorted keys)")
    g.add_argument("--min-freq", type=int, default=2)
    g.add_argument("--merge", help="existing glossary json to merge in")
    g.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="wall-clock budget in seconds, 0 disables it (default: 120)")
    g.add_argument("--brief", action="store_true", default=argparse.SUPPRESS,
                   help=argparse.SUPPRESS)
    g.set_defaults(func=cmd_build_glossary)

    c = sub.add_parser("check", formatter_class=argparse.RawDescriptionHelpFormatter,
                       help="align + lock + self-check a draft translation",
                       epilog=EXAMPLE)
    c.add_argument("--case")
    c.add_argument("--in", dest="case", help="alias of --case")
    c.add_argument("--glossary", help="glossary json; default: the case's own glossary")
    c.add_argument("--out", required=True)
    c.add_argument("--json", help="machine-readable result file (sorted keys)")
    c.add_argument("--md")
    c.add_argument("--strict", action="store_true",
                   help="treat warnings (non-pass status / manual_confirm) as errors")
    c.add_argument("--allow-fail", action="store_true",
                   help="exit 0 even when the draft is structurally broken")
    c.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="wall-clock budget in seconds, 0 disables it (default: 120)")
    c.add_argument("--scaffold", action="store_true",
                   help="write an empty skeleton of the report with a _todo list, "
                        "then exit 0 (reads --case only for output_contract names)")
    c.add_argument("--validate", action="store_true",
                   help="re-validate the report against schema/result.schema.json")
    c.add_argument("--review", action="store_true",
                   help="print a five-dimension PASS/FAIL table for a human reviewer")
    c.add_argument("--brief", action="store_true", default=argparse.SUPPRESS,
                   help=argparse.SUPPRESS)
    c.set_defaults(func=cmd_check)

    args = ap.parse_args(_normalise_argv(argv))
    scaffold = bool(getattr(args, "scaffold", False))
    if not args.case and not scaffold:
        sys.stderr.write("error: missing_argument: --case/--in is required\n")
        return 2
    started = time.perf_counter()
    rc = args.func(args)
    if scaffold:
        return rc
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    print("elapsed_ms=%d" % elapsed_ms)
    if getattr(args, "brief", False):
        print(json.dumps(_brief_compact(args, elapsed_ms), ensure_ascii=False,
                         sort_keys=True))
    return rc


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
