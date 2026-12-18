"""Mechanical before/after comparison for template adaptation; no composite quality score."""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from typing import Any

from .caseio import write_json
from .ooxml import inspect_deck
from .verify import _template_preserved

_NATIVE_PREFIXES = ("ppt/media/", "ppt/charts/", "ppt/embeddings/")


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _native_hashes(archive: zipfile.ZipFile) -> set[str]:
    return {hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()
            if name.startswith(_NATIVE_PREFIXES) and not name.endswith("/") and not name.endswith(".rels")}


def _metrics(path: str | Path, template_path: str | Path, requested_count: int | None) -> tuple[dict[str, Any], set[str]]:
    inspected = inspect_deck(path)
    with zipfile.ZipFile(path) as deck, zipfile.ZipFile(template_path) as target:
        target_names = set(target.namelist())
        target_layout_matches = []
        for slide in inspected["slides"]:
            part = slide.get("layout_part")
            target_layout_matches.append(bool(part and part in target_names and part in deck.namelist() and
                                              deck.read(part) == target.read(part)))
        native = _native_hashes(deck)
    preserved, preservation_detail = _template_preserved(str(template_path), str(path))
    template_inspected = inspect_deck(template_path)
    metrics = {
        "sha256": _sha256(path),
        "slides": len(inspected["slides"]),
        "slide_size_matches_target": [inspected.get("slide_width"), inspected.get("slide_height")] ==
                                     [template_inspected.get("slide_width"), template_inspected.get("slide_height")],
        "slides_with_layout_relationship": sum(bool(slide.get("layout_part")) for slide in inspected["slides"]),
        "slides_bound_to_byte_identical_target_layout": sum(target_layout_matches),
        "target_master_layout_theme_preserved": preserved,
        "changed_or_missing_target_parts": preservation_detail.get("changed_or_missing", []) if isinstance(preservation_detail, dict) else preservation_detail,
        "slides_with_nonempty_native_notes": sum(bool(slide.get("notes", "").strip()) for slide in inspected["slides"]),
        "slides_with_editable_text": sum(bool(slide.get("content_texts")) for slide in inspected["slides"]),
        "native_media_chart_embedding_payloads": len(native),
        "requested_slide_count": requested_count,
        "fixed_slide_count_match": None if requested_count is None else len(inspected["slides"]) == int(requested_count),
    }
    return metrics, native


def compare_decks(baseline_path: str | Path, candidate_path: str | Path, template_path: str | Path,
                  requested_count: int | None = None, document: dict[str, Any] | None = None) -> dict[str, Any]:
    baseline, baseline_native = _metrics(baseline_path, template_path, requested_count)
    candidate, candidate_native = _metrics(candidate_path, template_path, requested_count)
    retained = baseline_native & candidate_native
    source_groups = [([page.get("source_slide")] if page.get("source_slide") else list(page.get("merged_source_slides", [])))
                     for page in (document or {}).get("pages", [])]
    source_groups = [group for group in source_groups if group]
    source_sequence = [source_slide for group in source_groups for source_slide in group]
    baseline_numbers = iter(range(1, baseline["slides"] + 1))
    ordered = all(any(number == source_slide for number in baseline_numbers) for source_slide in source_sequence)
    report = {
        "scope": "Mechanical before/after evidence only. No scientific-quality, visual-quality or benchmark score is computed.",
        "baseline": {"role": "unadapted starting deck", "path": str(baseline_path), "metrics": baseline},
        "candidate": {"role": "template-adapted deck", "path": str(candidate_path), "metrics": candidate},
        "template": str(template_path),
        "source_native_payload_retention": {
            "baseline_unique_payloads": len(baseline_native), "retained_unique_payloads": len(retained),
            "ratio": round(len(retained) / len(baseline_native), 6) if baseline_native else None,
            "missing_payload_sha256": sorted(baseline_native - candidate_native)[:20],
            "scope": "Whole-package media/chart/embedding hash sets; omissions during fixed-count compression are visible rather than hidden."},
        "source_slide_sequence": {"candidate_source_slides": source_sequence, "candidate_source_slide_groups": source_groups,
                                  "is_ordered_subsequence_of_baseline": ordered,
                                  "unique_source_slide_coverage": len(set(source_sequence)) / baseline["slides"] if baseline["slides"] else None},
        "mechanical_deltas": {
            "slides_bound_to_byte_identical_target_layout": candidate["slides_bound_to_byte_identical_target_layout"] - baseline["slides_bound_to_byte_identical_target_layout"],
            "slides_with_nonempty_native_notes": candidate["slides_with_nonempty_native_notes"] - baseline["slides_with_nonempty_native_notes"]},
        "metric_definitions": {
            "slides_bound_to_byte_identical_target_layout": "The slide's resolved layout part exists in both decks and is byte-identical to the organizer target layout.",
            "target_master_layout_theme_preserved": "Every organizer master/layout/theme part remains byte-identical in the compared deck.",
            "source_native_payload_retention": "Intersection of source and candidate native payload SHA-256 sets divided by the source set size; not a scientific completeness score.",
            "source_slide_sequence": "Records selection/order consequences of compression or reordering without declaring either universally desirable."},
    }
    return report


def write_comparison(path: str | Path, baseline_path: str | Path, candidate_path: str | Path,
                     template_path: str | Path, requested_count: int | None = None,
                     document: dict[str, Any] | None = None) -> dict[str, Any]:
    report = compare_decks(baseline_path, candidate_path, template_path, requested_count, document)
    write_json(Path(path), report)
    return report
