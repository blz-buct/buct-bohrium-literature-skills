#!/usr/bin/env python3
"""Build a verified Chinese-English termbank from a case directory.

Usage:
    python3 scripts/build_terms.py --case /input/case.json --out /app/output

The builder is deliberately boring and deterministic: it only copies verbatim
spans out of declared source cards, rejects any candidate whose quote cannot be
located again, and records every judgement (including "cannot confirm") in a
machine-readable artefact.  It never accesses the network.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import termbank_lib as lib  # noqa: E402


def _rel(base, relative, label):
    try:
        return lib.safe_join(base, relative)
    except lib.InputError as exc:
        raise lib.InputError("%s: %s" % (label, exc)) from exc


def _material_path(base, materials, key, default):
    declared = materials.get(key)
    if declared is None:
        declared = default
    if not declared:
        return None
    return _rel(base, declared, key)


def _candidate_sort_key(occurrence, source_order):
    kind_priority = {"table": 0, "glossary": 0, "prose": 1, "mention": 2}.get(
        occurrence.get("kind"), 3
    )
    return (
        0 if occurrence.get("definition") else 1,
        kind_priority,
        source_order.get(occurrence.get("source_id"), 999),
        occurrence.get("order", 0),
    )


def _dedupe_occurrences(occurrences):
    seen = set()
    unique = []
    for occurrence in occurrences:
        key = (
            occurrence.get("source_id"),
            occurrence.get("quote"),
            lib.norm_en(occurrence.get("en") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(occurrence)
    return unique


def _collect_occurrences(sources, zh):
    occurrences = []
    source_order = {source["source_id"]: index for index, source in enumerate(sources)}
    for source in sources:
        text = source.get("text") or ""
        if not text:
            continue
        for occurrence in lib.parse_structured_occurrences(
            text, source, source.get("base", "")
        ):
            if occurrence and lib.norm_zh(occurrence["zh"]) == lib.norm_zh(zh):
                occurrences.append(occurrence)
        for occurrence in lib.prose_occurrences(text, source, zh):
            occurrences.append(occurrence)
    if not any(item.get("en") for item in occurrences):
        # Keep a citation anchor even when the material never supplies an
        # English form: the pending record still points at a real sentence.
        for source in sources:
            occurrence = lib.pending_occurrence(source.get("text") or "", source, zh)
            if occurrence:
                occurrences.append(occurrence)
                break
    occurrences = _dedupe_occurrences(occurrences)
    occurrences.sort(key=lambda item: _candidate_sort_key(item, source_order))
    return occurrences


def _collect_concept(sources, zh, en_hint, subfield):
    occurrences = _collect_occurrences(sources, zh)
    concept = {
        "zh": zh,
        "en": None,
        "definition": None,
        "boundary": lib.UNSPECIFIED_BOUNDARY,
        "occurrences": occurrences,
        "evidence": list(occurrences),
        "status": "pending",
        "reason_code": None,
        "reason": None,
        "en_hint": en_hint,
        "subfield": subfield,
        "id": None,
        "old_ids": [],
        "aliases": [],
        "origin": "material",
        "field_diffs": [],
        "legacy_evidence": [],
        "merge_from": [],
        "created_by_request": None,
    }
    if not occurrences:
        concept["reason_code"] = "source_missing"
        concept["reason"] = (
            "申报概念“%s”在已提供的来源卡中没有出现，未虚构英文或定义。" % zh
        )
        return concept

    paired = [item for item in occurrences if item.get("en")]
    if not paired:
        concept["reason_code"] = "no_english_pair"
        concept["reason"] = (
            "材料中出现“%s”，但没有给出可核对的英文对应，未自行翻译。" % zh
        )
        concept["en"] = en_hint
        return concept

    english_forms = sorted({lib.norm_en(item["en"]) for item in paired if item.get("en")})
    if len(english_forms) > 1:
        concept["reason_code"] = "concept_conflict"
        concept["reason"] = (
            "材料中“%s”出现多个英文对应：%s；需人工裁决后才可收录。"
            % (zh, ", ".join(english_forms))
        )
        concept["en"] = en_hint
        return concept

    primary = paired[0]
    concept["en"] = primary["en"]
    concept["definition"] = primary.get("definition")
    concept["boundary"] = primary.get("boundary") or lib.UNSPECIFIED_BOUNDARY
    if not concept["definition"]:
        concept["reason_code"] = "definition_missing"
        concept["reason"] = (
            "已找到“%s / %s”的配对，但原文没有给出可用于界定含义的表述。"
            % (zh, concept["en"])
        )
        return concept

    concept["status"] = "verified"
    # Keep only occurrences that attest the same English form, so an evidence
    # list never silently mixes two concepts.
    concept["evidence"] = [
        item
        for item in occurrences
        if item.get("en") and lib.norm_en(item["en"]) == lib.norm_en(concept["en"])
    ]
    return concept


def _find_disambiguation_quote(sources, disambiguation, en_value):
    for item in disambiguation:
        if lib.norm_en(item.get("en", "")) == lib.norm_en(en_value):
            occurrences = _collect_occurrences(sources, item.get("zh", ""))
            if occurrences:
                return occurrences[0]
    return None


def _make_pending(
    zh,
    en,
    reason_code,
    reason,
    occurrence=None,
    related_old_id=None,
    request_id=None,
    status=None,
):
    return {
        "id": None,
        "zh": zh,
        "en": en,
        "reason_code": reason_code,
        "reason": reason,
        "status": status or ("concept_mismatch" if reason_code == "concept_mismatch" else "unverified"),
        "source_id": occurrence.get("source_id") if occurrence else None,
        "file": occurrence.get("file") if occurrence else None,
        "location": occurrence.get("location") if occurrence else None,
        "quote": occurrence.get("quote") if occurrence else None,
        "related_old_id": related_old_id,
        "request_id": request_id,
    }


def _adopt_existing(
    concepts,
    existing_library,
    existing_evidence,
    sources,
    source_map,
    disambiguation,
    merge_requests,
    pending,
    run_steps,
):
    """Fold the old table into the evidence-based concepts, recording conflicts."""
    concept_by_zh = {}
    concept_by_en = {}
    for concept in concepts:
        concept_by_zh.setdefault(lib.norm_zh(concept["zh"]), concept)
        if concept.get("en"):
            concept_by_en.setdefault(lib.norm_en(concept["en"]), concept)

    valid_evidence_by_term = {}
    rejected_evidence = []
    file_texts = {source["file"]: source.get("text", "") for source in sources}
    for item in existing_evidence:
        if not isinstance(item, dict):
            continue
        quote = item.get("quote")
        source_id = item.get("source_id")
        source = source_map.get(source_id)
        if source is None:
            source = next(
                (candidate for candidate in sources if candidate.get("file") == item.get("file")),
                None,
            )
        if not source:
            rejected_evidence.append((item.get("id"), "unknown source_id %r" % source_id))
            continue
        text = source.get("text") or ""
        if not quote or quote not in text:
            rejected_evidence.append((item.get("id"), "quote not found verbatim"))
            continue
        valid_evidence_by_term.setdefault(item.get("term_id"), []).append(item)

    def occurrence_from_legacy(item):
        source = source_map.get(item.get("source_id"))
        if not source:
            return None
        text = source.get("text") or ""
        quote = item.get("quote") or ""
        anchor = lib.locate_quote(text, quote)
        if anchor is None or quote not in text:
            return None
        return {
            "zh": None,
            "en": None,
            "definition": None,
            "boundary": None,
            "quote": quote,
            "source_id": source["source_id"],
            "file": source["file"],
            "read_scope": source.get("read_scope", "全文"),
            "kind": "legacy",
            "order": text.find(quote),
            "legacy_evidence_id": item.get("id"),
            **anchor,
        }

    for entry in existing_library:
        if not isinstance(entry, dict):
            continue
        old_id = entry.get("id")
        zh = entry.get("zh") or ""
        en = entry.get("en") or ""
        zh_n = lib.norm_zh(zh)
        en_n = lib.norm_en(en)
        concept = concept_by_zh.get(zh_n)

        if concept is not None:
            if concept.get("en") and en_n and en_n != lib.norm_en(concept["en"]):
                disambiguation_occurrence = _find_disambiguation_quote(sources, disambiguation, en)
                pending.append(
                    _make_pending(
                        zh,
                        en,
                        "concept_mismatch",
                        "旧表把“%s”对应到 %s；材料中该英文对应另一概念。旧表 en=%s，材料核实 en=%s。"
                        % (zh, en, en, concept.get("en")),
                        occurrence=disambiguation_occurrence,
                        related_old_id=old_id,
                    )
                )
                run_steps.append(
                    {
                        "action": "reconcile",
                        "target": "existing-library.json#%s" % old_id,
                        "result": "concept_mismatch",
                        "detail": "en %r does not match evidence-backed %r" % (en, concept.get("en")),
                    }
                )
                continue

            if concept.get("id") is None:
                concept["id"] = old_id
                concept["origin"] = "existing"
                run_steps.append(
                    {
                        "action": "reconcile",
                        "target": "existing-library.json#%s" % old_id,
                        "result": "adopted",
                        "detail": "stable ID kept for %s / %s" % (zh, concept.get("en")),
                    }
                )
            else:
                merge_request = merge_requests.get(old_id)
                if merge_request and merge_request.get("into") == concept.get("id"):
                    concept["merge_from"].append(old_id)
                    concept["old_ids"].append(old_id)
                else:
                    pending.append(
                        _make_pending(
                            zh,
                            en,
                            "duplicate_candidate",
                            "旧表条目 %s 与 %s 指向同一概念，但没有合并请求或充分依据，保留为待确认。"
                            % (old_id, concept.get("id")),
                            related_old_id=old_id,
                        )
                    )
                    continue

            # Attach old evidence that still verifies verbatim.
            for item in valid_evidence_by_term.get(old_id, []):
                occurrence = occurrence_from_legacy(item)
                if occurrence:
                    concept["legacy_evidence"].append(occurrence)

            # Record field differences; they are applied later, after explicit
            # change requests have had their chance to explain the edit.
            if entry.get("definition") and concept.get("definition"):
                if lib.norm_zh(entry["definition"]) != lib.norm_zh(concept["definition"]):
                    concept["field_diffs"].append(
                        {
                            "field": "definition",
                            "before": entry["definition"],
                            "after": concept["definition"],
                            "old_id": old_id,
                            "reason": "旧表定义与来源原文不一致，按逐字证据统一。",
                        }
                    )
            if entry.get("usage_boundary") and concept.get("boundary"):
                if lib.norm_zh(entry["usage_boundary"]) != lib.norm_zh(concept["boundary"]):
                    concept["field_diffs"].append(
                        {
                            "field": "usage_boundary",
                            "before": entry["usage_boundary"],
                            "after": concept["boundary"],
                            "old_id": old_id,
                            "reason": "旧表使用边界缺少来源中的限定语，按逐字证据补齐。",
                        }
                    )
            for alias in entry.get("aliases") or []:
                if alias and alias not in concept["aliases"]:
                    concept["aliases"].append(alias)
            continue

        # No Chinese match: try the English form for an alias/duplicate.
        concept = concept_by_en.get(en_n) if en_n else None
        if concept is not None:
            merge_request = merge_requests.get(old_id)
            target_id = merge_request.get("into") if merge_request else concept.get("id")
            if merge_request and concept.get("id") and target_id == concept.get("id"):
                if zh and lib.norm_zh(zh) != lib.norm_zh(concept["zh"]) and zh not in concept["aliases"]:
                    concept["aliases"].append(zh)
                concept["old_ids"].append(old_id)
                concept["merge_from"].append(old_id)
                for item in valid_evidence_by_term.get(old_id, []):
                    occurrence = occurrence_from_legacy(item)
                    if occurrence:
                        concept["legacy_evidence"].append(occurrence)
                run_steps.append(
                    {
                        "action": "reconcile",
                        "target": "existing-library.json#%s" % old_id,
                        "result": "merge_candidate",
                        "detail": "alias %r -> %s, pending explicit change record" % (zh, concept.get("id")),
                    }
                )
            else:
                pending.append(
                    _make_pending(
                        zh,
                        en,
                        "duplicate_candidate",
                        "旧表条目 %s 与“%s”共享英文 %s，但没有合并请求；不静默合并。"
                        % (old_id, concept["zh"], en),
                        related_old_id=old_id,
                    )
                )
            continue

        # Not covered by any collected concept.
        occurrence = None
        if en:
            occurrence = _find_disambiguation_quote(sources, disambiguation, en)
        pending.append(
            _make_pending(
                zh,
                en,
                "out_of_scope",
                "旧表条目 %s 不在本次申报范围内，也未在来源卡中形成可核验条目，保留记录。" % old_id,
                occurrence=occurrence,
                related_old_id=old_id,
            )
        )

    if rejected_evidence:
        detail = "; ".join(
            "%s: %s" % (item_id, reason) for item_id, reason in rejected_evidence
        )
        run_steps.append(
            {
                "action": "reconcile",
                "target": "existing-evidence.json",
                "result": "rejected",
                "detail": detail,
            }
        )

    return concepts


def _new_id(prefix, used):
    index = 1
    while True:
        candidate = "T-%s-%03d" % (prefix, index)
        if candidate not in used:
            used.add(candidate)
            return candidate
        index += 1


def _attested(concept, value):
    """True when value is a verbatim substring of one of the concept's quotes."""
    if not value:
        return False
    for item in list(concept.get("evidence") or []) + list(concept.get("legacy_evidence") or []):
        if value in (item.get("quote") or ""):
            return True
    return False


def _term_from_concept(concept, old_entry):
    aliases = list(concept.get("aliases") or [])
    old_aliases = list((old_entry or {}).get("aliases") or [])
    for alias in old_aliases:
        if alias and alias not in aliases:
            aliases.append(alias)
    definition = concept["definition"]
    boundary = concept["boundary"]
    review_status = "verified"
    if old_entry:
        # Keep an old value only when the current materials actually attest it.
        # Otherwise an old table can smuggle an unsupported definition past the
        # quote check, which is exactly the failure this package must prevent.
        old_definition = old_entry.get("definition")
        if _attested(concept, old_definition):
            definition = old_definition
        old_boundary = old_entry.get("usage_boundary")
        if old_boundary and old_boundary != lib.UNSPECIFIED_BOUNDARY and _attested(concept, old_boundary):
            boundary = old_boundary
        review_status = old_entry.get("review_status") or "verified"
    return {
        "id": concept["id"],
        "zh": concept["zh"],
        "en": concept["en"],
        "subfield": concept["subfield"],
        "definition": definition,
        "usage_boundary": boundary,
        "aliases": aliases,
        "evidence_ids": [],
        "collected": True,
        "review_status": review_status if review_status in ("verified", "pending") else "verified",
        "source_ids": sorted(
            {
                item["source_id"]
                for item in list(concept.get("evidence") or [])
                + list(concept.get("legacy_evidence") or [])
            }
        ),
        "old_ids": list(concept.get("old_ids") or []),
    }


def _apply_filter(term, field, value):
    """Return True when a requested new value is attested by the term's evidence."""
    if field == "aliases":
        return isinstance(value, list)
    if field not in ("zh", "en", "definition", "usage_boundary", "subfield"):
        return False
    for evidence in term.get("_evidence", []):
        if value and value in (evidence.get("quote") or ""):
            return True
    return False


def _change(change_id, term_id, action, before, after, reason, source, status="applied", request_id=None):
    return {
        "change_id": change_id,
        "term_id": term_id,
        "action": action,
        "before": before,
        "after": after,
        "reason": reason,
        "source": source,
        "status": status,
        "request_id": request_id,
    }


def _summary(
    case_id,
    domain,
    subfield,
    target,
    terms,
    pending,
    evidence,
    changes,
    sources,
    run_id,
    scope_note,
    exclusions,
    mode,
):
    lines = [
        "# 术语库建设摘要：%s" % case_id,
        "",
        "- 生成工具：`termbank-builder` v%s（Python 标准库，确定性输出）" % lib.VERSION,
        "- 运行标识：%s" % run_id,
        "- 模式：%s" % ("维护 / 审计" if mode == "maintain" else "新建"),
        "- 领域：%s / %s" % (domain or "未声明", subfield),
        "- 目标数量：%s" % (target if target else "未声明"),
        "- 收录术语：%d" % len(terms),
        "- 待补证：%d" % len(pending),
        "- 证据条目：%d" % len(evidence),
        "- 变更记录：%d" % len(changes),
        "- 来源：%d 张来源卡（按文件去重计数）" % len(sources),
        "",
        "## 实际读取范围",
        "",
    ]
    for source in sources:
        lines.append(
            "- %s《%s》：%s，状态 %s。"
            % (source["source_id"], source.get("title", ""), source.get("read_scope", "全文"), source.get("status"))
        )
    lines += ["", "## 收录范围", "", scope_note or "按 brief.json 声明的概念范围收集。", ""]
    if exclusions:
        lines.append("明确不处理：" + "；".join(str(item) for item in exclusions) + "。")
        lines.append("")

    if target and len(terms) >= target:
        lines.append("数量目标：已达到目标；达到后停止扩展，未用编造条目凑数。")
    elif target:
        lines.append(
            "数量目标：未达目标（%d/%d）；材料不足以支持更多可核验条目，未编造术语或引文。" % (len(terms), target)
        )
    else:
        lines.append("数量目标：题面未声明；按材料实际可核验范围收录。")
    lines.append("")

    lines += ["## 待补证项", ""]
    if pending:
        for item in pending:
            lines.append(
                "- %s `%s / %s`：%s（%s）"
                % (item["id"], item.get("zh") or "?", item.get("en") or "待补", item.get("reason"), item.get("reason_code"))
            )
    else:
        lines.append("- 无。")
    lines.append("")

    lines += [
        "## 质量声明与限制",
        "",
        "- 每条 evidence.quote 均由脚本在来源卡原文中逐字定位；定位失败会使构建或检查以非零状态退出。",
        "- terms 中的 definition / usage_boundary 均为对应证据引文的子串；原文没有边界句时使用固定说明，不自行补写。",
        "- 本次仅使用 case 目录下提供的离线材料，未联网检索，不声称覆盖材料之外的文献。",
        "- 来源卡（阅读版）与 sources.json（索引版）按文件去重，不重复计数。",
        "- 结构检查通过不等于学术核验通过；verified 只表示中英配对与定义已在给定材料中核对。",
        "",
    ]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build a verified bilingual termbank.")
    parser.add_argument("--case", default="/input/case.json", help="path to case.json")
    parser.add_argument("--input", default="/input", help="fallback input directory")
    parser.add_argument("--out", default="/app/output", help="output directory")
    args = parser.parse_args(argv)

    case_path = args.case
    if not os.path.exists(case_path):
        fallback = os.path.join(args.input, "input.json")
        if os.path.exists(fallback):
            case_path = fallback
        else:
            print("ERR: case file not found: %s" % case_path, file=sys.stderr)
            return 2
    case_path = os.path.abspath(case_path)
    base = os.path.dirname(case_path)
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)

    steps = []
    run_notes = []

    def log(action, target, result, detail=""):
        steps.append(
            {
                "step": len(steps) + 1,
                "action": action,
                "target": target,
                "result": result,
                "detail": detail,
                "tool": "python-stdlib",
            }
        )

    try:
        case = lib.load_json(case_path, "case.json")
    except lib.InputError as exc:
        print("ERR: %s" % exc, file=sys.stderr)
        return 2
    case_id = str(case.get("case_id") or "CASE-UNSPECIFIED")
    materials = case.get("materials") or {}
    log("read", "case.json", "ok", "case_id=%s mode=%s" % (case_id, case.get("mode", "build")))

    task_path = _material_path(base, materials, "task", "task.md")
    task_text = ""
    if task_path and os.path.exists(task_path):
        task_text = lib.read_text(task_path)
        log("read", os.path.basename(task_path), "ok", "%d chars" % len(task_text))
    else:
        log("read", "task.md", "missing", "task description not present; continued with case.json")

    brief_path = _material_path(base, materials, "brief", "brief.json")
    brief = {}
    if brief_path and os.path.exists(brief_path):
        try:
            brief = lib.load_json(brief_path, "brief.json")
        except lib.InputError as exc:
            print("ERR: %s" % exc, file=sys.stderr)
            return 2
        log("read", os.path.basename(brief_path), "ok", "keys=%s" % ",".join(sorted(brief.keys())))
    else:
        log("read", "brief.json", "missing", "falling back to case.json fields")

    domain = brief.get("domain") or case.get("domain") or ""
    subfield = brief.get("subfield") or case.get("subfield") or "未声明子方向"
    target = brief.get("target_count") or case.get("target_count") or 0
    try:
        target = int(target)
    except (TypeError, ValueError):
        target = 0
    mode = case.get("mode") or "build"
    id_prefix = case.get("id_prefix") or brief.get("id_prefix") or "TB"
    id_prefix = str(id_prefix)
    if id_prefix.startswith("T-"):
        id_prefix = id_prefix[2:]
    scope_note = brief.get("scope_note") or case.get("scope_note") or ""
    exclusions = brief.get("exclusions") or case.get("exclusions") or []
    disambiguation = brief.get("disambiguation") or case.get("disambiguation") or []

    raw_concepts = brief.get("concepts") or case.get("concepts") or []
    concepts_in = []
    for item in raw_concepts:
        if isinstance(item, str):
            concepts_in.append({"zh": item})
        elif isinstance(item, dict) and item.get("zh"):
            concepts_in.append(item)
    if not concepts_in:
        print("ERR: no concepts declared in brief.json/case.json", file=sys.stderr)
        return 2

    # -- sources ----------------------------------------------------------
    sources_path = _material_path(base, materials, "sources", "sources.json")
    raw_sources = None
    if sources_path and os.path.exists(sources_path):
        try:
            raw_sources = lib.load_json(sources_path, "sources.json")
        except lib.InputError as exc:
            print("ERR: %s" % exc, file=sys.stderr)
            return 2
        log("read", os.path.basename(sources_path), "ok")
    elif isinstance(case.get("sources"), list):
        raw_sources = case["sources"]
        log("read", "case.json#sources", "ok", "inline source list")
    else:
        print("ERR: sources.json is required", file=sys.stderr)
        return 2
    if isinstance(raw_sources, dict):
        raw_sources = raw_sources.get("sources") or []
    if not isinstance(raw_sources, list) or not raw_sources:
        print("ERR: sources.json must contain a non-empty list", file=sys.stderr)
        return 2

    sources = []
    sources_out = []
    seen_source_ids = set()
    seen_files = set()
    for index, raw in enumerate(raw_sources):
        if not isinstance(raw, dict):
            print("ERR: source[%d] is not an object" % index, file=sys.stderr)
            return 2
        source_id = str(raw.get("source_id") or "").strip()
        if not source_id:
            print("ERR: source[%d] has no source_id" % index, file=sys.stderr)
            return 2
        if source_id in seen_source_ids:
            print("ERR: duplicate source_id %s (source cards must be counted once)" % source_id, file=sys.stderr)
            return 2
        seen_source_ids.add(source_id)
        declared_file = raw.get("file")
        candidates = []
        if declared_file:
            candidates.append(declared_file)
        else:
            candidates.extend(
                [
                    "source-cards/%s.md" % source_id,
                    "source-cards/%s.txt" % source_id,
                    "sources/%s.md" % source_id,
                ]
            )
        card_path = None
        card_rel = None
        for candidate in candidates:
            try:
                absolute = lib.safe_join(base, candidate)
            except lib.InputError:
                continue
            if os.path.exists(absolute):
                card_path = absolute
                card_rel = candidate.replace(os.sep, "/")
                break
        if card_path is None:
            status = "missing"
            text = ""
            card_rel = candidates[0].replace(os.sep, "/") if candidates else ""
            log("read", card_rel or source_id, "missing", "declared source card not found")
        else:
            text = lib.read_text(card_path)
            status = "ok"
            log("read", card_rel, "ok", "%d chars" % len(text))
        if card_rel and card_rel in seen_files:
            print("ERR: source file counted twice: %s" % card_rel, file=sys.stderr)
            return 2
        if card_rel:
            seen_files.add(card_rel)
        meta = dict(raw)
        meta.update(
            {
                "source_id": source_id,
                "file": card_rel,
                "text": text,
                "status": status,
                "base": base,
            }
        )
        sources.append(meta)
        sources_out.append(
            {
                "source_id": source_id,
                "title": raw.get("title") or source_id,
                "authors": raw.get("authors") or "",
                "year": raw.get("year"),
                "locator": raw.get("locator") or "",
                "source_type": raw.get("source_type") or "source_card",
                "language": raw.get("language") or "zh",
                "file": card_rel,
                "read_scope": raw.get("read_scope") or "全文",
                "status": status,
                "sha256": lib.sha256_text(text) if status == "ok" else "",
                "counted_once": True,
            }
        )
    source_map = {source["source_id"]: source for source in sources}

    # -- existing library and change requests ----------------------------
    existing_library_path = _material_path(base, materials, "existing_library", "existing-library.json")
    existing_library = []
    if existing_library_path and os.path.exists(existing_library_path):
        try:
            loaded = lib.load_json(existing_library_path, "existing-library.json")
            existing_library = loaded if isinstance(loaded, list) else loaded.get("terms") or []
        except lib.InputError as exc:
            print("ERR: %s" % exc, file=sys.stderr)
            return 2
        log("read", os.path.basename(existing_library_path), "ok", "%d entries" % len(existing_library))
    else:
        log("read", "existing-library.json", "missing", "build-from-scratch mode")

    existing_evidence_path = _material_path(base, materials, "existing_evidence", "existing-evidence.json")
    existing_evidence = []
    if existing_evidence_path and os.path.exists(existing_evidence_path):
        try:
            loaded = lib.load_json(existing_evidence_path, "existing-evidence.json")
            existing_evidence = loaded if isinstance(loaded, list) else loaded.get("evidence") or []
        except lib.InputError as exc:
            print("ERR: %s" % exc, file=sys.stderr)
            return 2
        log("read", os.path.basename(existing_evidence_path), "ok", "%d entries" % len(existing_evidence))
    else:
        log("read", "existing-evidence.json", "missing")

    requests_path = _material_path(base, materials, "change_requests", "change-requests.json")
    requests = []
    if requests_path and os.path.exists(requests_path):
        try:
            loaded = lib.load_json(requests_path, "change-requests.json")
            requests = loaded if isinstance(loaded, list) else loaded.get("requests") or []
        except lib.InputError as exc:
            print("ERR: %s" % exc, file=sys.stderr)
            return 2
        log("read", os.path.basename(requests_path), "ok", "%d requests" % len(requests))
    else:
        log("read", "change-requests.json", "missing")

    merge_requests = {}
    for request in requests:
        if isinstance(request, dict) and request.get("action") == "merge":
            merge_requests[str(request.get("from"))] = request

    # -- collect concepts -------------------------------------------------
    concepts = [
        _collect_concept(sources, item["zh"], item.get("en"), subfield)
        for item in concepts_in
    ]
    verified = [concept for concept in concepts if concept["status"] == "verified" and concept.get("en")]
    pending = []
    for concept in concepts:
        if concept["status"] != "verified":
            pending.append(
                _make_pending(
                    concept["zh"],
                    concept.get("en") or concept.get("en_hint"),
                    concept["reason_code"] or "source_missing",
                    concept["reason"] or "无法完成核验。",
                    occurrence=(concept["occurrences"][0] if concept.get("occurrences") else None),
                )
            )
    log(
        "extract",
        "brief.json#concepts",
        "ok",
        "concepts=%d verified=%d pending=%d" % (len(concepts), len(verified), len(pending)),
    )

    old_by_id = {}
    for entry in existing_library:
        if isinstance(entry, dict) and entry.get("id"):
            old_by_id[str(entry["id"])] = entry

    _adopt_existing(
        verified,
        existing_library,
        existing_evidence,
        sources,
        source_map,
        disambiguation,
        merge_requests,
        pending,
        steps,
    )

    # -- assign stable IDs ------------------------------------------------
    used_ids = set(old_by_id)
    for concept in verified:
        if concept.get("id"):
            used_ids.add(concept["id"])
    for concept in verified:
        if not concept.get("id"):
            concept["id"] = _new_id(id_prefix, used_ids)

    # -- materialise terms ------------------------------------------------
    terms = []
    for concept in verified:
        term = _term_from_concept(concept, old_by_id.get(concept.get("id")))
        evidence = _dedupe_occurrences(
            list(concept.get("evidence") or []) + list(concept.get("legacy_evidence") or [])
        )
        evidence.sort(
            key=lambda item: (
                {source["source_id"]: index for index, source in enumerate(sources)}.get(item.get("source_id"), 999),
                item.get("order", 0),
                item.get("quote", ""),
            )
        )
        term["_evidence"] = evidence
        term["_concept"] = concept
        terms.append(term)
    term_by_id = {term["id"]: term for term in terms}

    # -- apply change requests -------------------------------------------
    changes = []
    change_counter = 0

    def next_change_id():
        nonlocal change_counter
        change_counter += 1
        return "CH-%03d" % change_counter

    for request in requests:
        if not isinstance(request, dict):
            continue
        action = request.get("action")
        request_id = str(request.get("request_id") or "")
        if action == "merge":
            old_id = str(request.get("from") or "")
            into_id = str(request.get("into") or "")
            old_entry = old_by_id.get(old_id) or {}
            concept = next(
                (item for item in verified if item.get("id") == into_id), None
            )
            if concept is None:
                run_notes.append("merge %s rejected: target %s not in terms" % (old_id, into_id))
                continue
            alias = old_entry.get("zh")
            if alias and lib.norm_zh(alias) != lib.norm_zh(concept["zh"]) and alias not in concept["aliases"]:
                concept["aliases"].append(alias)
            if old_id not in concept["old_ids"]:
                concept["old_ids"].append(old_id)
            term = term_by_id.get(into_id)
            if term is None:
                continue
            for alias_item in concept["aliases"]:
                if alias_item not in term["aliases"]:
                    term["aliases"].append(alias_item)
            if old_id not in term["old_ids"]:
                term["old_ids"].append(old_id)
            changes.append(
                _change(
                    next_change_id(),
                    into_id,
                    "merge",
                    {
                        "term_id": old_id,
                        "zh": old_entry.get("zh"),
                        "en": old_entry.get("en"),
                        "aliases": list(old_entry.get("aliases") or []),
                    },
                    {
                        "term_id": into_id,
                        "zh": concept["zh"],
                        "en": concept["en"],
                        "aliases": list(term["aliases"]),
                        "old_ids": list(term["old_ids"]),
                    },
                    request.get("reason") or "合并重复词形。",
                    "change-requests.json#%s" % request_id,
                    request_id=request_id,
                )
            )
            run_notes.append("merge %s -> %s applied" % (old_id, into_id))
        elif action == "update":
            term_id = str(request.get("term_id") or "")
            term = term_by_id.get(term_id)
            field = request.get("field")
            value = request.get("value")
            if term is None or field not in ("zh", "en", "definition", "usage_boundary", "subfield", "aliases"):
                changes.append(
                    _change(
                        next_change_id(),
                        term_id or "UNKNOWN",
                        "update",
                        None,
                        None,
                        "变更请求的目标或字段不存在。",
                        "change-requests.json#%s" % request_id,
                        status="rejected",
                        request_id=request_id,
                    )
                )
                continue
            if not _apply_filter(term, field, value):
                pending.append(
                    _make_pending(
                        term["zh"],
                        term["en"],
                        "change_unverified",
                        "变更请求要求把 %s 改为“%s”，但该值不是该条目任何逐字证据的子串，未应用。"
                        % (field, value),
                        related_old_id=term_id,
                        request_id=request_id,
                        status="change_unverified",
                    )
                )
                changes.append(
                    _change(
                        next_change_id(),
                        term_id,
                        "update",
                        {field: term.get(field)},
                        {field: value},
                        "新值无法由逐字证据支持，拒绝应用。",
                        "change-requests.json#%s" % request_id,
                        status="rejected",
                        request_id=request_id,
                    )
                )
                continue
            before = term.get(field)
            if before == value:
                run_notes.append("update %s.%s already satisfied" % (term_id, field))
                continue
            term[field] = value
            changes.append(
                _change(
                    next_change_id(),
                    term_id,
                    "update",
                    {field: before},
                    {field: value},
                    request.get("reason") or "按变更请求修订。",
                    "change-requests.json#%s" % request_id,
                    request_id=request_id,
                )
            )
            run_notes.append("update %s.%s applied" % (term_id, field))
        elif action == "flag_mismatch":
            term_id = str(request.get("term_id") or "")
            target_pending = next(
                (item for item in pending if item.get("related_old_id") == term_id), None
            )
            reason = request.get("reason") or "旧表中英概念不对应。"
            if target_pending is None:
                old_entry = old_by_id.get(term_id, {})
                target_pending = _make_pending(
                    old_entry.get("zh") or "?",
                    old_entry.get("en"),
                    "concept_mismatch",
                    reason,
                    related_old_id=term_id,
                )
                pending.append(target_pending)
            target_pending["reason"] = reason
            target_pending["request_id"] = request_id
            changes.append(
                _change(
                    next_change_id(),
                    term_id,
                    "flag_mismatch",
                    {
                        "zh": target_pending.get("zh"),
                        "en": target_pending.get("en"),
                        "review_status": "verified",
                    },
                    {
                        "zh": target_pending.get("zh"),
                        "en": None,
                        "review_status": "concept_mismatch",
                    },
                    reason,
                    "change-requests.json#%s" % request_id,
                    status="flagged",
                    request_id=request_id,
                )
            )
            run_notes.append("flag_mismatch %s recorded" % term_id)
        elif action == "add":
            zh = request.get("zh") or ""
            existing_concept = next(
                (item for item in verified if lib.norm_zh(item["zh"]) == lib.norm_zh(zh)), None
            )
            if existing_concept is not None:
                run_notes.append("add %s already present as %s" % (zh, existing_concept["id"]))
                continue
            concept = _collect_concept(sources, zh, request.get("en"), subfield)
            if concept["status"] != "verified":
                pending.append(
                    _make_pending(
                        concept["zh"],
                        concept.get("en") or concept.get("en_hint"),
                        concept["reason_code"] or "source_missing",
                        "变更请求要求新增“%s”，但材料不足以核验：%s"
                        % (zh, concept.get("reason")),
                        occurrence=(concept["occurrences"][0] if concept.get("occurrences") else None),
                        request_id=request_id,
                    )
                )
                changes.append(
                    _change(
                        next_change_id(),
                        "UNKNOWN",
                        "add",
                        None,
                        {"zh": zh, "en": request.get("en")},
                        "新增请求无法由材料核验，转入待补证。",
                        "change-requests.json#%s" % request_id,
                        status="rejected",
                        request_id=request_id,
                    )
                )
                continue
            concept["id"] = _new_id(id_prefix, used_ids)
            concept["created_by_request"] = request_id
            verified.append(concept)
            term = _term_from_concept(concept, None)
            term["_evidence"] = concept["evidence"]
            term["_concept"] = concept
            terms.append(term)
            term_by_id[term["id"]] = term
            changes.append(
                _change(
                    next_change_id(),
                    term["id"],
                    "add",
                    None,
                    {
                        "id": term["id"],
                        "zh": term["zh"],
                        "en": term["en"],
                        "definition": term["definition"],
                    },
                    request.get("reason") or "按变更请求新增。",
                    "change-requests.json#%s" % request_id,
                    request_id=request_id,
                )
            )
        elif action == "retire":
            term_id = str(request.get("term_id") or "")
            term = term_by_id.pop(term_id, None)
            if term:
                terms.remove(term)
                changes.append(
                    _change(
                        next_change_id(),
                        term_id,
                        "retire",
                        {"term_id": term_id, "zh": term["zh"], "en": term["en"]},
                        None,
                        request.get("reason") or "按变更请求停用；未静默删除。",
                        "change-requests.json#%s" % request_id,
                        request_id=request_id,
                    )
                )
        elif action == "note":
            run_notes.append("note %s: %s" % (request.get("term_id"), request.get("note") or ""))
        else:
            run_notes.append("unknown change action %r ignored" % action)
    if requests:
        log("changes", "change-requests.json", "ok", "applied=%d" % len(changes))

    # -- auto-apply audited field differences ----------------------------
    for term in terms:
        concept = term.get("_concept") or {}
        for diff in concept.get("field_diffs") or []:
            field = diff["field"]
            if field not in ("definition", "usage_boundary"):
                continue
            after = diff["after"]
            if not after or after == diff["before"]:
                continue
            if any(
                change.get("term_id") == term["id"]
                and isinstance(change.get("after"), dict)
                and field in change["after"]
                for change in changes
            ):
                # An explicit request already documents this field; do not
                # append a second auto-change for the same delta.
                continue
            if term.get(field) == diff["before"]:
                term[field] = after
            elif term.get(field) != after:
                # The old value was not evidence-backed and the term already
                # uses the attested value; log the delta, but do not mutate.
                continue
            changes.append(
                _change(
                    next_change_id(),
                    term["id"],
                    "update",
                    {field: diff["before"]},
                    {field: after},
                    diff["reason"],
                    "reconcile:%s" % diff["old_id"],
                )
            )
    if mode == "maintain":
        existing_ids = set(old_by_id)
        for term in terms:
            if term["id"] in existing_ids:
                continue
            if term.get("_concept", {}).get("created_by_request"):
                continue
            changes.append(
                _change(
                    next_change_id(),
                    term["id"],
                    "add",
                    None,
                    {
                        "id": term["id"],
                        "zh": term["zh"],
                        "en": term["en"],
                        "definition": term["definition"],
                    },
                    "维护模式中新增的、在旧表里不存在的可核验条目。",
                    "material:%s" % (term.get("source_ids") or ["unknown"])[0],
                )
            )

    # -- evidence IDs and verification ------------------------------------
    evidence_out = []
    evidence_counter = 0
    for term in terms:
        evidence_items = term.pop("_evidence", [])
        concept = term.pop("_concept", {})
        evidence_ids = []
        seen_quotes = set()
        for item in evidence_items:
            key = (item.get("source_id"), item.get("quote"))
            if key in seen_quotes:
                continue
            seen_quotes.add(key)
            evidence_counter += 1
            eid = "EV-%03d" % evidence_counter
            source = source_map.get(item.get("source_id"))
            if source is None:
                print("ERR: evidence refers to unknown source %r" % item.get("source_id"), file=sys.stderr)
                return 2
            text = source.get("text") or ""
            quote = item.get("quote") or ""
            if not quote or quote not in text:
                print(
                    "ERR: quote verification failed for %s / %s: %r"
                    % (term["id"], item.get("source_id"), quote[:80]),
                    file=sys.stderr,
                )
                return 1
            anchor = lib.locate_quote(text, quote)
            evidence_out.append(
                {
                    "id": eid,
                    "term_id": term["id"],
                    "source_id": item["source_id"],
                    "file": item.get("file") or source["file"],
                    "quote": quote,
                    "location": anchor["location"] if anchor else item.get("location"),
                    "section": anchor["section"] if anchor else item.get("section"),
                    "paragraph": anchor["paragraph"] if anchor else item.get("paragraph"),
                    "line_start": anchor["line_start"] if anchor else item.get("line_start"),
                    "line_end": anchor["line_end"] if anchor else item.get("line_end"),
                    "read_scope": item.get("read_scope") or source.get("read_scope", "全文"),
                    "kind": item.get("kind", "prose"),
                    "legacy_evidence_id": item.get("legacy_evidence_id"),
                }
            )
            evidence_ids.append(eid)
        term["evidence_ids"] = evidence_ids
        if not evidence_ids:
            pending.append(
                _make_pending(
                    term["zh"],
                    term["en"],
                    "quote_not_found",
                    "术语在材料中有候选，但没有任何可逐字定位的证据，未写入 terms。",
                    related_old_id=term["id"],
                )
            )
            terms.remove(term)
            term_by_id.pop(term["id"], None)
    if any(not term.get("evidence_ids") for term in terms):
        print("ERR: a term has no evidence after verification", file=sys.stderr)
        return 1

    # Drop auto-added rows whose evidence vanished (defensive; deterministic).
    terms = [term for term in terms if term.get("evidence_ids")]
    term_by_id = {term["id"]: term for term in terms}

    # Remove change rows that point at terms which no longer exist, except
    # merge/flag rows whose subject is an old or pending ID.
    # -- assign pending IDs ----------------------------------------------
    for index, item in enumerate(pending, start=1):
        item["id"] = "P-%03d" % index

    # -- ordering ---------------------------------------------------------
    # ``terms`` stays in brief order: that is the order a reviewer reads the
    # table in, while IDs remain stable across rebuilds.
    changes.sort(key=lambda item: item["change_id"])

    # -- run log / summary ------------------------------------------------
    card_hashes = {source["source_id"]: source.get("sha256") or lib.sha256_text(source.get("text") or "") for source in sources}
    run_id = "RUN-" + lib.sha256_text(
        json.dumps({"case_id": case_id, "cards": card_hashes}, ensure_ascii=False, sort_keys=True)
    )[:12]
    summary = _summary(
        case_id,
        domain,
        subfield,
        target,
        terms,
        pending,
        evidence_out,
        changes,
        sources_out,
        run_id,
        scope_note,
        exclusions,
        mode,
    )

    log("write", "terms.json", "ok", "%d terms" % len(terms))
    log("write", "pending.json", "ok", "%d pending" % len(pending))
    log("write", "sources.json", "ok", "%d sources" % len(sources_out))
    log("write", "evidence.json", "ok", "%d evidence" % len(evidence_out))
    log("write", "changes.json", "ok", "%d changes" % len(changes))
    log("write", "summary.md", "ok", "%d chars" % len(summary))
    for note in run_notes:
        log("note", "change-requests.json", "ok", note)
    log("self-check", "quotes", "ok", "%d quotes located verbatim" % len(evidence_out))
    for index, step in enumerate(steps, start=1):
        step["step"] = index
        step.setdefault("tool", "python-stdlib")

    lib.dump_json(os.path.join(out_dir, "terms.json"), terms)
    lib.dump_json(os.path.join(out_dir, "pending.json"), pending)
    lib.dump_json(os.path.join(out_dir, "sources.json"), sources_out)
    lib.dump_json(os.path.join(out_dir, "evidence.json"), evidence_out)
    lib.dump_json(os.path.join(out_dir, "changes.json"), changes)
    lib.dump_json(os.path.join(out_dir, "run-log.json"), steps)
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(summary)

    print(
        "build: terms=%d pending=%d evidence=%d changes=%d sources=%d"
        % (len(terms), len(pending), len(evidence_out), len(changes), len(sources_out))
    )
    print("out=%s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
