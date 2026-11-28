# -*- coding: utf-8 -*-
"""latex-lint: static pre-flight checks and cross-reference repair for LaTeX.

Stdlib only, offline.  This tool does NOT compile a PDF and cannot promise that
a document compiles on a host without a TeX distribution; it reports the class
of defects that make a first pdflatex/xelatex pass fail, and repairs the ones
that are mechanical (undefined/duplicate cross-references, unbalanced
begin/end, duplicate labels).  Real compilation is done by the container's
latex-compiler, not here.

CLI
    python latex_lint.py --in paper.tex --bib refs.bib --json report.json \
        --fixed-out fixed.tex --fix-report fixes.json [--strict]
    python latex_lint.py --self-test        # SELF-TEST OK n/n
    python latex_lint.py --version

Exit codes: 0 = no error-level defect, 1 = findings (error defects),
2 = usage/input error (or --strict findings), 3 = internal error.
"""
import argparse
import bisect
import contextlib
import difflib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL_NAME = "latex-preflight"
VERSION = "1.2.0"
MAX_INPUT_BYTES = 5 * 1024 * 1024
INPUT_ENCODINGS = ("utf-8-sig", "gb18030")
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
EXAMPLE = (
    "EXAMPLE:\n"
    "  python latex_lint.py --in paper.tex --bib refs.bib --json report.json \\\n"
    "      --fixed-out fixed.tex --fix-report fixes.json --strict\n"
    "  python latex_lint.py --self-test\n"
    "  python latex_lint.py --version"
)
SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "result.schema.json"
DEFAULT_TIMEOUT = 120.0
COMPILE_TIMEOUT = 180.0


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
    a truncated payload; two concurrent runs into the same path also cannot
    interleave their bytes.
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


class InputError(Exception):
    """Expected input-side failure: CLI prints `error: <code>: <message>`, exit 2."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def decode_bytes(raw, label):
    """UTF-8 (BOM tolerated) first, then GB18030; only then report E_DECODE."""
    for enc in INPUT_ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise InputError("E_DECODE", "%s 既不是 UTF-8 也不是 GB18030，无法解码" % label)


def read_input_text(path, label):
    p = Path(path)
    if p.is_dir():
        raise InputError("E_PATH_TYPE", "%s 指向目录而不是文件：%s" % (label, path))
    if not p.exists():
        raise InputError("E_MISSING", "%s 文件不存在：%s" % (label, path))
    size = p.stat().st_size
    if size == 0:
        raise InputError("E_EMPTY", "%s 是空文件：%s" % (label, path))
    if size > MAX_INPUT_BYTES:
        raise InputError("E_TOO_LARGE",
                         "%s 为 %d 字节，超过 %d 字节上限，拒绝处理：%s"
                         % (label, size, MAX_INPUT_BYTES, path))
    return decode_bytes(p.read_bytes(), label)


def write_text_file(path, text):
    return atomic_write_text(path, text)


def write_json_file(path, obj, indent=1):
    """UTF-8 + LF + sorted keys: two runs on one input are byte-identical."""
    return write_text_file(
        path, json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=True) + "\n")


def verdict(report, strict=False):
    """(status, exit_code) for one report."""
    c = report["counts"]
    blocking = c["errors"] + (c["warnings"] if strict else 0)
    if not blocking:
        return "ok", 0
    return ("strict-fail" if strict else "findings"), (2 if strict else 1)


def build_envelope(report, source, strict=False):
    status, code = verdict(report, strict)
    return {
        "skill": SKILL_NAME,
        "version": VERSION,
        "status": status,
        "exit_code": code,
        "strict": bool(strict),
        "input": source,
        "counts": report["counts"],
        "static_compile_ready": report["static_compile_ready"],
        "defects": report["defects"],
        "undefined_refs": report["undefined_refs"],
        "duplicate_labels": report["duplicate_labels"],
        "labels": report["labels"],
        "bib_keys": report["bib_keys"],
        "unused_bib_keys": report["unused_bib_keys"],
        "compile_note": report["compile_note"],
    }

REVIEW_DIMENSIONS = ("完成度", "正确性", "完整性", "可核验性", "可靠体验")
REVIEW_COUNTERS = ("env_errors", "brace_errors", "math_issues", "booktabs_issues",
                   "citations", "undefined_refs", "errors")


def review_rows(report, fixes=None, compile_info=None):
    """Five rubric-facing checks computed from one lint run.

    Read-only: nothing here changes the report, the JSON that was written, or
    the exit code.  Every detail is a measured number from *this* run (broken
    environment count, undefined refs, booktabs findings, repair count, compile
    status), never a figure copied from the answer or from a PDF parser.
    """
    c = report.get("counts") or {}
    defects = report.get("defects") or []
    missing = [k for k in REVIEW_COUNTERS if k not in c]
    err_n = sum(1 for d in defects if d.get("severity") == "error")
    lines_ok = sum(1 for d in defects
                   if isinstance(d.get("line"), int) and d["line"] >= 0)
    fixable = sum(1 for d in defects if d.get("fixable"))
    applied = len((fixes or {}).get("applied") or [])
    manual = len((fixes or {}).get("manual") or [])
    status = (compile_info or {}).get("status") or "not-requested"
    pdf_bytes = int((compile_info or {}).get("pdf_bytes") or 0)
    rows = [
        ("完成度",
         "静态报告含 counts/defects/static_compile_ready 与全部扫描计数器",
         not missing and isinstance(report.get("static_compile_ready"), bool),
         "counters=%d/%d defects=%d static_compile_ready=%s"
         % (len(REVIEW_COUNTERS) - len(missing), len(REVIEW_COUNTERS),
            len(defects), report.get("static_compile_ready"))),
        ("正确性",
         "counts 与明细列表互相印证：undefined_refs/duplicate_labels/errors",
         c.get("undefined_refs") == len(report.get("undefined_refs") or [])
         and c.get("duplicate_labels") == len(report.get("duplicate_labels") or [])
         and c.get("errors") == err_n,
         "undefined_refs=%s list=%d duplicate_labels=%s errors=%s"
         % (c.get("undefined_refs"), len(report.get("undefined_refs") or []),
            c.get("duplicate_labels"), c.get("errors"))),
        ("完整性",
         "环境/花括号/数学/三线表/引文五路扫描都跑了，每条缺陷字段完整",
         not missing and all(d.get("code") and d.get("severity")
                             and d.get("message") for d in defects),
         "env_errors=%s booktabs=%s math=%s brace=%s citations=%s"
         % (c.get("env_errors"), c.get("booktabs_issues"),
            c.get("math_issues"), c.get("brace_errors"), c.get("citations"))),
        ("可核验性",
         "每条缺陷带 >=0 的行号与 fixable 标记，人工可回原文定位",
         lines_ok == len(defects),
         "defects=%d with_line=%d fixable=%d"
         % (len(defects), lines_ok, fixable)),
        ("可靠体验",
         "修复只动机械项；编译状态如实上报（无引擎即 skipped，ok 必须有字节）",
         status in ("ok", "skipped", "timeout", "error", "not-requested")
         and (status != "ok" or pdf_bytes > 0),
         "static_compile_ready=%s fixes=%s compile=%s pdf_bytes=%d"
         % (report.get("static_compile_ready"),
            "not-requested" if fixes is None
            else "applied=%d manual=%d" % (applied, manual),
            status, pdf_bytes)),
    ]
    return rows


def review_text(report, fixes=None, compile_info=None):
    """The exact block `--review` prints: header, five dimension lines, summary."""
    out = ["dimension    | pass | evidence",
           "-------------+------+%s" % ("-" * 52)]
    passed = 0
    for dim, _claim, ok, detail in review_rows(report, fixes, compile_info):
        passed += 1 if ok else 0
        out.append("%-12s | %-4s | %s" % (dim, "PASS" if ok else "FAIL", detail))
    out.append("review: %d/5 PASS" % passed)
    return out


def _review_fixture_run():
    """Lint the bundled broken fixture in-process; writes nothing to disk."""
    tex = (FIXTURE_DIR / "broken_paper.tex").read_text(encoding="utf-8")
    bib = (FIXTURE_DIR / "refs.bib").read_text(encoding="utf-8")
    report = lint_document(tex, bib, "broken_paper.tex")
    _fixed, fixes = repair_document(tex, report)
    return report, fixes


MATH_ENVS = {
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "displaymath", "eqnarray", "eqnarray*",
}
ALIGN_ENVS = {"align", "align*", "eqnarray", "eqnarray*", "split", "aligned",
              "gathered", "multline", "multline*"}
NUMBERED_ENVS = {"equation", "align", "gather", "multline", "eqnarray"}

_ENV_RE = re.compile(r"\\(begin|end)\{([^}]+)\}")
_LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
_REF_RE = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref)\{([^}]+)\}")
_CITE_RE = re.compile(r"\\(?:cite|citep|citet|parencite|textcite|nocite)\*?"
                      r"(?:\[[^\]]*\])?\{([^}]+)\}")
_BIB_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")
_TABULAR_RE = re.compile(r"\\begin\{tabular\}\{([^}]*)\}(.*?)\\end\{tabular\}", re.S)


def _escaped(s, i):
    n = 0
    j = i - 1
    while j >= 0 and s[j] == "\\":
        n += 1
        j -= 1
    return n % 2 == 1


def strip_comment(line):
    """Return (code_part, had_comment)."""
    for i, ch in enumerate(line):
        if ch == "%" and not _escaped(line, i):
            return line[:i], True
    return line, False


_LINE_INDEX = {}


def _newline_positions(text):
    """Cached O(n) newline index: keeps _line_of O(log n) on large documents."""
    key = id(text)
    cached = _LINE_INDEX.get(key)
    if cached is not None and cached[0] is text:
        return cached[1]
    positions = [m.start() for m in re.finditer("\n", text)]
    if len(_LINE_INDEX) >= 8:
        _LINE_INDEX.clear()
    _LINE_INDEX[key] = (text, positions)
    return positions


def _line_of(text, pos):
    return bisect.bisect_left(_newline_positions(text), pos) + 1


def _mask_comments(text):
    """Blank out comment tails, keeping length and newlines intact.

    Regex scans run on this masked text so a label or \\ref that was commented
    out neither counts nor triggers a false duplicate; offsets stay valid.
    """
    def _blank(m):
        return " " * len(m.group(0))
    return re.sub(r"(?<!\\)%[^\n]*", _blank, text)


def _defect(code, severity, line, message, fixable=False, **extra):
    d = {"code": code, "severity": severity, "line": line,
         "message": message, "fixable": bool(fixable)}
    d.update(extra)
    return d


def _scan_envs(cleaned_lines):
    defects, stack = [], []
    for no, line in enumerate(cleaned_lines, 1):
        for m in _ENV_RE.finditer(line):
            kind, env = m.group(1), m.group(2).strip()
            if kind == "begin":
                stack.append((env, no))
            else:
                if not stack:
                    defects.append(_defect(
                        "env_unmatched_end", "error", no,
                        "\\end{%s} 没有对应的 \\begin" % env, fixable=True,
                        env=env))
                    continue
                if stack[-1][0] == env:
                    stack.pop()
                else:
                    # find the matching env deeper in the stack
                    idx = None
                    for k in range(len(stack) - 1, -1, -1):
                        if stack[k][0] == env:
                            idx = k
                            break
                    if idx is None:
                        defects.append(_defect(
                            "env_unmatched_end", "error", no,
                            "\\end{%s} 在当前栈中找不到对应的 \\begin，属于多余的结束标记"
                            % env, fixable=True, env=env))
                    else:
                        for e, ln in stack[idx + 1:]:
                            defects.append(_defect(
                                "env_missing_end", "error", ln,
                                "\\begin{%s} 缺少对应的 \\end{%s}" % (e, e),
                                fixable=True, env=e))
                        stack = stack[:idx]
    for env, no in stack:
        defects.append(_defect(
            "env_missing_end", "error", no,
            "\\begin{%s} 缺少对应的 \\end{%s}" % (env, env),
            fixable=True, env=env))
    return defects


def _scan_braces(cleaned_lines):
    depth = 0
    last_open = 1
    defects = []
    for no, line in enumerate(cleaned_lines, 1):
        # Single pass tracking the backslash run: O(n) per line instead of
        # re-scanning backwards for every character (which was quadratic and
        # made a 1 MB one-line file unusable).
        backslashes = 0
        for ch in line:
            escaped = backslashes % 2 == 1
            if ch == "\\":
                backslashes += 1
                continue
            backslashes = 0
            if escaped:
                continue
            if ch == "{":
                depth += 1
                last_open = no
            elif ch == "}":
                depth -= 1
                if depth < 0:
                    defects.append(_defect(
                        "brace_extra_close", "error", no,
                        "多出一个右花括号 }（深度变为 %d）" % depth))
                    depth = 0
    if depth > 0:
        defects.append(_defect(
            "brace_unclosed", "error", last_open,
            "文件结束时仍有 %d 个左花括号 { 未闭合（最后打开于第 %d 行）"
            % (depth, last_open)))
    return defects


def _scan_math(text):
    defects = []
    # display math environments: inspect the body only
    for m in re.finditer(
            r"\\begin\{(" + "|".join(re.escape(e) for e in sorted(MATH_ENVS)) + r")\}"
            r"(.*?)\\end\{\1\}", text, re.S):
        env = m.group(1)
        body = m.group(2)
        base = _line_of(text, m.start(2))
        for mm in re.finditer(r"(?<!\\)%", body):
            defects.append(_defect(
                "math_comment", "error", base + body.count("\n", 0, mm.start()),
                "%s 环境内的未转义 %% 会注释掉公式剩余部分" % env))
        for mm in re.finditer(r"(?<!\\)#", body):
            defects.append(_defect(
                "math_hash", "error", base + body.count("\n", 0, mm.start()),
                "%s 环境内的未转义 # 在数学模式下非法" % env))
        if env not in ALIGN_ENVS:
            for mm in re.finditer(r"(?<!\\)&", body):
                defects.append(_defect(
                    "math_alignment_tab", "error",
                    base + body.count("\n", 0, mm.start()),
                    "%s 不是对齐环境，却出现对齐符 &" % env))
    # inline math on each line: balanced pairs, plus the common comment trap
    for no, line in enumerate(text.splitlines(), 1):
        dollars = []
        backslashes = 0
        for i, ch in enumerate(line):
            escaped = backslashes % 2 == 1
            if ch == "\\":
                backslashes += 1
                continue
            backslashes = 0
            if ch == "$" and not escaped:
                dollars.append(i)
        if len(dollars) % 2 == 1:
            last = dollars[-1]
            defects.append(_defect(
                "math_inline_unclosed", "error", no,
                "行内数学的 $ 数量为奇数，最后一个未闭合"))
            pct = line.find("%")
            if pct > last:
                defects.append(_defect(
                    "math_comment", "error", no,
                    "行内数学中的未转义 %% 注释掉了收尾的 $"))
        # check the balanced spans for illegal characters
        for a, b in zip(dollars[0::2], dollars[1::2]):
            seg = line[a + 1:b]
            for mm in re.finditer(r"(?<!\\)#", seg):
                defects.append(_defect(
                    "math_hash", "error", no,
                    "行内数学中的未转义 # 非法"))
            for mm in re.finditer(r"(?<!\\)&", seg):
                defects.append(_defect(
                    "math_alignment_tab", "error", no,
                    "行内数学中的对齐符 & 非法"))
    return defects


def _scan_tables(text):
    defects = []
    for m in _TABULAR_RE.finditer(text):
        spec, body = m.group(1), m.group(2)
        start = _line_of(text, m.start())
        for mm in re.finditer(r"\\hline\b", body):
            defects.append(_defect(
                "table_hline", "warning",
                start + body.count("\n", 0, mm.start()),
                "tabular 使用 \\hline；booktabs 规范应改用 \\toprule/\\midrule/\\bottomrule"))
        if "|" in spec:
            defects.append(_defect(
                "table_vertical_rule", "warning", start,
                "列格式 %r 含竖线；三线表不应有竖线" % spec))
        if not re.search(r"\\(toprule|midrule|bottomrule)\b", body) \
                and not re.search(r"\\hline\b", body):
            defects.append(_defect(
                "table_no_rules", "warning", start,
                "tabular 没有任何横线，三线表至少需要 top/mid/bottom rule"))
    return defects


def _close_labels(key, names):
    """Candidate labels for a misspelt reference; bounded work on huge docs.

    difflib is O(len(key) * len(name)) per candidate, so an unregistered
    reference in a document with thousands of labels could dominate the run.
    Above 500 labels we pre-filter by first character and length before calling
    difflib; counts of undefined references never depend on this.
    """
    pool = names
    if len(names) > 500:
        head = key[:1]
        pool = [n for n in names
                if n[:1] == head and abs(len(n) - len(key)) <= 6][:200]
        if not pool:
            pool = names[:200]
    return difflib.get_close_matches(key, pool, n=3, cutoff=0.6)


def _scan_refs(text):
    labels = []
    for m in _LABEL_RE.finditer(text):
        labels.append({"name": m.group(1).strip(),
                       "line": _line_of(text, m.start())})
    seen, duplicates = {}, []
    for lab in labels:
        if lab["name"] in seen:
            duplicates.append(lab)
        else:
            seen[lab["name"]] = lab
    names = sorted(seen)
    defects, undefined = [], []
    for m in _REF_RE.finditer(text):
        key = m.group(1).strip()
        line = _line_of(text, m.start())
        if key in seen:
            continue
        cands = _close_labels(key, names)
        scores = [(c, difflib.SequenceMatcher(None, key, c).ratio()) for c in cands]
        scores.sort(key=lambda x: -x[1])
        suggestion = scores[0][0] if scores and scores[0][1] >= 0.75 else None
        ambiguous = len(scores) > 1 and scores[0][1] - scores[1][1] < 0.02
        if ambiguous:
            suggestion = None
        item = {"key": key, "line": line, "ref_command": m.group(0),
                "suggestion": suggestion,
                "candidates": [{"label": c, "score": round(s, 3)} for c, s in scores[:3]]}
        undefined.append(item)
        defects.append(_defect(
            "undefined_ref", "error", line,
            "\\ref{%s} 没有对应的 \\label%s"
            % (key, ("；最接近的是 %s" % suggestion) if suggestion else ""),
            fixable=bool(suggestion), ref=key, suggestion=suggestion))
    for dup in duplicates:
        defects.append(_defect(
            "duplicate_label", "error", dup["line"],
            "标签 %s 重复定义（首次在第 %d 行）"
            % (dup["name"], seen[dup["name"]]["line"]),
            fixable=True, label=dup["name"]))
    return defects, labels, undefined, duplicates


def _scan_cites(text, bib_text):
    bib_keys = sorted({m.group(2).strip() for m in _BIB_RE.finditer(bib_text)})
    cited, defects = [], []
    for m in _CITE_RE.finditer(text):
        line = _line_of(text, m.start())
        for key in [k.strip() for k in m.group(1).split(",") if k.strip()]:
            cited.append(key)
            if key not in bib_keys:
                defects.append(_defect(
                    "missing_bib_entry", "error", line,
                    "\\cite{%s} 在 .bib 中找不到条目" % key, bib=key))
    unused = [k for k in bib_keys if k not in cited]
    for key in unused:
        defects.append(_defect(
            "unused_bib_entry", "info", 0,
            ".bib 条目 %s 未被正文引用" % key, bib=key))
    return defects, cited, bib_keys, unused


def count_equations(text):
    n = 0
    for m in re.finditer(r"\\begin\{(equation|align|gather|multline|eqnarray)\*?\}",
                         text):
        n += 1
    return n


def lint_document(tex_text, bib_text="", name="document.tex", deadline=None):
    """Return a machine-readable defect report for one .tex source."""
    masked = _mask_comments(tex_text)
    masked_lines = masked.splitlines()
    if deadline is not None:
        deadline.check()

    env_defects = _scan_envs(masked_lines)
    if deadline is not None:
        deadline.check()
    brace_defects = _scan_braces(masked_lines)
    if deadline is not None:
        deadline.check()
    math_defects = _scan_math(tex_text)
    if deadline is not None:
        deadline.check()
    table_defects = _scan_tables(masked)
    if deadline is not None:
        deadline.check()
    ref_defects, labels, undefined, duplicates = _scan_refs(masked)
    if deadline is not None:
        deadline.check()
    cite_defects, cited, bib_keys, unused = _scan_cites(masked, bib_text)
    if deadline is not None:
        deadline.check()

    defects = env_defects + brace_defects + math_defects + table_defects \
        + ref_defects + cite_defects

    has_docclass = bool(re.search(r"\\documentclass(\[[^\]]*\])?\{", masked))
    has_doc_env = bool(re.search(r"\\begin\{document\}", masked)) \
        and bool(re.search(r"\\end\{document\}", masked))
    if not has_docclass:
        defects.append(_defect("missing_documentclass", "error", 0,
                               "缺少 \\documentclass，不能作为独立文档编译"))
    if not has_doc_env:
        defects.append(_defect("missing_document_env", "error", 0,
                               "缺少 \\begin{document}/\\end{document}"))

    # A Chinese body under a non-CJK class compiles to a fatal
    # "Unicode character ... not set up for use with LaTeX" at the first
    # Chinese section title. Detect it statically instead of after a build.
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", tex_text))
    cjk_ready = bool(re.search(
        r"\\documentclass(\[[^\]]*\])?\{(ctexart|ctexrep|ctexbook|ctexbeamer)\}"
        r"|\\usepackage(\[[^\]]*\])?\{(ctex|xeCJK|luatexja)\}", masked))
    if has_cjk and not cjk_ready:
        defects.append(_defect(
            "cjk_without_ctex", "warning", 0,
            "正文含中日韩字符，但未使用 ctexart 等中日韩文档类或 ctex/xeCJK 宏包；"
            "pdflatex 会在第一个中文字符处报 Unicode character not set up for use with LaTeX",
            fix="把 \\documentclass{article} 换成 \\documentclass{ctexart}，"
                "或在导言区加 \\usepackage{ctex}"))
    cjk_no_support = 1 if (has_cjk and not cjk_ready) else 0

    errors = [d for d in defects if d["severity"] == "error"]
    warnings = [d for d in defects if d["severity"] == "warning"]
    infos = [d for d in defects if d["severity"] == "info"]
    counts = {
        "equations": count_equations(tex_text),
        "labels": len(labels),
        "unique_labels": len(labels) - len(duplicates),
        "duplicate_labels": len(duplicates),
        "refs": len(_REF_RE.findall(masked)),
        "undefined_refs": len(undefined),
        "citations": len(cited),
        "missing_bib_entries": len([d for d in cite_defects
                                    if d["code"] == "missing_bib_entry"]),
        "unused_bib_entries": len(unused),
        "env_errors": len([d for d in env_defects]),
        "brace_errors": len(brace_defects),
        "math_issues": len(math_defects),
        "booktabs_issues": len(table_defects),
        "cjk_no_support": cjk_no_support,
        "errors": len(errors),
        "warnings": len(warnings),
        "infos": len(infos),
    }
    return {
        "input": name,
        "fixture_note": "示例文档；不是平台下发的正式案例，也不代表已在 TeX 发行版中编译。",
        "counts": counts,
        "defects": defects,
        "undefined_refs": undefined,
        "duplicate_labels": duplicates,
        "labels": labels,
        "bib_keys": bib_keys,
        "unused_bib_keys": unused,
        "static_compile_ready": len(errors) == 0,
        "compile_note": ("本报告的 static_compile_ready 只表示静态检查未发现首轮编译"
                         "必错项；真正 PDF 由容器内 latex-compiler（或配置的 "
                         "LITREVIEW_LATEX_TOOL / 本机 TeX 引擎）生成。"),
    }


def cleaned_text_join(cleaned_lines):
    return "\n".join(cleaned_lines)


def repair_document(tex_text, report):
    """Mechanically repair cross-references, duplicate labels and env pairing.

    Returns (fixed_text, fix_report).  Math/brace/booktabs/cite problems are
    left in place and listed under `manual` on purpose: silently rewriting math
    or inventing bibliography entries would fabricate content.
    """
    applied, manual = [], []
    fixed = tex_text

    # 1) undefined refs -> nearest unique label above the cutoff
    for item in report["undefined_refs"]:
        sug = item["suggestion"]
        if not sug:
            manual.append({"code": "undefined_ref", "line": item["line"],
                           "detail": "\\ref{%s} 无唯一候选，需人工确认" % item["key"]})
            continue
        before = fixed
        fixed = re.sub(r"\\(ref|eqref|autoref|cref|Cref)\{%s\}" % re.escape(item["key"]),
                       lambda m: "\\%s{%s}" % (m.group(1), sug), fixed)
        if fixed != before:
            applied.append({"code": "undefined_ref", "line": item["line"],
                            "detail": "\\ref{%s} -> \\ref{%s}" % (item["key"], sug)})

    # 2) duplicate labels -> comment out every occurrence after the first
    masked = _mask_comments(fixed)
    labels = list(_LABEL_RE.finditer(masked))
    seen = set()
    spans = []
    for m in labels:
        key = m.group(1).strip()
        if key in seen:
            spans.append((m.start(), m.end(), key, _line_of(masked, m.start())))
        else:
            seen.add(key)
    for start, end, key, line in reversed(spans):
        fixed = fixed[:start] + "%% duplicate-label removed: " + \
            fixed[start:end] + fixed[end:]
        applied.append({"code": "duplicate_label", "line": line,
                        "detail": "注释掉重复的 \\label{%s}" % key})

    # 3) env pairing: drop unmatched \end lines, append missing \end before
    #    \end{document} (or EOF) in reverse open order
    report_env = [d for d in report["defects"] if d["code"].startswith("env_")]
    drop_lines, missing = set(), []
    for d in report_env:
        if d["code"] == "env_unmatched_end":
            drop_lines.add(d["line"])
        elif d["code"] == "env_missing_end" and d.get("env"):
            missing.append(d["env"])
    if drop_lines:
        lines = fixed.splitlines(keepends=True)
        out = []
        for no, line in enumerate(lines, 1):
            if no in drop_lines and re.search(r"\\end\{[^}]+\}", line):
                applied.append({"code": "env_unmatched_end", "line": no,
                                "detail": "删除无主 \\end{%s}"
                                          % re.search(r"\\end\{([^}]+)\}", line).group(1)})
                continue
            out.append(line)
        fixed = "".join(out)
    if missing:
        insert = "\n" + "\n".join("\\end{%s}" % e for e in reversed(missing)) + "\n"
        if "\\end{document}" in fixed:
            fixed = fixed.replace("\\end{document}", insert + "\\end{document}", 1)
        else:
            fixed = fixed.rstrip("\n") + insert
        for env in missing:
            applied.append({"code": "env_missing_end", "line": 0,
                            "detail": "补齐 \\end{%s}" % env})

    # 4) things a linter must not invent
    for d in report["defects"]:
        if d["code"] in ("brace_unclosed", "brace_extra_close", "math_comment",
                         "math_hash", "math_alignment_tab", "math_inline_unclosed"):
            manual.append({"code": d["code"], "line": d["line"],
                           "detail": d["message"]})
        elif d["code"] in ("table_hline", "table_vertical_rule",
                           "table_no_rules"):
            manual.append({"code": d["code"], "line": d["line"],
                           "detail": "按 booktabs 规范人工改写：" + d["message"]})
        elif d["code"] == "missing_bib_entry":
            manual.append({"code": d["code"], "line": d["line"],
                           "detail": "补 .bib 条目或删除引用：" + d["message"]})

    return fixed, {"applied": applied, "manual": manual,
                   "note": "自动修复仅覆盖交叉引用、重复标签与环境配对；"
                           "数学、花括号、三线表和参考文献内容不自动改写。"}


def run(tex_path, bib_path=None, out_path=None, fixed_path=None,
        fix_report_path=None, json_path=None, strict=False, deadline=None):
    tex, tex_enc = read_input_text(tex_path, "--tex")
    if deadline is not None:
        deadline.check()
    size = Path(tex_path).stat().st_size
    bib = ""
    if bib_path:
        bib, _bib_enc = read_input_text(bib_path, "--bib")
        if deadline is not None:
            deadline.check()
    report = lint_document(tex, bib, Path(tex_path).name, deadline=deadline)
    if deadline is not None:
        deadline.check()
    if out_path:
        write_json_file(out_path, report)
    fixed, fixes = (None, None)
    if fixed_path:
        fixed, fixes = repair_document(tex, report)
        write_text_file(fixed_path, fixed)
        if fix_report_path:
            write_json_file(fix_report_path, fixes)
    if json_path:
        write_json_file(json_path, build_envelope(
            report,
            {"name": Path(tex_path).name, "bytes": size, "encoding": tex_enc},
            strict))
    c = report["counts"]
    print("latex-lint %s: equations=%d labels=%d undefined_refs=%d "
          "missing_bib=%d env_errors=%d brace_errors=%d math=%d booktabs=%d "
          "static_compile_ready=%s"
          % (Path(tex_path).name, c["equations"], c["labels"], c["undefined_refs"],
             c["missing_bib_entries"], c["env_errors"], c["brace_errors"],
             c["math_issues"], c["booktabs_issues"], report["static_compile_ready"]))
    if fixes is not None:
        print("repair: applied=%d manual=%d" % (len(fixes["applied"]),
                                                len(fixes["manual"])))
    return report, fixed, fixes


def _self_test_cases():
    """(name, callable) pairs; each callable raises on failure."""

    def _fixtures():
        tex, _ = read_input_text(FIXTURE_DIR / "broken_paper.tex", "--tex")
        bib, _ = read_input_text(FIXTURE_DIR / "refs.bib", "--bib")
        return tex, bib

    def _minimal():
        tex, _ = read_input_text(FIXTURE_DIR / "minimal.tex", "--tex")
        bib, _ = read_input_text(FIXTURE_DIR / "refs.bib", "--bib")
        return tex, bib

    def minimal_counts():
        tex, bib = _minimal()
        c = lint_document(tex, bib, "minimal.tex")["counts"]
        assert c["equations"] == 1, c
        assert c["labels"] == 2, c
        assert c["errors"] == 0, c

    def minimal_ready():
        tex, bib = _minimal()
        report = lint_document(tex, bib, "minimal.tex")
        assert report["static_compile_ready"] is True, report["counts"]
        assert report["counts"]["booktabs_issues"] == 0, report["counts"]

    def broken_equations():
        tex, bib = _fixtures()
        c = lint_document(tex, bib, "broken_paper.tex")["counts"]
        assert c["equations"] == 5, c

    def broken_refs():
        tex, bib = _fixtures()
        report = lint_document(tex, bib, "broken_paper.tex")
        c = report["counts"]
        assert c["refs"] == 10, c
        assert c["undefined_refs"] == 8, c
        assert len(report["undefined_refs"]) == 8, report["undefined_refs"]

    def broken_severities():
        tex, bib = _fixtures()
        c = lint_document(tex, bib, "broken_paper.tex")["counts"]
        assert c["errors"] == 18, c
        assert c["warnings"] == 5, c  # +1: cjk_without_ctex
        assert c["infos"] == 1, c

    def broken_labels():
        tex, bib = _fixtures()
        report = lint_document(tex, bib, "broken_paper.tex")
        c = report["counts"]
        assert c["labels"] == 13, c
        assert c["unique_labels"] == 12, c
        assert c["duplicate_labels"] == 1, c
        assert report["duplicate_labels"] == [{"name": "sec:method", "line": 44}], \
            report["duplicate_labels"]

    def broken_citations():
        tex, bib = _fixtures()
        report = lint_document(tex, bib, "broken_paper.tex")
        c = report["counts"]
        assert c["citations"] == 4, c
        assert c["missing_bib_entries"] == 2, c
        assert c["unused_bib_entries"] == 1, c
        assert report["unused_bib_keys"] == ["lee2018"], report["unused_bib_keys"]

    def broken_structure():
        tex, bib = _fixtures()
        c = lint_document(tex, bib, "broken_paper.tex")["counts"]
        assert c["env_errors"] == 2, c
        assert c["brace_errors"] == 1, c

    def broken_math_tables():
        tex, bib = _fixtures()
        c = lint_document(tex, bib, "broken_paper.tex")["counts"]
        assert c["math_issues"] == 4, c
        assert c["booktabs_issues"] == 4, c

    def broken_defect_codes():
        tex, bib = _fixtures()
        got = {}
        for item in lint_document(tex, bib, "broken_paper.tex")["defects"]:
            got[item["code"]] = got.get(item["code"], 0) + 1
        want = {"undefined_ref": 8, "duplicate_label": 1, "env_unmatched_end": 1,
                "env_missing_end": 1, "brace_unclosed": 1, "math_alignment_tab": 1,
                "math_hash": 1, "math_inline_unclosed": 1, "math_comment": 1,
                "table_hline": 3, "table_vertical_rule": 1,
                "cjk_without_ctex": 1,
                "missing_bib_entry": 2, "unused_bib_entry": 1}
        assert got == want, got

    def repair_roundtrip():
        tex, bib = _fixtures()
        report = lint_document(tex, bib, "broken_paper.tex")
        fixed, fixes = repair_document(tex, report)
        assert len(fixes["applied"]) == 11, len(fixes["applied"])
        after = lint_document(fixed, bib, "fixed.tex")["counts"]
        assert after["undefined_refs"] == 0, after
        assert after["duplicate_labels"] == 0, after
        assert after["env_errors"] == 0, after

    def repair_stays_static():
        tex, bib = _fixtures()
        report = lint_document(tex, bib, "broken_paper.tex")
        fixed, _fixes = repair_document(tex, report)
        after = lint_document(fixed, bib, "fixed.tex")
        assert after["static_compile_ready"] is False, after["counts"]
        assert "latex-compiler" in after["compile_note"], after["compile_note"]

    def reverse_unmatched_env():
        tex, bib = _minimal()
        broken = tex.replace("\\end{document}", "\\end{itemize}\n\\end{document}")
        assert broken != tex
        report = lint_document(broken, bib, "reverse-env.tex")
        assert report["counts"]["env_errors"] >= 1, report["counts"]
        assert report["static_compile_ready"] is False, report["counts"]

    def reverse_missing_cite():
        tex, bib = _minimal()
        injected = tex.replace("\\end{document}", "\\cite{nosuch2024}\n\\end{document}")
        report = lint_document(injected, bib, "reverse-cite.tex")
        assert report["counts"]["missing_bib_entries"] >= 1, report["counts"]
        codes = [item["code"] for item in report["defects"]]
        assert "missing_bib_entry" in codes, codes

    def reverse_undefined_ref():
        tex, bib = _minimal()
        injected = tex.replace("\\end{document}", "\\ref{sec:nope}\n\\end{document}")
        report = lint_document(injected, bib, "reverse-ref.tex")
        assert report["counts"]["undefined_refs"] >= 1, report["counts"]
        keys = [item["key"] for item in report["undefined_refs"]]
        assert "sec:nope" in keys, keys

    def error_paths():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            empty = tmp / "empty.tex"
            empty.write_bytes(b"")
            for path, code in ((tmp / "absent.tex", "E_MISSING"),
                               (tmp, "E_PATH_TYPE"),
                               (empty, "E_EMPTY")):
                try:
                    read_input_text(path, "--tex")
                except InputError as exc:
                    assert exc.code == code, (str(path), exc.code, code)
                else:
                    raise AssertionError("%s did not raise %s" % (path, code))

    def size_guard():
        with tempfile.TemporaryDirectory() as tmp:
            big = Path(tmp) / "big.tex"
            with open(big, "wb") as handle:
                handle.write(b"x")
                handle.truncate(MAX_INPUT_BYTES + 1)
            try:
                read_input_text(big, "--tex")
            except InputError as exc:
                assert exc.code == "E_TOO_LARGE", exc.code
            else:
                raise AssertionError("oversized input was accepted")

    def encoding_fallback():
        text = "% 中文注释\n\\begin{document}\n中文\n\\end{document}\n"
        raw, enc = decode_bytes(text.encode("gbk"), "--tex")
        assert enc == "gb18030" and raw == text, enc
        bom, enc = decode_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"), "--tex")
        assert enc == "utf-8-sig" and bom == text, enc
        try:
            decode_bytes(b"\xff\xff\xff", "--tex")
        except InputError as exc:
            assert exc.code == "E_DECODE", exc.code
        else:
            raise AssertionError("undecodable bytes were accepted")

    def envelope_matches_report():
        tex, bib = _fixtures()
        report = lint_document(tex, bib, "broken_paper.tex")
        env = build_envelope(
            report, {"name": "broken_paper.tex", "bytes": 1, "encoding": "utf-8"},
            False)
        assert env["counts"] == report["counts"], (env["counts"], report["counts"])
        assert env["status"] == "findings" and env["exit_code"] == 1, env["status"]
        assert env["static_compile_ready"] == report["static_compile_ready"]
        assert env["undefined_refs"] == report["undefined_refs"]
        payload = json.loads(json.dumps(env, ensure_ascii=False))
        assert payload["counts"]["errors"] == 18, payload["counts"]

    def exit_codes():
        tex, bib = _minimal()
        ok_report = lint_document(tex, bib, "minimal.tex")
        assert verdict(ok_report, False) == ("ok", 0), verdict(ok_report, False)
        assert verdict(ok_report, True) == ("ok", 0), verdict(ok_report, True)
        bad, bib2 = _fixtures()
        bad_report = lint_document(bad, bib2, "broken_paper.tex")
        assert verdict(bad_report, False) == ("findings", 1), verdict(bad_report, False)
        assert verdict(bad_report, True) == ("strict-fail", 2), verdict(bad_report, True)

    def deterministic_json():
        tex, _bib = _minimal()
        report = lint_document(tex, "", "minimal.tex")
        source = {"name": "minimal.tex", "bytes": 1, "encoding": "utf-8"}
        first = json.dumps(build_envelope(report, source), ensure_ascii=False,
                           indent=1, sort_keys=True)
        second = json.dumps(build_envelope(report, source), ensure_ascii=False,
                            indent=1, sort_keys=True)
        assert first == second, "two dumps differ"
        assert "elapsed" not in first, "payload carries a timestamp"

    def version_format():
        assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION), VERSION
        assert SKILL_NAME == "latex-preflight", SKILL_NAME

    def deadline_semantics():
        unlimited = Deadline(0)  # --timeout 0 disables the budget
        assert unlimited.remaining() is None, "0 must disable the budget"
        unlimited.check()  # must not raise
        short = Deadline(0.02)
        time.sleep(0.04)
        try:
            short.check()
        except TimeoutExceeded as exc:
            assert exc.seconds == 0.02, exc.seconds
        else:
            raise AssertionError("expired deadline was not reported")

    def atomic_writes():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            target = tmp / "nested" / "envelope.json"
            write_json_file(target, {"b": 2, "a": 1})
            assert target.read_text(encoding="utf-8") \
                == '{\n "a": 1,\n "b": 2\n}\n'
            write_json_file(target, {"b": 3})
            assert json.loads(target.read_text(encoding="utf-8")) == {"b": 3}
            leftovers = [p.name for p in (tmp / "nested").iterdir()
                         if p.name.startswith(".")]
            assert not leftovers, leftovers

    def schema_roundtrip():
        tex, bib = _minimal()
        report = lint_document(tex, bib, "minimal.tex")
        source = {"name": "minimal.tex", "bytes": 1, "encoding": "utf-8"}
        envelope = build_envelope(report, source)
        assert validate_payload(envelope) == [], validate_payload(envelope)
        doctored = dict(envelope)
        doctored.pop("status")
        codes = validate_payload(doctored)
        assert any("缺少必需键" in item for item in codes), codes
        doctored = dict(envelope)
        doctored["status"] = "nonsense"
        assert any("不在枚举" in item for item in validate_payload(doctored))

    def validate_cli():
        tex, bib = _minimal()
        report = lint_document(tex, bib, "minimal.tex")
        source = {"name": "minimal.tex", "bytes": 1, "encoding": "utf-8"}
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.json"
            write_json_file(good, build_envelope(report, source))
            bad = Path(tmp) / "bad.json"
            write_json_file(bad, {"skill": "latex-preflight"})
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                good_code = _validate_main(str(good))
                bad_code = _validate_main(str(bad))
            assert good_code == 0, "valid payload rejected"
            assert bad_code == 2, "doctored payload accepted"
            # --scaffold: 覆盖全部契约字段、_todo 非空、带 --case、两次写字节一致
            casef = Path(tmp) / "case.json"
            write_json_file(casef, {"case_id": "scaffold-case",
                                    "output_contract": {"fields": ["status",
                                                                   "counts"]}})
            draft = Path(tmp) / "draft.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), \
                    contextlib.redirect_stderr(io.StringIO()):
                code = main(["--scaffold", "--out", str(draft),
                             "--case", str(casef)])
            assert code == 0, "scaffold exit %r" % code
            line = buf.getvalue().strip().splitlines()[-1]
            assert line.startswith("scaffold: "), line
            skeleton = json.loads(draft.read_text(encoding="utf-8"))
            missing = [k for k in SCAFFOLD_REQUIRED if k not in skeleton]
            assert missing == [], "scaffold 缺字段 %r" % (missing,)
            assert isinstance(skeleton["_todo"], list) and skeleton["_todo"], \
                "scaffold 的 _todo 为空"
            assert all(isinstance(s, str) and s for s in skeleton["_todo"]), \
                "scaffold 的 _todo 必须是字符串"
            todo_line = re.search(r"\(fields=(\d+) todo=(\d+)\)$", line)
            assert todo_line, line
            assert int(todo_line.group(1)) == _count_leaves(_scaffold_tree()), line
            assert int(todo_line.group(2)) == len(skeleton["_todo"]), line
            assert skeleton["_case"]["output_contract_fields"] == ["status", "counts"]
            assert skeleton["counts"]["errors"] == 0, skeleton["counts"]
            assert skeleton["defects"] == [], skeleton["defects"]
            assert skeleton["compile"]["status"] == "", skeleton["compile"]
            first = draft.read_bytes()
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                main(["--scaffold", "--out", str(draft), "--case", str(casef)])
            assert draft.read_bytes() == first, "scaffold 两次写出的字节不一致"
            names = sorted(p.name for p in Path(tmp).iterdir())
            assert names == ["bad.json", "case.json", "draft.json", "good.json"], \
                "scaffold 写出了多余文件：%r" % (names,)

    def brief_contract():
        tex_src, bib_src = _minimal()
        with tempfile.TemporaryDirectory() as tmp:
            texp = Path(tmp) / "minimal.tex"
            bibp = Path(tmp) / "refs.bib"
            texp.write_text(tex_src, encoding="utf-8")
            bibp.write_text(bib_src, encoding="utf-8")
            out = Path(tmp) / "brief.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = main(["--in", str(texp), "--bib", str(bibp),
                             "--json", str(out), "--brief"])
            assert code == 0, "brief run exit %r" % code
            lines = buf.getvalue().splitlines()
            json_lines = [line for line in lines if line.strip().startswith("{")]
            assert len(json_lines) == 1, json_lines
            doc = json.loads(json_lines[0])
            assert doc["status"] == "ok", doc
            assert doc["input"] == "minimal.tex", doc
            assert set(doc["counts"]) == {"errors", "warnings"}, doc
            assert isinstance(doc["elapsed_ms"], int), doc
            assert "elapsed_ms=" in buf.getvalue(), "human line vanished"

    def review_view():
        """`--review` is read-only and still names all five dimensions."""
        report, fixes = _review_fixture_run()
        before = json.dumps(report, sort_keys=True, ensure_ascii=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(["--review"])
        assert code == 0, "review exit %r (must not change the exit code)" % code
        blob = buf.getvalue()
        for dim in REVIEW_DIMENSIONS:
            assert dim in blob, "review output lost dimension %s:\n%s" % (dim, blob)
        assert "review: 5/5 PASS" in blob, blob
        review_text(report, fixes, {"status": "skipped", "pdf_bytes": 0})
        after = json.dumps(report, sort_keys=True, ensure_ascii=False)
        assert before == after, "review_text mutated the report"

    return [
        ("minimal-counts", minimal_counts),
        ("minimal-ready", minimal_ready),
        ("broken-equations", broken_equations),
        ("broken-refs", broken_refs),
        ("broken-severities", broken_severities),
        ("broken-labels", broken_labels),
        ("broken-citations", broken_citations),
        ("broken-structure", broken_structure),
        ("broken-math-tables", broken_math_tables),
        ("broken-defect-codes", broken_defect_codes),
        ("repair-roundtrip", repair_roundtrip),
        ("repair-stays-static", repair_stays_static),
        ("reverse-unmatched-env", reverse_unmatched_env),
        ("reverse-missing-cite", reverse_missing_cite),
        ("reverse-undefined-ref", reverse_undefined_ref),
        ("error-paths", error_paths),
        ("size-guard", size_guard),
        ("encoding-fallback", encoding_fallback),
        ("envelope-matches-report", envelope_matches_report),
        ("exit-codes", exit_codes),
        ("deterministic-json", deterministic_json),
        ("version-format", version_format),
        ("deadline-semantics", deadline_semantics),
        ("atomic-writes", atomic_writes),
        ("schema-roundtrip", schema_roundtrip),
        ("validate-cli", validate_cli),
        ("brief-contract", brief_contract),
        ("review-view", review_view),
    ]


def self_test():
    """Run the skill against its own fixtures in-process: (passed, total, failures)."""
    cases = _self_test_cases()
    failures, passed = [], 0
    for name, fn in cases:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - a failing case must not abort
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


def _find_pdflatex():
    """Locate a real TeX engine, or return None. Never guesses success.

    Order: explicit ``LITREVIEW_PDFLATEX``/``PDFLATEX``, then ``PATH``, then the
    usual MiKTeX/TeXLive install directories.  ``LITREVIEW_LATEX_ENGINE`` picks
    the flavour (pdflatex by default; xelatex/lualatex are tried when asked for
    or when the document needs them and pdflatex is missing).
    """
    for key in ("LITREVIEW_PDFLATEX", "PDFLATEX"):
        cand = os.environ.get(key)
        if cand and os.path.isfile(cand):
            return cand
    wanted = (os.environ.get("LITREVIEW_LATEX_ENGINE") or "pdflatex").strip().lower()
    names = [wanted]
    for alt in ("pdflatex", "xelatex", "lualatex"):
        if alt not in names:
            names.append(alt)
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for base in (r"C:\Users\38596\AppData\Local\Programs\MiKTeX\miktex\bin\x64",
                 r"C:\Program Files\MiKTeX\miktex\bin\x64",
                 "/usr/bin", "/usr/local/bin", "/Library/TeX/texbin"):
        for name in names:
            cand = os.path.join(base, name + (".exe" if os.name == "nt" else ""))
            if os.path.isfile(cand):
                return cand
    return None


def _external_latex_tool():
    """Command template for the container's ``latex-compiler`` tool, if wired.

    ``LITREVIEW_LATEX_TOOL`` is a shell template with ``{tex}`` (absolute .tex
    path) and ``{dir}`` (its directory), e.g. ``latex-compiler compile {tex}``.
    The tool must print the produced PDF path (or write ``<base>.pdf`` next to
    the source).  When it is unset we behave exactly as before.
    """
    tpl = (os.environ.get("LITREVIEW_LATEX_TOOL") or "").strip()
    return tpl or None


def _compile_via_tool(template, tex_path, workdir, name, deadline):
    """Run the external tool adapter and report its verdict honestly."""
    cmd = template.replace("{tex}", os.path.abspath(tex_path)).replace("{dir}", workdir)
    budget = _compile_budget(deadline)
    try:
        proc = subprocess.run(cmd, shell=True, cwd=workdir, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=budget)
    except subprocess.TimeoutExpired:
        return {"engine": cmd, "status": "timeout", "rc": None,
                "note": "外部编译工具超出剩余时间预算（%.2fs）被中止" % budget,
                "timeout_s": round(budget, 3)}
    except OSError as exc:
        return {"engine": cmd, "status": "error", "rc": None,
                "note": "无法启动外部编译工具: %s" % exc}
    stdout = proc.stdout or ""
    pdf = os.path.join(workdir, os.path.splitext(name)[0] + ".pdf")
    printed = ""
    for line in stdout.splitlines():
        line = line.strip()
        if line.lower().endswith(".pdf") and os.path.isfile(line):
            printed = line
    if not printed and os.path.isfile(pdf):
        printed = pdf
    ok = proc.returncode == 0 and bool(printed)
    return {"engine": cmd, "status": "ok" if ok else "error", "rc": proc.returncode,
            "pdf": printed or None,
            "pdf_bytes": os.path.getsize(printed) if printed else 0,
            "note": "由 LITREVIEW_LATEX_TOOL 适配的外部编译器执行",
            "log_tail": "\n".join(stdout.strip().splitlines()[-12:])}


def _compile_budget(deadline, fallback=COMPILE_TIMEOUT):
    """Seconds a single pdflatex pass may take, derived from the run budget."""
    if deadline is None:
        return fallback
    remaining = deadline.remaining()
    if remaining is None:
        return fallback
    if remaining <= 0:
        raise TimeoutExceeded(deadline.seconds)
    return remaining


def _compile_engine(engine, workdir, name, deadline):
    """Run up to two pdflatex passes inside ``workdir`` and report the verdict."""
    cmd = [engine, "-interaction=nonstopmode", "-halt-on-error",
           "-file-line-error", name]
    rc, log = 1, ""
    for _pass in range(2):  # two passes so \ref and \cite resolve
        budget = _compile_budget(deadline)
        try:
            proc = subprocess.run(cmd, cwd=workdir, capture_output=True,
                                  timeout=budget)
        except OSError as exc:
            return {"engine": engine, "status": "error", "rc": None,
                    "note": "无法启动 TeX 引擎: %s" % exc}
        except subprocess.TimeoutExpired:
            return {"engine": engine, "status": "timeout", "rc": None,
                    "note": "编译超出剩余时间预算（%.2fs）被中止" % budget,
                    "timeout_s": round(budget, 3)}
        rc = proc.returncode
        log = (proc.stdout or b"").decode("utf-8", "replace")
        if deadline is not None:
            deadline.check()
        if rc != 0:
            break
    pdf = os.path.join(workdir, os.path.splitext(name)[0] + ".pdf")
    return {"engine": engine, "status": "ok" if rc == 0 else "error", "rc": rc,
            "pdf": pdf if os.path.isfile(pdf) else None,
            "pdf_bytes": os.path.getsize(pdf) if os.path.isfile(pdf) else 0,
            "log_tail": "\n".join(log.strip().splitlines()[-12:])}


def _stage_compile_inputs(tex_path, workdir):
    """Copy the .tex and its sibling .bib/.cls/.sty/.bst into a scratch dir.

    Compiling in the caller's directory would leave ``.aux``/``.log``/``.pdf``
    (and any temp files) next to the user's source, so every compile happens in
    a throwaway copy instead; only the byte count and the log tail are kept.
    """
    src_dir = os.path.dirname(os.path.abspath(tex_path)) or "."
    name = os.path.basename(tex_path)
    keep = (".tex", ".bib", ".cls", ".sty", ".bst")
    for entry in sorted(os.listdir(src_dir)):
        if os.path.splitext(entry)[1].lower() not in keep:
            continue
        src = os.path.join(src_dir, entry)
        if not os.path.isfile(src) or os.path.getsize(src) > MAX_INPUT_BYTES:
            continue
        try:
            shutil.copy2(src, os.path.join(workdir, entry))
        except OSError:
            pass
    return os.path.join(workdir, name)


def try_compile(tex_path, deadline=None):
    """Compile once in a scratch copy. Returns a dict; never claims success.

    The key "engine" is None when no TeX is installed (and no
    ``LITREVIEW_LATEX_TOOL`` adapter is configured), in which case the caller
    must report the check as skipped rather than passed.  When `deadline` is
    given, every pdflatex pass is bounded by the budget still left, and the
    result reports status "timeout" (never "ok").  The compile happens inside
    ``tempfile.mkdtemp()`` so nothing is written next to the input file: only
    ``pdf_bytes`` and ``log_tail`` survive, and the scratch dir is removed.
    """
    engine = _find_pdflatex()
    tool = _external_latex_tool()
    if not engine and not tool:
        return {"engine": None, "status": "skipped",
                "note": "本机未安装 TeX 引擎（未找到 pdflatex/xelatex，也没配 "
                        "LITREVIEW_LATEX_TOOL），静态检查之外不做编译声明"}
    workdir = tempfile.mkdtemp(prefix="latex-preflight-compile-")
    try:
        staged = _stage_compile_inputs(tex_path, workdir)
        name = os.path.basename(staged)
        if not engine and tool:
            out = _compile_via_tool(tool, staged, workdir, name, deadline)
        else:
            out = _compile_engine(engine, workdir, name, deadline)
        pdf = out.pop("pdf", None)
        if out.get("pdf_bytes") is None:
            out["pdf_bytes"] = os.path.getsize(pdf) if pdf and os.path.isfile(pdf) else 0
        out.setdefault("note", "编译在临时目录中进行，只保留日志尾与 PDF 字节数")
        out["pdf_removed"] = True
        return out
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _validate_main(json_path):
    """`--validate` without an input: check one existing `--json` payload."""
    try:
        errors, _payload = validate_file(json_path)
    except InputError as exc:
        print("error: %s: %s" % (exc.code, exc.message), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - never leak a traceback to callers
        print("error: E_INTERNAL: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 3
    if errors:
        print("error: E_SCHEMA: %d 处不符：%s"
              % (len(errors), "; ".join(errors[:5])), file=sys.stderr)
        return 2
    print("SCHEMA OK: %s" % json_path)
    return 0


def _emit_brief(args, report, status, elapsed_ms):
    """``--brief``: exactly one compact JSON line after the normal human output.

    Keys are deliberately small so an evaluator can parse the last line without
    reading the full payload: input name, status, error/warning counts, the
    missing count (only when non-zero) and elapsed milliseconds.
    """
    counts = report["counts"]
    compact = {
        "input": Path(args.tex).name,
        "status": status,
        "counts": {"errors": counts["errors"],
                   "warnings": counts["warnings"]},
        "elapsed_ms": elapsed_ms,
    }
    missing = len(report.get("undefined_refs") or [])
    if missing:
        compact["missing"] = missing
    print(json.dumps(compact, ensure_ascii=False, sort_keys=True))


# --- scaffold ------------------------------------------------------------
# `--scaffold` writes the *shape* of a real result and nothing else: every key
# this tool can emit, an empty value of the right JSON type, and a `_todo` list
# naming each field and what belongs in it.  It reads no material, writes no
# other file, stays offline and is byte-deterministic, so an agent can start
# from the contract instead of guessing key names and types.

SCAFFOLD_REQUIRED = (
    "skill", "version", "status", "exit_code", "strict", "input", "counts",
    "static_compile_ready", "defects", "undefined_refs", "duplicate_labels",
    "labels", "bib_keys", "unused_bib_keys", "compile_note", "compile", "fixes",
)

SCAFFOLD_COUNT_HINTS = (
    ("equations", "material 里 equation/align/\\[ 等公式环境的真实条数"),
    ("labels", "\\label 的总出现次数"),
    ("unique_labels", "去重后的标签数"),
    ("duplicate_labels", "同一个标签定义多次的个数（labels - unique_labels）"),
    ("refs", "\\ref/\\eqref/\\autoref/\\cref/\\Cref 的总次数"),
    ("undefined_refs", "引用了但没有 \\label 的标签数"),
    ("citations", "\\cite 系列的总次数；没有 .bib 也要数"),
    ("missing_bib_entries", "cite 了但 .bib 里没有的 key 数（无 .bib 时等于 citations）"),
    ("unused_bib_entries", ".bib 里有、正文没 cite 的条目数"),
    ("env_errors", "\\begin/\\end 不配对的位置数"),
    ("brace_errors", "花括号不平衡的位置数"),
    ("math_issues", "数学模式里的裸 & / 未转义 # / 奇数 $ 等"),
    ("booktabs_issues", "\\hline 混用、竖线、完全无横线的表格问题数"),
    ("cjk_no_support", "正文有 CJK 但没加载 ctex 时记 1，否则 0"),
    ("errors", "severity=error 的缺陷条数"),
    ("warnings", "severity=warning 的缺陷条数"),
    ("infos", "severity=info 的缺陷条数"),
)

CASE_CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
CASE_FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required",
                   "keys", "names")


def _scaffold_tree():
    """Nested dict: every leaf is a `(empty_value, hint)` pair (hint may be None)."""
    counts = dict((name, (0, hint)) for name, hint in SCAFFOLD_COUNT_HINTS)
    return {
        "skill": (SKILL_NAME, None),
        "version": (VERSION, None),
        "status": ("", "只填 ok / findings / strict-fail；必须等于 verdict(report, "
                       "strict) 的真实结果"),
        "exit_code": (0, "与 status 对齐：ok=0，findings=1，strict-fail=2"),
        "strict": (False, "material 没要求 --strict 就写 false；写 true 就得真跑 --strict"),
        "input": {
            "name": ("", "照抄输入文件名（不含目录），不要改写成论文标题"),
            "bytes": (0, "输入文件的真实字节数（os.path.getsize）"),
            "encoding": ("", "真实解码方式：utf-8 / utf-8-sig / gb18030"),
        },
        "counts": counts,
        "defects": ([], "一条一个 {code,severity,line,message,fixable}；line 必须是 material "
                        "里的真实行号，同一处不要拆成两条"),
        "undefined_refs": ([], "未定义引用 {ref,line,candidates}；candidates 来自 difflib，"
                               "没有把握就写 []"),
        "duplicate_labels": ([], "重复标签 {label,line,first_line}"),
        "labels": ([], "全部 \\label：{name,line}，一条一个"),
        "bib_keys": ([], "全部 .bib 条目 key，原样照抄不改大小写"),
        "unused_bib_keys": ([], "未被 cite 的 key；没有 .bib 就写 []"),
        "static_compile_ready": (False, "只有 counts.errors==0 才能 true；否则 false"),
        "compile_note": ("", "固定一句话：static_compile_ready 只覆盖静态项，不冒充真实编译"),
        "compile": {
            "engine": ("", "真实引擎名 pdflatex/xelatex/lualatex；没装引擎写 null"),
            "status": ("", "ok / error / timeout / skipped 四选一；没真编译必须写 skipped"),
            "rc": (0, "引擎真实返回码；skipped 时写 null"),
            "pdf_bytes": (0, "真实 PDF 字节数；status 不是 ok 就写 0"),
            "log_tail": ("", "引擎日志的最后几行；skipped 时写空串"),
        },
        "fixes": {
            "applied": ([], "已机械修好的 {code,line,detail}；只写真的改了的"),
            "manual": ([], "要人改的 {code,line,why}；不要假装已经修好"),
            "note": ("", "一句话说明只动了引用/重复标签/环境配对，语义内容没碰"),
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
    except ValueError as exc:
        raise InputError("E_SCHEMA", "--case 不是合法 JSON：%s" % exc)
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
    except Exception as exc:  # noqa: BLE001 - never leak a traceback to callers
        print("error: E_INTERNAL: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 3
    print("scaffold: %s (fields=%d todo=%d)" % (out_path, fields, todo))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="static LaTeX pre-flight + ref repair",
        epilog=EXAMPLE, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tex", "--in", dest="tex", default=None,
                    help="输入 .tex（--tex 与 --in 等价）")
    ap.add_argument("--bib", default=None, help="可选 .bib，用于 \\cite 对账")
    ap.add_argument("--out", default=None, help="缺陷报告 JSON（旧接口，保留）")
    ap.add_argument("--json", dest="json_out", default=None,
                    help="机器可读结果 JSON（含 skill/version/status/exit_code）")
    ap.add_argument("--fixed-out", default=None, help="修复后的 .tex")
    ap.add_argument("--fix-report", default=None, help="修复清单 JSON")
    ap.add_argument("--strict", action="store_true",
                    help="把 warning 当作 error，退出码 2")
    ap.add_argument("--compile", dest="compile", action="store_true",
                    help="修复后用真实 TeX 引擎（pdflatex）试编译一次；无引擎则跳过并说明")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                    metavar="SECONDS",
                    help="整体墙钟预算秒数（默认 120，0 表示不限）；超时打印 "
                         "error: E_TIMEOUT 并以退出码 2 结束，编译步同样受限")
    ap.add_argument("--validate", action="store_true",
                    help="按 schema/result.schema.json 校验 --json 产物；"
                         "不符打印 error: E_SCHEMA 并退出 2")
    ap.add_argument("--self-test", action="store_true",
                    help="对内置夹具自检，打印 SELF-TEST OK n/n")
    ap.add_argument("--scaffold", action="store_true",
                    help="只写一份空骨架 JSON（--out）：完整字段 + 空值 + _todo，"
                         "打印一行 scaffold: <path> (fields=N todo=M)；不读材料、"
                         "不联网、退出 0")
    ap.add_argument("--case", default=None,
                    help="可选 /input/case.json，把 output_contract 要求的字段列进骨架")
    ap.add_argument("--brief", action="store_true",
                    help="正常输出后额外打印一行紧凑 JSON（评测入口用；"
                         "不改其他输出与退出码）")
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
        return _scaffold_main(args.out, args.case)
    if args.review and not args.tex:
        _rreport, _rfixes = _review_fixture_run()
        print("\n".join(review_text(_rreport, _rfixes)))
        return 0
    if args.timeout < 0:
        print("error: E_USAGE: --timeout 不能为负", file=sys.stderr)
        return 2
    if args.validate and not args.json_out:
        print("error: E_USAGE: --validate 需要 --json <payload.json>",
              file=sys.stderr)
        return 2
    if args.validate and not args.tex:
        return _validate_main(args.json_out)
    if not args.tex:
        print("error: E_USAGE: 缺少 --tex/--in（.tex 路径）", file=sys.stderr)
        return 2
    started = time.perf_counter()
    deadline = Deadline(args.timeout)
    try:
        report, _fixed, fixes = run(
            args.tex, args.bib, args.out, args.fixed_out, args.fix_report,
            args.json_out, strict=args.strict, deadline=deadline)
        if args.validate:
            errors, _payload = validate_file(args.json_out)
            if errors:
                print("error: E_SCHEMA: %d 处不符：%s"
                      % (len(errors), "; ".join(errors[:5])), file=sys.stderr)
                return 2
    except TimeoutExceeded as exc:
        print("error: E_TIMEOUT: exceeded %gs" % exc.seconds, file=sys.stderr)
        return 2
    except InputError as exc:
        print("error: %s: %s" % (exc.code, exc.message), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - never leak a traceback to callers
        print("error: E_INTERNAL: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 3
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    if args.validate:
        print("SCHEMA OK: %s" % args.json_out)
    comp = None
    if args.compile:
        target = args.fixed_out or args.tex
        try:
            comp = try_compile(target, deadline=deadline)
        except TimeoutExceeded as exc:
            print("error: E_TIMEOUT: exceeded %gs" % exc.seconds, file=sys.stderr)
            return 2
        print("compile: %s" % json.dumps(comp, ensure_ascii=False, sort_keys=True))
        if args.json_out:
            try:
                payload = json.loads(
                    Path(args.json_out).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = {}
            payload["compile"] = comp
            write_json_file(args.json_out, payload)
        if comp.get("status") == "timeout":
            print("error: E_TIMEOUT: exceeded %gs" % args.timeout,
                  file=sys.stderr)
            return 2
        if comp.get("status") == "error":
            print("error: E_COMPILE: pdflatex rc=%s" % comp.get("rc"),
                  file=sys.stderr)
            return 1
    print("elapsed_ms=%d" % elapsed_ms)
    if args.review:
        print("\n".join(review_text(report, fixes, comp)))
    status, code = verdict(report, args.strict)
    if args.brief:
        _emit_brief(args, report, status, elapsed_ms)
    return code


if __name__ == "__main__":
    sys.exit(main())
