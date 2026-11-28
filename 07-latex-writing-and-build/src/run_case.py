#!/usr/bin/env python3
"""Evaluator-facing case runner for this skill (stdlib only, no network).

Contract implemented here (see the challenge Full Guide / Runtime contract):

  input   /input/case.json      one fixed case: {case_id, ... , output_contract}
          /input/task.md        optional human-readable task text
          /input/*.pdf | *.txt  optional raw material next to the json
  work    /app/work             scratch space
  output  /app/output/result.json   final answer, superset of output_contract

Behaviour
---------
* ``case_id`` is echoed from the input (never invented).
* Every field the case lists in ``output_contract`` is looked up and reported;
  fields we cannot map are listed in ``missing_fields`` instead of guessed.
* A **partial** ``result.json`` is written before the heavy work starts and
  rewritten after every stage, so a timeout still leaves an honest deliverable
  (the budget is 900 s for the whole task, 64 model requests).
* ``--budget`` (or ``LITREVIEW_BUDGET``) bounds the wall clock; the remaining
  time is handed to the skill CLI through ``--timeout`` so its own per-page
  guard fires first and we can still read whatever partial JSON it produced.

Exit codes: 0 ok, 1 partial/failed-but-reported, 2 usage/input error,
3 internal error. Nothing is ever emitted to stdout except one summary line.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

SKILL_NAME = "latex-preflight"
CHALLENGE_ID = "product-arena-07-865de7e4"
ENTRY = "data/latex_lint.py"          # skill CLI, relative to the package root
DEFAULT_BUDGET = 900.0

INPUT_DIR = Path(os.environ.get("LITREVIEW_INPUT_DIR", "/input"))
OUTPUT_DIR = Path(os.environ.get("LITREVIEW_OUTPUT_DIR", "/app/output"))
WORK_DIR = Path(os.environ.get("LITREVIEW_WORK_DIR", "/app/work"))
ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CONTRACT_KEYS = ("output_contract", "outputContract", "outputs")
FIELD_KEYS = ("fields", "expected_fields", "required_keys", "required", "keys", "names")


def _norm(name):
    """Normalise a field name so ``completion_rate``/``completionRate``/``完成率`` compare."""
    s = str(name)
    s = re.sub(r"[\s_\-]+", "", s)
    return s.lower()


def _flatten(obj, prefix=""):
    """Yield (dotted_path, value) for every leaf, plus (path, container) for dicts/lists."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = "%s.%s" % (prefix, k) if prefix else str(k)
            yield p, v
            for sub in _flatten(v, p):
                yield sub
    elif isinstance(obj, list):
        yield prefix, obj
        for i, v in enumerate(obj[:50]):
            for sub in _flatten(v, "%s[%d]" % (prefix, i)):
                yield sub
    else:
        yield prefix, obj


def _lookup(payload, name):
    """Find ``name`` anywhere in payload: exact key, then normalised key, then suffix match."""
    want = _norm(name)
    hits = []
    for path, value in _flatten(payload):
        tail = path.split(".")[-1]
        tail = re.sub(r"\[\d+\]$", "", tail)
        if tail == name:
            hits.append((0, path, value))
        elif _norm(tail) == want:
            hits.append((1, path, value))
        elif want and _norm(tail).endswith(want):
            hits.append((2, path, value))
    if not hits:
        return None, None
    hits.sort(key=lambda h: (h[0], len(h[1])))
    return hits[0][1], hits[0][2]


def _contract_fields(case):
    block = None
    for key in CONTRACT_KEYS:
        if isinstance(case.get(key), (dict, list)):
            block = case[key]
            break
    if block is None:
        return []
    if isinstance(block, list):
        out = []
        for item in block:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id"):
                    if isinstance(item.get(key), str):
                        out.append(item[key])
                        break
        return out
    for key in FIELD_KEYS:
        value = block.get(key)
        if isinstance(value, list):
            return [v if isinstance(v, str) else str(v) for v in value]
        if isinstance(value, dict):
            return list(value.keys())
    return [k for k in block.keys()]


def _find_material(case, base=None):
    """Pick the case's raw material: explicit path in the json, else the only file in the input dir."""
    bases = [b for b in (base, INPUT_DIR, WORK_DIR) if b is not None]
    for key in ("pdf", "input", "file", "path", "source", "material", "data_path", "document"):
        value = case.get(key)
        if isinstance(value, str) and value.strip():
            candidate = Path(value)
            if candidate.is_absolute() and candidate.exists():
                return candidate
            for b in bases:
                alt = b / value
                if alt.exists():
                    return alt
    for parent in bases:
        if not parent.exists():
            continue
        files = [p for p in sorted(parent.rglob("*"))
                 if p.is_file() and p.suffix.lower() in (".pdf", ".txt", ".md", ".json")]
        files = [p for p in files if p.name not in ("case.json", "task.md")]
        if len(files) == 1:
            return files[0]
    return None


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".result-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _make_partial(case_id, fields, reason, started):
    return {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill": SKILL_NAME,
        "status": "partial",
        "produced_by": {"entrypoint": "src/run_case.py", "skill_cli": ENTRY},
        "fields": {name: fields.get(name) for name in fields},
        "missing_fields": sorted(k for k, v in fields.items() if v is None),
        "evidence": {"note": reason, "elapsed_s": round(time.time() - started, 2)},
        "uncertainty": ["partial result written before completion; see evidence.note"],
    }


def run(args):
    started = time.time()
    budget = float(args.budget if args.budget is not None else
                   os.environ.get("LITREVIEW_BUDGET", DEFAULT_BUDGET))
    case_path = Path(args.case) if args.case else INPUT_DIR / "case.json"
    if not case_path.exists():
        print("error: E_INPUT: no case.json at %s" % case_path, file=sys.stderr)
        return 2
    try:
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        print("error: E_INPUT: case.json is not valid JSON (%s)" % exc, file=sys.stderr)
        return 2
    if not isinstance(case, dict):
        print("error: E_INPUT: case.json must be an object", file=sys.stderr)
        return 2

    case_id = None
    for key in ("case_id", "caseId", "id", "name", "slug"):
        if isinstance(case.get(key), str) and case[key].strip():
            case_id = case[key].strip()
            break
    if not case_id:
        case_id = case_path.parent.name or "case-unknown"

    fields = {name: None for name in _contract_fields(case)}
    out_path = Path(args.out) if args.out else OUTPUT_DIR / "result.json"
    _write_json(out_path, _make_partial(case_id, fields, "started; no stage has finished yet", started))

    material = _find_material(case, base=case_path.parent)
    entry = ROOT / ENTRY
    if not entry.exists():
        print("error: E_INTERNAL: skill CLI not found at %s" % entry, file=sys.stderr)
        return 3

    payload_path = WORK_DIR / "skill_result.json"
    payload_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(entry)]
    if material is not None:
        cmd += ["--in", str(material), "--out", str(payload_path), "--json", str(payload_path)]
    else:
        cmd += ["--out", str(payload_path), "--json", str(payload_path)]
    remaining = max(1.0, budget - (time.time() - started) - 5.0)
    if "--timeout" not in args.passthrough:
        cmd += ["--timeout", "%d" % int(remaining)]
    cmd += list(args.passthrough)

    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    note = "skill finished"
    rc = 0
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=remaining + 10, env=env)
        rc = proc.returncode
        if proc.stderr.strip():
            note = proc.stderr.strip().splitlines()[-1][:300]
    except subprocess.TimeoutExpired:
        rc = 2
        note = "E_TIMEOUT: skill exceeded the remaining budget (%.1fs)" % remaining

    payload = None
    if payload_path.exists():
        try:
            payload = json.loads(payload_path.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            note = "skill output unreadable (%s)" % exc

    if payload is None:
        result = _make_partial(case_id, fields, note, started)
        _write_json(out_path, result)
        print("partial %s (no skill payload: %s)" % (case_id, note))
        return 1

    found = {}
    for name in fields:
        path, value = _lookup(payload, name)
        found[name] = value
        if path:
            fields[name] = value
    missing = sorted(k for k, v in fields.items() if v is None)

    result = {
        "case_id": case_id,
        "challenge_id": CHALLENGE_ID,
        "skill": SKILL_NAME,
        "status": payload.get("status") or ("complete" if rc == 0 else "partial"),
        "produced_by": {"entrypoint": "src/run_case.py", "skill_cli": ENTRY, "exit_code": rc},
        "fields": fields,
        "missing_fields": missing,
        "skill_result": payload,
        "evidence": {
            "input": str(material) if material else None,
            "skill_note": note,
            "elapsed_s": round(time.time() - started, 2),
            "budget_s": budget,
        },
        "uncertainty": (payload.get("uncertainty") if isinstance(payload.get("uncertainty"), list) else [])
        + ([] if not missing else ["output_contract fields not mapped: " + ", ".join(missing)]),
    }
    _write_json(out_path, result)
    print("%s %s (fields=%d missing=%d rc=%d %.1fs)"
          % (result["status"], case_id, len(fields), len(missing), rc, time.time() - started))
    return 0 if rc == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Run one fixed evaluation case and write result.json")
    ap.add_argument("--case", help="path to case.json (default /input/case.json)")
    ap.add_argument("--out", help="path to result.json (default /app/output/result.json)")
    ap.add_argument("--budget", type=float, help="wall-clock budget in seconds (default 900)")
    ap.add_argument("--passthrough", nargs=argparse.REMAINDER, default=[],
                    help="extra arguments forwarded to the skill CLI")
    args = ap.parse_args(argv)
    try:
        return run(args)
    except Exception:
        traceback.print_exc()
        print("error: E_INTERNAL: unhandled exception in run_case.py", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
