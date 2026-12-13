#!/usr/bin/env python3
"""Shared, deterministic helpers for the termbank-builder Skill.

Standard library only.  The module is imported by build_terms.py,
check_terms.py and assemble_result.py; it has no side effects on import.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata

VERSION = "2.0.0"
SKILL_NAME = "termbank-builder"

OUTPUT_FILES = [
    "terms.json",
    "pending.json",
    "sources.json",
    "evidence.json",
    "changes.json",
    "run-log.json",
    "summary.md",
]
REQUIRED_OUTPUTS = list(OUTPUT_FILES)
RESULT_FILE = "result.json"

TERM_REQUIRED = [
    "id",
    "zh",
    "en",
    "subfield",
    "definition",
    "usage_boundary",
    "aliases",
    "evidence_ids",
    "collected",
    "review_status",
]
EVIDENCE_REQUIRED = [
    "id",
    "term_id",
    "source_id",
    "file",
    "quote",
    "location",
    "section",
    "paragraph",
    "line_start",
    "line_end",
    "read_scope",
]
PENDING_REQUIRED = [
    "id",
    "zh",
    "en",
    "reason_code",
    "reason",
    "status",
    "source_id",
    "file",
    "location",
    "quote",
]
SOURCE_REQUIRED = [
    "source_id",
    "title",
    "file",
    "read_scope",
    "status",
    "sha256",
]
CHANGE_REQUIRED = [
    "change_id",
    "term_id",
    "action",
    "before",
    "after",
    "reason",
    "source",
    "status",
]

TERM_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*-\d{3}$")
EVIDENCE_ID_RE = re.compile(r"^EV-\d{3,}$")
PENDING_ID_RE = re.compile(r"^P-\d{3,}$")
CHANGE_ID_RE = re.compile(r"^CH-\d{3,}$")

REVIEW_STATUSES = {"verified", "pending"}
COLLECTED_VALUES = {True, False}
PENDING_STATUSES = {
    "unverified",
    "missing",
    "unread",
    "access_failed",
    "concept_mismatch",
    "change_unverified",
}
CHANGE_ACTIONS = {
    "merge",
    "update",
    "flag_mismatch",
    "add",
    "retire",
    "note",
}
CHANGE_STATUSES = {"applied", "flagged", "rejected"}
SOURCE_STATUSES = {"ok", "missing", "unread", "access_failed"}

PENDING_REASONS = {
    "no_english_pair": "材料中出现中文术语，但未给出可核对的英文对应。",
    "no_chinese_pair": "材料中出现英文术语，但未给出可核对的中文对应。",
    "definition_missing": "已找到中英配对，但原文没有可用于界定含义的表述。",
    "concept_mismatch": "旧表或候选的中英表达在材料语境中指向不同概念。",
    "concept_conflict": "同一中文术语在材料中出现两个不同英文对应，需人工裁决。",
    "source_missing": "申报范围内的概念没有在已提供的材料中出现。",
    "quote_not_found": "旧证据的引文无法在声明的来源原文中逐字找到。",
    "unread": "材料存在但本轮没有实际读取。",
    "access_failed": "来源访问失败，未取得可引用内容。",
    "duplicate_candidate": "同英文（或同中文）的重复词形，但没有合并请求或充分依据。",
    "change_unverified": "变更请求给出的新值无法由现有逐字证据支持，未应用。",
    "out_of_scope": "旧表条目不在本次申报范围内，保留记录但不纳入本轮术语表。",
    "unknown_action": "变更请求动作无法识别。",
}

UNSPECIFIED_BOUNDARY = "未在来源中给出边界说明；仅按上述原文语境使用。"
DEFINITION_CUES = ("是描述", "是", "指", "称为", "定义为", "表示", "描述")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|secret|password|bearer|access[_-]?token)\b\s*[:=]\s*\S{8,}"
)


class InputError(Exception):
    """Raised when the case input cannot be interpreted."""


# ---------------------------------------------------------------------------
# Text / JSON helpers
# ---------------------------------------------------------------------------


def read_text(path):
    with open(path, "r", encoding="utf-8", newline=None) as handle:
        return handle.read()


def load_json(path, label=None):
    label = label or os.path.basename(path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise InputError("missing JSON file: %s" % label) from exc
    except json.JSONDecodeError as exc:
        raise InputError("invalid JSON in %s: %s" % (label, exc)) from exc


def dump_json(path, payload):
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def norm_zh(value):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value)
    value = re.sub(r"\s+", "", value)
    return value.strip("，。；：、（）()[]【】《》“”\"'·-—_ ")


def norm_en(value):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value).lower()
    value = re.sub(r"\s+", " ", value).strip()
    return value.strip(".,;:()[]{}<>\"'·-—_ ")


def is_chinese(value):
    return bool(re.search(r"[\u4e00-\u9fff]", value or ""))


def is_english(value):
    return bool(re.search(r"[A-Za-z]", value or "")) and not is_chinese(value or "")


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def relpath(path, base):
    """Return a POSIX-style path relative to base; reject escapes."""
    absolute = os.path.abspath(path)
    base_abs = os.path.abspath(base)
    try:
        common = os.path.commonpath([absolute, base_abs])
    except ValueError:
        common = ""
    if common != base_abs:
        raise InputError("material path escapes the case directory: %s" % path)
    relative = os.path.relpath(absolute, base_abs)
    return relative.replace(os.sep, "/")


def safe_join(base, relative):
    """Join a declared relative material path and keep it inside base."""
    if os.path.isabs(relative):
        raise InputError("absolute material path is not allowed: %s" % relative)
    joined = os.path.abspath(os.path.join(base, relative))
    base_abs = os.path.abspath(base)
    if os.path.commonpath([joined, base_abs]) != base_abs:
        raise InputError("material path escapes the case directory: %s" % relative)
    return joined


# ---------------------------------------------------------------------------
# Source cards, anchors and sentence extraction
# ---------------------------------------------------------------------------


def line_start_at(text, index):
    return text.rfind("\n", 0, index) + 1


def line_end_at(text, index):
    end = text.find("\n", index)
    return len(text) if end < 0 else end


def line_span(text, index):
    return line_start_at(text, index), line_end_at(text, index)


def section_bounds(text, index):
    matches = list(HEADING_RE.finditer(text))
    start = 0
    title = "正文"
    end = len(text)
    for position, match in enumerate(matches):
        if match.start() <= index:
            start = match.end()
            title = match.group(2).strip()
            end = (
                matches[position + 1].start()
                if position + 1 < len(matches)
                else len(text)
            )
        else:
            end = match.start()
            break
    return start, end, title


def locate_quote(text, quote, from_index=0):
    """Return a deterministic anchor for a verbatim quote, or None."""
    index = text.find(quote, from_index)
    if index < 0:
        return None
    section_start, _, section = section_bounds(text, index)
    prefix = text[section_start:index]
    paragraph = 1 + len(re.findall(r"\n[ \t]*\n", prefix))
    if re.search(r"\n[ \t]*\n[ \t]*$", prefix):
        paragraph += 1
    line_start = text.count("\n", 0, index) + 1
    line_end = text.count("\n", 0, index + max(len(quote) - 1, 0)) + 1
    location = "%s / 第%d段 / L%d" % (section, paragraph, line_start)
    if line_end != line_start:
        location += "-L%d" % line_end
    return {
        "section": section,
        "paragraph": paragraph,
        "line_start": line_start,
        "line_end": line_end,
        "location": location,
    }


def sentence_span(text, index):
    start = max(
        text.rfind("。", 0, index),
        text.rfind("！", 0, index),
        text.rfind("？", 0, index),
        text.rfind("\n", 0, index),
    ) + 1
    candidates = [
        pos
        for pos in (
            text.find("。", index),
            text.find("！", index),
            text.find("？", index),
            text.find("\n", index),
        )
        if pos >= 0
    ]
    end = min(candidates) + 1 if candidates else len(text)
    while start < end and text[start] in " \t\r\n":
        start += 1
    return start, end


def sentence_quote(text, index):
    start, end = sentence_span(text, index)
    quote = text[start:end].strip()
    if quote:
        start = text.find(quote, start)
        end = start + len(quote)
    return start, end, quote


def line_quote(text, index):
    start, end = line_span(text, index)
    quote = text[start:end].strip()
    if quote:
        start = text.find(quote, start)
        end = start + len(quote)
    return start, end, quote


def is_table_row(line):
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return False
    cells = [cell.strip() for cell in stripped.strip("|").split("|")]
    return bool(cells) and not all(re.fullmatch(r":?-{2,}:?", cell or "") for cell in cells)


def table_cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def is_bullet(line):
    return bool(re.match(r"^\s*[-*]\s+", line))


def strip_trailing(value):
    return (value or "").strip().rstrip("。；;，, ").strip()


BOUNDARY_CLAUSE = re.compile(
    r"[，,；;]\s*(?:需与|应同|不能与|仅适用于|不包括|仅指)"
)


def clean_definition(value):
    """Drop a trailing usage-boundary clause from a definition candidate."""
    value = BOUNDARY_CLAUSE.split(value or "", maxsplit=1)[0]
    return strip_trailing(value)


def extract_boundary(quote):
    match = re.search(r"(?:使用)?边界\s*[：:]\s*(.+?)(?=[。；;]|$)", quote)
    if match:
        value = strip_trailing(match.group(1))
        if value and value in quote:
            return value
    match = re.search(
        r"(需与[^。；;]*|应同[^。；;]*|不能与[^。；;]*|仅适用于[^。；;]*|"
        r"不包括[^。；;]*|仅指[^。；;]*)",
        quote,
    )
    if match:
        value = strip_trailing(match.group(1))
        if value and value in quote:
            return value
    return UNSPECIFIED_BOUNDARY


def prose_definition(quote, after_pair):
    """Extract a definition clause that is a verbatim substring of quote."""
    for cue in DEFINITION_CUES:
        match = re.match(r"\s*" + re.escape(cue) + r"\s*(.+?)(?=[。；;]|$)", after_pair)
        if match:
            value = clean_definition(match.group(1))
            if value and value in quote:
                return value
    return None


def parse_bullet_line(line):
    """Parse ``- **中文（English）**：定义。边界：...`` style glossary lines."""
    match = re.match(r"^\s*[-*]\s+(?:\*\*)?(.+?)(?:\*\*)?\s*[：:]\s*(.+)$", line)
    if not match:
        return None
    head, body = match.group(1).strip(), match.group(2).strip()
    pair = re.match(
        r"^(?P<zh>.+?)\s*[（(]\s*(?P<en>[A-Za-z][A-Za-z0-9 .,'’\-–/&]{1,60}?)\s*[)）]$",
        head,
    )
    if not pair:
        pair = re.match(r"^(?P<zh>[\u4e00-\u9fff][^（(：:]*)\s*[：:]\s*(?P<en>.+)$", head)
    if not pair:
        return None
    zh = pair.group("zh").strip()
    en = pair.group("en").strip()
    if not is_chinese(zh) or not is_english(en):
        return None
    boundary = extract_boundary(body)
    if boundary == UNSPECIFIED_BOUNDARY:
        pieces = re.split(r"(?:使用)?边界\s*[：:]", body, maxsplit=1)
        definition = clean_definition(pieces[0])
    else:
        pieces = re.split(r"(?:使用)?边界\s*[：:]", body, maxsplit=1)
        definition = clean_definition(pieces[0])
    if not definition or definition not in line:
        definition = None
    return {"zh": zh, "en": en, "definition": definition, "boundary": boundary}


# ---------------------------------------------------------------------------
# Pair search
# ---------------------------------------------------------------------------


def pair_patterns(zh):
    # The Chinese lookbehind is intentionally absent: a term is often preceded
    # by a particle ("材料的孔容（pore volume）").  find_pair_spans filters a
    # suffix inside a longer compound ("微孔孔容") by inspecting the preceding
    # character instead of using a brittle regex boundary.
    escaped = re.escape(zh)
    return [
        re.compile(
            r"(" + escaped + r")\s*[（(]\s*([A-Za-z][A-Za-z0-9 .,'’\-–/&]{0,60}?)\s*[)）]"
        ),
        re.compile(
            r"([A-Za-z][A-Za-z0-9 .,'’\-–/&]{1,60}?)\s*[（(]\s*("
            + escaped
            + r")\s*[)）]"
        ),
    ]


ALLOWED_ZH_PREV = set(
    " \t\r\n，。；：、（）()[]【】《》“”\"'·-—_的在了是为与和及对将把用由从或即其该本"
)


def find_pair_spans(text, zh):
    """Find exact ``zh（en）`` / ``en（zh）`` spans, deduplicated by position."""
    spans = []
    for pattern_index, pattern in enumerate(pair_patterns(zh)):
        for match in pattern.finditer(text):
            if pattern_index == 0 and match.start() > 0:
                previous = text[match.start() - 1]
                if is_chinese(previous) and previous not in ALLOWED_ZH_PREV:
                    continue
            if pattern_index == 0:
                en = match.group(2).strip()
            else:
                en = match.group(1).strip()
            en = en.strip(" ,.;")
            if not is_english(en):
                continue
            span = (match.start(), match.end(), en)
            if span not in spans:
                spans.append(span)
    spans.sort()
    return spans


def find_term_occurrences(text, zh):
    """Find exact term occurrences for pending evidence (avoid longer compounds)."""
    positions = []
    for match in re.finditer(re.escape(zh), text):
        if match.start() > 0:
            previous = text[match.start() - 1]
            if is_chinese(previous) and previous not in ALLOWED_ZH_PREV:
                continue
        positions.append(match.start())
    return positions


def parse_structured_occurrences(text, source_meta, base):
    """Return table/bullet occurrences for every zh term found on a line."""
    results = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        if is_table_row(line):
            cells = table_cells(line)
            if len(cells) >= 2 and is_chinese(cells[0]) and is_english(cells[1]):
                zh = re.sub(r"（.*?）|\(.*?\)", "", cells[0]).strip()
                en = re.sub(r"（.*?）|\(.*?\)", "", cells[1]).strip()
                definition = strip_trailing(cells[2]) if len(cells) >= 3 else None
                boundary = strip_trailing(cells[3]) if len(cells) >= 4 else None
                if definition and definition not in line:
                    definition = None
                if boundary and boundary not in line:
                    boundary = None
                results.append(
                    make_occurrence(
                        text, source_meta, base, zh, en, definition,
                        boundary or UNSPECIFIED_BOUNDARY, offset, line,
                    )
                )
        elif is_bullet(line):
            parsed = parse_bullet_line(line)
            if parsed:
                results.append(
                    make_occurrence(
                        text, source_meta, base, parsed["zh"], parsed["en"],
                        parsed["definition"], parsed["boundary"], offset, line,
                    )
                )
        offset += len(raw_line)
    return results


def make_occurrence(text, source_meta, base, zh, en, definition, boundary, offset, quote):
    anchor = locate_quote(text, quote, offset)
    if anchor is None:
        anchor = locate_quote(text, quote)
    if anchor is None:
        return None
    return {
        "zh": zh,
        "en": en,
        "definition": definition if definition and definition in quote else None,
        "boundary": boundary if boundary and boundary in quote else UNSPECIFIED_BOUNDARY,
        "quote": quote,
        "source_id": source_meta["source_id"],
        "file": source_meta["file"],
        "read_scope": source_meta.get("read_scope", "全文"),
        "kind": "table" if is_table_row(quote) else "glossary",
        "order": offset,
        **anchor,
    }


def prose_occurrences(text, source_meta, zh):
    """Find prose ``zh（en）`` spans and extract definition/boundary verbatim."""
    results = []
    for start, end, en in find_pair_spans(text, zh):
        # Skip spans already inside a table row or a glossary bullet: those were
        # handled by parse_structured_occurrences with a fuller quote.
        line_start, line_end = line_span(text, start)
        line = text[line_start:line_end]
        if is_table_row(line) or (is_bullet(line) and "**" in line):
            continue
        q_start, q_end, quote = sentence_quote(text, start)
        if not quote or start < q_start or end > q_end:
            q_start, q_end, quote = line_quote(text, start)
        after = text[end:q_end]
        definition = prose_definition(quote, after)
        boundary = extract_boundary(quote)
        anchor = locate_quote(text, quote, start)
        if anchor is None:
            continue
        results.append(
            {
                "zh": zh,
                "en": en,
                "definition": definition,
                "boundary": boundary,
                "quote": quote,
                "source_id": source_meta["source_id"],
                "file": source_meta["file"],
                "read_scope": source_meta.get("read_scope", "全文"),
                "kind": "prose",
                "order": start,
                **anchor,
            }
        )
    return results


def pending_occurrence(text, source_meta, zh):
    """Best-effort sentence anchor for a term that has no English pair."""
    positions = find_term_occurrences(text, zh)
    if not positions:
        return None
    q_start, q_end, quote = sentence_quote(text, positions[0])
    anchor = locate_quote(text, quote, positions[0])
    if anchor is None:
        return None
    return {
        "zh": zh,
        "en": None,
        "definition": None,
        "boundary": None,
        "quote": quote,
        "source_id": source_meta["source_id"],
        "file": source_meta["file"],
        "read_scope": source_meta.get("read_scope", "全文"),
        "kind": "mention",
        "order": positions[0],
        **anchor,
    }


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _append(errors, warnings, level, message):
    if level == "ERR":
        errors.append(message)
    else:
        warnings.append(message)


def _require_fields(item, fields, label, errors):
    if not isinstance(item, dict):
        errors.append("%s is not an object" % label)
        return False
    for field in fields:
        if field not in item:
            errors.append("%s missing field %s" % (label, field))
    return True


def _load_json_file(path, label, errors):
    if not os.path.exists(path):
        errors.append("missing %s" % label)
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception as exc:  # noqa: BLE001 - report, never crash on user data
        errors.append("invalid JSON %s: %s" % (label, exc))
        return None


def _load_case_materials(case_path):
    case = load_json(case_path, "case.json")
    base = os.path.dirname(os.path.abspath(case_path))
    materials = case.get("materials") or {}
    defaults = {
        "sources": "sources.json",
        "brief": "brief.json",
        "task": "task.md",
    }
    paths = {}
    for key, default in defaults.items():
        declared = materials.get(key, default)
        candidate = safe_join(base, declared) if declared else None
        paths[key] = candidate
    return case, base, paths


def validate_outputs(case_path, out_dir, require_result=False):
    """Validate an output directory against its case materials.

    Returns a dict with errors, warnings and loaded payloads.  It never raises
    for malformed user data; all problems are accumulated in ``errors``.
    """
    errors = []
    warnings = []
    stats = {}
    payload = {}

    try:
        case, base, material_paths = _load_case_materials(case_path)
    except InputError as exc:
        return {
            "errors": [str(exc)],
            "warnings": [],
            "stats": {},
            "payload": {},
            "case": {},
        }

    case_id = str(case.get("case_id") or "")
    target_count = case.get("target_count") or case.get("brief_target_count")
    brief_path = material_paths.get("brief")
    if not target_count and brief_path and os.path.exists(brief_path):
        try:
            brief = load_json(brief_path, "brief.json")
            if isinstance(brief, dict):
                target_count = brief.get("target_count")
        except InputError as exc:
            errors.append(str(exc))

    for name in REQUIRED_OUTPUTS:
        if not os.path.exists(os.path.join(out_dir, name)):
            errors.append("missing %s" % name)

    terms = _load_json_file(os.path.join(out_dir, "terms.json"), "terms.json", errors)
    evidence = _load_json_file(os.path.join(out_dir, "evidence.json"), "evidence.json", errors)
    pending = _load_json_file(os.path.join(out_dir, "pending.json"), "pending.json", errors)
    sources = _load_json_file(os.path.join(out_dir, "sources.json"), "sources.json", errors)
    changes = _load_json_file(os.path.join(out_dir, "changes.json"), "changes.json", errors)
    run_log = _load_json_file(os.path.join(out_dir, "run-log.json"), "run-log.json", errors)
    result = None
    result_path = os.path.join(out_dir, RESULT_FILE)
    if os.path.exists(result_path):
        result = _load_json_file(result_path, RESULT_FILE, errors)
    elif require_result:
        errors.append("missing %s" % RESULT_FILE)

    for key, value, label in (
        ("terms", terms, "terms.json"),
        ("evidence", evidence, "evidence.json"),
        ("pending", pending, "pending.json"),
        ("sources", sources, "sources.json"),
        ("changes", changes, "changes.json"),
        ("run-log", run_log, "run-log.json"),
        ("result", result, RESULT_FILE),
    ):
        if value is None and os.path.exists(os.path.join(out_dir, label)):
            value = []
        payload[key] = value

    # -- sources ----------------------------------------------------------
    source_map = {}
    source_by_file = {}
    file_texts = {}
    if not isinstance(sources, list) or not sources:
        errors.append("sources.json must be a non-empty list")
        sources = []
    for index, source in enumerate(sources):
        label = "source[%d]" % index
        if not _require_fields(source, SOURCE_REQUIRED, label, errors):
            continue
        sid = source.get("source_id")
        if not isinstance(sid, str) or not sid:
            errors.append("%s has invalid source_id" % label)
            continue
        if sid in source_map:
            errors.append("duplicate source_id %s" % sid)
            continue
        source_map[sid] = source
        relative = source.get("file")
        if not isinstance(relative, str) or not relative:
            errors.append("source %s has invalid file" % sid)
            continue
        if relative in source_by_file:
            errors.append(
                "source file counted twice: %s (%s, %s)"
                % (relative, source_by_file[relative], sid)
            )
        source_by_file[relative] = sid
        status = source.get("status")
        if status not in SOURCE_STATUSES:
            errors.append("source %s has bad status %r" % (sid, status))
        if status == "ok":
            try:
                absolute = safe_join(base, relative)
            except InputError as exc:
                errors.append(str(exc))
                continue
            if not os.path.exists(absolute):
                errors.append("source %s file not found: %s" % (sid, relative))
                continue
            text = read_text(absolute)
            file_texts[relative] = text
            expected_hash = source.get("sha256")
            actual_hash = sha256_text(text)
            if not expected_hash:
                warnings.append("source %s has no sha256" % sid)
            elif expected_hash != actual_hash:
                errors.append("source %s sha256 mismatch" % sid)
            read_scope = source.get("read_scope")
            if not read_scope:
                errors.append("source %s has empty read_scope" % sid)

    # Declared sources in the case must all appear in output sources.json.
    declared_sources = []
    source_decl_path = material_paths.get("sources")
    if source_decl_path and os.path.exists(source_decl_path):
        try:
            declared = load_json(source_decl_path, "sources.json (input)")
            if isinstance(declared, dict):
                declared = declared.get("sources") or []
            if isinstance(declared, list):
                declared_sources = [str(item.get("source_id")) for item in declared if isinstance(item, dict)]
        except InputError as exc:
            errors.append(str(exc))
    elif isinstance(case.get("sources"), list):
        declared_sources = [str(item.get("source_id")) for item in case["sources"] if isinstance(item, dict)]
    for sid in declared_sources:
        if sid not in source_map:
            errors.append("declared source %s missing from sources.json" % sid)

    # -- terms ------------------------------------------------------------
    term_map = {}
    seen_pairs = {}
    if not isinstance(terms, list) or not terms:
        errors.append("terms.json must be a non-empty list")
        terms = []
    for index, term in enumerate(terms):
        label = "term[%d]" % index
        if not _require_fields(term, TERM_REQUIRED, label, errors):
            continue
        tid = term.get("id")
        if not isinstance(tid, str) or not TERM_ID_RE.match(tid):
            errors.append("%s has invalid id %r" % (label, tid))
            continue
        if tid in term_map:
            errors.append("duplicate term id %s" % tid)
            continue
        term_map[tid] = term
        if not term.get("zh") or not isinstance(term.get("zh"), str):
            errors.append("term %s has empty zh" % tid)
        if not term.get("en") or not isinstance(term.get("en"), str):
            errors.append("term %s has empty en" % tid)
        if not term.get("definition"):
            errors.append("term %s has empty definition" % tid)
        if not term.get("usage_boundary"):
            errors.append("term %s has empty usage_boundary" % tid)
        if not isinstance(term.get("aliases"), list):
            errors.append("term %s aliases must be a list" % tid)
        if not isinstance(term.get("evidence_ids"), list) or not term.get("evidence_ids"):
            errors.append("term %s must reference at least one evidence id" % tid)
        if term.get("collected") not in COLLECTED_VALUES:
            errors.append("term %s collected must be true/false" % tid)
        if term.get("review_status") not in REVIEW_STATUSES:
            errors.append("term %s has bad review_status" % tid)
        pair = (norm_zh(term.get("zh", "")), norm_en(term.get("en", "")))
        if pair in seen_pairs:
            errors.append(
                "duplicate zh/en pair %s / %s (%s and %s)"
                % (term.get("zh"), term.get("en"), seen_pairs[pair], tid)
            )
        seen_pairs[pair] = tid

    # -- evidence ---------------------------------------------------------
    evidence_map = {}
    term_quotes = {}
    if not isinstance(evidence, list):
        errors.append("evidence.json must be a list")
        evidence = []
    for index, item in enumerate(evidence):
        label = "evidence[%d]" % index
        if not _require_fields(item, EVIDENCE_REQUIRED, label, errors):
            continue
        eid = item.get("id")
        if not isinstance(eid, str) or not EVIDENCE_ID_RE.match(eid):
            errors.append("%s has invalid id %r" % (label, eid))
            continue
        if eid in evidence_map:
            errors.append("duplicate evidence id %s" % eid)
            continue
        evidence_map[eid] = item
        tid = item.get("term_id")
        if tid not in term_map:
            errors.append("evidence %s references unknown term %r" % (eid, tid))
        sid = item.get("source_id")
        if sid not in source_map:
            errors.append("evidence %s references unknown source %r" % (eid, sid))
        relative = item.get("file")
        if not isinstance(relative, str):
            errors.append("evidence %s has invalid file" % eid)
            continue
        if relative not in file_texts:
            errors.append("evidence %s file not loaded: %s" % (eid, relative))
            continue
        quote = item.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append("evidence %s has empty quote" % eid)
            continue
        if quote != quote.strip():
            warnings.append("evidence %s quote has leading/trailing whitespace" % eid)
        if len(quote) < 2:
            errors.append("evidence %s quote is too short" % eid)
        text = file_texts[relative]
        if quote not in text:
            errors.append("evidence %s quote not found verbatim in %s: %s" % (eid, relative, quote[:60]))
        else:
            anchor = locate_quote(text, quote)
            if item.get("location") and anchor and item.get("location") != anchor["location"]:
                warnings.append(
                    "evidence %s location does not match recomputed anchor (%s != %s)"
                    % (eid, item.get("location"), anchor["location"])
                )
            if item.get("line_start") and anchor and item.get("line_start") != anchor["line_start"]:
                warnings.append("evidence %s line_start does not match quote" % eid)
        term_quotes.setdefault(tid, []).append(quote)

    for tid, term in term_map.items():
        for eid in term.get("evidence_ids") or []:
            if eid not in evidence_map:
                errors.append("term %s references unknown evidence %s" % (tid, eid))
            elif evidence_map[eid].get("term_id") != tid:
                errors.append("evidence %s term_id does not match term %s" % (eid, tid))
        quotes = term_quotes.get(tid, [])
        zh_text = term.get("zh") or ""
        en_text = term.get("en") or ""
        if quotes and not any(
            zh_text and zh_text in quote and en_text and en_text.lower() in quote.lower()
            for quote in quotes
        ):
            errors.append(
                "term %s zh/en pair is not present verbatim in one evidence quote: %s / %s"
                % (tid, zh_text, en_text)
            )
        definition = term.get("definition") or ""
        if definition and quotes and not any(definition in quote for quote in quotes):
            errors.append(
                "term %s definition is not a verbatim substring of its evidence: %s"
                % (tid, definition)
            )
        boundary = term.get("usage_boundary") or ""
        if boundary and boundary != UNSPECIFIED_BOUNDARY and quotes:
            if not any(boundary in quote for quote in quotes):
                errors.append(
                    "term %s usage_boundary is neither evidence-backed nor the documented fallback: %s"
                    % (tid, boundary)
                )
        if not term.get("evidence_ids"):
            errors.append("term %s has no evidence_ids" % tid)
        if term.get("evidence_ids") and not any(
            evidence_map.get(eid, {}).get("quote") for eid in term.get("evidence_ids") or []
        ):
            errors.append("term %s has no usable evidence quote" % tid)

    # -- pending ----------------------------------------------------------
    pending_map = {}
    if not isinstance(pending, list):
        errors.append("pending.json must be a list")
        pending = []
    for index, item in enumerate(pending):
        label = "pending[%d]" % index
        if not _require_fields(item, PENDING_REQUIRED, label, errors):
            continue
        pid = item.get("id")
        if not isinstance(pid, str) or not PENDING_ID_RE.match(pid):
            errors.append("%s has invalid id %r" % (label, pid))
            continue
        if pid in pending_map:
            errors.append("duplicate pending id %s" % pid)
            continue
        pending_map[pid] = item
        if item.get("status") not in PENDING_STATUSES:
            errors.append("pending %s has bad status %r" % (pid, item.get("status")))
        if item.get("reason_code") not in PENDING_REASONS:
            errors.append("pending %s has unknown reason_code %r" % (pid, item.get("reason_code")))
        if not item.get("reason"):
            errors.append("pending %s has empty reason" % pid)
        quote = item.get("quote")
        if quote:
            sid = item.get("source_id")
            relative = item.get("file")
            if sid not in source_map:
                errors.append("pending %s quote has unknown source %r" % (pid, sid))
            elif relative not in file_texts:
                errors.append("pending %s quote file not loaded: %r" % (pid, relative))
            elif quote not in file_texts[relative]:
                errors.append("pending %s quote not found verbatim in %s" % (pid, relative))

    # -- changes ----------------------------------------------------------
    known_ids = set(term_map) | set(pending_map)
    for term in term_map.values():
        for old_id in term.get("old_ids") or []:
            if isinstance(old_id, str):
                known_ids.add(old_id)
    for item in pending_map.values():
        if isinstance(item.get("related_old_id"), str):
            known_ids.add(item["related_old_id"])
    for change in changes if isinstance(changes, list) else []:
        for holder in ("before", "after"):
            value = change.get(holder)
            if isinstance(value, dict) and isinstance(value.get("term_id"), str):
                known_ids.add(value["term_id"])
    if not isinstance(changes, list):
        errors.append("changes.json must be a list")
        changes = []
    change_map = {}
    for index, change in enumerate(changes):
        label = "change[%d]" % index
        if not _require_fields(change, CHANGE_REQUIRED, label, errors):
            continue
        cid = change.get("change_id")
        if not isinstance(cid, str) or not CHANGE_ID_RE.match(cid):
            errors.append("%s has invalid change_id %r" % (label, cid))
            continue
        if cid in change_map:
            errors.append("duplicate change_id %s" % cid)
            continue
        change_map[cid] = change
        if change.get("action") not in CHANGE_ACTIONS:
            errors.append("change %s has bad action %r" % (cid, change.get("action")))
        if change.get("status") not in CHANGE_STATUSES:
            errors.append("change %s has bad status %r" % (cid, change.get("status")))
        if not change.get("reason"):
            errors.append("change %s has empty reason" % cid)
        if not change.get("source"):
            errors.append("change %s has empty source" % cid)
        if change.get("term_id") not in known_ids:
            errors.append("change %s references unknown term %r" % (cid, change.get("term_id")))
        if change.get("before") is None and change.get("after") is None:
            errors.append("change %s has neither before nor after" % cid)
        if change.get("action") == "merge":
            before = change.get("before")
            if not isinstance(before, dict) or not before.get("term_id"):
                errors.append("change %s merge must record before.term_id" % cid)

    # -- run log ----------------------------------------------------------
    if not isinstance(run_log, list) or not run_log:
        errors.append("run-log.json must be a non-empty list")
        run_log = []
    previous_step = 0
    for index, step in enumerate(run_log):
        label = "run-log[%d]" % index
        if not isinstance(step, dict):
            errors.append("%s is not an object" % label)
            continue
        for key in ("step", "action", "target", "result"):
            if key not in step:
                errors.append("%s missing %s" % (label, key))
        if isinstance(step.get("step"), int):
            if step["step"] <= previous_step:
                warnings.append("run-log step numbers are not strictly increasing")
            previous_step = step["step"]

    # -- summary ----------------------------------------------------------
    summary_path = os.path.join(out_dir, "summary.md")
    summary = ""
    if os.path.exists(summary_path):
        summary = read_text(summary_path)
        if not summary.strip():
            errors.append("summary.md is empty")
        if case_id and case_id not in summary:
            warnings.append("summary.md does not mention case_id %s" % case_id)
        if terms:
            marker = "收录术语：%d" % len(terms)
            if marker not in summary:
                warnings.append("summary.md does not contain %r" % marker)
        if pending:
            marker = "待补证：%d" % len(pending)
            if marker not in summary:
                warnings.append("summary.md does not contain %r" % marker)

    count_terms = len(term_map)
    count_pending = len(pending_map)
    count_evidence = len(evidence_map)
    count_changes = len(change_map)
    stats = {
        "terms": count_terms,
        "pending": count_pending,
        "evidence": count_evidence,
        "changes": count_changes,
        "sources": len(source_map),
        "verified": sum(1 for term in term_map.values() if term.get("review_status") == "verified"),
    }

    if target_count:
        try:
            target = int(target_count)
        except (TypeError, ValueError):
            target = 0
        stats["target_count"] = target
        stats["target_met"] = count_terms >= target
        if target and count_terms < target and "未达" not in summary:
            errors.append(
                "terms=%d is below target_count=%d; summary.md must state 未达目标"
                % (count_terms, target)
            )

    # -- result.json (optional unless require_result) ---------------------
    if isinstance(result, dict):
        if case_id and result.get("case_id") != case_id:
            errors.append("result.json case_id mismatch")
        if result.get("status") not in {"ok", "partial", "failed"}:
            errors.append("result.json has bad status")
        block = result.get("result")
        if not isinstance(block, dict):
            errors.append("result.json missing result object")
        else:
            for key, expected in (
                ("terms", count_terms),
                ("pending", count_pending),
                ("changes", count_changes),
            ):
                if block.get(key) != expected:
                    errors.append(
                        "result.json result.%s=%r but outputs have %d"
                        % (key, block.get(key), expected)
                    )
        if not isinstance(result.get("evidence"), list):
            errors.append("result.json evidence must be a list")
        if not isinstance(result.get("uncertainties"), list):
            errors.append("result.json uncertainties must be a list")
    elif require_result:
        errors.append("result.json is required")

    # -- red lines --------------------------------------------------------
    for name in REQUIRED_OUTPUTS + ([RESULT_FILE] if result else []):
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            continue
        try:
            content = read_text(path)
        except Exception:  # noqa: BLE001
            continue
        if SECRET_RE.search(content):
            errors.append("%s appears to contain a credential" % name)

    return {
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
        "payload": payload,
        "case": case,
        "summary": summary,
    }
