"""autodraft - an honest, extractive first deck built from the evidence layer alone (no model).

Purpose: save a real, openable deliverable early (status 'auto'); the model then replaces slides one by one with its own storyline.
Every slide is flagged status='auto' and the result lists them as exceptions - an auto draft is never presented as a finished talk.
Bullets are verbatim sentences (short ones), so they pass the evidence checks but are NOT rewritten statements.
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nlib  # noqa: E402


BORING = re.compile(r"informed consent|written consent|ethic|approved by|institutional review|review board|helsinki|funding|funded by|grant|conflict of interest|competing interest|data availability|code availability|were paid|compensat|acknowledg|\bIRB\b|知情同意|伦理|资助|基金", re.I)


def _short(sent, limit=26):
    return nlib.wcount(sent) <= limit and len(sent) > 25 and not BORING.search(sent)


def claim_title(sent, max_words=16):
    """a result sentence -> a claim-style slide title (the paper's own words, statistics and figure pointers left to the bullets)"""
    t = re.sub(r"\s*[\(\[][^\)\]]*(?:\d|fig|table|see|p\s*[<=>])[^\)\]]*[\)\]]", "", sent, flags=re.I)
    t = re.sub(r"^(?:most importantly|importantly|in addition|additionally|moreover|furthermore|overall|notably|finally|first|second|third|here|thus|therefore|however)\s*,\s*", "", t.strip(), flags=re.I)
    t = re.split(r";|\s[—–-]\s|,\s(?:which|whereas|while|indicating|suggesting|consistent with)\b", t)[0].strip().rstrip(".:,")
    words = t.split()
    if len(words) > max_words:
        cut = " ".join(words[:max_words])
        k = max(cut.rfind(","), cut.rfind(" and "))
        t = cut[:k] if k > len(cut) * 0.5 else cut
    t = t.strip().rstrip(",;:")
    return t[:1].upper() + t[1:] if t else ""


def _caption_title(cap):
    t = re.sub(r"^\s*(?:fig(?:ure)?s?\.?|table|tab\.?)\s*[SIVX\d]+[a-zA-Z]?\s*[.:|—-]?\s*", "", cap or "", flags=re.I)
    first = nlib.split_sentences(t)[:1]
    s = (first[0] if first else t).strip().rstrip(".")
    if len(s) > 90:
        s = s[:90].rsplit(" ", 1)[0].rstrip(",;: ") + "..."
    return s if s else "Key result"


def _next_sentences(ix, uid, sent_no, k=2):
    u = ix.units.get(uid)
    out = []
    if not u:
        return out
    sents = u["sentences"]
    for j in range(sent_no, min(sent_no + k, len(sents))):
        out.append(sents[j])
    return out


def autodraft(ev, ix, constraints=None, meta=None):
    constraints = constraints or {}
    total = constraints.get("total_slides") or 10
    if constraints.get("slide_count_is_max"):
        total = min(total, 10)
    cues = ev["cues"]
    sec = {s["id"]: s for s in ev["sections"]}
    used = set()

    def pick(kinds, roles=None, n=2, maxw=26, section=None, page_range=None):
        out = []
        for c in sorted(cues, key=lambda c: -c["score"]):
            if c["id"] in used or not any(k in c["kinds"] for k in kinds):
                continue
            if roles and sec.get(c["section"], {}).get("role") not in roles:
                continue
            if section and c["section"] != section:
                continue
            if page_range and not (page_range[0] <= (c["page"] or 0) <= page_range[1]):
                continue
            if not _short(c["text"], maxw):
                continue
            out.append(c)
            used.add(c["id"])
            if len(out) >= n:
                break
        return out

    def bullets(cs):
        return [{"text": c["text"].strip(), "anchors": [c["id"]], "quote": None, "derived": False} for c in cs]

    def notes_for(cs, extra=""):
        ctx = []
        for c in cs:
            ctx += _next_sentences(ix, c["unit"], c["sent"], 2)
        base = " ".join(ctx)[:420]
        return ("%s %s %s" % (L["auto"], (("论文在此处接着写道：" if zh else "Around this point the paper continues: ") + base), ("先说明这页展示了什么，再说明听众应记住什么。" if zh else "Say what the slide shows, then what the audience should remember.") + " " + extra)).strip()

    zh = (ev.get("language") == "zh") or ((meta or {}).get("language") == "zh")
    L = {"problem": "研究问题与动机" if zh else "Why this paper: the problem", "method": "方法与数据" if zh else "Approach and data", "limit": "局限与待解决的问题" if zh else "Limitations and open questions",
         "concl": "结论" if zh else "Conclusion", "main": "主要发现" if zh else "Main findings", "auto": "（自动草稿，请替换为自己的讲稿）" if zh else "(Auto draft - replace with your own talk track.)",
         "next": "下一页：" if zh else "Next: ", "intro_notes": "（自动草稿）介绍论文、作者和报告时长，然后说明本次报告回答的一个问题；按论文自身顺序展开：问题、方法、证据、局限、结论。" if zh else None}
    title = (meta or {}).get("title") or ev.get("title") or "Untitled paper"
    slides = []
    slides.append({"id": "s1", "role": "title", "title": title, "claim": "", "bullets": [], "figure": None, "table": None, "layout": "auto",
                   "notes": L["intro_notes"] or "(Auto draft) Introduce the paper, the authors and the talk length, then state the one question the talk answers. Follow the paper's own order: problem, approach, evidence, limits, conclusion.",
                   "transition": "", "qa": [], "status": "auto", "order": 1})
    prob = pick(["contribution", "definition", "limitation"], roles=("abstract", "intro"), n=1) or []
    abs_sents = [c for c in cues if sec.get(c["section"], {}).get("role") == "abstract" and c["id"] not in used and _short(c["text"])]
    prob += abs_sents[:2 - len(prob)] if len(prob) < 2 else []
    for c in prob:
        used.add(c["id"])
    slides.append({"id": "s2", "role": "problem", "title": L["problem"], "claim": "", "bullets": bullets(prob) or [], "figure": None, "table": None, "layout": "auto",
                   "notes": notes_for(prob), "transition": L["next"] + ("方法" if zh else "what the authors did."), "qa": [], "status": "auto", "order": 2})
    method_fig = next((f for f in ev["figures"] if f["kind_hint"] == "schematic" and not f["id"].startswith("fig:S")), None)
    mcs = pick(["contribution"], n=1, maxw=30) + pick(["data", "setting"], roles=("method", "intro", "abstract"), n=2)
    slides.append({"id": "s3", "role": "method", "title": L["method"], "claim": "", "bullets": bullets(mcs), "figure": ({"anchor": method_fig["id"], "kind": "schematic"} if method_fig else None),
                   "table": None, "layout": "auto", "notes": notes_for(mcs), "transition": L["next"] + ("证据" if zh else "the evidence."), "qa": [], "status": "auto", "order": 3})
    n_res = max(1, min(total - 5, 6))
    res_items = []
    for f in ev["figures"]:
        if f["kind_hint"] == "own" and not f["id"].startswith("fig:S") and sec.get(f.get("section"), {}).get("role") in ("result", "discussion", "other", "method"):
            res_items.append(("fig", f["id"], f))
    for t in ev["tables"]:
        if sec.get(t.get("section"), {}).get("role") == "result" and t.get("rows"):
            res_items.append(("tab", t["id"], t))
    res_items = sorted(res_items, key=lambda x: (x[2]["page"], x[1]))[:n_res]
    for k, (kind, aid, obj) in enumerate(res_items, 1):
        label = ("Fig. %s" if kind == "fig" else "Table %s") % obj["label"]
        rc = pick(["result"], n=2, page_range=(max(obj["page"] - 1, 1), obj["page"] + 1))
        if not rc:
            rc = pick(["result", "contribution"], n=1, roles=("result", "abstract"))
        ct = claim_title(rc[0]["text"]) if rc and nlib.cjk_ratio(rc[0]["text"]) < 0.2 else ""
        result_title = ct if len(ct.split()) >= 5 else _caption_title(obj["caption"])
        slides.append({"id": "s%d" % (len(slides) + 1), "role": "result", "title": result_title, "claim": "", "bullets": bullets(rc),
                       "figure": {"anchor": aid, "kind": "own"} if kind == "fig" else None, "table": {"anchor": aid, "mode": "auto"} if kind == "tab" else None, "layout": "auto",
                       "notes": notes_for(rc, ("读这张图/表（%s）：先说坐标轴或列表示什么，再指出要看的那一组对比。" if zh else "Read %s: what is on each axis or column, then the one comparison to look at.") % label), "transition": L["next"] + ("下一项结果" if zh else "next result."), "qa": [], "status": "auto", "order": len(slides) + 1})
    if not res_items:
        rc = pick(["result"], n=3)
        slides.append({"id": "s%d" % (len(slides) + 1), "role": "result", "title": L["main"], "claim": "", "bullets": bullets(rc), "figure": None, "table": None, "layout": "auto",
                       "notes": notes_for(rc), "transition": L["next"] + ("局限" if zh else "limits."), "qa": [], "status": "auto", "order": len(slides) + 1})
    lc = pick(["limitation", "future"], roles=("discussion", "conclusion", "result"), n=3, maxw=30) or pick(["limitation"], n=2, maxw=30)
    slides.append({"id": "s%d" % (len(slides) + 1), "role": "limitation", "title": L["limit"], "claim": "", "bullets": bullets(lc), "figure": None, "table": None,
                   "layout": "auto", "notes": notes_for(lc), "transition": ("最后总结。" if zh else "To wrap up."), "qa": [], "status": "auto", "order": len(slides) + 1})
    cc = pick(["contribution", "result"], roles=("conclusion", "discussion"), n=2, maxw=30) or pick(["contribution", "result"], roles=("abstract",), n=2, maxw=30)
    slides.append({"id": "s%d" % (len(slides) + 1), "role": "conclusion", "title": L["concl"], "claim": "", "bullets": bullets(cc), "figure": None, "table": None, "layout": "auto",
                   "notes": notes_for(cc), "transition": "", "qa": [], "status": "auto", "order": len(slides) + 1})
    if total < 6:
        # Reserve a slide for the evidence. Carry the compressed narrative in its notes.
        priority = ("result", "problem", "method", "conclusion", "limitation")
        by_role = {s["role"]: s for s in slides}
        keep = set(priority[:total])
        result = by_role["result"]
        condensed = [s for s in slides if s["role"] not in keep and s["role"] != "title"]
        result["source_extra"] = list(dict.fromkeys(b["anchors"][0] for s in condensed for b in s["bullets"]))
        lead = title if total == 1 else ""
        context = ["%s: %s" % (s["title"], " ".join(b["text"] for b in s["bullets"]))
                   for s in condensed if s["bullets"]]
        result["notes"] = "\n\n".join(filter(None, [lead, *context, result["notes"]]))
        slides = [s for s in slides if s["role"] in keep]
    else:
        while len(slides) > total:
            idx = max(i for i, s in enumerate(slides) if s["role"] == "result")
            slides.pop(idx)
    if slides:
        slides[-1]["transition"] = ""
    for i, s in enumerate(slides, 1):
        s["order"] = i
        if total < 6:
            s["id"] = "s%d" % i
        if total < 6 and i < len(slides):
            s["transition"] = L["next"] + slides[i]["title"]
    return {"meta": dict(meta or {}, title=title, language=ev.get("language", "en")), "slides": slides}
