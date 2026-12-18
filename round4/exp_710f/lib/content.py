"""Conservative source-only fallback outline and page-model helpers."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from .ooxml import inspect_deck


ROLE_SEQUENCE = ["question", "background", "method", "result", "result", "discussion", "limitation", "conclusion"]
ROLE_KEYWORDS = {
    "question": ("research question", "objective", "aim", "hypothesis", "problem", "asks whether", "we investigate", "this study", "研究问题", "研究目的", "目标", "假设"),
    "background": ("background", "introduction", "previous", "prior work", "prior", "背景", "引言", "已有研究"),
    "method": ("method", "materials", "experiment", "procedure", "dataset", "model", "comparison", "compared", "analysis", "analyzed", "collected", "measured", "reviewers", "simulation", "calculated", "implemented", "方法", "材料", "实验", "数据", "比较", "测量", "分析"),
    "result": ("result", "we found", "showed", "observed", "outperform", "accuracy", "reduced", "increased", "decreased", "improved", "achieved", "yielded", "median", "performance", "outcome", "significant", "结果", "发现", "表明", "提高", "下降", "上升", "提升", "达到", "显著"),
    "discussion": ("discussion", "interpret", "suggest", "implication", "讨论", "解释", "提示"),
    "limitation": ("limitation", "limited", "however", "future work", "caveat", "cannot", "does not", "not reported", "not clinical", "局限", "限制", "未来工作", "但", "无法", "不能", "未报告"),
    "conclusion": ("conclusion", "in summary", "overall", "demonstrate", "the results support", "we conclude", "结论", "总结", "总之"),
}
ROLE_TITLES = {
    "question": "Research question and objective", "background": "Background and evidence scope",
    "method": "Methods and study design", "result": "Results: source-reported findings",
    "discussion": "Interpretation within the reported evidence", "limitation": "Limitations and uncertainty",
    "conclusion": "Conclusion bounded by the source",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _sentences(page_text: str) -> list[str]:
    lines = []
    for raw in page_text.splitlines():
        line = _norm(raw)
        if not line or line.startswith(("===", "#")) or len(line) < 25 or len(line) > 700:
            continue
        if re.match(r"^(references|acknowledg|appendix|参考文献|致谢)", line, re.IGNORECASE):
            continue
        pieces = re.split(r"(?<=[.!?。！？])\s+(?=[A-Z0-9(（\[一-龥])", line)
        for piece in pieces:
            clean = _norm(piece)
            if 25 <= len(clean) <= 420 and len(clean.split()) >= 4:
                lines.append(clean)
    return lines


def _section_role(line: str) -> str | None:
    clean = _norm(line).lstrip("# ").strip()
    clean = re.sub(r"^(?:\d+(?:\.\d+)*[.):]?\s*)", "", clean)
    patterns = [
        ("question", r"(?:research\s+questions?|objectives?|aims?|hypothes[ei]s|研究问题|研究目的|研究假设)"),
        ("background", r"(?:background|introduction|背景|引言)"),
        ("method", r"(?:materials?\s+and\s+methods?|methods?|methodology|experimental\s+(?:design|procedure)|研究方法|方法|材料与方法)"),
        ("result", r"(?:results?|findings|evaluation|研究结果|结果|评估结果)"),
        ("discussion", r"(?:discussion|讨论)"),
        ("limitation", r"(?:limitations?|limitations?\s+and\s+uncertainty|局限性|研究限制|限制与不确定性)"),
        ("conclusion", r"(?:conclusions?|summary|结论|总结)"),
    ]
    for role, pattern in patterns:
        if re.match(pattern, clean, re.IGNORECASE):
            return role
    return None


def _evidence(source: dict[str, Any], page: int, quote: str) -> dict[str, Any]:
    item = {"source": source["path"], "page": page, "quote": quote}
    caption = next((value for value in source.get("captions", []) if value and value in quote), None)
    if caption:
        item["caption"] = caption
    return item


def _collect_candidates(source_index: dict[str, Any]) -> list[dict[str, Any]]:
    candidates = []
    for source in source_index.get("sources", []):
        if source.get("status") == "failed" or source.get("name") == "task.md":
            continue
        try:
            marked = Path(source["extracted_text"]).read_text(encoding="utf-8")
        except OSError:
            continue
        chunks = re.split(r"^=== PAGE (\d+) ===\s*$", marked, flags=re.MULTILINE)
        for index in range(1, len(chunks) - 1, 2):
            page_number = int(chunks[index])
            section_role = None
            for raw_line in chunks[index + 1].splitlines():
                if re.match(r"^\s*(?:references|acknowledg|appendix|参考文献|致谢)", raw_line, re.IGNORECASE):
                    section_role = "references"
                    continue
                detected = _section_role(raw_line)
                if detected:
                    section_role = detected
                if section_role == "references":
                    continue
                for sentence in _sentences(raw_line):
                    candidates.append({"source": source, "page": page_number, "quote": sentence,
                                       "section_role": section_role})
    return candidates


_STOPWORDS = set("about above after again against along among and are because been before being below between both but can could did does doing down during each few for from further had has have having her here hers him his how into its itself just more most not now off once only other our out over own same she should some such than that the their them then there these they this those through too under until very was were what when where which while who whom why will with you your study studies results result research method methods using used use".split())
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+±]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?")
_LABEL_RE = re.compile(r"(?i)\b(?:fig(?:ure)?s?\.?|tables?)\s*S?\d+(?:[.:-]\d+)*[A-Z]?|(?:图|表)\s*S?\d+(?:[.:-]\d+)*[A-Z]?")


def _features(text: str) -> set[str]:
    lowered = text.casefold()
    words = {word for word in re.findall(r"[a-z][a-z-]{3,}", lowered) if word not in _STOPWORDS}
    for sequence in re.findall(r"[\u3400-\u9fff]{2,}", text):
        words.update(sequence[index:index + 2] for index in range(len(sequence) - 1))
    return words


def _prepare_paper_index(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prepared = [dict(candidate, features=_features(candidate["quote"])) for candidate in candidates]
    frequency = Counter(feature for candidate in prepared for feature in candidate["features"])
    total = max(1, len(prepared))
    for candidate in prepared:
        candidate["weights"] = {feature: 1.0 + __import__("math").log((total + 1) / (frequency[feature] + 1))
                                for feature in candidate["features"]}
    return prepared


def _paper_links(prepared: list[dict[str, Any]], text: str, limit: int = 3) -> list[dict[str, Any]]:
    features = _features(text)
    numbers = set(_NUMBER_RE.findall(text))
    labels = {_norm(value).casefold() for value in _LABEL_RE.findall(text)}
    normalized_text = _norm(text).casefold()
    scored = []
    for position, candidate in enumerate(prepared):
        quote = candidate["quote"]
        shared = features & candidate["features"]
        lexical = sum(candidate["weights"][feature] for feature in shared)
        matched_numbers = numbers & set(_NUMBER_RE.findall(quote))
        quote_labels = {_norm(value).casefold() for value in _LABEL_RE.findall(quote)}
        matched_labels = labels & quote_labels
        normalized_quote = _norm(quote).casefold()
        exact = ((len(normalized_quote) >= 25 and normalized_quote in normalized_text) or
                 (len(normalized_text) >= 25 and normalized_text in normalized_quote))
        score = lexical + 6 * len(matched_numbers) + 12 * len(matched_labels) + (25 if exact else 0)
        # Numeric/label-only matches are useful, but require some context unless the source text is exact.
        if not exact and not matched_labels and lexical < 4.0:
            continue
        if score < 5.0:
            continue
        scored.append((-score, position, candidate, sorted(matched_numbers), sorted(matched_labels), exact))
    scored.sort(key=lambda row: (row[0], row[1]))
    selected = []
    seen = set()
    for negative, _, candidate, matched_numbers, matched_labels, exact in scored:
        key = (candidate["source"]["path"], candidate["page"], candidate["quote"])
        if key in seen:
            continue
        seen.add(key)
        selected.append(dict(_evidence(candidate["source"], candidate["page"], candidate["quote"]),
                             match_method="exact-source-text" if exact else "auditable lexical/numeric/figure-label retrieval",
                             relevance_score=round(-negative, 3), matched_numbers=matched_numbers,
                             matched_labels=matched_labels,
                             verification_note="Quote and locator are exact; contextual equivalence must be reviewed by the Agent."))
        if len(selected) >= limit:
            break
    return selected


def _visual_suggestions(source_index: dict[str, Any], text: str, paper_links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    labels = {_norm(value).casefold() for value in _LABEL_RE.findall(text)}
    linked_pages = {(item["source"], item.get("page")) for item in paper_links}
    terms = _features(text)
    ranked = []
    for source in source_index.get("sources", []):
        if source.get("suffix") == ".pptx":
            continue
        for candidate in source.get("visual_candidates", []):
            caption = candidate.get("caption", "")
            caption_labels = {_norm(value).casefold() for value in _LABEL_RE.findall(caption)}
            label_match = labels & caption_labels
            shared = terms & _features(caption)
            score = 20 * len(label_match) + len(shared)
            if (candidate.get("source"), candidate.get("page")) in linked_pages:
                score += 2
            if score >= 3:
                ranked.append(dict(candidate, match_score=score, matched_labels=sorted(label_match),
                                   status="suggestion only; inspect the source page and caption before assigning a bbox"))
    ranked.sort(key=lambda item: (-item["match_score"], item.get("source", ""), item.get("page", 0)))
    return ranked[:3]


def _pick(candidates: list[dict[str, Any]], role: str, used: set[str], count: int = 2,
          require_positive: bool = False) -> list[dict[str, Any]]:
    keywords = ROLE_KEYWORDS.get(role, ())
    scored = []
    for position, candidate in enumerate(candidates):
        quote = candidate["quote"]
        if quote in used:
            continue
        lowered = quote.casefold()
        score = 0
        for word in keywords:
            lowered_word = word.casefold()
            if re.fullmatch(r"[a-z]+", lowered_word):
                matched = re.search(r"\b" + re.escape(lowered_word) + r"s?\b", lowered) is not None
            else:
                matched = lowered_word in lowered
            if matched:
                score += 3
        if candidate.get("section_role") == role:
            score += 8
        elif role == "question" and candidate.get("section_role") == "background":
            score += 2
        if role == "result" and re.search(r"\d", quote) and score:
            score += 6
        if role == "limitation" and not score:
            continue
        if score and 45 <= len(quote) <= 280:
            score += 1
        scored.append((-score, position, candidate))
    scored.sort(key=lambda row: (row[0], row[1]))
    positive = [row for row in scored if row[0] < 0]
    pool = positive if require_positive else (positive or scored)
    selected = []
    for negative_score, _, candidate in pool:
        selected.append(candidate)
        used.add(candidate["quote"])
        if len(selected) >= count:
            break
    return selected


def infer_operations(task_text: str) -> list[dict[str, str]]:
    operations = []
    rules = [
        ("compress", r"compress|reduce|shorten|压缩|精简|压到|减少"),
        ("expand", r"expand|elaborate|add detail|扩写|扩展|增加细节"),
        ("retarget", r"audience|reviewer|panel|advisor|peer|听众|受众|评审|导师|同行"),
        ("translate", r"translate|in English|in Chinese| bilingual|翻译|英文|中文|双语"),
        ("reorder", r"reorder|move .*slide|page order|重排|调整.*顺序|移动.*页"),
        ("adapt_template", r"template|master|layout|模板|母版|版式"),
    ]
    for operation, pattern in rules:
        match = re.search(pattern, task_text, re.IGNORECASE)
        if match:
            operations.append({"op": operation, "instruction": match.group(0), "reason": "Explicit task language; Agent must implement it in pages.json before rendering"})
    return operations


def _allocate_seconds(count: int, total: int | None) -> list[int]:
    if not total or count <= 0:
        return [0] * count
    base, remainder = divmod(int(total), count)
    return [base + (1 if index < remainder else 0) for index in range(count)]


def _infer_role(position: int, count: int, text: str) -> str:
    lowered = text.casefold()
    if position == 1:
        return "title"
    if position == count:
        return "conclusion"
    for role, keywords in ROLE_KEYWORDS.items():
        if any(keyword in lowered for keyword in keywords):
            return role
    return "background" if position == 2 else "result"


def _claim_evidence(page: dict[str, Any]) -> list[dict[str, Any]]:
    evidence = page.get("evidence", [])
    claims = [{"kind": "claim", "index": 0, "text": str(page.get("claim") or page.get("title") or "")}]
    claims.extend({"kind": "bullet", "index": index, "text": text} for index, text in enumerate(page.get("body", []), 1))
    for claim in claims:
        text = claim["text"].strip()
        normalized_text = _norm(text).casefold()
        features = _features(text)
        numbers = set(_NUMBER_RE.findall(text))
        labels = {_norm(value).casefold() for value in _LABEL_RE.findall(text)}
        scored = []
        for evidence_index, item in enumerate(evidence, 1):
            quote = str(item.get("quote", ""))
            normalized_quote = _norm(quote).casefold()
            shared = features & _features(quote)
            matched_numbers = numbers & set(_NUMBER_RE.findall(quote))
            matched_labels = labels & {_norm(value).casefold() for value in _LABEL_RE.findall(quote)}
            exact = ((len(normalized_text) >= 12 and normalized_text in normalized_quote) or
                     (len(normalized_quote) >= 12 and normalized_quote in normalized_text))
            score = min(12, len(shared)) + 5 * len(matched_numbers) + 10 * len(matched_labels) + (25 if exact else 0)
            if score >= 4:
                scored.append((-score, evidence_index, item, exact, sorted(matched_numbers), sorted(matched_labels)))
        scored.sort(key=lambda row: (row[0], row[1]))
        selected = scored[:2]
        claim["evidence_indices"] = [row[1] for row in selected]
        claim["candidate_links"] = [{"evidence_index": row[1], "source": row[2].get("source"),
                                     "locator": {key: row[2].get(key) for key in ("page", "slide", "row", "field") if row[2].get(key) is not None},
                                     "match_score": round(-row[0], 3),
                                     "method": "exact-containment" if row[3] else "lexical/numeric/figure-label",
                                     "matched_numbers": row[4], "matched_labels": row[5]} for row in selected]
        claim["status"] = "candidate_links" if selected else "page_level_evidence_only"
        claim["scope_note"] = "Candidate indices assist review; lexical similarity alone does not prove semantic equivalence."
    for position, claim in enumerate(claims, 1):
        claim["claim_id"] = "%s.c%02d" % (page.get("id", "page"), position)
    return claims


def make_starting_pages(case_data: dict[str, Any], starting_path: str,
                        source_index: dict[str, Any] | None = None) -> dict[str, Any]:
    """Expose every real source slide and link it back to original research materials when possible."""
    inspected = inspect_deck(starting_path)
    source_slides = inspected.get("slides", [])
    count = len(source_slides)
    seconds = _allocate_seconds(count, case_data.get("requested_duration"))
    paper_candidates = [candidate for candidate in _collect_candidates(source_index or {})
                        if candidate["source"].get("suffix") != ".pptx"]
    prepared_paper = _prepare_paper_index(paper_candidates)
    pages = []
    for index, slide in enumerate(source_slides, 1):
        texts = [str(value) for value in slide.get("content_texts", slide.get("texts", [])) if str(value).strip()]
        title = texts[0] if texts else "Untitled source page"
        quote = "\n".join(texts).strip()
        original_notes = str(slide.get("notes", "") or "").strip()
        notes = original_notes or "Explain the source-bounded message, direct attention to the relevant evidence, and connect this page to the next without adding new facts."
        deck_evidence = []
        if quote:
            deck_evidence.append({"source": starting_path, "slide": index, "quote": quote,
                                  "role": "starting-deck content preservation"})
        if original_notes:
            deck_evidence.append({"source": starting_path, "slide": index, "quote": original_notes,
                                  "role": "starting-deck native-notes preservation"})
        paper_links = _paper_links(prepared_paper, "\n".join(texts + ([original_notes] if original_notes else [])))
        suggestions = _visual_suggestions(source_index or {}, "\n".join(texts), paper_links)
        evidence = paper_links + deck_evidence
        pages.append({
            "id": "p%02d" % index, "source_slide": index, "content_mode": "keep",
            "role": _infer_role(index, count, " ".join(texts)), "title": title,
            "body": texts[1:], "claim": title, "notes": notes, "seconds": seconds[index - 1],
            "evidence": evidence,
            "source_mapping": {"status": "linked_to_research_material" if paper_links else "starting_deck_only",
                               "paper_evidence_count": len(paper_links),
                               "method": "Exact quotes returned by auditable lexical/numeric/figure-label retrieval; relevance remains subject to Agent context review."},
            "visual_suggestions": suggestions,
            "source_visuals": [{"source": starting_path, "slide": index, "image": image_index}
                               for image_index, media_part in enumerate(slide.get("images", []), 1)
                               if not str(media_part).startswith(("http:", "https:")) and str(media_part).lower().endswith((".png", ".jpg", ".jpeg"))],
        })
    document = {"case_id": case_data["case_id"], "slide_count": count,
                "requested_slide_count": case_data.get("requested_slide_count"),
                "requested_duration": case_data.get("requested_duration"),
                "language": str(case_data["case"].get("language") or case_data["case"].get("output_language") or "source"),
                "audience": str(case_data["case"].get("audience") or case_data["case"].get("target_audience") or "as specified in task.md"),
                "edit_operations": infer_operations(case_data.get("task_text", "")),
                "paper_linkage": {"linked_pages": sum(bool(page["evidence"] and page["source_mapping"]["paper_evidence_count"]) for page in pages),
                                  "starting_deck_only_pages": [index for index, page in enumerate(pages, 1) if not page["source_mapping"]["paper_evidence_count"]],
                                  "candidate_sentences": len(paper_candidates)},
                "curation": {"status": "starting-deck", "instruction": "Verify each research-material link in context and replace weak lexical matches. For text changes set content_mode=edit; use slots for exact target placeholder indices. Keep unchanged science with content_mode=keep. visual_suggestions are not approved crops."},
                "pages": pages}
    return _reconcile_starting_count(document, paper_candidates, source_index or {})


def _merge_source_pages(group: list[dict[str, Any]]) -> dict[str, Any]:
    if len(group) == 1:
        return group[0]
    roles = []
    for page in group:
        role = str(page.get("role") or "content")
        if role not in roles:
            roles.append(role)
    short_titles = {"question": "Research question", "background": "Background", "method": "Methods",
                    "result": "Results", "discussion": "Discussion", "limitation": "Limitations",
                    "conclusion": "Conclusion"}
    title_parts = [short_titles.get(role, group[0].get("title", role.title)) for role in roles]
    title = " + ".join(title_parts)
    body = []
    for page in group:
        page_body = list(page.get("body", []))
        if not page_body and page.get("role") != "title":
            page_body = [page.get("title", "")]
        body.extend(item for item in page_body if item)
    evidence = []
    seen = set()
    for page in group:
        for item in page.get("evidence", []):
            key = tuple(item.get(key) for key in ("source", "page", "slide", "row", "field", "quote"))
            if key not in seen:
                seen.add(key)
                evidence.append(item)
    suggestions = sorted((item for page in group for item in page.get("visual_suggestions", [])),
                         key=lambda item: -item.get("match_score", 0))[:3]
    paper_count = sum(page.get("source_mapping", {}).get("paper_evidence_count", 0) for page in group)
    ordered_group = sorted(group, key=lambda page: (page.get("role") != "result", page.get("role") != "method"))
    source_visuals = [dict(visual, caption="Source visual from slide %s: %s" % (page.get("source_slide"), page.get("title")))
                      for page in ordered_group for visual in page.get("source_visuals", [])]
    visual = source_visuals[0] if source_visuals else None
    return {"role": "_".join(roles), "title": title[:180], "body": body, "claim": title[:180],
            "notes": " ".join(dict.fromkeys(page.get("notes", "") for page in group if page.get("notes"))),
            "content_mode": "edit", "evidence": evidence,
            "merged_source_slides": [page.get("source_slide") for page in group if page.get("source_slide")],
            "count_reconciliation_merge": True,
            "needs_source_review": any(page.get("needs_source_review") for page in group),
            "source_mapping": {"status": "linked_to_research_material" if paper_count else "starting_deck_only",
                               "paper_evidence_count": paper_count,
                               "method": "Merged adjacent source-page content for fixed-count compression; every original source-slide locator is retained."},
            "visual_suggestions": suggestions,
            "source_visuals": source_visuals, "visual": visual,
            "native_visual_scope": ("A real source raster picture is reused with contain scaling; native charts/SmartArt are not claimed as preserved editable objects on a merged page." if visual else
                                    "No source raster picture was selected; native charts/SmartArt are not claimed as preserved editable objects on a merged page.")}


def _reconcile_starting_count(document: dict[str, Any], paper_candidates: list[dict[str, Any]],
                              source_index: dict[str, Any]) -> dict[str, Any]:
    """Reconcile only actual count mismatches; leave the successful equal-count path untouched."""
    requested = document.get("requested_slide_count")
    original_pages = list(document["pages"])
    original_count = len(original_pages)
    if not requested or int(requested) == original_count:
        return document
    target = max(1, min(60, int(requested)))
    pages = list(original_pages)
    omitted = []
    added = []
    merged = []
    if target < original_count:
        priority = {"title": 100, "conclusion": 90, "question": 85, "result": 80,
                    "method": 75, "limitation": 70, "discussion": 55, "background": 40}
        core_indices = []
        for role in ("title", "question", "method", "result", "limitation", "conclusion"):
            candidates = [index for index, page in enumerate(original_pages)
                          if index not in core_indices and (page.get("role") == role or
                          (role == "question" and page.get("role") == "background"))]
            if role == "title" and 0 not in core_indices:
                candidates = [0]
            if role == "conclusion":
                candidates = list(reversed(candidates))
            if candidates:
                core_indices.append(candidates[0])
        core_indices.sort()
        if target < len(core_indices):
            core = [original_pages[index] for index in core_indices]
            if target == 1:
                groups = [core]
            elif target == 2:
                split = (len(core) + 1) // 2
                groups = [core[:split], core[split:]]
            else:
                middle = core[1:-1]
                slots = target - 2
                groups = [[core[0]]]
                for slot in range(slots):
                    start = round(slot * len(middle) / slots)
                    end = round((slot + 1) * len(middle) / slots)
                    groups.append(middle[start:end])
                groups.append([core[-1]])
            pages = []
            for group in groups:
                if not group:
                    continue
                page = _merge_source_pages(group)
                if len(group) > 1:
                    merged.append(page)
                pages.append(page)
            covered = set(core_indices)
        else:
            selected = set(core_indices)
            while len(selected) < target:
                remaining = [index for index in range(original_count) if index not in selected]
                if not remaining:
                    break
                selected.add(max(remaining, key=lambda index: (priority.get(str(original_pages[index].get("role")), 30), -index)))
            pages = [original_pages[index] for index in sorted(selected)]
            covered = selected
        omitted = [{"source_slide": page.get("source_slide"), "title": page.get("title"),
                    "reason": "Non-core source page omitted from the rendered draft; merged core pages and their evidence are recorded separately."}
                   for index, page in enumerate(original_pages) if index not in covered]
    else:
        used = {item.get("quote") for page in pages for item in page.get("evidence", [])}
        roles = ["result", "method", "discussion", "limitation", "background", "question"]
        while len(pages) + len(added) < target:
            role = roles[len(added) % len(roles)]
            selected = _pick(paper_candidates, role, used, 1, require_positive=True)
            if not selected:
                selected = _pick(paper_candidates, "result", used, 1, require_positive=True)
            if not selected:
                break
            item = selected[0]
            evidence = _evidence(item["source"], item["page"], item["quote"])
            title = ROLE_TITLES.get(role, role.replace("_", " ").title())
            page = {"role": role, "title": title, "body": [item["quote"]], "claim": title,
                    "notes": "Explain this source-bounded addition and its connection to the adjacent slides; revise the generic title during curation.",
                    "content_mode": "edit", "evidence": [evidence],
                    "source_mapping": {"status": "linked_to_research_material", "paper_evidence_count": 1,
                                       "method": "Exact source sentence selected for fixed-count expansion; Agent must review narrative fit."},
                    "visual_suggestions": _visual_suggestions(source_index, item["quote"], [evidence]),
                    "count_reconciliation_addition": True}
            added.append(page)
        if added:
            insert_at = next((index for index in range(len(pages) - 1, 0, -1)
                              if pages[index].get("role") == "conclusion"), len(pages))
            pages = pages[:insert_at] + added + pages[insert_at:]
    seconds = _allocate_seconds(len(pages), document.get("requested_duration"))
    for index, page in enumerate(pages, 1):
        page["id"] = "p%02d" % index
        page["seconds"] = seconds[index - 1]
    document["pages"] = pages
    document["slide_count"] = len(pages)
    document["paper_linkage"] = {
        "linked_pages": sum(page.get("source_mapping", {}).get("paper_evidence_count", 0) > 0 for page in pages),
        "starting_deck_only_pages": [index for index, page in enumerate(pages, 1)
                                     if page.get("source_slide") and not page.get("source_mapping", {}).get("paper_evidence_count")],
        "candidate_sentences": len(paper_candidates)}
    document["count_reconciliation"] = {
        "status": "draft_needs_agent_review" if len(pages) == target else "unresolved_source_gap",
        "original_slide_count": original_count, "requested_slide_count": target, "draft_slide_count": len(pages),
        "operation": "compress" if target < original_count else "expand",
        "selected_source_slides": [page.get("source_slide") for page in pages if page.get("source_slide")],
        "covered_source_slides": sorted({source_slide for page in pages for source_slide in
                                         ([page.get("source_slide")] if page.get("source_slide") else page.get("merged_source_slides", []))}),
        "omitted_source_slides": omitted,
        "merged_source_pages": [{"id": page.get("id"), "role": page.get("role"),
                                 "merged_source_slides": page.get("merged_source_slides", []),
                                 "native_visual_scope": page.get("native_visual_scope")} for page in merged],
        "added_source_pages": [{"id": page.get("id"), "role": page.get("role"), "evidence": page.get("evidence")} for page in added],
        "policy": "Compression preserves core narrative roles, merges adjacent source pages with separate source-slide evidence when necessary, and records native-visual limitations. Expansion uses only unused, positively role-matched exact source sentences; it never duplicates a slide to reach the count."}
    document["curation"] = {"status": "count-reconciliation-draft",
                            "instruction": "Review count_reconciliation before building: restore or replace selections as the task requires, preserve exact requested count/time, and verify every added source sentence in context."}
    return document


def make_auto_pages(case_data: dict[str, Any], source_index: dict[str, Any]) -> dict[str, Any]:
    case = case_data["case"]
    count = case_data.get("requested_slide_count") or 8
    count = max(4, min(16, count))
    title = str(case.get("title") or case.get("paper_title") or case.get("topic") or "Source-grounded academic presentation")
    task_quote = next((_norm(line).lstrip("# ").strip() for line in case_data.get("task_text", "").splitlines() if _norm(line)), "Academic presentation")
    task_source = case_data.get("task_path") or "task.md"
    pages: list[dict[str, Any]] = [{
        "id": "p01", "role": "title", "title": title[:180], "subtitle": "Editable draft with page-level evidence",
        "body": [], "claim": title[:180], "notes": "State the presentation purpose and source scope. Replace generic draft language during Agent curation.",
        "evidence": [{"source": task_source, "page": 1, "quote": task_quote}],
    }]
    candidates = _collect_candidates(source_index)
    used: set[str] = set()
    slots = max(1, count - 2)
    if slots >= 4:
        roles = ["question", "method", "result"]
        fillers = ["background", "result", "discussion", "method", "result"]
        while len(roles) < slots - 1:
            roles.append(fillers[(len(roles) - 3) % len(fillers)])
        roles.append("limitation")
    elif slots == 3:
        roles = ["question", "method_result", "limitation"]
    elif slots == 2:
        roles = ["question_method", "result_limitation"]
    else:
        roles = ["question_method_result_limitation"]
    for index, role in enumerate(roles, 2):
        role_parts = [part for part in role.split("_") if part in ROLE_KEYWORDS]
        selected = []
        unresolved_roles = []
        for part in role_parts:
            picked = _pick(candidates, part, used, 1, require_positive=True)
            if picked:
                selected.extend(picked)
            else:
                unresolved_roles.append(part)
        if selected:
            evidence = [_evidence(item["source"], item["page"], item["quote"]) for item in selected]
            body = [item["quote"] for item in selected]
        else:
            evidence = [{"source": task_source, "page": 1, "quote": task_quote,
                         "role": "task locator only; required source-role sentences were not automatically selected"}]
            body = ["Source content for %s requires direct review; the fallback did not select supported role statements." % role.replace("_", " / ")]
        pages.append({
            "id": "p%02d" % index, "role": role, "title": ROLE_TITLES.get(role, role.replace("_", " / ").title()),
            "body": body, "claim": ROLE_TITLES.get(role, role.replace("_", " / ").title()),
            "notes": "Explain how this page advances the argument; distinguish source statements from interpretation. This fallback retains source wording for verification.",
            "evidence": evidence,
            "needs_source_review": bool(unresolved_roles), "unresolved_roles": unresolved_roles,
            "source_mapping": {"status": "direct_source_extract" if not unresolved_roles else "unresolved_" + "_".join(unresolved_roles)},
        })
    conclusion_items = (_pick(candidates, "conclusion", used, 1, require_positive=True) or
                        _pick(candidates, "result", used, 1, require_positive=True))
    conclusion_evidence = ([_evidence(item["source"], item["page"], item["quote"]) for item in conclusion_items] if conclusion_items else
                           [{"source": task_source, "page": 1, "quote": task_quote, "role": "task locator only; conclusion source review is required"}])
    conclusion_body = ([item["quote"] for item in conclusion_items] if conclusion_items else
                       ["Source conclusion requires direct review; no supported conclusion or result statement was selected."])
    pages.append({
        "id": "p%02d" % len(pages + [1]), "role": "conclusion", "title": ROLE_TITLES["conclusion"],
        "body": conclusion_body, "claim": ROLE_TITLES["conclusion"],
        "notes": "Close with conclusions explicitly supported by the cited material; state unresolved uncertainty rather than extending the findings.",
        "evidence": conclusion_evidence, "needs_source_review": not conclusion_items,
        "unresolved_roles": [] if conclusion_items else ["conclusion"],
    })
    pages = pages[:count]
    seconds = _allocate_seconds(len(pages), case_data.get("requested_duration"))
    for index, page in enumerate(pages, 1):
        page["id"] = "p%02d" % index
        page["seconds"] = seconds[index - 1]
        page["content_mode"] = "edit"
        page["visual_suggestions"] = _visual_suggestions(
            source_index, "\n".join([page.get("title", ""), page.get("claim", "")] + page.get("body", [])),
            page.get("evidence", []))
    return {
        "case_id": case_data["case_id"], "slide_count": len(pages),
        "requested_slide_count": case_data.get("requested_slide_count"),
        "requested_duration": case_data.get("requested_duration"),
        "language": str(case.get("language") or case.get("output_language") or "source"),
        "audience": str(case.get("audience") or case.get("target_audience") or "as specified in task.md"),
        "edit_operations": infer_operations(case_data.get("task_text", "")),
        "curation": {"status": "fallback", "instruction": "Harness Agent should replace generic titles and source-dump bullets with concise, source-faithful claims before final rendering."},
        "pages": pages,
    }


def normalize_pages(document: dict[str, Any], case_data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(document, dict) or not isinstance(document.get("pages"), list):
        raise ValueError("pages.json must be an object containing a pages array")
    pages = document["pages"]
    if not 1 <= len(pages) <= 60:
        raise ValueError("pages array must contain 1–60 slides")
    for index, page in enumerate(pages, 1):
        if not isinstance(page, dict):
            raise ValueError("page %d is not an object" % index)
        page.setdefault("id", "p%02d" % index)
        page.setdefault("role", "content")
        page["title"] = str(page.get("title") or "").strip()
        if not page["title"]:
            raise ValueError("page %d has an empty title" % index)
        body = page.get("body", [])
        if isinstance(body, str):
            body = [body]
        if not isinstance(body, list):
            raise ValueError("page %d body must be an array" % index)
        page["body"] = [str(item).strip() for item in body if str(item).strip()]
        page["notes"] = str(page.get("notes") or "").strip()
        evidence = page.get("evidence", [])
        if isinstance(evidence, dict):
            evidence = [evidence]
        page["evidence"] = evidence if isinstance(evidence, list) else []
        page.setdefault("claim", page["title"])
        try:
            page["seconds"] = max(0, int(round(float(page.get("seconds", 0)))))
        except (TypeError, ValueError):
            page["seconds"] = 0
        page["content_mode"] = str(page.get("content_mode") or ("keep" if page.get("source_slide") else "edit"))
        page["claim_evidence"] = _claim_evidence(page)
    document["case_id"] = case_data["case_id"]
    document["slide_count"] = len(pages)
    document["requested_slide_count"] = case_data.get("requested_slide_count")
    document["requested_duration"] = case_data.get("requested_duration")
    document.setdefault("edit_operations", infer_operations(case_data.get("task_text", "")))
    return document


def outline_from_pages(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [{
        "page": index, "id": page["id"], "role": page["role"], "claim": page.get("claim", page["title"]),
        "title": page["title"], "evidence": page.get("evidence", []), "notes": page.get("notes", ""),
        "claim_evidence": page.get("claim_evidence", []),
        "seconds": page.get("seconds", 0), "source_slide": page.get("source_slide"),
        "content_mode": page.get("content_mode"),
    } for index, page in enumerate(document["pages"], 1)]
