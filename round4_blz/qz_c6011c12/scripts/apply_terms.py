#!/usr/bin/env python3
"""Apply terms.csv to <text>/<tspan>/<title>/<desc> *content only* (never attributes/ids/classes).

Longest-first single-pass regex, alphanumeric boundaries (no \\b), idempotent, handles terms split across tspans.
Usage: apply_terms.py --input-dir /input --out-dir /app/output [--terms terms.csv]
"""
import argparse
import csv
import io
import os
import re
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa

FROM_NAMES = {"source", "src", "from", "old", "original", "variant", "alias", "aliases", "synonym", "synonyms",
              "wrong", "before", "find", "search", "legacy", "current", "raw", "input", "pattern", "match",
              "non_standard", "nonstandard", "deprecated", "term_a", "variants", "old_term", "source_term"}
TO_NAMES = {"target", "to", "new", "canonical", "preferred", "standard", "standardized", "standardised", "unified",
            "replacement", "replace", "after", "normalized", "normalised", "correct", "output", "replace_with",
            "use", "final", "term_b", "canonical_term", "preferred_term", "new_term", "target_term"}
FLAG_TRUE = {"1", "true", "yes", "y", "t", "是"}


def _truthy(v):
    return str(v).strip().lower() in FLAG_TRUE


def parse_terms_text(text):
    """-> list of dict(source, target, case_sensitive, whole_word, regex)."""
    text = text.lstrip("\ufeff")
    try:
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t|")
        delim = dialect.delimiter
    except Exception:
        delim = "\t" if "\t" in text.split("\n", 1)[0] else ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if not rows:
        return []
    head = [c.strip().lower().replace(" ", "_") for c in rows[0]]
    has_header = any(h in FROM_NAMES or h in TO_NAMES or h in ("term", "case_sensitive", "whole_word", "regex") for h in head)
    fi = ti = None
    flags = {}
    if has_header:
        for i, h in enumerate(head):
            if h in FROM_NAMES and fi is None:
                fi = i
            elif h in TO_NAMES and ti is None:
                ti = i
            elif h in ("case_sensitive", "casesensitive", "case"):
                flags["case_sensitive"] = i
            elif h in ("whole_word", "wholeword", "word", "match_whole"):
                flags["whole_word"] = i
            elif h in ("regex", "is_regex", "regexp"):
                flags["regex"] = i
        if fi is None and "term" in head:
            fi = head.index("term")
        if ti is None and fi is not None:
            others = [i for i, h in enumerate(head) if i != fi and i not in flags.values() and h not in ("note", "notes", "comment", "category", "context", "id")]
            ti = others[0] if others else None
        if fi is None and ti is not None:
            others = [i for i, h in enumerate(head) if i != ti and i not in flags.values() and h not in ("note", "notes", "comment", "category", "context", "id")]
            fi = others[0] if others else None
        if fi is None and ti is None:
            fi, ti = 0, 1
        data = rows[1:]
    else:
        fi, ti = 0, 1
        data = rows
    out = []
    for r in data:
        if len(r) <= max(fi, ti or 0):
            continue
        src, tgt = r[fi].strip(), r[ti].strip()
        if not src:
            continue
        ent = {"source": src, "target": tgt, "case_sensitive": True, "whole_word": True, "regex": False}
        if "case_sensitive" in flags and len(r) > flags["case_sensitive"] and r[flags["case_sensitive"]].strip():
            ent["case_sensitive"] = _truthy(r[flags["case_sensitive"]])
        if "whole_word" in flags and len(r) > flags["whole_word"] and r[flags["whole_word"]].strip():
            ent["whole_word"] = _truthy(r[flags["whole_word"]])
        if "regex" in flags and len(r) > flags["regex"] and r[flags["regex"]].strip():
            ent["regex"] = _truthy(r[flags["regex"]])
        srcs = [src]
        if not ent["regex"] and re.search(r"[|;]", src) and (head[fi] if has_header else "") in ("alias", "aliases", "variants", "synonyms"):
            srcs = [s.strip() for s in re.split(r"[|;]", src) if s.strip()]
        for s in srcs:
            e2 = dict(ent, source=s)
            out.append(e2)
    return out


def load_terms(path):
    if not path or not os.path.isfile(path):
        return []
    return parse_terms_text(read_text(path))


def _is_word(ch):
    return ch.isalnum()


class TermMatcher:
    def __init__(self, terms):
        self.terms = [t for t in terms if t["source"] != t["target"]]
        self.noop = [t for t in terms if t["source"] == t["target"]]
        self.by_key = {}
        parts_cs, parts_ci = [], []
        self.entries = []
        for t in sorted(self.terms, key=lambda t: -len(t["source"])):
            pat = t["source"] if t.get("regex") else re.escape(t["source"])
            if t.get("whole_word", True) and not t.get("regex"):
                if _is_word(t["source"][0]):
                    pat = r"(?<![^\W_])" + pat
                if _is_word(t["source"][-1]):
                    pat = pat + r"(?![^\W_])"
            self.entries.append((t, pat))
        self.rx = None
        try:
            groups = []
            flags_all = 0
            # case-insensitive terms get inline (?i:...) scope
            for i, (t, pat) in enumerate(self.entries):
                g = "(?P<t%d>%s)" % (i, pat)
                if not t.get("case_sensitive", True):
                    g = "(?P<t%d>(?i:%s))" % (i, pat)
                groups.append(g)
            if groups:
                self.rx = re.compile("|".join(groups))
        except re.error:
            # fall back: compile individually, skipping invalid ones
            good = []
            for i, (t, pat) in enumerate(self.entries):
                try:
                    re.compile(pat)
                    good.append("(?P<t%d>%s)" % (i, pat if t.get("case_sensitive", True) else "(?i:%s)" % pat))
                except re.error:
                    pass
            self.rx = re.compile("|".join(good)) if good else None

    def replace(self, s, stats=None):
        """-> (new_string, [(start, end, replacement)]) ; idempotence guard keeps already-canonical text."""
        if not self.rx:
            return s, []
        edits = []
        pos = 0
        while pos <= len(s):
            m = self.rx.search(s, pos)
            if not m:
                break
            idx = int(m.lastgroup[1:])
            t = self.entries[idx][0]
            a, b = m.start(), m.end()
            if b == a:
                pos = b + 1
                continue
            tgt = t["target"]
            if t.get("regex"):
                try:
                    tgt = m.expand(t["target"])
                except Exception:
                    pass
            skip = False
            all_targets = [tgt] + [e_t["target"] for e_t, _ in self.entries if e_t["target"] != tgt]
            matched_str = m.group(0)
            for cand_tgt in all_targets:
                if not cand_tgt:
                    continue
                pos_in = cand_tgt.find(matched_str)
                while pos_in != -1 and not skip:
                    lo = a - pos_in
                    if lo >= 0 and s[lo:lo + len(cand_tgt)] == cand_tgt:
                        skip = True
                    pos_in = cand_tgt.find(matched_str, pos_in + 1)
                if skip:
                    break
            if skip:
                pos = b
                continue
            edits.append((a, b, tgt))
            if stats is not None:
                stats[(t["source"], t["target"])] += 1
            pos = b
        if not edits:
            return s, []
        out, last = [], 0
        for a, b, r in edits:
            out.append(s[last:a])
            out.append(r)
            last = b
        out.append(s[last:])
        return "".join(out), edits


def apply_to_runs(runs, matcher, stats):
    full = "".join(run_get(r) for r in runs)
    new, edits = matcher.replace(full, stats)
    if not edits:
        return 0
    offs, o = [], 0
    for r in runs:
        n = len(run_get(r))
        offs.append((o, o + n))
        o += n
    newvals = [list(run_get(r)) for r in runs]
    # apply edits: replacement goes into the run containing the match start; other covered chars blanked
    for a, b, rep in edits:
        placed = False
        for i, (s0, s1) in enumerate(offs):
            lo, hi = max(a, s0), min(b, s1)
            if lo < hi or (a == b and s0 <= a < s1):
                for k in range(lo, hi):
                    newvals[i][k - s0] = ""
                if not placed:
                    newvals[i][lo - s0] = rep + newvals[i][lo - s0]
                    placed = True
    for r, vals in zip(runs, newvals):
        run_set(r, "".join(vals))
    return len(edits)


def apply_terms_to_root(root, matcher, stats):
    n = 0
    for e in list(walk(root)):
        t = ln(e.tag)
        if t == "text":
            runs = text_runs(e)
            changed = apply_to_runs(runs, matcher, stats)
            n += changed
            if changed:
                e.set("data-term-replaced", "1")
        elif t in ("title", "desc") and ln(getattr(e, "tag", "")) in ("title", "desc"):
            if e.text:
                new, ed = matcher.replace(e.text, stats)
                if ed:
                    e.text = new
                    n += len(ed)
    return n


def apply_terms_text(texts, matcher):
    return [matcher.replace(t)[0] for t in texts]


def run(figs, terms):
    """figs: [dict(name, root)] -> report dict (mutates roots)."""
    matcher = TermMatcher(terms)
    rep = {"terms_loaded": len(terms), "noop_terms": len(matcher.noop), "per_figure": {}, "table": []}
    total = Counter()
    for f in figs:
        st = Counter()
        n = apply_terms_to_root(f["root"], matcher, st)
        rep["per_figure"][f["name"]] = {"replacements": n, "by_term": {"%s=>%s" % k: v for k, v in st.items()}}
        total.update(st)
    for t in terms:
        k = (t["source"], t["target"])
        rep["table"].append({"source": t["source"], "target": t["target"], "count": total.get(k, 0)})
    rep["unused_terms"] = [r["source"] for r in rep["table"] if r["count"] == 0 and r["source"] != r["target"]]
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case")
    ap.add_argument("--series-dir")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--terms")
    a = ap.parse_args(argv)
    found = discover_inputs(a.input_dir, a.case, a.out_dir)
    paths = sorted(glob.glob(os.path.join(a.series_dir, "*.svg")), key=natural_key) if a.series_dir else found["series"]
    terms = load_terms(a.terms or found["terms"])
    figs = []
    for p in paths:
        try:
            figs.append({"name": os.path.basename(p), "root": load_svg(p)})
        except Exception as ex:
            log("SKIP %s: %s" % (p, ex))
    rep = run(figs, terms)
    for f in figs:
        save_svg(f["root"], os.path.join(a.out_dir, f["name"]))
    log("-- terms applied --")
    log(table([(r["source"], r["target"], r["count"]) for r in rep["table"]], ["source", "target", "count"]) if rep["table"] else "(no terms)")
    log("per figure:", {k: v["replacements"] for k, v in rep["per_figure"].items()}, "unused:", rep["unused_terms"])
    jdump(rep, os.path.join(a.out_dir, "reports", "terms_report.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
