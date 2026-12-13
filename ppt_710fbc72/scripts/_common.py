#!/usr/bin/env python3
"""Shared helpers for the academic slide-template skill.

Standard library only.  Every helper here is deliberately free of any
absolute, machine-specific path: callers resolve paths from CLI flags,
environment variables or the documented platform mount points
(/input, /app/work, /app/output, /skills/<name>).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

EMU_PER_INCH = 914400
EMU_PER_PT = 12700
EMU_PER_CM = 360000


class SkillError(Exception):
    """A fatal, user-facing error.  Exit code defaults to 2 (usage/data)."""

    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.message = message
        self.code = code


def die(message: str, code: int = 2) -> "None":
    raise SkillError(message, code)


def log(message: str) -> None:
    print(message, flush=True)


def warn(message: str) -> None:
    print("WARNING: " + message, file=sys.stderr, flush=True)


def script_dir() -> Path:
    return Path(__file__).resolve().parent


def pick_dir(cli_value, env_name: str, candidates, label: str) -> Path:
    """Resolve a working directory without hard-coding this machine.

    Order: explicit CLI flag -> environment variable -> first existing
    candidate -> last candidate (created on demand by the caller).
    """
    if cli_value:
        p = Path(cli_value).expanduser()
    elif env_name and os.environ.get(env_name):
        p = Path(os.environ[env_name]).expanduser()
    else:
        p = None
        for cand in candidates:
            c = Path(cand)
            if c.is_dir():
                p = c
                break
        if p is None:
            p = Path(candidates[-1])
    return p


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_json(path, required=(), what="JSON file"):
    p = Path(path)
    if not p.is_file():
        die(f"{what} not found: {p}")
    try:
        with p.open("r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        die(f"{what} is not valid JSON: {p}: {exc}")
    if not isinstance(data, dict):
        die(f"{what} must be a JSON object at top level: {p}")
    missing = [k for k in required if k not in data]
    if missing:
        die(f"{what} {p} is missing required key(s): {', '.join(missing)}")
    return data


def save_json(path, obj) -> Path:
    p = Path(path)
    ensure_dir(p.parent)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")
    tmp.replace(p)
    return p


def read_text(path) -> str:
    p = Path(path)
    if not p.is_file():
        die(f"text file not found: {p}")
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    die(f"cannot decode text file as UTF-8/GB18030: {p}")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def human_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def posix_rel(path, base) -> str:
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


# --------------------------------------------------------------------------
# Evidence references: "<relative source>#L12-L18" (1-based, inclusive)
# --------------------------------------------------------------------------

REF_RE = re.compile(r"^(?P<src>[^#]+)#L(?P<start>\d+)(?:-L(?P<end>\d+))?$")


def parse_ref(ref: str):
    """Return (src, start, end) or None when the ref is not line based."""
    if not isinstance(ref, str):
        return None
    m = REF_RE.match(ref.strip())
    if not m:
        return None
    start = int(m.group("start"))
    end = int(m.group("end") or start)
    if start < 1 or end < start:
        return None
    return m.group("src"), start, end


def resolve_ref(base_dir, ref: str):
    """Resolve an evidence ref against base_dir.

    Returns (path, start, end, lines) or raises SkillError.  Non line based
    refs return (None, None, None, None) so callers can record them as
    unverifiable instead of pretending they were checked.
    """
    parsed = parse_ref(ref)
    if parsed is None:
        return None, None, None, None
    src, start, end = parsed
    candidates = [Path(base_dir) / src, Path(base_dir) / "materials" / src]
    for cand in candidates:
        if cand.is_file():
            lines = read_text(cand).splitlines()
            if end > len(lines):
                die(f"evidence ref out of range: {ref} (file has {len(lines)} lines)")
            return cand, start, end, lines[start - 1:end]
    die(f"evidence source not found for ref: {ref} (looked in {base_dir})")


def excerpt(lines, limit: int = 160) -> str:
    text = " ".join(x.strip() for x in lines if x.strip())
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


# --------------------------------------------------------------------------
# Rough but honest text metrics.  Used to *detect* overflow, never to
# claim pixel accuracy; the renderer's report is labelled accordingly.
# --------------------------------------------------------------------------

def char_em(ch: str) -> float:
    if ch == "\u3000":
        return 1.0
    width = unicodedata.east_asian_width(ch)
    if width in ("W", "F"):
        return 1.0
    if ch == " ":
        return 0.28
    if ch.isdigit():
        return 0.56
    if ch.isupper():
        return 0.64
    if ch.islower():
        return 0.52
    return 0.36


def text_width_emu(text: str, size_pt: float) -> int:
    return int(round(sum(char_em(c) for c in text) * size_pt * EMU_PER_PT))


def _tokens(text: str):
    """Split into break opportunities: latin words and CJK characters."""
    buf = ""
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            if buf:
                yield buf
                buf = ""
            yield ch
        elif ch == " ":
            if buf:
                yield buf
                buf = ""
            yield " "
        else:
            buf += ch
    if buf:
        yield buf


def count_lines(text: str, width_emu: int, size_pt: float) -> int:
    if width_emu <= 0:
        return 10 ** 6
    lines = 1
    acc = 0.0
    for tok in _tokens(text):
        tw = text_width_emu(tok, size_pt)
        if acc + tw > width_emu and acc > 0:
            lines += 1
            acc = 0.0
            if tok == " ":
                continue
        if tw > width_emu and acc == 0:
            # A single unbreakable token wider than the box: hard-split.
            lines += int(tw // width_emu)
            acc = tw % width_emu
            continue
        acc += tw
    return lines


def fit_report(box, paragraphs, insets=(91440, 45720, 91440, 45720), line_factor=1.22):
    """Estimate whether paragraphs fit a box.

    box: dict with x, y, w, h in EMU.  paragraphs: list of
    {"text": str, "size": pt, "space_before": pt, "line_spacing": float}.
    Returns dict(width_emu, height_needed, height_avail, ratio, overflows).
    """
    left, top, right, bottom = insets
    avail_w = max(1, int(box["w"]) - left - right)
    avail_h = max(1, int(box["h"]) - top - bottom)
    total = 0.0
    for para in paragraphs:
        size = float(para.get("size", 18))
        spacing = float(para.get("line_spacing", 1.15))
        lines = count_lines(para.get("text", ""), avail_w, size)
        total += lines * size * line_factor * spacing * EMU_PER_PT
        total += float(para.get("space_before", 0)) * EMU_PER_PT
        total += float(para.get("space_after", 0)) * EMU_PER_PT
    return {
        "width_emu": avail_w,
        "height_needed": int(total),
        "height_avail": avail_h,
        "ratio": round(total / avail_h, 3) if avail_h else 99.0,
        "overflows": total > avail_h * 1.001,
    }


def xml_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def add_common_args(parser: argparse.ArgumentParser, *, work=True, out=False) -> None:
    parser.add_argument("--verbose", action="store_true", help="print extra diagnostics")


def run_main(fn):
    """Run a script main() with uniform error handling and exit codes."""
    parser_holder = {}

    def wrapper(argv=None):
        try:
            return fn(argv)
        except SkillError as exc:
            print("ERROR: " + exc.message, file=sys.stderr)
            return exc.code
        except KeyboardInterrupt:
            print("ERROR: interrupted", file=sys.stderr)
            return 130
        except BrokenPipeError:
            return 1

    return wrapper
