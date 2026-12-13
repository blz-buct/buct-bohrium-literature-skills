#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the academic-deck skill (Python 3.8+, standard library only).

Nothing in this module imports third-party packages, so importing it never makes
python-pptx or Pillow a hard requirement.
"""
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

MAX_TEXT_BYTES = 4_000_000
TEXT_EXT = {".md", ".markdown", ".txt", ".docx", ".pdf", ".tex", ".rst", ".json", ".csv"}
INSTruction_NAMES = {"case.json", "task.md", "versions.json", "capability_scope.json",
                     "resources.yaml", "environment.yaml", "readme.md"}

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def setup_stdout():
    """Make Windows consoles print UTF-8 instead of raising UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg, err=False):
    """Small stdout/stderr logger shared by the scripts (never raises)."""
    stream = sys.stderr if err else sys.stdout
    try:
        stream.write(str(msg) + "\n")
        stream.flush()
    except Exception:
        pass


def read_text(path):
    """Read a text-ish file with a small encoding ladder; never raises."""
    p = Path(path)
    try:
        raw = p.read_bytes()[:MAX_TEXT_BYTES]
    except Exception:
        return ""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    for enc in ("utf-8", "utf-16", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(p)


def read_json(path, default=None):
    try:
        # utf-8-sig: playground harnesses and Windows editors happily emit a BOM,
        # and json.loads refuses it.
        return json.loads(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
    except Exception:
        return default


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def file_info(path, base=None):
    p = Path(path)
    info = {"path": str(p), "exists": p.is_file()}
    if p.is_file():
        info["bytes"] = p.stat().st_size
        info["sha256"] = sha256_file(p)
        if base:
            try:
                info["rel"] = str(p.resolve().relative_to(Path(base).resolve())).replace("\\", "/")
            except Exception:
                info["rel"] = p.name
    return info


def norm_space(s):
    return re.sub(r"\s+", " ", s or "").strip()


def strip_speaker_notes_noise(s):
    """Remove markdown emphasis/links while keeping the words verbatim."""
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s or "")
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", s)
    return norm_space(s)


SENT_SPLIT = re.compile(r"(?<=[。！？!?])\s*|(?<=[.;；])\s+(?=[A-Z0-9\u4e00-\u9fff\"'“（(])")


def sentences(text):
    """Split into sentences, preserving the original wording (quotes stay verbatim)."""
    text = norm_space(text)
    if not text:
        return []
    parts = [p.strip() for p in SENT_SPLIT.split(text) if p and p.strip()]
    out = []
    for p in parts:
        # a lone trailing punctuation fragment gets merged back into the previous sentence
        if out and len(p) <= 2:
            out[-1] = out[-1] + p
        else:
            out.append(p)
    return out


CLIP_BOUNDARY = "，,；;：:、)）]】 \t"


def clip(s, limit, ellipsis="…"):
    """Clip a verbatim sentence at a clause boundary; never cut mid-word if avoidable."""
    s = norm_space(s)
    if len(s) <= limit:
        return s
    cut = s[: max(1, limit - 1)]
    idx = max(cut.rfind(ch) for ch in CLIP_BOUNDARY)
    if idx >= limit * 0.55:
        cut = cut[:idx]
    cut = cut.rstrip(CLIP_BOUNDARY + "。.")
    if not cut:
        cut = s[: max(1, limit - 1)]
    return cut + ellipsis


def cjk_ratio(text):
    if not text:
        return 0.0
    return len(CJK_RE.findall(text)) / float(max(1, len(text)))


def text_units(text):
    """Rough advance width in em: CJK/full-width glyphs count 1.0, Latin 0.55."""
    return sum(1.0 if ord(ch) > 127 else 0.55 for ch in str(text or ""))


def fit_bullets(bullets, width_in, height_in, sizes=(22, 21, 20, 19, 18, 17, 16, 15)):
    """Pick the largest bullet size (pt) that should fit a box, plus paragraph space.

    A layout estimate, not a text engine: both backends use it so the python-pptx
    and stdlib decks stay visually close, and check_deck.py re-checks the result.
    """
    items = [b for b in bullets if str(b).strip()]
    if not items:
        return sizes[0], 12
    for size in sizes:
        space = max(8, int(size * 0.7))
        cap = max(8.0, width_in * 72.0 / size)
        lines = sum(max(1, int(-(-text_units(b) // cap))) for b in items)
        est = (lines * size * 1.2 * 1.2 + (len(items) - 1) * space) / 72.0
        if est <= height_in:
            return size, space
    return sizes[-1], max(6, int(sizes[-1] * 0.6))


def detect_language(text, forced=None):
    if forced in ("zh", "en", "zh-CN", "en-US"):
        return "zh" if str(forced).lower().startswith("zh") else "en"
    return "zh" if cjk_ratio(text) > 0.12 else "en"


def slug(s, maxlen=60):
    s = norm_space(s)
    s = re.sub(r"[^\w\u4e00-\u9fff\-. ]+", "", s)
    s = re.sub(r"\s+", "-", s).strip("-._")
    return (s[:maxlen] or "deck").strip("-._")


def safe_rel(path, base):
    """Return a POSIX relative path when possible, else the original string."""
    try:
        return str(Path(path).resolve().relative_to(Path(base).resolve())).replace("\\", "/")
    except Exception:
        return str(path)


def resolve_under(base, rel):
    """Resolve a user-supplied relative path under base, refusing escapes."""
    p = Path(rel)
    if not p.is_absolute():
        p = Path(base) / p
    try:
        return p.resolve()
    except Exception:
        return p


def find_case_file(input_dir):
    """Locate case.json (preferred) or input.json under the input directory."""
    root = Path(input_dir)
    for name in ("case.json", "input.json", "meta.json"):
        p = root / name
        if p.is_file():
            return p
    for p in sorted(root.rglob("case.json")):
        return p
    return None


def load_case(input_dir):
    p = find_case_file(input_dir)
    case = read_json(p, default={}) if p else {}
    if not isinstance(case, dict):
        case = {"raw_case": case}
    if p:
        case["__case_file__"] = str(p)
    return case


def discover_materials(input_dir, case=None, exclude=()):
    """Return [{id, path, rel, name, kind, text}] for the paper/materials to present.

    Listed paths in case.json win; otherwise every readable material under /input is
    used, with instruction files (case.json / task.md / ...) only as a last resort.
    `exclude` holds paths that are inputs to the deck (template / starting deck) and
    must not be mistaken for the paper.
    """
    root = Path(input_dir)
    case = case or {}
    skip = set()
    for item in exclude or ():
        try:
            skip.add(str(Path(str(item)).resolve()).lower())
        except Exception:
            pass
    listed = []

    def add(v):
        if isinstance(v, str):
            listed.append(v)
        elif isinstance(v, dict):
            for k in ("path", "file", "src", "material"):
                if isinstance(v.get(k), str):
                    listed.append(v[k])
                    break
        elif isinstance(v, list):
            for x in v:
                add(x)

    for key in ("materials", "material", "paper", "papers", "files", "sources", "documents", "input_files"):
        if key in case:
            add(case[key])
    if isinstance(case.get("inputs"), dict):
        for key in ("paper", "materials", "files"):
            add(case["inputs"].get(key))

    out, seen = [], set()

    def emit(p):
        try:
            if not p.is_file():
                return
            key = str(p.resolve()).lower()
            if key in seen or key in skip:
                return
            seen.add(key)
            text = extract_text(p)
            if not text.strip():
                return
            out.append({
                "id": "m%02d" % (len(out) + 1),
                "path": str(p),
                "rel": safe_rel(p, root),
                "name": p.name,
                "kind": p.suffix.lower().lstrip("."),
                "text": text,
            })
        except Exception:
            pass

    for rel in listed:
        emit(resolve_under(root, rel))

    if not out:
        candidates = []
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in TEXT_EXT:
                continue
            # Machine instructions (case.json, *.spec.json, ...) are never the paper:
            # their JSON braces would otherwise be parsed as "headings".
            if p.suffix.lower() in (".json", ".yaml", ".yml"):
                continue
            if str(p.resolve()).lower() in skip:
                continue
            if p.stat().st_size > MAX_TEXT_BYTES:
                continue
            candidates.append(p)
        primaries = [p for p in candidates if p.name.lower() not in INSTruction_NAMES]
        for p in primaries or candidates:
            emit(p)
            if len(out) >= 12:
                break

    return out


def extract_text(path):
    """Best-effort text extraction: md/txt directly, docx via zip+xml, pdf via zlib."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        from extract_outline import docx_text
        return docx_text(p)
    if ext == ".pdf":
        from extract_outline import pdf_text
        return pdf_text(p)
    return read_text(p)


def ensure_dir(path):
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def parse_requirements(case):
    """Collect audience / duration / slide count / language from common key shapes."""
    req = {}
    # Top-level scalars are the most common shape in playground cases
    # ({"template": "tpl.pptx", "slides": 10, ...}); keep them, but never let a
    # nested block overwrite an explicit top-level value.
    for key in ("template", "template_path", "master", "starting_deck", "deck",
                "input_deck", "edit_deck", "slide_count", "num_slides", "slides",
                "page_count", "target_slides", "duration_min", "duration", "audience",
                "language", "lang", "slide_size", "aspect", "notes_required"):
        if key in case and not isinstance(case[key], (dict, list)):
            req[key] = case[key]
    for key in ("requirements", "constraints", "spec", "presentation", "task"):
        v = case.get(key)
        if isinstance(v, dict):
            for k, val in v.items():
                req.setdefault(k, val)
    # flatten a few common aliases
    aliases = {
        "slide_count": ("slide_count", "slides", "num_slides", "page_count", "pages",
                        "target_slides", "slide_target", "num_pages", "slide_number"),
        "duration_min": ("duration_min", "duration", "minutes", "talk_minutes"),
        "audience": ("audience", "for", "occasion"),
        "language": ("language", "lang"),
        "template": ("template", "template_path", "master"),
        "starting_deck": ("starting_deck", "deck", "input_deck", "edit_deck"),
        "slide_size": ("slide_size", "aspect", "aspect_ratio"),
        "notes_required": ("notes", "speaker_notes", "with_notes"),
    }
    flat = {}
    for k, v in list(req.items()):
        flat[k.lower()] = v
    for canon, names in aliases.items():
        if canon in flat:
            continue
        for n in names:
            if n in flat:
                flat[canon] = flat[n]
                break
    for key in ("slide_count", "duration_min"):
        v = flat.get(key)
        if isinstance(v, str) and v.strip().isdigit():
            flat[key] = int(v.strip())
    return flat


def safe_int(v, default=None):
    try:
        return int(re.sub(r"[^0-9-]", "", str(v)))
    except Exception:
        return default


def json_safe(obj):
    """Convert Paths and other odd objects into JSON-serialisable values."""
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)
