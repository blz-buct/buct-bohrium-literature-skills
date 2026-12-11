#!/usr/bin/env python3
"""Audit a termbank output directory: structure + verbatim evidence quotes.

Usage: python3 scripts/audit.py <output_dir> [material_text_or_dir]
Exit 1 on any ERR; WARN does not fail.
"""
import json
import os
import sys

FILES = ["terms.json", "pending.json", "sources.json", "evidence.json",
         "changes.json", "run-log.json", "summary.md", "result.json"]
TERM_KEYS = ["id", "zh", "en", "subfield", "definition", "usage_boundary",
             "evidence_ids", "collected", "review_status"]


def load(path, errors, name):
    if not os.path.exists(path):
        errors.append(f"missing {name}")
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:  # noqa: BLE001
        errors.append(f"invalid JSON {name}: {e}")
        return None


def collect_text(root, extra):
    chunks = []
    if extra and os.path.exists(extra):
        if os.path.isdir(extra):
            for dp, _, fns in os.walk(extra):
                for fn in fns:
                    if fn.endswith((".md", ".txt", ".json")):
                        try:
                            chunks.append(open(os.path.join(dp, fn), encoding="utf-8").read())
                        except Exception:  # noqa: BLE001
                            pass
        else:
            chunks.append(open(extra, encoding="utf-8").read())
    return "\n".join(chunks)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/app/output"
    extra = sys.argv[2] if len(sys.argv) > 2 else None
    errs, warns = [], []
    for name in FILES:
        if not os.path.exists(os.path.join(out, name)):
            errs.append(f"missing {name}")
    terms = load(os.path.join(out, "terms.json"), errs, "terms.json") or []
    evidence = load(os.path.join(out, "evidence.json"), errs, "evidence.json") or []
    pending = load(os.path.join(out, "pending.json"), errs, "pending.json") or []
    ev_ids = {e.get("id") for e in evidence if isinstance(e, dict)}
    if not isinstance(terms, list) or not terms:
        errs.append("terms.json must be a non-empty list")
        terms = []
    for t in terms:
        for k in TERM_KEYS:
            if k not in t:
                errs.append(f"term {t.get('id', '?')} missing {k}")
        for eid in t.get("evidence_ids") or []:
            if eid not in ev_ids:
                errs.append(f"term {t.get('id')} references unknown evidence {eid}")
        if t.get("review_status") not in ("verified", "pending"):
            errs.append(f"term {t.get('id')} bad review_status")
    for p in pending:
        if not p.get("reason"):
            errs.append(f"pending {p.get('id')} missing reason")
    text = collect_text(out, extra)
    for e in evidence:
        q = (e.get("quote") or "").strip()
        if not q:
            warns.append(f"evidence {e.get('id')} empty quote")
        elif text and q not in text:
            warns.append(f"evidence {e.get('id')} quote not found verbatim in material")
    if os.path.exists(os.path.join(out, "run-log.json")):
        rl = load(os.path.join(out, "run-log.json"), errs, "run-log.json")
        if isinstance(rl, list) and not rl:
            warns.append("run-log.json is empty")
    print(f"terms={len(terms)} evidence={len(evidence)} pending={len(pending)} ERR={len(errs)} WARN={len(warns)}")
    for w in warns:
        print("WARN:", w)
    for e in errs:
        print("ERR:", e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
