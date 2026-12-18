"""plan - the slide plan: block-format parser + verification of every slide against the paper's evidence.

The model writes pages in a compact text block format (see references/plan-format.md); this module parses it and
checks each page the moment it arrives:  anchors resolve, quotes are verbatim, numbers+units occur in the cited
evidence, figure/table references exist and are not mislabelled (schematic as data, prior work as ours), notes
are not a copy of the slide, density is within limits.  Nothing here calls a model.
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evid  # noqa: E402
import nlib  # noqa: E402

ROLES = ("title", "context", "problem", "method", "result", "limitation", "conclusion", "backup", "agenda", "qa", "section")
MAIN_ROLES = ("problem", "method", "result", "limitation", "conclusion")
KINDS = ("own", "prior", "schematic")
UNITS = r"(?:%|‰|°C|°|µm|μm|nm|mm|cm|km|m|kg|mg|g|ms|µs|μs|s|min|h|Hz|kHz|MHz|GHz|dB|GB|MB|KB|Gb|Mb|K|eV|keV|MeV|GeV|mol|M|mM|µM|Pa|kPa|MPa|GPa|W|kW|V|mV|A|mA|px|fps|epochs?|samples?|stations?|events?|years?|days?|hours?)"
NUM_UNIT = re.compile(r"(?<![A-Za-z0-9_.])([-−–+±]?\d+(?:[.,]\d+)*)\s?(" + UNITS + r")(?![A-Za-zµμ])")
FIGREF = re.compile(r"(?:\b(Fig(?:ure)?s?\.?|Table|Tab\.?)\s*(S?\d+[A-Za-z]?|[IVX]{1,4})\b)|(?:(图|表)\s*(S?\d+[A-Za-z]?))")
ANCH_TOKEN = re.compile(r"@((?:E\d{3,}(?:\.\d+(?:-\d+)?)?)|(?:fig:S?\d+[A-Za-z]?)|(?:tab:[A-Za-z]?\d+|tab:tbl\d+)|(?:p:\d+)|(?:sec:[\w.\-]+)|(?:eq:\d+))")


def jload(p, default=None):
    return evid.jload(p, default)


# ------------------------------------------------------------------------------------------------ parsing
def _kv(line):
    m = re.match(r"^([A-Za-z_]+)\s*:\s*(.*)$", line)
    return (m.group(1).lower(), m.group(2)) if m else (None, None)


def parse_blocks(text):
    """=== meta | story | slide <id> ... === -> list of (kind, id, fields, bullets, qas)"""
    blocks, cur = [], None
    last_key = None
    for raw in text.splitlines():
        line = raw.rstrip()
        m = re.match(r"^===\s*(meta|story|slide|drop)\b\s*([\w\-.]*)\s*$", line, re.I)
        if m:
            if cur:
                blocks.append(cur)
            cur = {"kind": m.group(1).lower(), "id": m.group(2) or None, "fields": [], "bullets": []}
            last_key = None
            continue
        if re.match(r"^===\s*$", line):
            if cur:
                blocks.append(cur)
            cur, last_key = None, None
            continue
        if cur is None or not line.strip():
            continue
        if re.match(r"^\s*[-•]\s+\S", line):
            cur["bullets"].append(re.sub(r"^\s*[-•]\s+", "", line))
            last_key = "bullet"
            continue
        if raw[:1] in (" ", "\t") and last_key and cur["fields"] and last_key != "bullet":
            k, v = cur["fields"][-1]
            cur["fields"][-1] = (k, v + " " + line.strip())
            continue
        if raw[:1] in (" ", "\t") and last_key == "bullet" and cur["bullets"]:
            cur["bullets"][-1] += " " + line.strip()
            continue
        k, v = _kv(line)
        if k:
            cur["fields"].append((k, v))
            last_key = k
    if cur:
        blocks.append(cur)
    return blocks


def split_anchors(text):
    anchors = ANCH_TOKEN.findall(text or "")
    clean = ANCH_TOKEN.sub("", text or "")
    return clean, anchors


def parse_bullet(raw):
    quote = None
    body = raw
    if "||" in raw:
        body, q = raw.split("||", 1)
        qm = re.search(r"[\"“”']\s*(.+?)\s*[\"“”']\s*$", q.strip()) or re.match(r"^\s*(.+)$", q)
        quote = qm.group(1).strip().strip("\"“”") if qm else None
    derived = bool(re.search(r"!derived\b", body))
    body = re.sub(r"!derived\b", "", body)
    text, anchors = split_anchors(body)
    return {"text": re.sub(r"\s+", " ", text).strip(" ;"), "anchors": anchors, "quote": quote, "derived": derived}


def slide_from_block(b, auto_id):
    f = {}
    qas = []
    for k, v in b["fields"]:
        if k == "qa":
            q, _, a = v.partition("??")
            a_clean, a_anch = split_anchors(a)
            qas.append({"q": q.strip(), "a": a_clean.strip(), "anchors": a_anch})
        else:
            f[k] = (f.get(k, "") + " " + v).strip() if k in ("notes", "transition") and k in f else v.strip()
    s = {"id": b["id"] or auto_id, "role": (f.get("role") or "result").lower(), "title": f.get("title", ""), "claim": f.get("claim", ""),
         "bullets": [parse_bullet(x) for x in b["bullets"]], "figure": None, "table": None, "layout": (f.get("layout") or "auto").lower(),
         "notes": f.get("notes", ""), "transition": f.get("transition", ""), "qa": qas, "status": "model"}
    if f.get("figure"):
        parts = f["figure"].split()
        s["figure"] = {"anchor": parts[0].lstrip("@"), "kind": (parts[1].lower() if len(parts) > 1 else None)}
    if f.get("table"):
        parts = f["table"].split()
        s["table"] = {"anchor": parts[0].lstrip("@"), "mode": (parts[1].lower() if len(parts) > 1 else "auto")}
        if "measure" in f:
            s["table"]["measure"] = f["measure"]
    if f.get("source"):
        s["source_extra"] = [a for a in ANCH_TOKEN.findall(f["source"])]
    return s


# ------------------------------------------------------------------------------------------------ verification
def _norm_units(text):
    return {(nlib.norm_num(n), u.lower().replace("μ", "µ")) for n, u in NUM_UNIT.findall(nlib.norm(text))}


def slide_anchors(s):
    out = []
    for b in s["bullets"]:
        out += b["anchors"]
    for key in ("figure", "table"):
        if s.get(key):
            out.append(s[key]["anchor"])
    for q in s["qa"]:
        out += q["anchors"]
    out += s.get("source_extra", [])
    seen, res = set(), []
    for a in out:
        if a not in seen:
            seen.add(a)
            res.append(a)
    return res


def slide_text(s):
    return " ".join([s["title"], s["claim"]] + [b["text"] for b in s["bullets"]])


def evidence_pool(s, ix):
    """text of every anchor the slide cites (figure/table caption included)"""
    texts, bad = [], []
    for a in slide_anchors(s):
        r = ix.resolve(a)
        if r is None:
            bad.append(a)
        else:
            texts.append(r["text"])
    return "\n".join(texts), bad


def verify_slide(s, ix, limits):
    issues = []
    sid = s["id"]

    def add(level, code, msg):
        issues.append({"slide": sid, "level": level, "code": code, "msg": msg})
    role = s["role"]
    if role not in ROLES:
        add("error", "BAD_ROLE", "role '%s' not in %s" % (role, "/".join(ROLES)))
    zh = nlib.cjk_ratio(slide_text(s)) > 0.3
    # structure / density
    if not s["title"]:
        add("error", "NO_TITLE", "slide has no title")
    tw = nlib.wcount(s["title"])
    if tw > (limits["title_words_zh"] if zh else limits["title_words"]):
        add("warn", "LONG_TITLE", "title is %d words (limit %d)" % (tw, limits["title_words_zh"] if zh else limits["title_words"]))
    if len(s["bullets"]) > limits["max_bullets"]:
        add("error", "TOO_MANY_BULLETS", "%d bullets (limit %d): one claim per slide, move the rest to notes or a backup slide" % (len(s["bullets"]), limits["max_bullets"]))
    cited = set()
    pool_text, bad = evidence_pool(s, ix)
    for a in bad:
        add("error", "BAD_ANCHOR", "anchor '%s' does not exist in this paper's evidence" % a)
    pool_nums = set(nlib.numbers_ev(pool_text))
    pool_units = _norm_units(pool_text)
    pool_squash = nlib.squash(pool_text)
    # bullets
    for i, b in enumerate(s["bullets"], 1):
        bw = nlib.wcount(b["text"])
        mx = limits["bullet_words_zh"] if nlib.cjk_ratio(b["text"]) > 0.3 else limits["bullet_words"]
        if bw > mx:
            add("warn", "LONG_BULLET", "bullet %d has %d words (limit %d): turn the sentence into a short statement" % (i, bw, mx))
        if not b["anchors"] and role not in ("title", "agenda", "qa", "section"):
            add("error", "NO_ANCHOR", "bullet %d has no @anchor" % i)
        btxt, ev_bad = [], []
        for a in b["anchors"]:
            r = ix.resolve(a)
            (btxt if r else ev_bad).append(r["text"] if r else a)
        btxt = "\n".join(btxt)
        if b["quote"]:
            if nlib.squash(b["quote"]) and nlib.squash(b["quote"]) not in nlib.squash(btxt):
                add("error", "QUOTE_NOT_VERBATIM", "bullet %d: quote not found verbatim in its anchors" % i)
        if btxt and not b["derived"]:
            ev_nums = set(nlib.numbers_ev(btxt))
            miss = [n for n in nlib.numbers(b["text"]) if n not in ev_nums]
            if miss:
                add("error", "NUMBER_NOT_IN_EVIDENCE", "bullet %d: %s not in its cited evidence (mark !derived if you computed it, or fix the anchor)" % (i, ", ".join(miss[:5])))
            ev_u = _norm_units(btxt)
            for n, u in _norm_units(b["text"]):
                if (n, u) not in ev_u and any(en == n for en, _ in ev_u):
                    add("error", "UNIT_MISMATCH", "bullet %d: '%s %s' - the evidence gives %s with another unit" % (i, n, u, n))
        elif b["derived"]:
            add("warn", "DERIVED_VALUE", "bullet %d is marked !derived (checked by hand, listed in exceptions)" % i)
        if btxt and bw >= limits["paste_words"]:
            for sent in nlib.split_sentences(btxt):
                a1, a2 = set(nlib.tokens(sent)), set(nlib.tokens(b["text"]))
                if a1 and a2 and len(a1 & a2) / max(len(a1 | a2), 1) > 0.85 and nlib.wcount(sent) >= limits["paste_words"]:
                    add("warn", "PASTED_SENTENCE", "bullet %d is the paper's sentence pasted: rewrite it as a short statement" % i)
                    break
        cited.update(b["anchors"])
    # numbers in title / claim
    head = " ".join([s["title"], s["claim"]])
    if head.strip() and pool_text:
        miss = [n for n in nlib.numbers(head) if n not in pool_nums]
        if miss and not any(b["derived"] for b in s["bullets"]):
            add("error", "NUMBER_NOT_IN_EVIDENCE", "title/claim: %s not in the slide's cited evidence" % ", ".join(miss[:5]))
        for n, u in _norm_units(head):
            if (n, u) not in pool_units and any(en == n for en, _ in pool_units):
                add("error", "UNIT_MISMATCH", "title/claim: '%s %s' - the evidence gives %s with another unit" % (n, u, n))
    # figure / table
    for key in ("figure", "table"):
        item = s.get(key)
        if not item:
            continue
        r = ix.resolve(item["anchor"])
        if r is None:
            add("error", "BAD_FIGURE", "%s anchor '%s' does not exist" % (key, item["anchor"]))
            continue
        if key == "table" and item.get("mode") == "chart":
            import paper_chart
            try:
                paper_chart.source_series(ix.tabs.get(item["anchor"], {}), item.get("measure"))
            except ValueError as err:
                add("error", "CHART_SOURCE", str(err))
        if key == "figure":
            hint = r.get("hint")
            kind = item.get("kind")
            if kind not in KINDS:
                add("error", "FIGURE_KIND", "figure needs a kind after the anchor: own | prior | schematic (hint for %s: %s)" % (item["anchor"], hint))
            else:
                if hint == "prior" and kind != "prior":
                    add("error", "PRIOR_AS_OWN", "%s is credited to earlier work in its caption but marked '%s'" % (item["anchor"], kind))
                if role == "result" and kind in ("schematic", "prior"):
                    add("error", "NOT_A_RESULT", "%s is %s: it cannot be the evidence on a results slide" % (item["anchor"], kind))
                if hint == "schematic" and kind == "own" and role == "result":
                    add("error", "SCHEMATIC_AS_DATA", "%s looks like a schematic by its caption; a results slide needs a data figure" % item["anchor"])
                if hint == "schematic" and kind == "own" and role != "result":
                    add("warn", "KIND_CHECK", "%s: caption suggests a schematic, you marked it 'own' (data)" % item["anchor"])
        cited.add(item["anchor"])
    # figure references written in the text must exist and be anchored
    texts = slide_text(s) + " " + s["notes"]
    anchored = set(slide_anchors(s))

    def refs(txt):
        out = []
        for k1, n1, k2, n2 in FIGREF.findall(txt):
            kind, lab = (k1, n1) if k1 else (k2, n2)
            kk = "tab" if (kind.lower().startswith("tab") or kind == "表") else "fig"
            label = evid.label_of(kk, lab)
            known = ix.tabs if kk == "tab" else ix.figs
            m = re.fullmatch(r"(S?\d+)[A-Za-z]", lab)
            if label not in known and m and evid.label_of(kk, m.group(1)) in known:
                label = evid.label_of(kk, m.group(1))  # a panel (Figure 2c) belongs to its figure (fig:2)
            out.append((label, kind, lab))
        return out
    on_slide = {x[0] for x in refs(slide_text(s))}
    for label, kind, lab in refs(texts):
        known = ix.tabs if label.startswith("tab") else ix.figs
        if label not in known:
            add("error", "REF_MISSING", "text mentions %s %s but the paper has no such %s" % (kind, lab, "table" if label.startswith("tab") else "figure"))
        elif label not in anchored and label in on_slide:
            add("warn", "REF_UNANCHORED", "slide text mentions %s %s but does not cite @%s" % (kind, lab, label))
    # notes
    n = s["notes"].strip()
    if role not in ("section",):
        if not n:
            add("error", "NO_NOTES", "slide has no speaker notes")
        else:
            if nlib.wcount(n) < limits["notes_min_words"]:
                add("warn", "SHORT_NOTES", "notes are short (%d words, wanted %d): add what to say, what to emphasise and a likely question" % (nlib.wcount(n), limits["notes_min_words"]))
            ts, ns_ = set(nlib.tokens(slide_text(s))), set(nlib.tokens(n))
            if ts and ns_:
                overlap = len(ts & ns_) / max(len(ns_), 1)
                jac = len(ts & ns_) / max(len(ts | ns_), 1)
                if jac > limits["notes_sim"] or (overlap > 0.85 and nlib.wcount(n) < 1.5 * nlib.wcount(slide_text(s))):
                    add("error", "NOTES_REPEAT_SLIDE", "notes repeat the slide text (similarity %.2f): say what the slide does not (why it matters, how to read the figure, the hand-over)" % jac)
    if role == "result" and not s["figure"] and not s["table"] and not any(re.search(r"\d", b["text"]) for b in s["bullets"]):
        add("warn", "RESULT_WITHOUT_EVIDENCE", "results slide with no figure, table or number")
    s["_anchors"] = sorted(cited)
    return issues


DEFAULT_LIMITS = {"max_bullets": 5, "bullet_words": 26, "bullet_words_zh": 48, "title_words": 20, "title_words_zh": 30, "paste_words": 18, "notes_min_words": 30, "notes_min_cjk": 45, "notes_sim": 0.55}


def limits_from(constraints):
    lim = dict(DEFAULT_LIMITS)
    for k in lim:
        if constraints and isinstance(constraints.get(k), (int, float)):
            lim[k] = constraints[k]
    return lim


def slide_count_check(total, main, constraints):
    """Evaluate the supplied limit or fixed count against the slide roles."""
    constraints = constraints or {}
    target = constraints.get("total_slides")
    actual = "%d slides (%d main + %d backup)" % (total, main, total - main)
    if not target:
        return None, actual + ". No slide count found in the workorder."
    scope = constraints.get("slide_count_scope", "all")
    counted = main if scope == "main" else total
    description = "main slides" if scope == "main" else "slides"
    if constraints.get("slide_count_is_max"):
        return counted <= target, "%s. Workorder allows up to %d %s." % (actual, target, description)
    return counted == target or (scope == "either" and main == target), "%s. Workorder asks for %d %s." % (actual, target, description)


def check_plan(plan, ix, constraints, limits):
    """plan-level checks: required roles, slide count, duplicates, coverage of the paper's main evidence."""
    issues = []

    def add(level, code, msg, slide=None):
        issues.append({"slide": slide, "level": level, "code": code, "msg": msg})
    slides = plan["slides"]
    total = (constraints or {}).get("total_slides")
    n_main = sum(x["role"] != "backup" for x in slides)
    count_ok, detail = slide_count_check(len(slides), n_main, constraints)
    if count_ok is False:
        add("error", "SLIDE_COUNT", detail)
    roles = [x["role"] for x in slides]
    need = ["problem", "method", "result", "conclusion"] + (["limitation"] if not total or total >= 6 else [])
    if total and total < len(need):
        # Compact decks can cover multiple parts of the story on one page or in its notes.
        if not set(roles).intersection((*MAIN_ROLES, "context")):
            add("error", "MISSING_ROLE", "a compact deck needs at least one slide about the research")
    else:
        for r in need:
            if r not in roles and not (r == "problem" and "context" in roles):
                add("error", "MISSING_ROLE", "no '%s' slide: cover the complete research story" % r)
    ordered = order_slides(slides)
    for k, x in enumerate(ordered[:-1]):
        if x["role"] in MAIN_ROLES and not (x.get("transition") or "").strip():
            add("warn", "NO_TRANSITION", "no transition to the next slide", x["id"])
    seen = {}
    for x in slides:
        for key in ("figure", "table"):
            if x.get(key):
                a = x[key]["anchor"]
                if a in seen and x["role"] != "backup" and seen[a][1] != "backup":
                    add("warn", "FIGURE_REUSED", "%s appears on slides %s and %s" % (a, seen[a][0], x["id"]), x["id"])
                seen.setdefault(a, (x["id"], x["role"]))
    titles = [x["title"].strip().lower() for x in slides]
    for t in set(titles):
        if t and titles.count(t) > 1:
            add("warn", "DUPLICATE_TITLE", "two slides share the title '%s'" % t[:50])
    # coverage: strongest result / limitation sentences that no slide cites
    cited = set()
    for x in slides:
        for a in x.get("_anchors") or slide_anchors(x):
            cited.add(a)
    cited_units = {a.split(".")[0] for a in cited if a.startswith("E")}
    top = [c for c in sorted(ix.ev["cues"], key=lambda c: -c["score"]) if "result" in c["kinds"] and c["score"] >= 4][:6]
    miss = [c["id"] for c in top if c["unit"] not in cited_units and c["id"] not in cited]
    if miss:
        add("warn", "COVERAGE", "high-signal result sentences not used on any slide: %s (read them: pslide.py read --ids ...)" % ", ".join(miss[:6]))
    lim = [c for c in sorted(ix.ev["cues"], key=lambda c: -c["score"]) if "limitation" in c["kinds"] and c["section"] and ix.sections.get(c["section"], {}).get("role") in ("discussion", "conclusion")][:3]
    if lim and "limitation" in roles and not any(c["unit"] in cited_units for c in lim):
        add("warn", "LIMITS_NOT_FROM_PAPER", "the limitation slide cites none of the paper's own limitation sentences (%s)" % ", ".join(c["id"] for c in lim))
    # all figures/tables of the results part used somewhere (main or backup)?
    res_figs = [f["id"] for f in ix.ev["figures"] if ix.sections.get(f.get("section"), {}).get("role") == "result" and not f["id"].startswith("fig:S")]
    unused = [a for a in res_figs if a not in cited]
    if unused:
        add("info", "UNUSED_FIGURES", "figures of the results part not on any slide: %s" % ", ".join(unused[:8]))
    return issues


def order_slides(slides):
    return sorted(slides, key=lambda s: s.get("order", 0))
