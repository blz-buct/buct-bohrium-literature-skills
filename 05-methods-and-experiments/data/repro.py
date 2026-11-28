#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""method-repro: turn loose experiment material into a reproducibility checklist.

Given a directory of material (a protocol note, a config file, a run log), the
tool extracts the five things a methods section must state — material
provenance, instrument model, software versions, statistical treatment, and
ethics / data availability — plus the numeric run parameters. Missing items
become TODO entries with a follow-up question; a key that two sources disagree
on is reported as a conflict with both locations and is *not* resolved by
picking a winner.

Standard library only, no network, deterministic output.

CLI contract
------------
    python3 repro.py --in <materials-dir> --out <dir> [--json <file>]
                     [--strict] [--quiet] [--self-test] [--version]

Exit codes: 0 = every category found and no conflict; 1 = missing category or
unresolved conflict; 2 = usage/input error, or --strict triggered by findings;
3 = internal error. Errors are printed as `error: <code>: <message>` on stderr
and never as a traceback.
"""
import argparse
import bisect
import contextlib
import io
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = "method-repro"
VERSION = "1.1.0"
MAX_BYTES = 5 * 1024 * 1024

CATEGORIES = [
    {"id": "materials", "label": "材料来源",
     "question": "材料/数据从哪里来：数据集名称、获取方式、许可？",
     "rules": [
         r"(?:collected|obtained|sourced) from (?P<v>[^\n;]{2,80})",
         r"(?:dataset|corpus|data ?set|benchmark)\s*[:=]\s*(?P<v>[^\n;]{2,60})",
         r"evaluat(?:e|ed) on (?:the )?(?P<v>[A-Za-z0-9][^,\n;]{2,50})",
     ]},
    {"id": "instrument", "label": "仪器型号",
     "question": "用了什么硬件：GPU/CPU 型号、数量、显存？",
     "rules": [
         r"(?:hardware|device|gpu|cpu|accelerator|instrument)\s*[:=]\s*(?P<v>[^\n;]{2,60})",
         r"\b(?:NVIDIA|AMD|Intel|Apple)\s+[A-Za-z0-9][A-Za-z0-9 \-]{1,30}",
     ]},
    {"id": "software", "label": "软件版本",
     "question": "框架与解释器的版本号各是多少？",
     "rules": [
         r"(?:software|framework|toolchain)\s*[:=]\s*(?P<v>[^\n;]{2,80})",
         r"\b(?:torch|pytorch|tensorflow|transformers|numpy|scipy|python|cuda)\s+(?P<v>\d+(?:\.\d+){1,3})",
     ]},
    {"id": "statistics", "label": "统计方法",
     "question": "用了什么统计检验、多少次重采样、报告的区间是什么？",
     "rules": [
         r"(?:statistics?|significance)\s*[:=]\s*(?P<v>[^\n;]{2,80})",
         r"\b(?:paired )?(?:bootstrap|t-test|wilcoxon|permutation test|confidence interval)[^\n;]{0,60}",
     ]},
    {"id": "ethics", "label": "伦理与数据可用性",
     "question": "伦理审批/知情同意情况，以及数据是否公开、如何获取？",
     "rules": [
         r"(?:ethics?|irb|consent|data availability|availability)\s*[:=]\s*(?P<v>[^\n;]{2,80})",
         r"\b(?:public(?:ly)? (?:available|released)|de-identified|anonymi[sz]ed|data (?:is|are) available)\b",
     ]},
]

PARAM_RE = re.compile(r"\b([a-z][a-z0-9_]{2,20})\s*[=:]\s*([0-9][0-9.eE+-]*)\b")
EVALUATOR_RE = re.compile(r"\b(f1|accuracy|em|bleu|rouge[-\w]*|ndcg|auc|exact match|perplexity)\b", re.I)
SUFFIXES = (".md", ".cfg", ".log", ".txt", ".yaml", ".yml")


class CliError(Exception):
    """A failure with a machine-readable code and a one-line message."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


DEFAULT_TIMEOUT = 120.0


class Deadline:
    """Cooperative wall-clock guard, checked once per top-level unit of work.

    Deliberately cheap: no threads and no signals, only ``perf_counter()`` between
    material files, so an overrun stops at the next file with ``E_TIMEOUT``.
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


# --------------------------------------------------------------- I/O guards
def _decode(raw, p):
    """UTF-8 (with or without BOM) first, then GBK/GB18030."""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CliError("undecodable_input", "%s is not valid UTF-8 text: %s" % (p, exc))
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise CliError("undecodable_input",
                   "%s cannot be decoded as UTF-8 or GBK/GB18030" % p)


def _normalise(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_text(p, what="material file"):
    """Read one text file with the documented guard order; never a traceback."""
    p = Path(p)
    try:
        st = p.stat()
    except FileNotFoundError:
        raise CliError("missing_input", "%s not found: %s" % (what, p))
    except OSError as exc:
        raise CliError("unreadable_input", "%s cannot be inspected: %s (%s)" % (what, p, exc))
    if p.is_dir():
        raise CliError("wrong_path_type", "%s is a directory, not a file: %s" % (what, p))
    if st.st_size > MAX_BYTES:
        raise CliError("input_too_large",
                       "%s is %d bytes; the limit is %d bytes (>5 MB is refused before parsing)"
                       % (what, st.st_size, MAX_BYTES))
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise CliError("unreadable_input", "%s cannot be read: %s (%s)" % (what, p, exc))
    if not raw:
        raise CliError("empty_input", "%s is an empty file: %s" % (what, p))
    text = _normalise(_decode(raw, p))
    if not text.strip():
        raise CliError("empty_input", "%s contains only whitespace: %s" % (what, p))
    return text


def check_materials_dir(materials_dir):
    """Validate the input directory and return the sorted material files."""
    d = Path(materials_dir)
    try:
        d.stat()
    except FileNotFoundError:
        raise CliError("missing_input", "materials directory not found: %s" % d)
    except OSError as exc:
        raise CliError("unreadable_input", "materials directory cannot be inspected: %s (%s)" % (d, exc))
    if not d.is_dir():
        raise CliError("wrong_path_type", "materials input is a file, not a directory: %s" % d)
    files = list_material(d)
    if not files:
        raise CliError("empty_input",
                       "materials directory has no readable text file (%s): %s"
                       % (", ".join(SUFFIXES), d))
    return files


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read(p):
    """Backwards-compatible reader used by callers that expect a traceback-free API."""
    return read_text(p)


def list_material(materials_dir):
    files = [p for p in sorted(Path(materials_dir).rglob("*"))
             if p.is_file() and p.suffix.lower() in SUFFIXES]
    return files


def _line_offsets(text):
    return [i for i, ch in enumerate(text) if ch == "\n"]


def _line_of(text, index, offsets=None):
    offsets = offsets if offsets is not None else _line_offsets(text)
    return bisect.bisect_left(offsets, index) + 1


def _clean(value):
    return value.strip().strip(" \t,;:").rstrip(".")


# ------------------------------------------------------------------ analysis
def extract(materials_dir, deadline=None):
    """Return (files, hits, params) with every hit carrying its file:line."""
    materials_dir = Path(materials_dir)
    files, hits, params = [], [], {}
    for path in check_materials_dir(materials_dir):
        if deadline is not None:
            deadline.check()  # one unit of work = one material file
        text = read_text(path)
        rel = path.relative_to(materials_dir).as_posix()
        offsets = _line_offsets(text)
        files.append({"path": rel,
                      "bytes": len(text.encode("utf-8")),
                      "lines": text.count("\n") + (0 if text.endswith("\n") else 1),
                      "sha256": _sha(text)})
        for cat in CATEGORIES:
            for pattern in cat["rules"]:
                for m in re.finditer(pattern, text, re.I):
                    value = _clean(m.groupdict().get("v") or m.group(0))
                    if len(value) < 3:
                        continue
                    hits.append({"category": cat["id"], "value": value,
                                 "source": "%s:%d" % (rel, _line_of(text, m.start(), offsets))})
        for m in PARAM_RE.finditer(text):
            key, value = m.group(1), m.group(2)
            params.setdefault(key, []).append(
                {"value": value, "source": "%s:%d" % (rel, _line_of(text, m.start(), offsets))})
    return files, hits, params


def build_checklist(materials_dir, deadline=None):
    materials_dir = Path(materials_dir)
    files, hits, params_raw = extract(materials_dir, deadline)
    if deadline is not None:
        deadline.check()

    categories = []
    for cat in CATEGORIES:
        uniq = {}
        for h in hits:
            if h["category"] == cat["id"]:
                uniq.setdefault(h["value"], h)
        sources = list(dict.fromkeys(h["source"] for h in uniq.values()))
        categories.append({
            "id": cat["id"],
            "label": cat["label"],
            "status": "found" if uniq else "missing",
            "value": next(iter(uniq.values()))["value"] if uniq else None,
            "sources": sources,
        })

    parameters, conflicts = {}, []
    for key in sorted(params_raw):
        seen = {}
        for rec in params_raw[key]:
            seen.setdefault(rec["value"], []).append(rec["source"])
        if len(seen) == 1:
            value = next(iter(seen))
            parameters[key] = {"value": value, "sources": seen[value], "conflict": False}
        else:
            values = sorted(seen)
            parameters[key] = {"value": None,
                               "sources": [s for v in values for s in seen[v]],
                               "conflict": True}
            conflicts.append({
                "key": key,
                "values": [{"value": v, "sources": seen[v]} for v in values],
                "detail": "%s 在不同来源里取值不同：%s（未擅自取值）"
                          % (key, "；".join("%s 说 %s" % (", ".join(seen[v]), v) for v in values)),
            })

    todos = []
    for entry in categories:
        if entry["status"] == "missing":
            cat = next(c for c in CATEGORIES if c["id"] == entry["id"])
            todos.append({"code": "MISSING_MATERIAL", "category": entry["id"],
                          "where": "categories[%s]" % entry["id"],
                          "question": cat["question"]})
    for c in conflicts:
        c["question"] = "请确认 %s 的真实取值（两份材料不一致，未擅自选择）？" % c["key"]

    found_n = sum(1 for e in categories if e["status"] == "found")
    coverage = round(found_n / len(categories), 4)

    evaluator = None
    for path in files:
        text = read_text(Path(materials_dir) / path["path"])
        m = EVALUATOR_RE.search(text)
        if m:
            evaluator = m.group(1).lower()
            break

    input_sha = hashlib.sha256(
        "\n".join("%s %s" % (f["path"], f["sha256"]) for f in files).encode("utf-8")).hexdigest()
    return {
        "materials_dir": materials_dir.name,
        "files": files,
        "categories": categories,
        "coverage": {"categories": coverage, "fields_found": found_n,
                     "fields_total": len(categories)},
        "parameters": parameters,
        "conflicts": conflicts,
        "todos": todos,
        "evaluator": evaluator,
        "input_sha256": input_sha,
    }


def has_findings(checklist):
    return bool(checklist["conflicts"]) or checklist["coverage"]["categories"] < 1.0


def exit_code_for(checklist, strict=False):
    if strict and has_findings(checklist):
        return 2
    return 1 if has_findings(checklist) else 0


def json_payload(checklist, strict, exit_code):
    """Machine-readable, sorted-key, timestamp-free result."""
    status = "ok" if exit_code == 0 else ("gate" if strict else "findings")
    return {
        "skill": SKILL,
        "version": VERSION,
        "materials": checklist["materials_dir"],
        "status": status,
        "strict": bool(strict),
        "exit_code": int(exit_code),
        "coverage": checklist["coverage"],
        "counts": {
            "files": len(checklist["files"]),
            "categories_found": checklist["coverage"]["fields_found"],
            "categories_total": checklist["coverage"]["fields_total"],
            "conflicts": len(checklist["conflicts"]),
            "todos": len(checklist["todos"]),
            "parameters": len(checklist["parameters"]),
        },
        "files": [{"path": f["path"], "bytes": f["bytes"], "lines": f["lines"],
                   "sha256": f["sha256"]} for f in checklist["files"]],
        "categories": [{"id": c["id"], "status": c["status"], "value": c["value"],
                        "sources": c["sources"]} for c in checklist["categories"]],
        "parameters": {k: {"value": v["value"], "sources": v["sources"],
                           "conflict": v["conflict"]}
                       for k, v in checklist["parameters"].items()},
        "conflicts": checklist["conflicts"],
        "todos": checklist["todos"],
        "evaluator": checklist["evaluator"],
        "input_sha256": checklist["input_sha256"],
    }


# ----------------------------------------------------------------- rendering
def render_methods(checklist):
    out = ["# Methods — reproducibility checklist", ""]
    out.append("> Generated by `method-repro` from the material bundle `%s`. "
               "Values are copied from the sources named in brackets; a missing item is a TODO "
               "with a question, never a guess." % checklist["materials_dir"])
    out.append("")

    titles = {"materials": "1. Materials and data", "instrument": "2. Hardware",
              "software": "3. Software", "statistics": "4. Statistical analysis",
              "ethics": "5. Ethics and data availability"}
    for entry in checklist["categories"]:
        out.append("## %s" % titles[entry["id"]])
        out.append("")
        if entry["status"] == "found":
            out.append("%s — %s [%s]" % (entry["label"], entry["value"], ", ".join(entry["sources"])))
        else:
            todo = next(t for t in checklist["todos"] if t["where"] == "categories[%s]" % entry["id"])
            out.append("TODO(categories[%s]): %s 未在材料中给出 — %s"
                       % (entry["id"], entry["label"], todo["question"]))
        out.append("")

    out.append("## 6. Run parameters")
    out.append("")
    out.append("| parameter | value | source |")
    out.append("|---|---|---|")
    for key, info in sorted(checklist["parameters"].items()):
        if info["conflict"]:
            values = [c for c in checklist["conflicts"] if c["key"] == key][0]["values"]
            value = " — ".join("%s(%s)" % (v["value"], ", ".join(v["sources"])) for v in values)
            out.append("| %s | CONFLICT: %s | %s |" % (key, value, ", ".join(info["sources"])))
        else:
            out.append("| %s | %s | %s |" % (key, info["value"], ", ".join(info["sources"])))
    out.append("")

    out.append("## 7. Checklist status")
    out.append("")
    out.append("| category | status | evidence |")
    out.append("|---|---|---|")
    for entry in checklist["categories"]:
        out.append("| %s | %s | %s |" % (entry["label"], entry["status"],
                                          ", ".join(entry["sources"]) or "—"))
    out.append("")
    out.append("coverage: **%s** (%d/%d categories found); conflicts: %d; todos: %d"
               % (checklist["coverage"]["categories"], checklist["coverage"]["fields_found"],
                  checklist["coverage"]["fields_total"], len(checklist["conflicts"]),
                  len(checklist["todos"])))
    out.append("")
    if checklist["todos"] or checklist["conflicts"]:
        out.append("## 8. TODO before submission")
        out.append("")
        for t in checklist["todos"]:
            out.append("- TODO(%s): %s" % (t["where"], t["question"]))
        for c in checklist["conflicts"]:
            out.append("- TODO(parameters[%s]): 冲突 — %s；%s" % (c["key"], c["detail"], c["question"]))
        out.append("")
    return "\n".join(out)


def write_outputs(checklist, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = checklist["materials_dir"] or "materials"
    atomic_write_text(out / ("checklist_%s.json" % name),
                      json.dumps(checklist, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    atomic_write_text(out / ("methods_%s.md" % name), render_methods(checklist))
    return name


def run(materials_dir, out_dir, strict=False, deadline=None):
    check_materials_dir(materials_dir)
    if deadline is not None:
        deadline.check()
    checklist = build_checklist(materials_dir, deadline)
    write_outputs(checklist, out_dir)
    checklist["_name"] = checklist["materials_dir"] or "materials"
    return checklist


def brief_payload(payload, started):
    """The one-line `--brief` summary: enough for an agent, no full JSON read."""
    counts = payload["counts"]
    return {
        "case_id": Path(payload["materials"]).name or "materials",
        "status": payload["status"],
        "counts": counts,
        "missing": counts["categories_total"] - counts["categories_found"],
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
    }


# ------------------------------------------------------------------ scaffold
# The empty draft an agent fills *before* it runs the skill: every field of the
# real --json payload, at the right type, plus one `_todo` string per field the
# agent must fill from the material. Read-only, no network, byte-deterministic.
CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
CONTRACT_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required", "keys", "names")

SCAFFOLD_GENERIC_HINT = ("该字段不在 method-repro 的 payload 里：照 case.json 的 "
                         "output_contract 原样填，材料里没有就留空并写进 missing_fields")


def scaffold_shape():
    """(name, empty value, hint, must_fill) for every top-level payload field."""
    return [
        ("skill", SKILL, "", False),
        ("version", VERSION, "", False),
        ("materials", "", "材料目录名或 case.json 的 input（单行，不写绝对路径）", True),
        ("status", "", "ok（五类全找到且无冲突）/ findings（有缺口或冲突）/ gate（--strict 被拦截）", True),
        ("strict", False, "", False),
        ("exit_code", 0, "", False),
        ("coverage", {"categories": 0.0, "fields_found": 0, "fields_total": 0},
         "五类要素命中率：fields_found / fields_total；categories 是 0–1 的小数", True),
        ("counts", {"files": 0, "categories_found": 0, "categories_total": 0,
                    "conflicts": 0, "todos": 0, "parameters": 0},
         "六个计数必须与 files/categories/parameters/conflicts/todos 的实际长度一致", True),
        ("files", [], "每个材料文件一行 {path, bytes, lines, sha256}", True),
        ("categories", [], "五类要素各一行 {id, status(found|missing), value, sources[]}", True),
        ("parameters", {}, "{参数名: {value, sources[], conflict}}，来源写 文件:行", True),
        ("conflicts", [], "同一个键两处取值不同才记 {key, values[], detail, question}，不要替人裁决", True),
        ("todos", [], "缺项 {code, category, where, question}，question 是给人回答的追问", True),
        ("evaluator", None, "材料写明的评估人/评估设置对象；材料没说就写 null，不要编造", True),
        ("input_sha256", "", "材料目录的 sha256，照抄 --json payload，不要自己重算", True),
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


# --------------------------------------------------------------------- review
REVIEW_DIMS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")


def review_rows(payload):
    """Five read-only rows over a real payload: (dimension, passed, measured detail)."""
    counts = payload["counts"]
    cats = payload["categories"]
    found = [c for c in cats if c["status"] == "found"]
    miss = [c for c in cats if c["status"] == "missing"]
    params = payload["parameters"]
    with_source = [k for k, v in params.items() if v.get("sources")]
    todos = [t for t in (payload.get("todos") or [])]
    return [
        ("完成度", counts["files"] >= 1 and counts["categories_found"] == counts["categories_total"],
         "files=%d categories=%d/%d"
         % (counts["files"], counts["categories_found"], counts["categories_total"])),
        ("正确性", payload["coverage"]["categories"] >= 1.0 and counts["conflicts"] == 0,
         "coverage=%.2f conflicts=%d" % (payload["coverage"]["categories"], counts["conflicts"])),
        ("完整性", len(miss) == len([t for t in todos
                                    if str(t.get("where", "")).startswith("categories[")]),
         "found=%d missing=%d todos=%d" % (len(found), len(miss), len(todos))),
        ("可核验性", bool(payload.get("input_sha256")) and len(with_source) == len(params),
         "parameters=%d with_source=%d sha256=%d"
         % (len(params), len(with_source), len(payload.get("input_sha256") or ""))),
        ("可靠体验", payload["status"] == "ok" and payload["exit_code"] == 0,
         "status=%s exit=%d" % (payload["status"], payload["exit_code"])),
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


# ------------------------------------------------------------------- self-test
def _selftest():
    passed = [0]
    failures = []

    def check(cond, msg):
        if cond:
            passed[0] += 1
        else:
            failures.append(msg)

    fixture = HERE / "materials"
    gold = json.loads((HERE / "gold.json").read_text(encoding="utf-8"))
    expect = gold["expectations"]

    built = {}
    for cid in sorted(expect):
        cl = build_checklist(fixture / cid)
        built[cid] = cl
        exp = expect[cid]
        check(cl["coverage"]["categories"] == exp["coverage"], "%s coverage" % cid)
        found = [c["id"] for c in cl["categories"] if c["status"] == "found"]
        missing = [c["id"] for c in cl["categories"] if c["status"] == "missing"]
        check(found == exp["found"], "%s found %s != %s" % (cid, found, exp["found"]))
        check(missing == exp["missing"], "%s missing %s != %s" % (cid, missing, exp["missing"]))
        check(len(cl["todos"]) == exp["todos"], "%s todos %d" % (cid, len(cl["todos"])))
        check([{"key": c["key"], "values": [v["value"] for v in c["values"]]}
               for c in cl["conflicts"]] == exp["conflicts"], "%s conflicts" % cid)
        for key, want in exp["parameters"].items():
            info = cl["parameters"].get(key)
            check(info is not None and info["value"] == want,
                  "%s parameter %s" % (cid, key))
        check(exit_code_for(cl, False) == (0 if not has_findings(cl) else 1),
              "%s default exit" % cid)
        check(exit_code_for(cl, True) == exp["strict_exit"], "%s strict exit" % cid)
        check(cl["input_sha256"] and len(cl["input_sha256"]) == 64, "%s input sha" % cid)

    # determinism: same material twice -> same rendered bytes
    tmp = Path(tempfile.mkdtemp(prefix="mr-selftest-"))
    try:
        a, b = tmp / "a", tmp / "b"
        run(fixture / "case_full", a)
        run(fixture / "case_full", b)
        check((a / "methods_case_full.md").read_bytes() == (b / "methods_case_full.md").read_bytes(),
              "methods md is not deterministic")
        check((a / "checklist_case_full.json").read_bytes()
              == (b / "checklist_case_full.json").read_bytes(), "checklist json is not deterministic")

        # GBK / BOM / CRLF copies of case_full must give the same payload
        base = built["case_full"]
        payload_base = json.dumps(json_payload(base, False, exit_code_for(base)),
                                  ensure_ascii=False, sort_keys=True)

        def copy_case(dst, transform):
            dst.mkdir(parents=True, exist_ok=True)
            for p in (fixture / "case_full").iterdir():
                raw = p.read_bytes()
                (dst / p.name).write_bytes(transform(raw))

        gbk = tmp / "gbk" / "case_full"
        copy_case(gbk, lambda raw: raw.decode("utf-8").encode("gbk"))
        cl_gbk = build_checklist(gbk)
        check(json.dumps(json_payload(cl_gbk, False, exit_code_for(cl_gbk)),
                         ensure_ascii=False, sort_keys=True) == payload_base, "GBK payload differs")
        bom = tmp / "bom" / "case_full"
        copy_case(bom, lambda raw: b"\xef\xbb\xbf" + raw)
        cl_bom = build_checklist(bom)
        check(json.dumps(json_payload(cl_bom, False, exit_code_for(cl_bom)),
                         ensure_ascii=False, sort_keys=True) == payload_base, "BOM payload differs")
        crlf = tmp / "crlf" / "case_full"
        copy_case(crlf, lambda raw: raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        cl_crlf = build_checklist(crlf)
        check(json.dumps(json_payload(cl_crlf, False, exit_code_for(cl_crlf)),
                         ensure_ascii=False, sort_keys=True) == payload_base, "CRLF payload differs")

        # guards
        def expect_error(code, fn):
            try:
                fn()
            except CliError as exc:
                check(exc.code == code, "wanted %s, got %s" % (code, exc.code))
            else:
                check(False, "expected %s, nothing raised" % code)

        expect_error("missing_input", lambda: check_materials_dir(tmp / "nope"))
        expect_error("wrong_path_type", lambda: check_materials_dir(fixture / "case_full" / "protocol.md"))
        empty_dir = tmp / "empty_dir"
        empty_dir.mkdir()
        expect_error("empty_input", lambda: check_materials_dir(empty_dir))
        empty_file = tmp / "empty.md"
        empty_file.write_bytes(b"")
        expect_error("empty_input", lambda: read_text(empty_file))
        big = tmp / "big.md"
        with open(big, "wb") as fh:
            fh.truncate(MAX_BYTES + 1)
        expect_error("input_too_large", lambda: read_text(big))
        undecodable = tmp / "undecodable.md"
        undecodable.write_bytes(b"\xff\xff\xff\xff")
        expect_error("undecodable_input", lambda: read_text(undecodable))
        lone = tmp / "lonely"
        lone.mkdir()
        (lone / "x.bin").write_bytes(b"binary")
        expect_error("empty_input", lambda: check_materials_dir(lone))

        # --json payloads are stable and sortable
        p1 = json_payload(built["case_full"], False, exit_code_for(built["case_full"]))
        p2 = json_payload(built["case_full"], False, exit_code_for(built["case_full"]))
        check(json.dumps(p1, ensure_ascii=False, sort_keys=True)
              == json.dumps(p2, ensure_ascii=False, sort_keys=True), "json payload unstable")
        text1 = json.dumps(p1, ensure_ascii=False, indent=1, sort_keys=True)
        pairs = json.loads(text1, object_pairs_hook=lambda kv: kv)
        check([k for k, _ in pairs] == sorted(k for k, _ in pairs),
              "top-level keys are not sorted on dump")
        check("elapsed" not in text1 and "timestamp" not in text1,
              "payload carries a timestamp")

        # --timeout: a big bundle on a tiny budget stops with one E_TIMEOUT line
        bigmat = tmp / "bigmat"
        bigmat.mkdir()
        (bigmat / "protocol.md").write_text(
            "# protocol\n" + "the dataset has 10 samples. " * 40000, encoding="utf-8")
        (bigmat / "params.cfg").write_text("lr = 0.1\n" * 24000, encoding="utf-8")
        (bigmat / "run.log").write_text("epoch 1 loss 0.5\n" * 24000, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            rc = main(["--in", str(bigmat), "--out", str(tmp / "bigout"),
                       "--timeout", "0.001", "--quiet"])
        check(rc == 2, "timeout exit %s" % rc)
        check(err.getvalue().strip() == "error: E_TIMEOUT: exceeded 0.001s",
              "timeout stderr %r" % err.getvalue())
        check(not (tmp / "bigout").exists(), "timeout still wrote outputs")

        # --timeout 0 disables the guard, and --validate accepts the payload
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            rc = main(["--in", str(fixture / "case_full"), "--out", str(tmp / "t0"),
                       "--timeout", "0", "--json", str(tmp / "t0.json"), "--validate", "--quiet"])
        check(rc == 0 and "E_TIMEOUT" not in err.getvalue(), "timeout 0 exit %s" % rc)
        validated = json.loads((tmp / "t0.json").read_text(encoding="utf-8"))
        try:
            validate_payload(validated)
            check(True, "")
        except CliError as exc:
            check(False, "payload invalid: %s" % exc)
        doctored = dict(validated)
        doctored["status"] = "definitely-not-ok"
        try:
            validate_payload(doctored)
            check(False, "doctored payload accepted")
        except CliError as exc:
            check(exc.code == "E_SCHEMA", "doctored code %s" % exc.code)

        # atomic writes land whole and leave no .tmp sibling behind
        atomic_write_text(tmp / "atomic" / "x.json", '{"a": 1}\n')
        check((tmp / "atomic" / "x.json").read_text(encoding="utf-8") == '{"a": 1}\n'
              and not list((tmp / "atomic").glob(".*.tmp")), "atomic write")

        # --brief: exactly one parseable JSON line, with the compact fields
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            rc = main(["--in", str(fixture / "case_full"), "--out", str(tmp / "brief"),
                       "--json", str(tmp / "brief" / "result.json"), "--brief", "--quiet"])
        lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
        check(rc == 0 and len(lines) == 1, "--brief printed %d lines (rc %s)" % (len(lines), rc))
        try:
            brief = json.loads(lines[0]) if lines else {}
        except ValueError:
            brief = {}
        check(brief.get("case_id") == "case_full", "--brief case_id %r" % brief.get("case_id"))
        check(brief.get("status") == "ok", "--brief status %r" % brief.get("status"))
        check(isinstance(brief.get("counts"), dict)
              and brief["counts"].get("categories_total") == 5
              and brief.get("missing") == 0, "--brief counts/missing %r" % (brief,))
        check(isinstance(brief.get("elapsed_ms"), (int, float)) and brief["elapsed_ms"] >= 0,
              "--brief elapsed_ms %r" % brief.get("elapsed_ms"))

        # --scaffold: empty skeleton + _todo, byte-identical, contract mode, needs --out
        sfail = []
        sc1 = tmp / "sc_draft.json"
        sc2 = tmp / "sc_draft2.json"
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            rc = main(["--scaffold", "--out", str(sc1)])
        sc_lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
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
        if "%s (fields=%d todo=%d)" % (str(sc1), len(shape_names), len(todo)) not in sc_lines[0]:
            sfail.append("scaffold line %r" % (sc_lines[0],))
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            main(["--scaffold", "--out", str(sc2)])
        if sc1.read_bytes() != sc2.read_bytes():
            sfail.append("two --scaffold runs differ")
        sc_case = tmp / "sc_case.json"
        sc_case.write_text(json.dumps({"case_id": "c", "output_contract": {
            "fields": ["status", "coverage", "counts"]}}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            rc = main(["--scaffold", "--case", str(sc_case), "--out", str(tmp / "sc3.json")])
        try:
            c3 = json.loads((tmp / "sc3.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            c3 = {}
        if rc != 0 or sorted(k for k in c3 if k != "_todo") != ["counts", "coverage", "status"]:
            sfail.append("contract scaffold %r (rc %s)" % (sorted(c3), rc))
        if "fields=3 todo=3" not in out.getvalue():
            sfail.append("contract scaffold line %r" % (out.getvalue(),))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            rc = main(["--scaffold"])
        if rc != 2 or "--scaffold needs an explicit --out" not in err.getvalue():
            sfail.append("bare --scaffold rc=%s stderr=%r" % (rc, err.getvalue()))
        check(not sfail, "scaffold: " + " | ".join(sfail))

        # --review: read-only five-dimension block on the packaged clean fixture
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rrc = main(["--review"])
        rtext = out.getvalue()
        check(rrc == 0 and "review: 5/5 PASS" in rtext
              and all(dim in rtext for dim in REVIEW_DIMS),
              "--review rc=%s output=%r" % (rrc, rtext[-120:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    return passed[0], passed[0] + len(failures), failures


# --------------------------------------------------------------------- argv
USAGE_EXAMPLES = """EXAMPLES:
  python3 data/repro.py --in data/materials/case_full --out out --json out/result.json
  python3 data/repro.py --materials case_partial --out-dir out --strict   # gate: exit 2
  python3 data/repro.py --self-test                                      # SELF-TEST OK <n>/<n>
  python3 data/repro.py --scaffold --out draft.json                      # scaffold: draft.json (fields=15 todo=11)
"""


def _parser():
    ap = _Parser(
        description="Extract a reproducibility checklist from experiment material "
                    "(%s %s)." % (SKILL, VERSION),
        epilog=USAGE_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--in", "--materials", dest="materials", default=None,
                    help="directory with protocol.md / params.cfg / run.log")
    ap.add_argument("--out", "--out-dir", dest="out", default=str(HERE / "out"),
                    help="output directory (default: data/out)")
    ap.add_argument("--json", dest="json_path", default="",
                    help="also write the machine-readable result to this path")
    ap.add_argument("--strict", action="store_true",
                    help="exit 2 when a category is missing or a value conflicts")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                    help="wall-clock budget for the run; 0 disables it (default: 120)")
    ap.add_argument("--validate", action="store_true",
                    help="re-validate the --json payload against schema/result.schema.json")
    ap.add_argument("--self-test", action="store_true", help="run the packaged fixtures in-process")
    ap.add_argument("--version", action="version", version="%s %s" % (SKILL, VERSION))
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--brief", action="store_true",
                    help="print one compact JSON summary line (case_id/status/counts/missing/elapsed_ms)")
    ap.add_argument("--review", action="store_true",
                    help="print a read-only five-dimension self-assessment "
                         "(完成度/正确性/完整性/可核验性/可靠体验); with no --in it uses "
                         "the packaged clean fixture and writes nothing")
    ap.add_argument("--scaffold", action="store_true",
                    help="write an empty skeleton with every payload field plus a _todo list, "
                         "then print one `scaffold: <path> (fields=N todo=M)` line; "
                         "needs an explicit --out FILE (read-only, no network)")
    ap.add_argument("--case", dest="case_path", default=None,
                    help="with --scaffold: read the output_contract field names from this case.json")
    return ap


def _write_json(payload, path):
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n")


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    given_out = any(a in ("--out", "--out-dir") or a.startswith("--out=")
                    or a.startswith("--out-dir=") for a in raw)
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    except CliError as exc:
        print("error: %s: %s" % (exc.code, exc), file=sys.stderr)
        return 2

    started = time.perf_counter()
    try:
        if args.self_test:
            ok, total, failures = _selftest()
            if failures:
                for f in failures[:10]:
                    print("  - %s" % f, file=sys.stderr)
                print("SELF-TEST FAIL %d/%d" % (ok, total))
                return 1
            print("SELF-TEST OK %d/%d" % (ok, total))
            return 0
        if args.scaffold:
            if not given_out:
                raise CliError("usage_error",
                               "--scaffold needs an explicit --out FILE (e.g. --out draft.json)")
            return scaffold_write(args.out, args.case_path)
        if args.review and not args.materials:
            checklist = build_checklist(HERE / "materials" / "case_full")
            rcode = exit_code_for(checklist, args.strict)
            print_review(json_payload(checklist, args.strict, rcode))
            return rcode
        if not args.materials:
            raise CliError("usage_error", "the following arguments are required: --in/--materials")
        deadline = Deadline(args.timeout, started)
        check_materials_dir(args.materials)
        deadline.check()
        checklist = build_checklist(args.materials, deadline)
        code = exit_code_for(checklist, args.strict)
        payload = json_payload(checklist, args.strict, code)
        if args.validate:
            validate_payload(payload)
        write_outputs(checklist, args.out)
        checklist["_name"] = checklist["materials_dir"] or "materials"
        if args.json_path:
            _write_json(payload, args.json_path)
        if not args.quiet:
            if args.validate:
                print("schema: ok (%s)" % SCHEMA_PATH.name)
            print("%s: coverage=%s (%d/%d) conflicts=%d todos=%d"
                  % (checklist["_name"], checklist["coverage"]["categories"],
                     checklist["coverage"]["fields_found"], checklist["coverage"]["fields_total"],
                     len(checklist["conflicts"]), len(checklist["todos"])))
            for entry in checklist["categories"]:
                print("  %-12s %-8s %s" % (entry["id"], entry["status"], entry["value"] or ""))
            for c in checklist["conflicts"]:
                print("  conflict %-14s %s" % (c["key"], c["detail"]))
            for t in checklist["todos"]:
                print("  todo %-22s %s" % (t["where"], t["question"]))
        if args.brief:
            print(json.dumps(brief_payload(payload, started), ensure_ascii=False, sort_keys=True))
        else:
            print("elapsed_ms=%.1f" % ((time.perf_counter() - started) * 1000.0))
        if args.review:
            print_review(payload)
        return code
    except CliError as exc:
        print("error: %s: %s" % (exc.code, exc), file=sys.stderr)
        return 2
    except Exception as exc:  # pragma: no cover - defensive, never a traceback
        print("error: internal_error: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
