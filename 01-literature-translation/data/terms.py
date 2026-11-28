# -*- coding: utf-8 -*-
"""Candidate term extraction and glossary merging (stdlib only, no network).

Design boundary: extraction only proposes *source-language* candidates. It never
invents a target rendering. A target can only enter the locked glossary from a
human-confirmed entry (fixture glossary or an existing glossary file), otherwise
the entry keeps ``status="todo"`` and shows up in ``manual_confirm`` at check
time instead of being silently guessed.
"""
import re

STOPWORDS = set("""a an the of in on for with to and or by from as at is are was were be been
being we our this that these those it its their they them than then which who whom whose when where
while how can could may might must should would not no nor if but also such more most less least
into over under between among across per via using used use uses show shows shown find finds found
propose proposed report reported reports based two three four first second third new novel both each
other some any all only very thus hence therefore however whereas although because due
""".split())

WORD = re.compile(r"[A-Za-z][A-Za-z\-\u2010-\u2015]*")
ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{1,5}\b")
SENT_SPLIT = re.compile(r"[.;:!?()\[\]\n\r\t\u3002\uff1b\uff1a\uff01\uff1f\u3001]")

# acronyms that are structural noise rather than domain terms
ACRONYM_BLOCK = {"DOI", "PDF", "URL", "HTML", "JSON", "SKILL", "TODO", "API", "FIG", "TAB"}


def norm(term):
    """Normalise a term for matching: lower case, hyphens as spaces, singular
    last word. ``graph neural networks`` and ``Graph-Neural-Network`` collide."""
    s = term.lower().replace("\u2013", " ").replace("\u2014", " ").replace("-", " ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    parts = [p for p in s.split() if p]
    if parts and len(parts[-1]) > 3 and parts[-1].endswith("s") and not parts[-1].endswith("ss"):
        parts[-1] = parts[-1][:-1]
    return " ".join(parts)


def chunks(text):
    for part in SENT_SPLIT.split(text):
        toks = WORD.findall(part)
        if len(toks) >= 2:
            yield toks


def extract_candidates(segments, min_freq=2, max_n=4):
    """segments: [(segment_id, text)]. Returns (phrases, acronyms) sorted by score."""
    counts, where = {}, {}
    for sid, text in segments:
        for toks in chunks(text):
            low = [t.lower() for t in toks]
            for n in range(2, max_n + 1):
                for i in range(0, len(low) - n + 1):
                    gram = low[i:i + n]
                    if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                        continue
                    if any(len(g) < 2 for g in gram):
                        continue
                    key = " ".join(gram)
                    counts[key] = counts.get(key, 0) + 1
                    where.setdefault(key, set()).add(sid)
    cands = {k: v for k, v in counts.items() if v >= min_freq}
    # drop a gram that is contained in a longer gram carrying the same count
    drop = set()
    for k, v in cands.items():
        for k2, v2 in cands.items():
            if k != k2 and v2 == v and len(k2) > len(k) and (" %s " % k) in (" %s " % k2):
                drop.add(k)
                break
    phrases = []
    for k, v in sorted(cands.items(), key=lambda kv: (-kv[1] * len(kv[0].split()), kv[0])):
        if k in drop:
            continue
        phrases.append({"source": k, "count": v, "tokens": len(k.split()),
                        "score": v * len(k.split()), "segments": sorted(where[k]),
                        "kind": "phrase"})
    acronyms = {}
    for sid, text in segments:
        for m in ACRONYM.finditer(text):
            a = m.group(0)
            if a in ACRONYM_BLOCK or len(a) < 2:
                continue
            acronyms[a] = acronyms.get(a, 0) + 1
    acr = [{"source": a, "count": c, "tokens": 1, "score": c, "segments": [],
            "kind": "acronym"} for a, c in sorted(acronyms.items()) if c >= min_freq]
    return phrases, acr


def build_glossary(segments, confirmed, min_freq=2, max_n=4):
    """Merge extraction candidates with human-confirmed entries, keyed by norm()."""
    phrases, acr = extract_candidates(segments, min_freq=min_freq, max_n=max_n)
    by_norm = {}

    def slot(src, kind):
        key = norm(src)
        if key not in by_norm:
            by_norm[key] = {"source": src, "target": None, "status": "todo",
                            "forbidden": [], "count": 0, "segments": [],
                            "kind": kind, "proposed_by": "extraction",
                            "required": False, "_first": True}
        return by_norm[key]

    for c in phrases + acr:
        e = slot(c["source"], c["kind"])
        e["count"] += c["count"]
        e["segments"] = sorted(set(e["segments"]) | set(c["segments"]))
        if e.get("_first"):
            # the highest-scoring spelling is written first, so it becomes the display form
            e["source"] = c["source"]
            e["_first"] = False

    for src_entry in (confirmed or []):
        e = slot(src_entry["source"], "confirmed")
        e["source"] = src_entry["source"]
        e["target"] = src_entry.get("target")
        e["status"] = src_entry.get("status", "confirmed")
        e["forbidden"] = list(src_entry.get("forbidden") or [])
        e["proposed_by"] = "extraction+human"
        # a human-confirmed entry is a requirement; extraction-only proposals are not
        e["required"] = bool(src_entry.get("required", True))

    entries = sorted(by_norm.values(), key=lambda e: (-e["count"], e["source"].lower()))
    for e in entries:
        e.pop("_first", None)
    confirmed_n = sum(1 for e in entries if e["status"] == "confirmed" and e["target"])
    return {
        "entries": entries,
        "stats": {
            "candidates": len(entries),
            "confirmed_with_target": confirmed_n,
            "todo": len(entries) - confirmed_n,
            "required_todo": sum(1 for e in entries
                                 if e.get("required") and not e.get("target")),
            "extraction_only": sum(1 for e in entries if e["proposed_by"] == "extraction"),
            "min_freq": min_freq,
            "segments": len(segments),
        },
    }


def load_glossary(path):
    import json
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and "entries" in data:
        return data["entries"]
    return data
