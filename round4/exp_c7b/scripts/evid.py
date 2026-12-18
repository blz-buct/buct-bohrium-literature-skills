"""evid - evidence layer for paper->slides.

Turns parse_pdf.py output (parsed.json) into addressable evidence:
  E012 / E012.3   paragraph unit / sentence      fig:3 / fig:S1   figure (caption + page + bbox)
  tab:2           table (caption + cells)         p:5              whole page text
  sec:3 / sec:abs section                         eq:1             formula
Every anchor resolves to verbatim PDF text, so slide claims can be checked against it by script.
Standard library only (plus the vendored nlib). Nothing here calls a model.
"""
from __future__ import annotations

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nlib  # noqa: E402

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}
CAP_RE = re.compile(r"^\s*(?P<kind>fig(?:ure)?s?|table|tab|图|表)\s*\.?\s*(?P<num>S?\d+[A-Za-z]?|[IVX]{1,5})\s*(?P<sep>[.:|\u2014\-\uff1a]|\s|[\u4e00-\u9fff])", re.I)
HEAD_NAMES = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+|[IVX]+\.\s+|[A-H]\.\s+)?(abstract|summary|introduction|background|related work|materials? and methods?|methods?|methodology|data(?: and methods?)?|"
                        r"study (?:area|site|region)|experiments?|experimental (?:setup|design|procedure)s?|results?(?: and discussion)?|discussion|conclusions?(?: and (?:outlook|future work))?|"
                        r"limitations?|future work|acknowledg\w+|references|appendix|supplementary|declarations?|data availability|author contributions?|model|approach|evaluation|analysis|"
                        r"results and discussion|introduction and background|theory|study area|dataset|datasets|implementation|ablation(?: studies| study)?|"
                        r"摘要|引言|绪论|前言|研究方法|方法|数据与方法|数据和方法|实验|实验方法|结果|结果与分析|结果与讨论|讨论|结论|结论与展望|结论与讨论|参考文献|致谢|附录)\s*$", re.I)
UPPER_HEAD = re.compile(r"^(?:[IVX]+\.|\d+(?:\.\d+)*\.?|[A-H]\.)\s+[A-Z][A-Za-z0-9 ,:;&\-\u2013/()]{2,70}$")
SKIP_TYPES = {"header", "footer", "margin"}
ROLE_HINT = [
    ("abstract", re.compile(r"^\s*(?:abstract|summary|摘要)\s*$")),
    ("intro", re.compile(r"introduction|background|motivation|related work|引言|背景")),
    ("method", re.compile(r"method|material|approach|model|data|dataset|experimental|study area|setup|design|implementation|procedure|theory|方法|数据")),
    ("result", re.compile(r"result|evaluation|experiment|analysis|finding|performance|ablation|结果|实验")),
    ("discussion", re.compile(r"discussion|limitation|caveat|implication|讨论|局限")),
    ("conclusion", re.compile(r"conclusion|outlook|future|summary and|结论|展望")),
    ("back", re.compile(r"acknowledg|^\s*references?\s*$|supplement|declaration|data availability|code availability|author contribution|funding|competing interest|additional (?:information|files)|decision letter|author response|致谢|参考文献")),
]


def jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def jsave(p, obj):
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def label_of(kind, num):
    kind = "tab" if (kind.lower().startswith("tab") or kind == "表") else "fig"
    num = num.upper()
    if re.fullmatch(r"[IVX]{1,5}", num) and num in ROMAN:
        num = str(ROMAN[num])
    return "%s:%s" % (kind, num)


def caption_label(text):
    m = CAP_RE.match(text or "")
    if not m:
        return None
    sep = m.group("sep")
    num = m.group("num")
    if re.fullmatch(r"[IVX]{1,5}", num.upper()) and num.upper() not in ROMAN:
        return None
    if sep.isspace() and not re.match(r"^\s*(?:table|tab|图|表)", text, re.I) and not text[m.end():m.end() + 1].isupper():
        return None  # "Figure 3 shows ..." is a reference, not a caption
    return label_of(m.group("kind"), num)


def split_run_in_heading(text):
    """'Abstract Prediction errors are ...' -> ('Abstract', 'Prediction errors ...') when the block starts with a known section name."""
    m = re.match(r"^(abstract|summary|introduction)\s+(?=[A-Z])", text, re.I)
    if m and len(text.split()) > 12:
        return m.group(1), text[m.end():]
    return None, text


def is_heading_block(b):
    t, text = b["type"], (b.get("text") or "").strip()
    if not text:
        return False
    words = len(text.split())
    if t == "heading":
        if words > 14 or (text[:1].islower()) or text.endswith((",", ";")) or re.search(r"published by|copyright|©|received:|accepted:|licen[cs]e|correspondence", text, re.I):
            return False
        return True
    if t not in ("paragraph", "front_matter") or words > 9 or text.endswith((".", ",", ";", ":")):
        return False
    if HEAD_NAMES.match(text):
        return True
    return bool(UPPER_HEAD.match(text) and (text.upper() == text or re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", text)))


def parse_heading(text):
    m = re.match(r"^((?:\d{1,2}(?:\.\d{1,2}){0,3})|(?:[IVX]{1,5})|(?:[A-H](?:\.\d{1,2})?))[.)]?\s+(.+)$", text)
    if m:
        num, title = m.group(1), m.group(2).strip()
        if re.fullmatch(r"[IVX]{1,5}", num) and num not in ROMAN:
            return None, text
        return num, title
    return None, text


def role_of_title(title):
    for role, rx in ROLE_HINT:
        if rx.search((title or "").lower()):
            return role
    return "other"


def build(parsed, args=None):
    """parsed.json dict -> evidence dict."""
    blocks = parsed["blocks"]
    tables_raw = {t["id"]: t for t in parsed.get("tables", [])}
    tables_by_block = {t.get("block"): t for t in parsed.get("tables", []) if t.get("block")}
    pages = {p["page"]: p for p in parsed.get("pages", [])}
    units, sections, figures, tables, formulas = [], [], {}, {}, []
    cur = {"id": "sec:front", "title": "(front matter)", "level": 0, "number": None, "role": "front", "units": [], "parent": None}
    sections.append(cur)
    stack = []
    title_text = ""
    seen_abs = False
    for b in blocks:
        t = b["type"]
        text = (b.get("text") or "").strip()
        if t in SKIP_TYPES or (not text and t != "table"):
            continue
        pg = b.get("page")
        if t == "title":
            title_text = title_text or text
            continue
        if t in ("reference_block", "reference"):
            continue
        if t == "caption":
            lab = caption_label(text)
            if lab:
                d = figures if lab.startswith("fig") else tables
                prev = d.get(lab)
                if prev is not None and prev.get("rows"):
                    prev["caption"] = prev["caption"] or text
                    prev.setdefault("caption_bbox", b.get("bbox"))
                    prev["caption_bbox"] = prev["caption_bbox"] or b.get("bbox")
                elif prev is None or len(text) > len(prev["caption"]):
                    d[lab] = {"id": lab, "label": lab.split(":")[1], "caption": text, "page": pg, "caption_bbox": b.get("bbox"), "block": b.get("id"),
                              "fragments": [], "section": cur["id"], "rows": None, "markdown": None, "n_rows": 0, "n_cols": 0, "bbox": None}
            continue
        if t == "table":
            tb = tables_by_block.get(b.get("id")) or tables_raw.get(b.get("table_id"))
            if tb is None:
                continue
            cap = tb.get("caption")
            cap_text = cap.get("text") if isinstance(cap, dict) else (cap if isinstance(cap, str) else "")
            lab = caption_label(cap_text) if cap_text else None
            key = lab or ("tab:%s" % tb["id"])
            tables[key] = {"id": key, "label": key.split(":")[1], "caption": cap_text or "", "page": (tb.get("pages") or [pg])[0], "bbox": tb.get("bbox"),
                           "rows": tb.get("rows"), "markdown": tb.get("markdown"), "n_rows": tb.get("n_rows"), "n_cols": tb.get("n_cols"),
                           "caption_bbox": (cap or {}).get("bbox") if isinstance(cap, dict) else None, "section": cur["id"], "confidence": tb.get("confidence")}
            continue
        if t == "formula":
            formulas.append({"id": "eq:%d" % (len(formulas) + 1), "page": pg, "bbox": b.get("bbox"), "text": text, "number": b.get("number")})
            continue
        if t == "abstract":
            if not seen_abs:
                seen_abs = True
                cur = {"id": "sec:abs", "title": "Abstract", "level": 1, "number": None, "role": "abstract", "units": [], "parent": None}
                sections.append(cur)
                stack[:] = [cur]
        else:
            head, rest = split_run_in_heading(text) if t in ("heading", "paragraph") else (None, text)
            if head:
                if not seen_abs and head.lower() in ("abstract", "summary"):
                    seen_abs = True
                    cur = {"id": "sec:abs", "title": head.title(), "level": 1, "number": None, "role": "abstract", "units": [], "parent": None}
                else:
                    cur = {"id": "sec:s%d" % (len(sections) + 1), "title": head.title(), "level": 1, "number": None, "role": role_of_title(head), "units": [], "parent": None}
                sections.append(cur)
                stack[:] = [cur]
                text, t = rest, "paragraph"
            elif is_heading_block(b):
                num, title = parse_heading(text)
                if re.match(r"^\s*(abstract|summary)\s*$", title, re.I) and not seen_abs:
                    seen_abs = True
                    sid, role = "sec:abs", "abstract"
                else:
                    sid, role = ("sec:%s" % num if num else "sec:s%d" % (len(sections) + 1)), role_of_title(title)
                if any(s["id"] == sid for s in sections):
                    sid += "-%d" % len(sections)
                lvl = (num.count(".") + 1) if num and re.match(r"^\d", num) else (b.get("level") if isinstance(b.get("level"), int) and b["level"] > 0 else 1)
                if num and re.fullmatch(r"[A-H]", num) and stack and stack[-1].get("number") and re.fullmatch(r"[IVX]+", stack[-1]["number"] or ""):
                    lvl = 2
                while stack and stack[-1]["level"] >= lvl:
                    stack.pop()
                parent = stack[-1]["id"] if stack else None
                prole = next((s["role"] for s in sections if s["id"] == parent), None) if parent else None
                if prole in ("intro", "method", "result", "discussion", "conclusion") and role not in ("discussion", "conclusion", "abstract", "back"):
                    role = prole  # a sub-section belongs to the part of the paper it sits in ("4.4 ... modelling" is still Results)
                elif role == "other" and prole:
                    role = prole
                elif role == "other" and lvl <= 1 and any(s["role"] == "back" and s["level"] <= 1 for s in sections):
                    role = "back"  # "Additional information" after Acknowledgements/References
                cur = {"id": sid, "title": title, "level": lvl, "number": num, "role": role, "units": [], "parent": parent}
                stack.append(cur)
                sections.append(cur)
                continue
        if cur["role"] == "back":
            continue
        typ = "list_item" if t == "list_item" else ("abstract" if t == "abstract" else "paragraph")
        if t == "front_matter" and cur["id"] == "sec:front":
            typ = "front"
        uid = "E%03d" % (len(units) + 1)
        sents = nlib.split_sentences(text) if typ != "front" else [text]
        units.append({"id": uid, "type": typ, "text": text, "sentences": sents, "page": pg, "bbox": b.get("bbox"), "section": cur["id"], "words": nlib.wcount(text)})
        cur["units"].append(uid)
    units, merged_n = merge_continuations(units, sections)
    # glue figure fragments to labelled captions (the parser mislabels order on some layouts, so group by caption text, not index)
    for f in parsed.get("figures", []):
        cap = f.get("caption") or {}
        lab = caption_label(cap.get("text") or "")
        if lab and lab in figures:
            figures[lab]["fragments"].append({"page": f["page"], "bbox": f["bbox"]})
            if cap.get("bbox") and not figures[lab].get("caption_bbox"):
                figures[lab]["caption_bbox"] = cap["bbox"]
    for lab, f in figures.items():
        same = [fr["bbox"] for fr in f["fragments"] if fr["page"] == f["page"]]
        if same:
            f["bbox"] = [min(b[0] for b in same), min(b[1] for b in same), max(b[2] for b in same), max(b[3] for b in same)]
            f["bbox_source"] = "image-fragments"
        elif f.get("caption_bbox"):
            f["bbox"], f["bbox_source"] = None, "caption-only"
        f["kind_hint"] = figure_kind_hint(f["caption"])
    for lab, tb in tables.items():
        tb["kind_hint"] = "own-data"
    # section sizes / pages
    by = {u["id"]: u for u in units}
    for s in sections:
        s["pages"] = sorted({by[u]["page"] for u in s["units"] if by[u].get("page")})
        s["words"] = sum(by[u]["words"] for u in s["units"])
        s["n_units"] = len(s["units"])
    sections = [s for s in sections if s["units"] or s["id"] != "sec:front"]
    ev = {"schema": "paper-slide-ledger/evidence/1", "title": title_text or (parsed.get("source", {}).get("metadata", {}) or {}).get("title") or "",
          "pages": len(parsed.get("pages", [])), "language": nlib.detect_lang(" ".join(u["text"] for u in units[:40])), "units": units, "sections": sections,
          "figures": sorted(figures.values(), key=lambda x: _numkey(x["label"])), "tables": sorted(tables.values(), key=lambda x: _numkey(x["label"])), "formulas": formulas,
          "source": parsed.get("source", {}), "parser_warnings": parsed.get("warnings", []), "unparsed": parsed.get("unparsed", [])}
    ev["cues"] = compute_cues(ev)
    return ev


TERMINAL = tuple(".?!:;。？！：；”’)）\"'")


def merge_continuations(units, sections):
    """a paragraph cut by a column / page break or by a hard line wrap is one unit again: join it with the next one when it does not end a sentence"""
    by_sec = {s["id"]: s for s in sections}
    out, drop, merged = [], set(), 0
    for i, u in enumerate(units):
        if u["id"] in drop:
            continue
        while u["type"] == "paragraph" and len(u["text"]) >= 8 and not u["text"].rstrip().endswith(TERMINAL):
            j = i + 1
            while j < len(units) and units[j]["id"] in drop:
                j += 1
            if j >= len(units):
                break
            v = units[j]
            if v["type"] != "paragraph" or v["section"] != u["section"] or (v["page"] or 0) - (u["page"] or 0) not in (0, 1):
                break
            first = v["text"].lstrip()[:1]
            if not first or not (first.islower() or first.isdigit() or first in "(,;" or nlib.CJK_RE.match(first)):
                break
            cjk = bool(nlib.CJK_RE.search(u["text"][-1:])) or bool(nlib.CJK_RE.match(first))
            txt = u["text"].rstrip()
            if txt.endswith("-") and re.search(r"[A-Za-z]-$", txt) and first.islower():
                u["text"] = txt[:-1] + v["text"].lstrip()
            else:
                u["text"] = txt + ("" if cjk else " ") + v["text"].lstrip()
            u["sentences"] = nlib.split_sentences(u["text"])
            u["words"] = nlib.wcount(u["text"])
            if v.get("bbox") and u.get("bbox") and v["page"] == u["page"]:
                a, b = u["bbox"], v["bbox"]
                u["bbox"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            drop.add(v["id"])
            by_sec[u["section"]]["units"].remove(v["id"])
            merged += 1
        out.append(u)
    return out, merged


def _numkey(label):
    m = re.match(r"(S?)(\d+)", label)
    return (1 if m and m.group(1) else 0, int(m.group(2)) if m else 999, label)


SCHEMATIC = re.compile(r"(示意图|流程图|框架图|结构图|原理图|技术路线|概念图|概念模型|架构图|\b(?:schematic|illustrat\w+|overview|architecture|workflow|work flow|pipeline|framework|diagram|conceptual|cartoon|flow ?chart|paradigm|design|proposed (?:model|network|method)|sketch|map of)\b)", re.I)
PRIOR = re.compile(r"(引自|改绘自|改编自|修改自|转引自|据.{1,12}绘制|\b(?:adapted from|reproduced from|reprinted from|modified from|redrawn from|from \w+ et al|after \w+ et al|taken from|courtesy of|image credit)\b)", re.I)


def figure_kind_hint(caption):
    """Suggest what a figure IS so a schematic is never shown as experimental data and prior work is never shown as ours (the model decides; the check enforces)."""
    if PRIOR.search(caption or ""):
        return "prior"
    if SCHEMATIC.search((caption or "")[:220]):
        return "schematic"
    return "own"


def compute_cues(ev):
    sec = {s["id"]: s for s in ev["sections"]}
    cues = []
    for u in ev["units"]:
        if u["type"] == "front":
            continue
        s = sec[u["section"]]
        title = s["title"]
        for i, sent in enumerate(u["sentences"], 1):
            kinds = nlib.classify_sentence(sent, title)
            if not kinds:
                continue
            score = 0.0
            for k in kinds:
                score += len(nlib.CUES[k].findall(sent)) if k in nlib.CUES else 1
            if s["role"] in ("abstract", "conclusion", "discussion"):
                score += 1.0
            if s["role"] == "result" and "result" in kinds:
                score += 1.0
            if re.search(r"\d", sent) and "result" in kinds:
                score += 0.5
            cues.append({"unit": u["id"], "sent": i, "id": "%s.%d" % (u["id"], i), "kinds": kinds, "score": round(score, 2), "section": s["id"], "page": u["page"], "text": sent})
    return cues


# ------------------------------------------------------------------------------------------------ anchors
ANCHOR = re.compile(r"(?:E(?P<u>\d{3,})(?:\.(?P<a>\d+)(?:-(?P<b>\d+))?)?)|(?P<fig>fig:S?\d+[A-Za-z]?)|(?P<tab>tab:[A-Za-z]?\d+|tab:tbl\d+)|(?P<pg>p:\d+)|(?P<sec>sec:[\w.\-]+)|(?P<eq>eq:\d+)")


def parse_anchor_list(spec):
    out, bad = [], []
    for part in re.split(r"[,;\s]+", (spec or "").strip()):
        if not part:
            continue
        part = part.lstrip("@")
        m = ANCHOR.fullmatch(part)
        if not m:
            bad.append(part)
            continue
        out.append(part)
    return out, bad


class Index:
    def __init__(self, ev):
        self.ev = ev
        self.units = {u["id"]: u for u in ev["units"]}
        self.sections = {s["id"]: s for s in ev["sections"]}
        self.figs = {f["id"]: f for f in ev["figures"]}
        self.tabs = {t["id"]: t for t in ev["tables"]}
        self.eqs = {q["id"]: q for q in ev["formulas"]}
        self._page_text = None

    def page_text(self, n):
        if self._page_text is None:
            d = {}
            for u in self.ev["units"]:
                d.setdefault(u["page"], []).append(u["text"])
            for f in self.ev["figures"]:
                d.setdefault(f["page"], []).append(f["caption"])
            for t in self.ev["tables"]:
                d.setdefault(t["page"], []).append((t["caption"] or "") + " " + (t.get("markdown") or ""))
            self._page_text = {k: "\n".join(v) for k, v in d.items()}
        return self._page_text.get(n, "")

    def resolve(self, a):
        """anchor -> dict(text, page, kind, label) or None"""
        m = ANCHOR.fullmatch(a)
        if not m:
            return None
        if m.group("u"):
            u = self.units.get("E" + m.group("u"))
            if not u:
                return None
            if m.group("a"):
                i, j = int(m.group("a")), int(m.group("b") or m.group("a"))
                if i < 1 or j > len(u["sentences"]) or j < i:
                    return None
                txt = " ".join(u["sentences"][i - 1:j])
            else:
                txt = u["text"]
            return {"text": txt, "page": u["page"], "kind": "text", "section": u["section"], "anchor": a}
        if m.group("fig"):
            f = self.figs.get(a)
            return {"text": f["caption"], "page": f["page"], "kind": "figure", "hint": f["kind_hint"], "anchor": a} if f else None
        if m.group("tab"):
            t = self.tabs.get(a)
            return {"text": ((t["caption"] or "") + "\n" + (t.get("markdown") or "")), "page": t["page"], "kind": "table", "hint": "own-data", "anchor": a} if t else None
        if m.group("pg"):
            n = int(a.split(":")[1])
            if n < 1 or n > self.ev["pages"]:
                return None
            return {"text": self.page_text(n), "page": n, "kind": "page", "anchor": a}
        if m.group("sec"):
            s = self.sections.get(a)
            if not s:
                return None
            return {"text": "\n".join(self.units[u]["text"] for u in s["units"]), "page": (s["pages"] or [None])[0], "kind": "section", "anchor": a}
        if m.group("eq"):
            q = self.eqs.get(a)
            return {"text": q["text"], "page": q["page"], "kind": "formula", "anchor": a} if q else None
        return None
