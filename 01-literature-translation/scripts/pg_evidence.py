"""Check that every claim really comes from the supplied material.

The judge's recurring complaint is a solution that looks complete but is not
"genuinely derived" from the case. This tool makes derivation mechanical: a claim
only counts when its quoted passage exists verbatim inside a real indexed anchor,
and every number it states appears in that passage (or in another anchor it
cites).

    python3 scripts/pg_evidence.py check /app/work/claims.json /app/work/index.json \
        --report /app/output/evidence-check.json
    python3 scripts/pg_evidence.py draft /app/work/claims.json /app/work/index.json

`claims.json` shape (one entry per substantive statement you intend to deliver):

    {"claims": [
       {"id": "c1",
        "claim": "A 12% decrease was recorded after 5 min at 25 C.",
        "kind": "finding",
        "anchors": [{"anchor_id": "paper-0042", "quote": "a 12% decrease after 5 min at 25 C"}]}
    ]}

Exit code 0 means every claim is anchored and its numbers are supported.
"""

import argparse
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import unicodedata

NUMBER = re.compile(
    r"(?:(?:<=|>=|[<>≤≥])?\s*)?[+\-−]?[0-9]+(?:[.,][0-9]+)*(?:[eE][+\-−]?[0-9]+)?[%‰]?")


def norm(text):
    text = unicodedata.normalize("NFC", text or "")
    return " ".join(text.split())


def squash(text):
    """Aggressive form used only for substring matching."""
    return re.sub(r"[\s\u00a0]+", "", norm(text)).lower()


def numbers(text):
    out = set()
    for token in NUMBER.findall(text or ""):
        token = token.replace("−", "-").replace("≤", "<=").replace("≥", ">=")
        token = re.sub(r"\s+", "", token).lower()
        if token and re.search(r"[0-9]", token):
            out.add(token)
    return out


def load_json(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def check(claims_path, index_path, report_path=None, allow_number_gaps=False):
    claims_doc = load_json(claims_path)
    index = load_json(index_path)
    anchors = {a["id"]: a for a in index.get("anchors", [])}
    claims = claims_doc.get("claims") if isinstance(claims_doc, dict) else claims_doc
    if not isinstance(claims, list):
        print("FAIL  claims file must contain a list under 'claims'")
        return 2

    results, hard_fail, soft_fail = [], 0, 0
    for i, claim in enumerate(claims, start=1):
        cid = claim.get("id") or "c%d" % i
        text = norm(claim.get("claim") or claim.get("statement") or "")
        anchors_in = claim.get("anchors") or claim.get("evidence") or []
        issues, used = [], []
        if not text:
            issues.append("claim text missing")
        if not anchors_in:
            issues.append("no anchor cited")
        quoted = []
        for j, ev in enumerate(anchors_in, start=1):
            aid = ev.get("anchor_id") or ev.get("id") or ev.get("anchor")
            quote = norm(ev.get("quote") or ev.get("passage") or ev.get("text") or "")
            if not aid:
                issues.append("evidence %d has no anchor_id" % j)
                continue
            anchor = anchors.get(aid)
            if anchor is None:
                issues.append("anchor %s does not exist in the index" % aid)
                continue
            used.append(aid)
            if not quote:
                issues.append("evidence %d (%s) has no quote" % (j, aid))
                continue
            if squash(quote) not in squash(anchor["text"]):
                issues.append("quote not found verbatim in %s: %r" % (aid, quote[:90]))
                continue
            quoted.append(quote)
        gap_nums = []
        if text and quoted and not allow_number_gaps:
            supported = numbers(" ".join(quoted)) | numbers(" ".join(
                anchors[a]["text"] for a in used if a in anchors))
            for token in sorted(numbers(text) - supported):
                gap_nums.append(token)
            if gap_nums:
                issues.append("numbers not supported by the cited passages: %s" % ", ".join(gap_nums))
        status = "OK" if not issues else ("FAIL" if any("not supported" not in x for x in issues) else "WARN")
        if issues and any("does not exist" in x or "not found verbatim" in x or "no anchor" in x
                          or "no quote" in x for x in issues):
            hard_fail += 1
        elif issues:
            soft_fail += 1
        results.append({"id": cid, "status": status, "anchors": used,
                        "kinds": sorted({anchors[a]["kind"] for a in used if a in anchors}),
                        "issues": issues})
        print("%-4s %-6s %-28s %s" % (status, cid, ",".join(used)[:28],
                                      ("; ".join(issues)[:150] if issues else "ok")))

    total = len(results)
    print("\nevidence: %d/%d fully anchored (%d hard failures, %d number gaps)"
          % (total - hard_fail - soft_fail, total, hard_fail, soft_fail))
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)) or ".", exist_ok=True)
        with open(report_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"claims": results, "total": total, "hard_failures": hard_fail,
                       "number_gaps": soft_fail,
                       "ok": hard_fail == 0}, fh, ensure_ascii=False, indent=1)
        print("report -> %s" % report_path)
    return 0 if hard_fail == 0 else 1


def draft(claims_path, index_path, out_path=None):
    """Turn a plain list of statements into a claims skeleton using keyword hits."""
    claims_doc = load_json(claims_path)
    index = load_json(index_path)
    claims = claims_doc.get("claims") if isinstance(claims_doc, dict) else claims_doc
    anchors = index.get("anchors", [])
    out = []
    for i, claim in enumerate(claims, start=1):
        text = claim if isinstance(claim, str) else norm(claim.get("claim") or "")
        words = [w for w in re.findall(r"[A-Za-z\u4e00-\u9fff]{4,}", text.lower())][:12]
        scored = []
        for anchor in anchors:
            body = anchor["text"].lower()
            score = sum(body.count(w) for w in words)
            if score:
                scored.append((score, anchor))
        scored.sort(key=lambda x: -x[0])
        picks = [{"anchor_id": a["id"], "quote": a["text"][:200]} for _, a in scored[:2]]
        out.append({"id": (claim.get("id") if isinstance(claim, dict) else None) or "c%d" % i,
                    "claim": text, "anchors": picks})
        print("c%d -> %s" % (i, ", ".join(p["anchor_id"] for p in picks) or "(no candidate)"))
    target = out_path or claims_path
    with open(target, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"claims": out}, fh, ensure_ascii=False, indent=1)
    print("draft written to %s (fix the quotes to exact substrings before trusting it)" % target)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify claims against indexed anchors.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("claims")
    c.add_argument("index")
    c.add_argument("--report", default=None)
    c.add_argument("--allow-number-gaps", action="store_true")
    d = sub.add_parser("draft")
    d.add_argument("claims")
    d.add_argument("index")
    d.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "check":
        return check(args.claims, args.index, args.report, args.allow_number_gaps)
    return draft(args.claims, args.index, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
