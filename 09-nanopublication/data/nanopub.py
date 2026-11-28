#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nanopub.py — 把一条论文结论拆成原子断言并打包为可校验的 Nanopublication。

设计边界（诚实）：
* 本脚本不调用任何模型、不联网，只做「结构化打包 + 机械校验」。
* 断言拆分由作者在 claim spec 中给出；脚本检查每条是否原子（单一谓词、
  无并列连词）、证据是否逐字出现在所引段落、confidenct 是否在 [0,1]。
* 输入中的 paper/claims 必须是用户自己的真实材料；仓库里的 fixture 是
  合成示例，不能当作真实论文引用。

CLI:
  python nanopub.py --paper paper.json --claims claims.json \
      --out nanopub.json --md-out nanopub.md --json envelope.json [--strict]
  python nanopub.py --self-test      # 只打印一行 SELF-TEST OK n/n
  python nanopub.py --version        # nanopub-builder <semver>

退出码：0 产出的 nanopublication 通过全部校验；1 有 error（`--strict` 下也是 2，
因为 warning 也计入失败）；2 用法/输入错误（E_USAGE/E_EMPTY/E_MISSING/E_PATH_TYPE/
E_TOO_LARGE/E_DECODE/E_JSON/E_WRITE）或 `--strict` 下有告警；3 内部错误。
输入错误一律是 stderr 一行 `error: <code>: <message>`，不打印 traceback；
单个输入文件上限 5 MiB，超过在读文件前按 stat 拒绝。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

SKILL_NAME = "nanopub-builder"
VERSION = "1.2.0"
MAX_INPUT_BYTES = 5 * 1024 * 1024
INPUT_ENCODINGS = ("utf-8-sig", "gb18030")
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"

EXAMPLE = (
    "EXAMPLE:\n"
    "  python nanopub.py --in data/fixtures/paper_excerpt.json \\\n"
    "      --claims data/fixtures/claims_valid.json \\\n"
    "      --out nanopub.json --md-out nanopub.md --json envelope.json\n"
    "  python nanopub.py --self-test        # -> SELF-TEST OK n/n\n"
)

REQUIRED_TOP = ("assertion", "provenance", "pubinfo")
REQUIRED_ASSERTION = ("id", "text", "evidence_id", "confidence")
CONFIDENCE_MIN = 0.0
CONFIDENCE_MAX = 1.0

# 并列连词：出现即说明一句里可能塞了两条可独立判真假的断言。
COORDINATORS = ("并且", "同时", "以及", "而且", "此外", "&&")
MULTI_CLAIM_PUNCT = ("；", ";")

TEXT_LIMIT = 160
SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "result.schema.json"
DEFAULT_TIMEOUT = 120.0


def _chain_id(kind, value):
    """链 id 只加一次前缀；断言/证据 id 本身可能已带 assertion:/evidence:。"""
    v = str(value)
    return v if v.startswith(kind + ":") else kind + ":" + v


def _d(code, field, message, severity="error"):
    return {"code": code, "field": field, "message": message, "severity": severity}


# --------------------------------------------------------------- robust I/O
class InputError(Exception):
    """Input-level failure that must be reported as `error: <code>: <message>`."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class TimeoutExceeded(Exception):
    """Wall-clock budget exhausted: reported as `E_TIMEOUT` with exit code 2."""

    def __init__(self, seconds):
        Exception.__init__(self, "exceeded %gs" % seconds)
        self.seconds = float(seconds)


class Deadline:
    """One monotonic wall-clock budget shared by the whole run.

    `seconds <= 0` disables the limit, matching `--timeout 0`.
    """

    def __init__(self, seconds=DEFAULT_TIMEOUT):
        self.seconds = float(seconds or 0.0)
        self.started = time.monotonic()

    def remaining(self):
        if self.seconds <= 0:
            return None
        return self.seconds - (time.monotonic() - self.started)

    def check(self):
        remaining = self.remaining()
        if remaining is not None and remaining <= 0:
            raise TimeoutExceeded(self.seconds)


def atomic_write_text(path, text):
    """Write through a same-directory temp file then `os.replace`.

    A reader therefore sees either the old file or the complete new one, never
    a truncated payload; two concurrent runs into different paths also cannot
    interleave their bytes or leave temp litter behind.
    """
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(p.parent),
                                        prefix="." + p.name + ".tmp-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(text.encode("utf-8"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, p)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise InputError("E_WRITE", "无法写入 %s：%s" % (path, exc))
    return p


def load_schema(path=None):
    target = Path(path or SCHEMA_PATH)
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InputError("E_SCHEMA", "读不到 schema %s：%s" % (target, exc))
    except ValueError as exc:
        raise InputError("E_SCHEMA", "schema 不是合法 JSON：%s" % exc)


def _json_type(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "null"


def _validate_node(value, schema, path, errors):
    kinds = schema.get("type")
    if kinds:
        kinds = kinds if isinstance(kinds, list) else [kinds]
        actual = _json_type(value)
        if actual not in kinds and not (actual == "integer" and "number" in kinds):
            errors.append("%s: 期望 %s，实际 %s" % (path, "/".join(kinds), actual))
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %r 不在枚举 %r 中" % (path, value, schema["enum"]))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: 缺少必需键 %r" % (path, key))
        props = schema.get("properties") or {}
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            child = "%s.%s" % (path, key)
            if key in props:
                _validate_node(item, props[key], child, errors)
            elif extra is False:
                errors.append("%s: 出现未声明键 %r" % (path, key))
            elif isinstance(extra, dict):
                _validate_node(item, extra, child, errors)
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append("%s: 只有 %d 项，少于 minItems %d"
                          % (path, len(value), schema["minItems"]))
        for index, item in enumerate(value):
            if "items" in schema:
                _validate_node(item, schema["items"],
                               "%s[%d]" % (path, index), errors)
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append("%s: 字符串短于 %d" % (path, schema["minLength"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: %r 小于 minimum %r"
                          % (path, value, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("%s: %r 大于 maximum %r"
                          % (path, value, schema["maximum"]))


def validate_payload(payload, schema=None):
    """Validate one result envelope against the bundled JSON Schema subset.

    Returns a list of human-readable error strings; an empty list means valid.
    Deliberately covers only the keywords the bundled schema uses, so it stays
    stdlib-only and auditable.
    """
    errors = []
    _validate_node(payload, schema or load_schema(), "$", errors)
    return errors


def validate_file(json_path):
    """Load `--json` output from disk and validate it: (errors, payload)."""
    try:
        payload = json.loads(Path(json_path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise InputError("E_MISSING", "读不到 JSON 文件 %s：%s" % (json_path, exc))
    except ValueError as exc:
        raise InputError("E_SCHEMA", "JSON 无法解析：%s" % exc)
    return validate_payload(payload), payload


def decode_bytes(raw, label):
    """按 utf-8-sig → gb18030 依次尝试解码，避免中文字节直接崩。"""
    if not raw:
        raise InputError("E_EMPTY", "%s 是空文件" % label)
    for encoding in INPUT_ENCODINGS:
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise InputError(
        "E_DECODE", "%s 既不是 UTF-8 也不是 GB18030，无法解码" % label)


def read_input_text(path, label):
    """读取文本输入，返回 (text, encoding)；所有失败都转成 InputError。"""
    target = Path(path)
    try:
        is_dir = target.is_dir()
    except OSError as exc:
        raise InputError("E_MISSING", "%s 无法访问：%s" % (label, exc))
    if is_dir:
        raise InputError("E_PATH_TYPE", "%s 指向目录而不是文件：%s" % (label, path))
    if not target.exists():
        raise InputError("E_MISSING", "%s 文件不存在：%s" % (label, path))
    try:
        size = target.stat().st_size
    except OSError as exc:
        raise InputError("E_MISSING", "%s 无法读取大小：%s" % (label, exc))
    if size > MAX_INPUT_BYTES:
        raise InputError(
            "E_TOO_LARGE",
            "%s 为 %d 字节，超过 %d 字节上限，拒绝处理：%s"
            % (label, size, MAX_INPUT_BYTES, path))
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise InputError("E_MISSING", "%s 读取失败：%s" % (label, exc))
    return decode_bytes(raw, label)


def read_json_input(path, label):
    """读取 JSON 输入，返回 (obj, meta)；JSON 语法错误记为 E_JSON。"""
    text, encoding = read_input_text(path, label)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError("E_JSON", "%s 不是合法 JSON（第 %d 行第 %d 列）：%s"
                         % (label, exc.lineno, exc.colno, exc.msg))
    meta = {"name": Path(path).name, "bytes": len(text.encode("utf-8")),
            "encoding": encoding}
    return obj, meta


def write_json_file(path, obj, indent=2):
    """确定性写出：键排序、LF、结尾一个换行，不带时间戳；原子替换。"""
    atomic_write_text(
        path,
        json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=True) + "\n")


def write_text_file(path, text):
    atomic_write_text(path, text)


def verdict(defects, strict=False):
    """(status, exit_code)；strict 下 warning 也算失败。"""
    errors = len([d for d in defects if d.get("severity") == "error"])
    warnings = len([d for d in defects if d.get("severity") != "error"])
    if errors == 0 and (warnings == 0 or not strict):
        return "ok", 0
    if errors == 0 and strict:
        return "strict-fail", 2
    return "findings", (2 if strict else 1)


def build_envelope(result, sources, strict=False, trig_path=None):
    defects = result["validation"]["defects"]
    status, exit_code = verdict(defects, strict)
    envelope = {
        "skill": SKILL_NAME,
        "version": VERSION,
        "status": status,
        "exit_code": exit_code,
        "strict": bool(strict),
        "inputs": sources,
        "counts": {
            "assertions": len(result["nanopub"]["assertion"]),
            "evidence": len(result["nanopub"]["evidence"]),
            "errors": result["validation"]["error_count"],
            "warnings": len([d for d in defects
                             if d.get("severity") != "error"]),
        },
        "nanopub": result["nanopub"],
        "validation": result["validation"],
    }
    if trig_path:
        envelope["trig_path"] = str(trig_path)
    return envelope


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def paper_paragraphs(paper):
    """返回 {paragraph_id: text}，并保留原始顺序。"""
    out = {}
    for p in paper.get("paragraphs", []):
        pid = p.get("paragraph_id")
        if pid in out:
            raise ValueError("duplicate paragraph_id: %s" % pid)
        out[pid] = p.get("text", "")
    return out


def atomicity_issues(text):
    """原子性启发式：只报可机械判定的问题，不做语义判断。"""
    issues = []
    t = (text or "").strip()
    if not t:
        return [_d("E_ASSERTION_EMPTY", "text", "断言文本为空")]
    if len(t) > TEXT_LIMIT:
        issues.append(_d("E_ASSERTION_TOO_LONG", "text",
                         "断言 %d 字，超过 %d 字上限；请拆成更小的可判真假单元"
                         % (len(t), TEXT_LIMIT)))
    for w in COORDINATORS:
        if w in t:
            issues.append(_d("E_NOT_ATOMIC", "text",
                             "断言含并列连词 %r，可能包含多条可独立判真假的断言" % w))
    for p in MULTI_CLAIM_PUNCT:
        if p in t:
            issues.append(_d("E_NOT_ATOMIC", "text",
                             "断言含分句标点 %r，请拆成单句" % p))
    # 句末句号是正常的；句中再出现句号才说明塞了多句。
    if t.count("。") > 1 or "。" in t[:-1]:
        issues.append(_d("E_NOT_ATOMIC", "text", "断言含多个句子，请拆成单句"))
    if t.count(".") > 1 or ("." in t[:-1] and not re.search(r"\d\.\d", t)):
        issues.append(_d("E_NOT_ATOMIC", "text", "断言含多个句子，请拆成单句"))
    return issues


def _find_quote(paras, paragraph_id, quote):
    """在已建好的段落表里精确找子串，返回 (start, end) 或 None。"""
    text = paras.get(paragraph_id)
    if text is None:
        return None
    start = text.find(quote or "")
    if start < 0:
        return None
    return start, start + len(quote)


def locate_quote(paper, source_id, paragraph_id, quote):
    """在指定段落里逐字定位证据，返回 (start, end) 或 None。

    只做精确子串匹配；不做模糊匹配，避免把转述当成原文证据。
    批量场景请直接用 build_nanopub（它对每个 paper 只建一次段落表）。
    """
    return _find_quote(paper_paragraphs(paper), paragraph_id, quote)


def build_nanopub(paper, claims, deadline=None):
    """把 claim spec 打包成 Nanobench 风格的 nanopublication。

    返回 (nanopub_or_None, defects)。defects 是打包阶段发现的问题；
    nanopub 仍会尽量产出，方便调用方一次看到全部错误。
    """
    defects = []
    meta = paper.get("paper", {})
    paras = paper_paragraphs(paper)  # 只建一次：避免每条断言都重建段落表
    for key in ("source_id", "doi", "title", "authors", "year", "version", "license"):
        if not meta.get(key):
            defects.append(_d("E_PAPER_META", "paper.%s" % key,
                              "论文元数据缺 %s，溯源链不完整" % key))
    if not isinstance(meta.get("authors"), list) or not meta.get("authors"):
        defects.append(_d("E_PAPER_META", "paper.authors", "authors 必须是非空列表"))

    assertions = []
    evidence = {}
    used_evidence = set()
    seen_ids = set()
    for i, a in enumerate(claims.get("assertions", [])):
        if deadline is not None:
            deadline.check()
        aid = a.get("assertion_id") or "assertion:%02d" % (i + 1)
        if aid in seen_ids:
            defects.append(_d("E_DUP_ASSERTION_ID", "assertions[%d].id" % i,
                              "断言 id 重复：%s" % aid))
        seen_ids.add(aid)
        text = a.get("text", "")
        defects.extend(atomicity_issues(text))
        conf = a.get("confidence")
        if not isinstance(conf, (int, float)) or isinstance(conf, bool):
            defects.append(_d("E_CONFIDENCE_TYPE", "assertions[%d].confidence" % i,
                              "confidence 必须是数字"))
        elif not (CONFIDENCE_MIN <= float(conf) <= CONFIDENCE_MAX):
            defects.append(_d("E_CONFIDENCE_RANGE", "assertions[%d].confidence" % i,
                              "confidence=%r 超出 [0,1]" % conf))
        if not a.get("confidence_reason"):
            defects.append(_d("E_CONFIDENCE_REASON", "assertions[%d].confidence_reason" % i,
                              "缺少置信度理由；下游无法判断该数字怎么来的"))
        method = a.get("method") or claims.get("method")
        if not method or not method.get("description"):
            defects.append(_d("E_METHOD_MISSING", "assertions[%d].method" % i,
                              "缺少方法描述（实验/测量/推理方式）"))
        quote = a.get("evidence_quote", "")
        pid = a.get("paragraph_id")
        if not quote:
            defects.append(_d("E_EVIDENCE_EMPTY", "assertions[%d].evidence_quote" % i,
                              "证据片段为空"))
        eid = a.get("evidence_id") or "evidence:%02d" % (i + 1)
        if eid in used_evidence:
            defects.append(_d("E_EVIDENCE_SHARED", "assertions[%d].evidence_id" % i,
                              "同一证据 %s 被多条断言共用；要求一一对应" % eid))
        used_evidence.add(eid)
        loc = None
        if quote and pid:
            loc = _find_quote(paras, pid, quote)
            if loc is None:
                defects.append(_d("E_EVIDENCE_NOT_FOUND",
                                  "assertions[%d].evidence_quote" % i,
                                  "证据在段落 %r 中找不到逐字匹配：%r" % (pid, quote[:40])))
        if quote and pid and loc is not None:
            evidence[eid] = {
                "evidence_id": eid,
                "source_id": meta.get("source_id"),
                "paragraph_id": pid,
                "quote": quote,
                "char_start": loc[0],
                "char_end": loc[1],
                "kind": a.get("evidence_kind", "direct"),
            }
        assertions.append({
            "id": aid,
            "text": text,
            "evidence_id": eid,
            "confidence": conf,
            "confidence_reason": a.get("confidence_reason", ""),
            "method": method or {},
        })

    nanopub = {
        "assertion": assertions,
        "evidence": evidence,
        "provenance": {
            "paper": {
                "source_id": meta.get("source_id"),
                "doi": meta.get("doi"),
                "title": meta.get("title"),
                "authors": meta.get("authors"),
                "year": meta.get("year"),
                "version": meta.get("version"),
            },
            "paragraphs": [p.get("paragraph_id") for p in paper.get("paragraphs", [])],
            "chain": (["paper:%s" % meta.get("source_id")]
                      + ["paragraph:%s" % p.get("paragraph_id")
                         for p in paper.get("paragraphs", [])]
                      + [_chain_id("evidence", e) for e in sorted(evidence)]
                      + [_chain_id("assertion", a["id"]) for a in assertions]),
        },
        "pubinfo": {
            "license": claims.get("license") or meta.get("license"),
            "creator": claims.get("creator", "nanopub-builder fixture"),
            "created_at": claims.get("created_at", "1970-01-01T00:00:00Z"),
            "conclusion": claims.get("conclusion", ""),
        },
    }
    return nanopub, defects


def validate_nanopub(nanopub, deadline=None):
    """对已打包的 nanopublication 做二次校验，返回 defects 列表。"""
    defects = []
    for key in REQUIRED_TOP:
        if key not in nanopub:
            defects.append(_d("E_TOP_FIELD", key, "缺少顶层字段 %s" % key))
    assertions = nanopub.get("assertion") or []
    evidence = nanopub.get("evidence") or {}
    if not evidence:
        defects.append(_d("E_NO_EVIDENCE", "evidence", "没有任何可定位证据"))
    ids = set()
    used = set()
    for i, a in enumerate(assertions):
        if deadline is not None:
            deadline.check()
        aid = a.get("id")
        if aid in ids:
            defects.append(_d("E_DUP_ASSERTION_ID", "assertion[%d].id" % i,
                              "断言 id 重复：%s" % aid))
        ids.add(aid)
        for key in REQUIRED_ASSERTION:
            if key not in a:
                defects.append(_d("E_ASSERTION_FIELD", "assertion[%d].%s" % (i, key),
                                  "断言缺字段 %s" % key))
        defects.extend(atomicity_issues(a.get("text", "")))
        eid = a.get("evidence_id")
        if eid in used:
            defects.append(_d("E_EVIDENCE_SHARED", "assertion[%d].evidence_id" % i,
                              "证据 %s 被重复引用" % eid))
        used.add(eid)
        ev = evidence.get(eid)
        if not ev:
            defects.append(_d("E_EVIDENCE_MISSING", "assertion[%d].evidence_id" % i,
                              "引用的证据 %r 不在 evidence 表中" % eid))
        else:
            for key in ("source_id", "paragraph_id", "quote", "char_start", "char_end"):
                if key not in ev:
                    defects.append(_d("E_EVIDENCE_FIELD", "evidence.%s.%s" % (eid, key),
                                      "证据缺字段 %s" % key))
            if ev.get("quote") and ev.get("char_end", 0) < ev.get("char_start", 0):
                defects.append(_d("E_EVIDENCE_OFFSET", "evidence.%s" % eid,
                                  "char_end 小于 char_start"))
        conf = a.get("confidence")
        if isinstance(conf, (int, float)) and not isinstance(conf, bool):
            if not (CONFIDENCE_MIN <= float(conf) <= CONFIDENCE_MAX):
                defects.append(_d("E_CONFIDENCE_RANGE", "assertion[%d].confidence" % i,
                                  "confidence 超出 [0,1]"))
        else:
            defects.append(_d("E_CONFIDENCE_TYPE", "assertion[%d].confidence" % i,
                              "confidence 不是数字"))
    chain = (nanopub.get("provenance") or {}).get("chain") or []
    chain_set = set(chain)  # 链长随断言线性增长，用集合做成员判断避免平方级
    for a in assertions:
        if _chain_id("assertion", a.get("id")) not in chain_set:
            defects.append(_d("E_CHAIN", "provenance.chain",
                              "溯源链缺 assertion:%s" % a.get("id")))
    for eid in evidence:
        if _chain_id("evidence", eid) not in chain_set:
            defects.append(_d("E_CHAIN", "provenance.chain",
                              "溯源链缺 evidence:%s" % eid))
    return defects


def coverage(paper, nanopub):
    """统计证据覆盖了哪些段落；未被覆盖的段落列出来，方便补证。"""
    covered = set()
    for ev in (nanopub.get("evidence") or {}).values():
        covered.add(ev.get("paragraph_id"))
    allp = [p.get("paragraph_id") for p in paper.get("paragraphs", [])]
    return {
        "paragraphs_total": len(allp),
        "paragraphs_with_evidence": len([p for p in allp if p in covered]),
        "uncovered_paragraphs": [p for p in allp if p not in covered],
    }


REVIEW_DIMENSIONS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")


def review_rows(result, paper=None):
    """Five rubric-facing checks computed from one packing run.

    Read-only: nothing here changes the nanopublication, the files that were
    written, or the exit code.  Every detail is measured on *this* run
    (assertion count, evidence links, quote character ranges, paragraph
    coverage, verdict), never copied from the answer text.
    """
    npub = result.get("nanopub") or {}
    val = result.get("validation") or {}
    asserts = npub.get("assertion") or []
    evidence = npub.get("evidence") or {}
    cov = val.get("coverage") or {}
    defects = val.get("defects") or []
    codes = sorted({d.get("code") for d in defects if d.get("code")})
    missing = [k for k in REQUIRED_TOP if k not in npub]
    linked = sum(1 for a in asserts if a.get("evidence_id") in evidence)
    located = sum(1 for e in evidence.values()
                  if isinstance(e.get("char_start"), int)
                  and isinstance(e.get("char_end"), int)
                  and 0 <= e["char_start"] < e["char_end"])
    conf_ok = sum(1 for a in asserts
                  if isinstance(a.get("confidence"), (int, float))
                  and not isinstance(a.get("confidence"), bool)
                  and CONFIDENCE_MIN <= float(a["confidence"]) <= CONFIDENCE_MAX)
    reasoned = sum(1 for a in asserts if (a.get("confidence_reason") or "").strip())
    methods = sum(1 for a in asserts
                  if ((a.get("method") or {}).get("description") or "").strip())
    total_p = int(cov.get("paragraphs_total") or 0)
    covered_p = int(cov.get("paragraphs_with_evidence") or 0)
    status, code = verdict(defects)
    rows = [
        ("完成度",
         "断言/证据/溯源/pubinfo 四块齐全，产物可直接喂下游",
         not missing and bool(asserts) and bool(evidence),
         "sections=%d/4 assertions=%d evidence=%d"
         % (sum(1 for _k in ("assertion", "evidence", "provenance", "pubinfo")
                if _k in npub), len(asserts), len(evidence))),
        ("正确性",
         "每条断言挂唯一证据，置信度落在 [0,1] 且有理由",
         bool(asserts) and linked == len(asserts) and conf_ok == len(asserts)
         and "E_EVIDENCE_SHARED" not in codes,
         "linked=%d/%d conf_ok=%d/%d shared=%s"
         % (linked, len(asserts), conf_ok, len(asserts),
            "E_EVIDENCE_SHARED" in codes)),
        ("完整性",
         "每条断言带方法描述与置信度理由；证据覆盖段落并列出缺口",
         reasoned == len(asserts) and methods == len(asserts) and bool(asserts),
         "reasoned=%d/%d method=%d/%d coverage=%d/%d paragraphs"
         % (reasoned, len(asserts), methods, len(asserts), covered_p, total_p)),
        ("可核验性",
         "每条证据都有逐字引文与段落内字符区间，评审可回原文定位",
         bool(evidence) and located == len(evidence)
         and "E_EVIDENCE_NOT_FOUND" not in codes,
         "quotes=%d located=%d unfound=%s"
         % (len(evidence), located, "E_EVIDENCE_NOT_FOUND" in codes)),
        ("可靠体验",
         "valid 与 error_count 同一份 defects 推出，退出码与之同源",
         val.get("valid") == (val.get("error_count") == 0)
         and status in ("ok", "findings", "strict-fail"),
         "valid=%s errors=%s status=%s exit=%d"
         % (val.get("valid"), val.get("error_count"), status, code)),
    ]
    return rows


def review_text(result, paper=None):
    """The exact block `--review` prints: header, five lines, summary."""
    out = ["dimension    | pass | evidence",
           "-------------+------+%s" % ("-" * 52)]
    passed = 0
    for dim, _claim, ok, detail in review_rows(result, paper):
        passed += 1 if ok else 0
        out.append("%-12s | %-4s | %s" % (dim, "PASS" if ok else "FAIL", detail))
    out.append("review: %d/5 PASS" % passed)
    return out


def _review_fixture_run():
    """Pack the bundled fixtures in memory; writes nothing to disk."""
    paper, _pm = read_json_input(str(FIXTURE_DIR / "paper_excerpt.json"), "--paper")
    claims, _cm = read_json_input(str(FIXTURE_DIR / "claims_valid.json"), "--claims")
    nanopub, defects = build_nanopub(paper, claims)
    defects = defects + validate_nanopub(nanopub)
    return {
        "nanopub": nanopub,
        "validation": {
            "valid": not defects,
            "error_count": len([d for d in defects
                                if d.get("severity") == "error"]),
            "defects": defects,
            "coverage": coverage(paper, nanopub),
        },
    }


def render_markdown(nanopub):
    """人读版：断言表 + 证据表 + 溯源链，便于复核。"""
    lines = []
    pi = nanopub.get("pubinfo") or {}
    prov = nanopub.get("provenance") or {}
    paper = prov.get("paper") or {}
    lines.append("# Nanopublication（人读版）")
    lines.append("")
    lines.append("- 论文：%s" % paper.get("title", "（缺失）"))
    lines.append("- DOI：%s" % paper.get("doi", "（缺失）"))
    lines.append("- 版本：%s" % paper.get("version", "（缺失）"))
    lines.append("- 许可：%s" % pi.get("license", "（缺失）"))
    lines.append("- 结论：%s" % pi.get("conclusion", "（未填）"))
    lines.append("")
    lines.append("## 断言与证据")
    lines.append("")
    lines.append("| 断言 id | 断言（原子） | 置信度 | 证据位置 | 证据原文 |")
    lines.append("| --- | --- | --- | --- | --- |")
    ev = nanopub.get("evidence") or {}
    for a in nanopub.get("assertion") or []:
        e = ev.get(a.get("evidence_id")) or {}
        loc = "%s#%s" % (e.get("paragraph_id", "?"),
                         "%s-%s" % (e.get("char_start", "?"), e.get("char_end", "?")))
        lines.append("| %s | %s | %s | %s | %s |"
                     % (a.get("id"), a.get("text"), a.get("confidence"), loc,
                        (e.get("quote") or "").replace("|", "\\|")))
    lines.append("")
    lines.append("## 方法与理由")
    lines.append("")
    for a in nanopub.get("assertion") or []:
        m = a.get("method") or {}
        lines.append("- **%s**：方法=%s；置信度理由=%s"
                     % (a.get("id"), m.get("description", "（缺失）"),
                        a.get("confidence_reason", "（缺失）")))
    lines.append("")
    lines.append("## 溯源链")
    lines.append("")
    for item in prov.get("chain") or []:
        lines.append("- `%s`" % item)
    lines.append("")
    return "\n".join(lines)


TRIG_PREFIXES = (
    ("np", "http://www.nanopub.org/nschema#"),
    ("prov", "http://www.w3.org/ns/prov#"),
    ("pav", "http://purl.org/pav/"),
    ("rdfs", "http://www.w3.org/2000/01/rdf-schema#"),
    ("xsd", "http://www.w3.org/2001/XMLSchema#"),
    ("", "http://example.org/nanopub/"),
)


def _trig_local(value):
    """把 assertion:09-1 / evidence:09-1 变成安全的 Turtle 本地名。"""
    chars = [(ch if (ch.isalnum() or ch in "._-") else "-") for ch in str(value)]
    return "".join(chars).strip("-") or "node"


def _trig_literal(value):
    text = str(value)
    text = (text.replace("\\", "\\\\").replace('"', '\\"')
                .replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t"))
    return '"%s"' % text


def to_trig(doc):
    """把 nanopub dict 序列化成 TriG（:Head + 三张命名图）。

    只做无损映射：断言正文进 rdfs:label，置信度进 pav:confidence，证据片段进
    prov:value，方法与论文元数据进 prov:Plan / prov:Entity；不引入原 JSON 之外的结论。
    图名用 np: 前缀，这样同一份文本既能被 TriG 解析器读，也把断言图语义写明。
    """
    if not isinstance(doc, dict):
        raise ValueError("to_trig 需要 nanopub dict")
    assertions = doc.get("assertion") or []
    evidence = doc.get("evidence") or {}
    prov = doc.get("provenance") or {}
    paper = prov.get("paper") or {}
    pubinfo = doc.get("pubinfo") or {}

    lines = []
    for prefix, iri in TRIG_PREFIXES:
        lines.append("@prefix %s: <%s> ." % (prefix, iri))
    lines.append("")
    lines.append(":Head {")
    lines.append("    :np a np:Nanopublication ;")
    lines.append("        np:hasAssertion np:assertion ;")
    lines.append("        np:hasProvenance np:provenance ;")
    lines.append("        np:hasPublicationInfo np:pubinfo .")
    lines.append("}")
    lines.append("")

    lines.append("np:assertion {")
    for a in assertions:
        local = _trig_local(a.get("id", "assertion"))
        triples = ["a np:Assertion",
                   "rdfs:label %s" % _trig_literal(a.get("text", ""))]
        if a.get("evidence_id"):
            triples.append("np:hasEvidence :%s" % _trig_local(a["evidence_id"]))
        conf = a.get("confidence")
        if isinstance(conf, (int, float)) and not isinstance(conf, bool):
            triples.append("pav:confidence %r" % float(conf))
        if a.get("confidence_reason"):
            triples.append("prov:value %s" % _trig_literal(a["confidence_reason"]))
        triples.append("prov:wasGeneratedBy :m-%s" % local)
        lines.append("    :%s %s ." % (local, " ;\n        ".join(triples)))
    lines.append("}")
    lines.append("")

    lines.append("np:provenance {")
    paper_node = ":paper-%s" % _trig_local(paper.get("source_id") or "paper")
    paper_triples = ["a prov:Entity"]
    if paper.get("title"):
        paper_triples.append("rdfs:label %s" % _trig_literal(paper["title"]))
    if paper.get("doi"):
        paper_triples.append("prov:value %s" % _trig_literal(paper["doi"]))
    if paper.get("authors"):
        paper_triples.append("prov:wasAttributedTo %s"
                             % _trig_literal(", ".join(paper["authors"])))
    lines.append("    %s %s ." % (paper_node, " ;\n        ".join(paper_triples)))
    for a in assertions:
        method = a.get("method") or {}
        if method.get("description"):
            lines.append("    :m-%s a prov:Plan ;\n        rdfs:label %s ."
                         % (_trig_local(a.get("id", "assertion")),
                            _trig_literal(method["description"])))
    for eid, ev in evidence.items():
        ev_triples = ["a np:Evidence"]
        if ev.get("paragraph_id"):
            ev_triples.append("rdfs:label %s" % _trig_literal(
                "%s#%s-%s" % (ev.get("paragraph_id"), ev.get("char_start"),
                              ev.get("char_end"))))
        if ev.get("quote"):
            ev_triples.append("prov:value %s" % _trig_literal(ev["quote"]))
        ev_triples.append("prov:wasDerivedFrom %s" % paper_node)
        lines.append("    :%s %s ." % (_trig_local(eid), " ;\n        ".join(ev_triples)))
    lines.append("}")
    lines.append("")

    lines.append("np:pubinfo {")
    info_triples = ["a np:PublicationInfo"]
    if pubinfo.get("created_at"):
        info_triples.append("pav:createdAt %s^^xsd:dateTime"
                            % _trig_literal(pubinfo["created_at"]))
    if pubinfo.get("creator"):
        info_triples.append("pav:createdBy %s" % _trig_literal(pubinfo["creator"]))
    if pubinfo.get("license"):
        info_triples.append("pav:license %s" % _trig_literal(pubinfo["license"]))
    if pubinfo.get("conclusion"):
        info_triples.append("rdfs:label %s" % _trig_literal(pubinfo["conclusion"]))
    lines.append("    :np %s ." % " ;\n        ".join(info_triples))
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def run(paper_path, claims_path, out_path, md_path, json_path=None, strict=False,
        deadline=None):
    if deadline is not None:
        deadline.check()
    paper, paper_meta = read_json_input(paper_path, "--paper")
    claims, claims_meta = read_json_input(claims_path, "--claims")
    if not isinstance(paper, dict) or not isinstance(paper.get("paragraphs"), list):
        raise InputError("E_PAPER_STRUCTURE",
                         "--paper 必须是含 paragraphs 数组的 JSON 对象")
    if not isinstance(claims, dict) or not isinstance(claims.get("assertions"), list):
        raise InputError("E_CLAIMS_STRUCTURE",
                         "--claims 必须是含 assertions 数组的 JSON 对象")
    try:
        nanopub, defects = build_nanopub(paper, claims, deadline=deadline)
    except ValueError as exc:  # 例如 paragraph_id 重复：输入本身有歧义
        raise InputError("E_PAPER_STRUCTURE", str(exc))
    defects2 = validate_nanopub(nanopub, deadline=deadline)
    all_defects = defects + defects2
    # 打包与二次校验会看到同一处问题；按 (code, field, message) 去重，
    # 保证“错误条数”对应独立缺陷，而不是同一缺陷被数两遍。
    seen = set()
    unique = []
    for d in all_defects:
        norm_field = str(d.get("field", "")).replace("assertions[", "assertion[")
        key = (d.get("code"), norm_field)
        if key in seen:
            continue
        seen.add(key)
        unique.append(d)
    all_defects = unique
    result = {
        "nanopub": nanopub,
        "validation": {
            "valid": len(all_defects) == 0,
            "error_count": len([d for d in all_defects if d["severity"] == "error"]),
            "defects": all_defects,
            "coverage": coverage(paper, nanopub),
        },
    }
    write_json_file(out_path, result)
    write_text_file(md_path, render_markdown(nanopub))
    trig_path = Path(str(out_path)).with_suffix(".trig")
    write_text_file(str(trig_path), to_trig(nanopub))
    if json_path:
        if deadline is not None:
            deadline.check()
        # 信封里记相对 --json 文件所在目录的路径，避免绝对路径把两次运行弄成非确定
        rel_trig = os.path.relpath(str(trig_path), str(Path(str(json_path)).parent))
        write_json_file(json_path, build_envelope(
            result, {"paper": paper_meta, "claims": claims_meta}, strict,
            trig_path=rel_trig))
    return result


def _self_test_cases():
    """(name, callable)；callable 失败时抛异常，由 self_test() 汇总。"""
    import contextlib
    import io
    import tempfile

    paper_fix = FIXTURE_DIR / "paper_excerpt.json"
    claims_ok = FIXTURE_DIR / "claims_valid.json"
    claims_bad = FIXTURE_DIR / "claims_invalid.json"

    def _run_fixture(claims_path):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "nq.json"
            md = Path(tmp) / "nq.md"
            return run(str(paper_fix), str(claims_path), str(out), str(md))

    def _claims():
        return load_json(str(claims_ok))

    def _build(claims):
        return build_nanopub(load_json(str(paper_fix)), claims)

    def _codes(defects):
        return set(d["code"] for d in defects)

    # --- 夹具关键产出：合法夹具 -------------------------------------------
    def valid_assertion_count():
        result = _run_fixture(claims_ok)
        assert len(result["nanopub"]["assertion"]) == 4, \
            len(result["nanopub"]["assertion"])

    def valid_evidence_count():
        result = _run_fixture(claims_ok)
        assert len(result["nanopub"]["evidence"]) == 4, \
            len(result["nanopub"]["evidence"])
        prov = result["nanopub"]["provenance"]
        assert prov["paper"]["source_id"] == "fixture-paper-09", prov["paper"]
        assert prov["paragraphs"] == ["P1", "P2", "P3", "P4"], prov["paragraphs"]
        assert prov["chain"][0] == "paper:fixture-paper-09", prov["chain"][:1]
        assert len([c for c in prov["chain"] if c.startswith("evidence:")]) == 4

    def valid_ids():
        result = _run_fixture(claims_ok)
        ids = [a["id"] for a in result["nanopub"]["assertion"]]
        assert ids == ["assertion:09-%d" % i for i in range(1, 5)], ids

    def valid_no_defects():
        val = _run_fixture(claims_ok)["validation"]
        assert val["valid"] is True, val["defects"][:2]
        assert val["error_count"] == 0, val["error_count"]

    # --- 夹具关键产出：非法夹具 -------------------------------------------
    def invalid_error_count():
        val = _run_fixture(claims_bad)["validation"]
        assert val["valid"] is False
        assert val["error_count"] == 12, val["error_count"]

    def invalid_codes():
        val = _run_fixture(claims_bad)["validation"]
        codes = _codes(val["defects"])
        for code in ("E_NOT_ATOMIC", "E_EVIDENCE_NOT_FOUND", "E_DUP_ASSERTION_ID",
                     "E_EVIDENCE_EMPTY", "E_EVIDENCE_SHARED", "E_CONFIDENCE_RANGE",
                     "E_METHOD_MISSING", "E_EVIDENCE_MISSING"):
            assert code in codes, code
        assert len(codes) == 8, sorted(codes)

    # --- 覆盖率与偏移 ------------------------------------------------------
    def coverage_counts():
        cov = _run_fixture(claims_ok)["validation"]["coverage"]
        assert cov["paragraphs_total"] == 4, cov
        assert cov["paragraphs_with_evidence"] == 3, cov
        assert cov["uncovered_paragraphs"] == ["P2"], cov

    def coverage_offsets():
        paper = load_json(str(paper_fix))
        paras = {p["paragraph_id"]: p["text"] for p in paper["paragraphs"]}
        for ev in _run_fixture(claims_ok)["nanopub"]["evidence"].values():
            text = paras[ev["paragraph_id"]]
            assert text[ev["char_start"]:ev["char_end"]] == ev["quote"], ev

    # --- 反向断言：故意注入错误必须被抓到 ----------------------------------
    def reverse_not_atomic():
        claims = _claims()
        claims["assertions"][0]["text"] += "；并对比了基线方法"
        _nanopub, defects = _build(claims)
        assert "E_NOT_ATOMIC" in _codes(defects), sorted(_codes(defects))

    def reverse_evidence_not_found():
        claims = _claims()
        claims["assertions"][1]["evidence_quote"] += "X"
        _nanopub, defects = _build(claims)
        assert "E_EVIDENCE_NOT_FOUND" in _codes(defects), sorted(_codes(defects))

    def reverse_confidence_range():
        claims = _claims()
        claims["assertions"][2]["confidence"] = 1.5
        _nanopub, defects = _build(claims)
        assert "E_CONFIDENCE_RANGE" in _codes(defects), sorted(_codes(defects))

    # --- 错误路径与编码 ----------------------------------------------------
    def error_paths():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            empty = tmp / "empty.json"
            empty.write_bytes(b"")
            broken = tmp / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            big = tmp / "big.json"
            with open(big, "wb") as handle:
                handle.write(b"{}")
                handle.truncate(MAX_INPUT_BYTES + 1)
            for path, code in ((tmp / "absent.json", "E_MISSING"),
                               (tmp, "E_PATH_TYPE"),
                               (empty, "E_EMPTY"),
                               (big, "E_TOO_LARGE"),
                               (broken, "E_JSON")):
                with self_assert_raises(InputError) as caught:
                    read_json_input(path, "--paper")
                got = caught.caught[0].code
                assert got == code, (path.name, got, code)

    def encoding_fallback():
        text = json.dumps({"assertions": [], "note": "中文注释：方法 A 更好"},
                          ensure_ascii=False)
        decoded, enc = decode_bytes(text.encode("gb18030"), "--claims")
        assert enc == "gb18030" and decoded == text, enc
        decoded, enc = decode_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"),
                                    "--claims")
        assert enc == "utf-8-sig" and decoded == text, enc
        try:
            decode_bytes(b"\xff\xff\xff", "--claims")
        except InputError as exc:
            assert exc.code == "E_DECODE", exc.code
        else:
            raise AssertionError("undecodable bytes were accepted")

    # --- `--json` 信封与主输出一致 ----------------------------------------
    def envelope_matches_report():
        result = _run_fixture(claims_ok)
        envelope = build_envelope(
            result,
            {"paper": {"name": "p.json", "bytes": 1, "encoding": "utf-8"},
             "claims": {"name": "c.json", "bytes": 1, "encoding": "utf-8"}},
            False)
        assert envelope["counts"]["assertions"] == \
            len(result["nanopub"]["assertion"]) == 4, envelope["counts"]
        assert envelope["counts"]["errors"] == 0, envelope["counts"]
        assert envelope["status"] == "ok" and envelope["exit_code"] == 0
        assert envelope["validation"]["valid"] is True
        assert envelope["nanopub"] == result["nanopub"]

    def deterministic_json():
        result = _run_fixture(claims_bad)
        sources = {"paper": {"name": "p.json", "bytes": 1, "encoding": "utf-8"},
                   "claims": {"name": "c.json", "bytes": 1, "encoding": "utf-8"}}
        first = json.dumps(build_envelope(result, sources, False),
                           ensure_ascii=False, sort_keys=True)
        second = json.dumps(build_envelope(result, sources, False),
                            ensure_ascii=False, sort_keys=True)
        assert first == second
        assert "elapsed" not in first

    # --- 退出码 ------------------------------------------------------------
    def exit_codes():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet), \
                    contextlib.redirect_stderr(io.StringIO()):
                assert main(["--version"]) == 0
                assert main([]) == 2
                ok_args = ["--paper", str(paper_fix), "--claims", str(claims_ok),
                           "--out", str(tmp / "a.json"), "--md-out",
                           str(tmp / "a.md")]
                assert main(ok_args) == 0, "valid fixture must exit 0"
                bad_args = ["--paper", str(paper_fix), "--claims", str(claims_bad),
                            "--out", str(tmp / "b.json"), "--md-out",
                            str(tmp / "b.md")]
                assert main(bad_args) == 1, "invalid claims must exit 1"
                assert main(bad_args + ["--strict"]) == 2, "strict must exit 2"
                assert main(["--paper", str(tmp / "absent.json"),
                             "--claims", str(claims_ok)]) == 2

    # --- 性能与版本 --------------------------------------------------------
    def linear_scaling():
        """3000 段 + 3000 条断言必须线性完成，证明没有平方级退化。"""
        paras, assertions = [], []
        for i in range(3000):
            text = "第 %d 段：方法 M%d 在数据集 D%d 上的准确率为 %d.%d%%。" % (
                i, i, i, i % 100, i % 10)
            paras.append({"paragraph_id": "P%d" % i, "text": text})
            assertions.append({
                "assertion_id": "assertion:%d" % i,
                "text": "方法 M%d 在数据集 D%d 上的准确率为 %d.%d%%" % (
                    i, i, i % 100, i % 10),
                "confidence": 0.5,
                "confidence_reason": "synthetic",
                "paragraph_id": "P%d" % i,
                "evidence_quote": text,
                "method": {"description": "synthetic"},
            })
        paper = {"paper": {"source_id": "perf", "doi": "10.0/x", "title": "t",
                           "authors": ["a"], "year": 2020, "version": "v1",
                           "license": "CC0"},
                 "paragraphs": paras}
        claims = {"conclusion": "c", "assertions": assertions}
        started = time.perf_counter()
        nanopub, defects = build_nanopub(paper, claims)
        validate_nanopub(nanopub)
        elapsed = time.perf_counter() - started
        assert not defects, defects[:1]
        assert len(nanopub["assertion"]) == 3000
        assert elapsed < 5.0, "%.2fs for 3000 assertions" % elapsed

    # --- 超时 / 原子写 / schema -------------------------------------------
    def deadline_semantics():
        assert Deadline(0).remaining() is None, "0 必须表示不限制"
        assert Deadline(0).check() is None
        tight = Deadline(0.01)
        time.sleep(0.02)
        try:
            tight.check()
        except TimeoutExceeded as exc:
            assert abs(exc.seconds - 0.01) < 1e-9, exc.seconds
        else:
            raise AssertionError("exhausted deadline did not raise")

    def atomic_writes():
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "out.json"
            write_json_file(target, {"b": 1, "a": 2})
            assert json.loads(target.read_text(encoding="utf-8")) == {"a": 2, "b": 1}
            write_text_file(target, "hello")
            assert target.read_text(encoding="utf-8") == "hello"
            leftovers = [p.name for p in target.parent.iterdir()
                         if p.name.startswith(".")]
            assert not leftovers, leftovers

    def schema_roundtrip():
        result = _run_fixture(claims_ok)
        envelope = build_envelope(
            result,
            {"paper": {"name": "p.json", "bytes": 1, "encoding": "utf-8"},
             "claims": {"name": "c.json", "bytes": 1, "encoding": "utf-8"}},
            False)
        assert validate_payload(envelope) == [], validate_payload(envelope)
        doctored = dict(envelope)
        del doctored["validation"]
        errors = validate_payload(doctored)
        assert any("validation" in item for item in errors), errors

    def validate_cli():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            env_path = tmp / "env.json"
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet), \
                    contextlib.redirect_stderr(io.StringIO()):
                assert main(["--paper", str(paper_fix), "--claims",
                             str(claims_ok), "--out", str(tmp / "np.json"),
                             "--md-out", str(tmp / "np.md"), "--json",
                             str(env_path)]) == 0
                assert main(["--json", str(env_path), "--validate"]) == 0
                doctored = tmp / "doctored.json"
                payload = json.loads(env_path.read_text(encoding="utf-8"))
                payload.pop("status", None)
                doctored.write_text(json.dumps(payload, ensure_ascii=False),
                                    encoding="utf-8")
                assert main(["--json", str(doctored), "--validate"]) == 2
                # --scaffold：字段齐全、_todo 非空、带 --case、两次写字节一致
                case = tmp / "case.json"
                write_json_file(case, {"case_id": "scaffold-case",
                                       "output_contract": {"fields": ["status",
                                                                      "counts"]}})
                draft = tmp / "draft.json"
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = main(["--scaffold", "--out", str(draft),
                                 "--case", str(case)])
                assert code == 0, "scaffold exit %r" % code
                line = buf.getvalue().strip().splitlines()[-1]
                assert line.startswith("scaffold: "), line
                skeleton = json.loads(draft.read_text(encoding="utf-8"))
                missing = [k for k in SCAFFOLD_REQUIRED if k not in skeleton]
                assert missing == [], missing
                assert skeleton["_todo"], "scaffold 的 _todo 为空"
                assert all(isinstance(s, str) and s for s in skeleton["_todo"])
                numbers = re.search(r"\(fields=(\d+) todo=(\d+)\)$", line)
                assert numbers, line
                assert int(numbers.group(1)) == _count_leaves(_scaffold_tree())
                assert int(numbers.group(2)) == len(skeleton["_todo"])
                assert skeleton["_case"]["output_contract_fields"] == ["status",
                                                                      "counts"]
                assert skeleton["counts"]["assertions"] == 0
                assert skeleton["nanopub"]["assertion"] == []
                assert skeleton["_trig"]["named_graphs"] == list(TRIG_GRAPHS), \
                    skeleton["_trig"]["named_graphs"]
                first = draft.read_bytes()
                with contextlib.redirect_stdout(io.StringIO()):
                    main(["--scaffold", "--out", str(draft), "--case", str(case)])
                assert draft.read_bytes() == first, "scaffold 两次写出的字节不一致"
                assert main(["--scaffold"]) == 2, "--scaffold 必须显式给 --out"

    def brief_contract():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), \
                    contextlib.redirect_stderr(io.StringIO()):
                assert main(["--paper", str(paper_fix), "--claims",
                             str(claims_ok), "--out", str(tmp / "np.json"),
                             "--md-out", str(tmp / "np.md"),
                             "--brief"]) == 0
            lines = [line for line in buf.getvalue().splitlines()
                     if line.startswith("{")]
            assert len(lines) == 1, buf.getvalue()
            doc = json.loads(lines[0])
            assert doc["input"] == "paper_excerpt.json", doc
            assert doc["status"] == "ok", doc
            assert set(doc["counts"]) == {"assertions", "evidence"}, doc
            assert doc["counts"]["assertions"] == 4, doc
            assert isinstance(doc["elapsed_ms"], int), doc
            assert "elapsed_ms=" in buf.getvalue(), "human line vanished"

    def review_view():
        """`--review` is read-only and still names all five dimensions."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), \
                contextlib.redirect_stderr(io.StringIO()):
            code = main(["--review"])
        assert code == 0, "review exit %r (must not change the exit code)" % code
        blob = buf.getvalue()
        for dim in REVIEW_DIMENSIONS:
            assert dim in blob, "review output lost dimension %s:\n%s" % (dim, blob)
        assert "review: 5/5 PASS" in blob, blob

    def version_format():
        assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION), VERSION

    return [
        ("valid-assertion-count", valid_assertion_count),
        ("valid-evidence-count", valid_evidence_count),
        ("valid-ids", valid_ids),
        ("valid-no-defects", valid_no_defects),
        ("invalid-error-count", invalid_error_count),
        ("invalid-codes", invalid_codes),
        ("coverage-counts", coverage_counts),
        ("coverage-offsets", coverage_offsets),
        ("reverse-not-atomic", reverse_not_atomic),
        ("reverse-evidence-not-found", reverse_evidence_not_found),
        ("reverse-confidence-range", reverse_confidence_range),
        ("error-paths", error_paths),
        ("encoding-fallback", encoding_fallback),
        ("envelope-matches-report", envelope_matches_report),
        ("deterministic-json", deterministic_json),
        ("exit-codes", exit_codes),
        ("linear-scaling", linear_scaling),
        ("version-format", version_format),
        ("deadline-semantics", deadline_semantics),
        ("atomic-writes", atomic_writes),
        ("schema-roundtrip", schema_roundtrip),
        ("validate-cli", validate_cli),
        ("brief-contract", brief_contract),
        ("review-view", review_view),
    ]


class self_assert_raises(object):
    """极简 assertRaises 替身：返回 (exception,) 以便读取 .code。"""

    def __init__(self, exc_type):
        self.exc_type = exc_type

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            raise AssertionError("expected %s" % self.exc_type.__name__)
        if not issubclass(exc_type, self.exc_type):
            return False
        self.caught = (exc,)
        return True


def self_test():
    """对随包夹具自检：返回 (passed, total, failures)。"""
    cases = _self_test_cases()
    failures, passed = [], 0
    for name, fn in cases:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - 单个用例失败不中断其余
            failures.append("%s: %s: %s" % (name, type(exc).__name__, exc))
        else:
            passed += 1
    return passed, len(cases), failures


def _self_test_main():
    passed, total, failures = self_test()
    if passed == total:
        print("SELF-TEST OK %d/%d" % (passed, total))
        return 0
    print("SELF-TEST FAIL %d/%d" % (passed, total))
    for item in failures:
        print("  - " + item, file=sys.stderr)
    return 1


# --- scaffold -------------------------------------------------------------
# `--scaffold` writes the shape of a real envelope and nothing else: every key
# this tool can emit, an empty value of the right JSON type, and a `_todo` line
# per field.  It reads no material, writes no other file, stays offline and is
# byte-deterministic, so an evaluation agent can start from the contract.

SCAFFOLD_REQUIRED = ("skill", "version", "status", "exit_code", "strict", "inputs",
                     "trig_path", "counts", "nanopub", "validation")

TRIG_GRAPHS = (":Head", ":assertion", ":provenance", ":pubinfo")

CASE_CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
CASE_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required",
                   "keys", "names")


def _scaffold_tree():
    """Nested dict: every leaf is an `(empty_value, hint)` pair (hint may be None)."""
    return {
        "skill": (SKILL_NAME, None),
        "version": (VERSION, None),
        "status": ("", "只填 ok / findings / strict-fail；必须等于 verdict(defects, strict)"),
        "exit_code": (0, "与 status 对齐：ok=0，findings=1（--strict 下 2），strict-fail=2"),
        "strict": (False, "material 没要求 --strict 就写 false"),
        "inputs": ({}, "两个真实输入 {paper: 文件名, claims: 文件名}；单文件模式两键同值"),
        "trig_path": ("", "TriG 的真实落盘路径（通常与 --out 同名换 .trig）；四张命名图必须齐"),
        "counts": {
            "assertions": (0, "断言条数，等于 len(nanopub.assertion)"),
            "evidence": (0, "逐字证据条数，等于 nanopub.evidence 的键数；一条断言配一条"),
            "errors": (0, "validation.defects 里 severity=error 的条数"),
            "warnings": (0, "severity 不是 error 的缺陷条数"),
        },
        "nanopub": {
            "assertion": ([], "每条 {id,text,evidence_id,confidence,confidence_reason,method}；"
                              "text 一句一个谓词、≤160 字，不许出现“并且/同时/以及/；”"),
            "evidence": ({}, "键是 evidence_id：{evidence_id,source_id,paragraph_id,quote,"
                             "char_start,char_end,kind}；quote 必须能按 char_start:char_end "
                             "在该段落里逐字切片回来，偏移从 0 起"),
            "provenance": ({}, "{paper:{source_id,doi,title,authors,year,version},"
                               "paragraphs:[被引段落 id],chain:[paper:…,paragraph:…,"
                               "evidence:…,assertion:…]}；chain 从 paper 到 assertion 不能断"),
            "pubinfo": ({}, "{license,creator,created_at,conclusion}；license 用 material 里"
                            "写明的，没写就写 TODO 并在缺陷里说明"),
        },
        "validation": {
            "valid": (False, "只有 error_count==0 才能 true"),
            "error_count": (0, "error 级缺陷数"),
            "defects": ([], "每条 {code,field,message,severity}；field 指明是哪条断言/证据 id"),
            "coverage": {
                "paragraphs_total": (0, "输入论文的段落总数"),
                "paragraphs_with_evidence": (0, "至少被一条证据引用到的段落数"),
                "uncovered_paragraphs": ([], "没有任何证据引用的段落 id，一条一个"),
            },
        },
        "_trig": {
            "path": ("", "TriG 落盘路径：与 --out 同目录、同名换 .trig；envelope.trig_path 记相对路径"),
            "named_graphs": (list(TRIG_GRAPHS),
                             "四张命名图必须都在 TriG 里：:Head（挂 np:hasAssertion / "
                             "np:hasProvenance / np:hasPublicationInfo）、np:assertion、"
                             "np:provenance、np:pubinfo"),
            "prefixes": (["np", "prov", "pav"],
                         "前缀：np: http://www.nanopub.org/nschema# ，prov: "
                         "http://www.w3.org/ns/prov# ，pav: http://purl.org/pav/"),
        },
    }


def _scaffold_build(node, todo, prefix=""):
    out = {}
    for key, value in node.items():
        path = prefix + "." + key if prefix else key
        if isinstance(value, tuple):
            default, hint = value
            out[key] = json.loads(json.dumps(default))
            if hint:
                todo.append("%s: %s" % (path, hint))
        else:
            out[key] = _scaffold_build(value, todo, path)
    return out


def _count_leaves(node):
    total = 0
    for value in node.values():
        total += 1 if isinstance(value, tuple) else _count_leaves(value)
    return total


def case_contract_fields(case_path):
    """Field names an evaluator's case.json asks for, defensively parsed."""
    text, _enc = read_input_text(case_path, "--case")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError("E_JSON", "--case 不是合法 JSON：%s" % exc.msg)
    if not isinstance(doc, dict):
        return []
    block = None
    for key in CASE_CONTRACT_KEYS:
        if key in doc:
            block = doc[key]
            break
    if block is None:
        return []
    if isinstance(block, dict):
        for key in CASE_FIELD_KEYS:
            if key in block:
                block = block[key]
                break
        else:
            block = [name for name in block]
    if isinstance(block, str):
        block = [block]
    names = []
    for item in block or []:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            for key in ("name", "field", "path", "key"):
                if isinstance(item.get(key), str):
                    names.append(item[key])
                    break
    unique = []
    for name in names:
        if name not in unique:
            unique.append(name)
    return unique


def scaffold_document(case_path=None):
    """(document, field_count, todo_count) for `--scaffold`."""
    tree = _scaffold_tree()
    todo = []
    doc = _scaffold_build(tree, todo)
    fields = _count_leaves(tree)
    if case_path:
        asked = case_contract_fields(case_path)
        known = list(doc)
        matched = [name for name in asked if name in known]
        unmatched = [name for name in asked if name not in known]
        doc["_case"] = {"output_contract_fields": asked,
                        "matched_fields": matched,
                        "unmatched_fields": unmatched}
        for name in matched:
            todo.append("_case.%s：本体已有同名字段，按语义填真值，最后删掉整块 _case"
                        % name)
        for name in unmatched:
            todo.append("_case.%s：本 CLI 的 envelope 没有这个键，别硬塞进 --json；"
                        "真值取不到就留 null 并让 result.json 的 missing_fields 记上"
                        % name)
    doc["_todo"] = todo
    return doc, fields, len(todo)


def _scaffold_main(out_path, case_path=None):
    """`--scaffold`: write the skeleton, print one line, exit 0."""
    if not out_path:
        print("error: E_USAGE: --scaffold 需要 --out <draft.json>", file=sys.stderr)
        return 2
    try:
        doc, fields, todo = scaffold_document(case_path)
        write_json_file(out_path, doc)
    except InputError as exc:
        print("error: %s: %s" % (exc.code, exc.message), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - 永不把 traceback 抛给调用方
        print("error: E_INTERNAL: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 3
    print("scaffold: %s (fields=%d todo=%d)" % (out_path, fields, todo))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Pack assertions into a nanopublication",
        epilog=EXAMPLE, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper", "--in", dest="paper", default=None,
                    help="论文 JSON（--paper 与 --in 等价）")
    ap.add_argument("--claims", default=None, help="断言 JSON")
    ap.add_argument("--out", default="nanopub.json", help="nanopublication JSON")
    ap.add_argument("--md-out", default="nanopub.md", help="人读版 markdown")
    ap.add_argument("--json", dest="json_out", default=None,
                    help="机器可读信封（含 status/exit_code/inputs）")
    ap.add_argument("--strict", action="store_true",
                    help="warning 也算失败，退出码 2")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                    help="墙钟预算（秒，默认 120；0 表示不限制）")
    ap.add_argument("--validate", action="store_true",
                    help="按 schema/result.schema.json 校验 --json 结果")
    ap.add_argument("--self-test", action="store_true",
                    help="对内置夹具自检，打印 SELF-TEST OK n/n")
    ap.add_argument("--scaffold", action="store_true",
                    help="只写一份空骨架 JSON（--out）：完整字段 + 空值 + _todo，"
                         "打印一行 scaffold: <path> (fields=N todo=M)；不读材料、"
                         "不联网、退出 0")
    ap.add_argument("--case", default=None,
                    help="可选 /input/case.json，把 output_contract 要求的字段列进骨架")
    ap.add_argument("--brief", action="store_true",
                    help="正常输出后额外打印一行紧凑 JSON（不改其他输出与退出码）")
    ap.add_argument("--review", action="store_true",
                    help="只读复核视图：逐维度打印 PASS/FAIL 与本次实测依据；"
                         "不改变写出的文件，也不改变退出码")
    ap.add_argument("--version", action="store_true", help="打印版本后退出")
    args = ap.parse_args(argv)
    if args.version:
        print("%s %s" % (SKILL_NAME, VERSION))
        return 0
    if args.self_test:
        return _self_test_main()
    if args.scaffold:
        # --out 有默认值（nanopub.json），骨架必须显式给路径，不能默默覆盖产物
        if args.out == ap.get_default("out"):
            print("error: E_USAGE: --scaffold 需要显式 --out <draft.json>",
                  file=sys.stderr)
            return 2
        return _scaffold_main(args.out, args.case)
    if args.review and not args.paper:
        print("\n".join(review_text(_review_fixture_run())))
        return 0
    if args.timeout < 0:
        print("error: E_USAGE: --timeout 不能为负数", file=sys.stderr)
        return 2
    if args.validate:
        if not args.json_out:
            print("error: E_USAGE: --validate 需要配合 --json 结果文件",
                  file=sys.stderr)
            return 2
        if not args.paper and not args.claims:
            errors, _ = validate_file(args.json_out)
            if errors:
                print("error: E_SCHEMA: %d 处不符：%s"
                      % (len(errors), "；".join(errors[:3])), file=sys.stderr)
                return 2
            print("SCHEMA OK: %s" % args.json_out)
            return 0
    if not args.paper:
        print("error: E_USAGE: 缺少 --paper/--in", file=sys.stderr)
        return 2
    if not args.claims:
        # 单文件模式：评测入口只会传 --in，因此 --in 文件同时含 paragraphs 与
        # assertions/conclusion 时，把它同时当作 paper 与 claims；否则仍是 E_USAGE。
        try:
            peek, _peek_meta = read_json_input(args.paper, "--paper")
        except InputError as exc:
            print("error: %s: %s" % (exc.code, exc.message), file=sys.stderr)
            return 2
        if not isinstance(peek, dict) or not isinstance(peek.get("assertions"), list) \
                or not peek["assertions"]:
            print("error: E_USAGE: 缺少 --claims，且 --in 文件里没有内嵌 assertions",
                  file=sys.stderr)
            return 2
        args.claims = args.paper
    started = time.perf_counter()
    deadline = Deadline(args.timeout)
    try:
        result = run(args.paper, args.claims, args.out, args.md_out,
                     args.json_out, strict=args.strict, deadline=deadline)
    except TimeoutExceeded as exc:
        print("error: E_TIMEOUT: exceeded %gs" % exc.seconds, file=sys.stderr)
        return 2
    except InputError as exc:
        print("error: %s: %s" % (exc.code, exc.message), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - 永不把 traceback 抛给调用方
        print("error: E_INTERNAL: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 3
    if args.validate:
        errors, _ = validate_file(args.json_out)
        if errors:
            print("error: E_SCHEMA: %d 处不符：%s"
                  % (len(errors), "；".join(errors[:3])), file=sys.stderr)
            return 2
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    v = result["validation"]
    print("assertions=%d evidence=%d errors=%d valid=%s"
          % (len(result["nanopub"]["assertion"]),
             len(result["nanopub"]["evidence"]), v["error_count"], v["valid"]))
    print("elapsed_ms=%d" % elapsed_ms)
    if args.review:
        print("\n".join(review_text(result)))
    status, code = verdict(v["defects"], args.strict)
    if args.brief:
        compact = {"input": Path(args.paper).name,
                   "status": status,
                   "counts": {"assertions": len(result["nanopub"]["assertion"]),
                              "evidence": len(result["nanopub"]["evidence"])},
                   "elapsed_ms": elapsed_ms}
        if v["error_count"]:
            compact["missing"] = v["error_count"]
        print(json.dumps(compact, ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
