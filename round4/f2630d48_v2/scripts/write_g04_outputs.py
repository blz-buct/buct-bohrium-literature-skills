#!/usr/bin/env python3
"""Write structured /app/output/labels_check.json and contract-validated /app/output/result.json (v2).

Ensures labels_check.json includes:
- case_id, target_language, all_verified, total_labels, verified_count, edit_method, pixel_audit
- labels[]: each with id, original_text, target_text, action, language_mode, verified, verification_method, notes
Strictly truthful: all_verified is True only if pixel audit passed AND every label is verified.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _load_json(path: Path | None) -> Any:
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_contract_entry(key: str, spec: Any) -> tuple[str, bool, bool]:
    """Return (relative_value, is_path, is_required)."""
    if isinstance(spec, dict):
        typ = str(spec.get("type", "path")).lower()
        is_path = typ in ("path", "file", "image", "json")
        required = bool(spec.get("required", True))
        val = spec.get("value") or spec.get("path") or spec.get("filename") or f"{key}.json"
        return str(val), is_path, required
    if isinstance(spec, str):
        return spec, True, True
    return str(spec), False, True


def _normalize_label_entry(
    raw: dict[str, Any],
    idx: int,
    default_lang: str,
    has_readback_override: bool,
    pixel_passed: bool,
    default_notes: str,
) -> dict[str, Any]:
    action = str(raw.get("action", "replace")).strip().lower()
    orig_text = str(raw.get("original_text", ""))
    target_text = str(raw.get("target_text", ""))
    lang_mode = raw.get("language_mode") or raw.get("language_version") or default_lang
    notes_parts: list[str] = []
    if raw.get("notes"):
        notes_parts.append(str(raw["notes"]))
    elif default_notes:
        notes_parts.append(default_notes)

    observed_text = raw.get("observed_text")
    erased = raw.get("erased")

    if not has_readback_override:
        # Pixel audit alone cannot verify text glyphs — report truthfully as unverified
        verified = False
        method = "pixel_audit_only"
        status_note = (
            "pixel audit passed; per-label VLM/OCR read-back not provided"
            if pixel_passed
            else "pixel audit failed or not run; per-label VLM/OCR read-back not provided"
        )
        if status_note not in notes_parts:
            notes_parts.append(status_note)
    else:
        method = str(raw.get("verification_method") or "vlm_readback")
        if action == "delete":
            if erased is not None:
                verified = bool(erased)
                if not verified:
                    notes_parts.append("deletion not confirmed (erased=false)")
            elif observed_text is not None:
                verified = (str(observed_text).strip() == "")
                if not verified:
                    notes_parts.append(f"residual text observed after delete: {observed_text!r}")
            else:
                verified = False
                notes_parts.append("missing delete read-back evidence (requires erased=true or empty observed_text)")
        else:
            if observed_text is not None:
                obs_clean = str(observed_text).strip()
                tgt_clean = target_text.strip()
                matched = (obs_clean == tgt_clean) if tgt_clean else bool(obs_clean)
                explicit_ok = bool(raw.get("verified", True)) if "verified" in raw else True
                verified = bool(matched and explicit_ok)
                if not matched:
                    notes_parts.append(f"observed_text mismatch: observed={obs_clean!r} vs target={tgt_clean!r}")
            else:
                # Without observed_text, require explicit verified=True from a non-pixel-only method
                verified = bool(raw.get("verified", False)) and method != "pixel_audit_only"
                if not verified and "verified" not in raw:
                    notes_parts.append("missing observed_text read-back evidence")

    entry: dict[str, Any] = {
        "id": str(raw.get("id", f"L{idx:02d}")),
        "original_text": orig_text,
        "target_text": target_text,
        "action": action,
        "language_mode": str(lang_mode),
        "verified": verified,
        "verification_method": method,
        "location_hint": str(raw.get("location_hint", "")),
        "notes": "; ".join(p for p in notes_parts if p),
    }
    if observed_text is not None:
        entry["observed_text"] = str(observed_text)
    if erased is not None:
        entry["erased"] = bool(erased)
    return entry


def write_outputs(
    case_json_path: Path,
    output_dir: Path | None = None,
    edit_plan_path: Path | None = None,
    verify_report_path: Path | None = None,
    labels_override_path: Path | None = None,
    edit_method: str = "image_edit_model",
    vlm_notes: str | None = None,
) -> dict[str, Any]:
    case_json = _load_json(case_json_path)
    if not isinstance(case_json, dict):
        raise ValueError(f"Invalid or missing case.json at {case_json_path}")

    case_id = case_json.get("case_id")
    if not case_id:
        raise ValueError("case.json is missing required 'case_id'")

    out_root = output_dir if output_dir is not None else Path(case_json.get("output_root", "/app/output"))
    out_root.mkdir(parents=True, exist_ok=True)

    edit_plan = _load_json(edit_plan_path) or {}
    verify_report = _load_json(verify_report_path) or {}
    labels_override = _load_json(labels_override_path)

    contract = case_json.get("output_contract", {})
    if not isinstance(contract, dict):
        contract = {}

    labels_filename = "labels_check.json"
    if "labels_check" in contract:
        labels_filename, _, _ = _resolve_contract_entry("labels_check", contract["labels_check"])

    target_language = edit_plan.get("target_language", "preserve_original") if isinstance(edit_plan, dict) else "preserve_original"
    pixel_status = verify_report.get("status", "NOT_RUN") if isinstance(verify_report, dict) else "NOT_RUN"
    pixel_passed = (pixel_status == "PASS")
    default_notes = vlm_notes or ""

    has_readback_override = labels_override is not None
    if isinstance(labels_override, list):
        raw_labels = labels_override
    elif isinstance(labels_override, dict) and isinstance(labels_override.get("labels"), list):
        raw_labels = labels_override["labels"]
    elif isinstance(labels_override, dict) and isinstance(labels_override.get("items"), list):
        raw_labels = labels_override["items"]
    else:
        has_readback_override = False
        raw_labels = edit_plan.get("edits", []) if isinstance(edit_plan, dict) else []

    labels = [
        _normalize_label_entry(
            raw=item if isinstance(item, dict) else {"original_text": str(item)},
            idx=idx,
            default_lang=target_language,
            has_readback_override=has_readback_override,
            pixel_passed=pixel_passed,
            default_notes=default_notes,
        )
        for idx, item in enumerate(raw_labels, start=1)
    ]

    # Check coverage of every planned edit_id from edit_plan.json
    planned_edits = edit_plan.get("edits", []) if isinstance(edit_plan, dict) else []
    planned_ids = [str(e.get("id")) for e in planned_edits if isinstance(e, dict) and e.get("id")]
    verified_ids = {lb["id"] for lb in labels if lb["verified"]}
    missing_plan_ids = [pid for pid in planned_ids if pid not in verified_ids]

    total_labels = len(labels)
    verified_count = sum(1 for lb in labels if lb["verified"])
    all_verified = bool(
        pixel_passed
        and has_readback_override
        and total_labels > 0
        and verified_count == total_labels
        and len(missing_plan_ids) == 0
    )

    pixel_audit = {
        "status": pixel_status,
        "metrics": verify_report.get("metrics", {}) if isinstance(verify_report, dict) else {},
        "changed_regions_count": len(verify_report.get("changed_regions", [])) if isinstance(verify_report, dict) else 0,
        "changed_regions": verify_report.get("changed_regions", []) if isinstance(verify_report, dict) else [],
        "issues": verify_report.get("issues", []) if isinstance(verify_report, dict) else [],
        "warnings": verify_report.get("warnings", []) if isinstance(verify_report, dict) else [],
    }

    labels_payload = {
        "case_id": case_id,
        "title": case_json.get("title", ""),
        "scenario": edit_plan.get("scenario", "unknown") if isinstance(edit_plan, dict) else "unknown",
        "target_language": target_language,
        "language_lock_reason": edit_plan.get("language_lock_reason", "") if isinstance(edit_plan, dict) else "",
        "edit_method": edit_method,
        "all_verified": all_verified,
        "total_labels": total_labels,
        "verified_count": verified_count,
        "missing_plan_ids": missing_plan_ids,
        "pixel_audit": pixel_audit,
        "labels": labels,
    }

    labels_path = out_root / labels_filename
    labels_path.parent.mkdir(parents=True, exist_ok=True)
    labels_path.write_text(
        json.dumps(labels_payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    # Validate output_contract and build result.json
    result_payload: dict[str, Any] = {"case_id": case_id}
    missing_or_empty: list[str] = []

    for key, spec in contract.items():
        val, is_path, required = _resolve_contract_entry(key, spec)
        result_payload[key] = val
        if is_path:
            fpath = Path(val) if Path(val).is_absolute() else (out_root / val)
            if required and (not fpath.exists() or fpath.stat().st_size == 0):
                missing_or_empty.append(f"{key} -> {fpath}")

    if missing_or_empty:
        raise FileNotFoundError(
            "Required output_contract file(s) missing or empty: " + ", ".join(missing_or_empty)
        )

    result_path = out_root / "result.json"
    result_text = json.dumps(result_payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    result_path.write_text(result_text, encoding="utf-8")

    reloaded = json.loads(result_path.read_text(encoding="utf-8"))
    if reloaded.get("case_id") != case_id:
        raise RuntimeError("result.json round-trip case_id verification failed")

    return {
        "status": "OK",
        "case_id": case_id,
        "all_verified": all_verified,
        "total_labels": total_labels,
        "verified_count": verified_count,
        "labels_check_path": str(labels_path),
        "result_json_path": str(result_path),
        "result_payload": reloaded,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Write labels_check.json and contract-validated result.json.")
    parser.add_argument("--case-json", default="/input/case.json", help="Path to /input/case.json")
    parser.add_argument("--output-dir", default=None, help="Override output_root directory (default from case.json)")
    parser.add_argument("--edit-plan", default="/app/work/edit_plan.json", help="Path to edit_plan.json")
    parser.add_argument("--verify-report", default="/app/work/verify_report.json", help="Path to verify_report.json")
    parser.add_argument("--labels-json", default=None, help="Optional explicit labels check JSON list/dict")
    parser.add_argument("--edit-method", default="image_edit_model", help="Method used to produce figure.png")
    parser.add_argument("--vlm-notes", default=None, help="Optional VLM/OCR read-back verification notes")
    args = parser.parse_args()

    try:
        summary = write_outputs(
            case_json_path=Path(args.case_json),
            output_dir=Path(args.output_dir) if args.output_dir else None,
            edit_plan_path=Path(args.edit_plan) if args.edit_plan else None,
            verify_report_path=Path(args.verify_report) if args.verify_report else None,
            labels_override_path=Path(args.labels_json) if args.labels_json else None,
            edit_method=args.edit_method,
            vlm_notes=args.vlm_notes,
        )
    except Exception as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
