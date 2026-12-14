#!/usr/bin/env python3
"""extract_spec.py - read the Playground case and turn materials + outline into a spec.

The spec is a deterministic JSON document (``spec.json``) that carries
everything later stages need: case metadata, requirements, material index with
content hashes, the page-by-page outline, and resolved evidence excerpts for
every bullet.  Missing references are reported as issues and the script exits
non-zero, but the spec is still written so the failure can be debugged.

Usage:
  python extract_spec.py --input /input --work /app/work [--out spec.json]
"""

import argparse
import json
import sys
from pathlib import Path

from _common import (
    SkillError,
    die,
    log,
    warn,
    pick_dir,
    ensure_dir,
    load_json,
    save_json,
    read_text,
    sha256_file,
    now_iso,
    parse_ref,
    resolve_ref,
    excerpt,
)

KIND_BY_EXT = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".csv": "table",
    ".tsv": "table",
    ".png": "figure",
    ".jpg": "figure",
    ".jpeg": "figure",
    ".svg": "figure",
    ".pdf": "document",
    ".docx": "document",
    ".pptx": "document",
    ".json": "file",
}


def infer_kind(material):
    kind = str(material.get("kind") or "").strip().lower()
    if kind:
        return kind
    ext = Path(str(material.get("path") or "")).suffix.lower()
    return KIND_BY_EXT.get(ext, "file")


def find_outline(case, input_dir):
    """Return (outline-list, source-name).  Kept deliberately dumb and explicit."""
    outline = case.get("outline")
    if isinstance(outline, list) and outline:
        return outline, "case.json"
    if isinstance(outline, dict) and isinstance(outline.get("slides"), list) and outline["slides"]:
        return outline["slides"], "case.json"
    for name in ("outline.json", "materials/outline.json"):
        path = input_dir / name
        if path.is_file():
            try:
                data = json.loads(read_text(path))
            except (ValueError, SkillError) as exc:
                raise SkillError(f"outline file is not valid JSON: {path}: {exc}")
            if isinstance(data, list) and data:
                return data, name
            if isinstance(data, dict) and isinstance(data.get("slides"), list) and data["slides"]:
                return data["slides"], name
    return None, None


def auto_outline(case, materials, target):
    """Fallback: derive a skeleton from markdown headings, clearly marked as generated."""
    paper = None
    for material in materials:
        if material["kind"] == "markdown" and material.get("role") in (None, "", "paper", "source"):
            paper = material
            break
    if paper is None:
        paper = next((m for m in materials if m["kind"] == "markdown"), None)
    if paper is None:
        raise SkillError("case has no outline and no markdown material to derive one from")
    text = read_text(paper["abs_path"])
    lines = text.splitlines()
    sections = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            title = stripped.lstrip("#").strip()
            if level <= 2 and title:
                sections.append((i + 1, title))
    if not sections:
        raise SkillError("markdown material has no headings; provide an explicit outline.json")
    pages = []
    title = case.get("title") or (sections[0][1] if sections else case.get("case_id", "研究汇报"))
    pages.append(
        {
            "id": "s1",
            "role": "cover",
            "layout": None,
            "title": title,
            "subtitle": case.get("requirements", {}).get("audience", ""),
            "bullets": [],
            "notes": "封面由大纲自动推导，汇报前请人工确认标题与署名。",
            "evidence": [f"{paper['rel_path']}#L{sections[0][0]}"],
        }
    )
    picks = sections[1:target] if len(sections) > 1 else sections[:1]
    for n, (line_no, heading) in enumerate(picks, start=2):
        body = []
        for raw in lines[line_no:line_no + 40]:
            stripped = raw.strip()
            if stripped.startswith("#") or not stripped:
                if body:
                    break
                continue
            body.append(stripped)
            if len(body) == 3:
                break
        pages.append(
            {
                "id": f"s{n}",
                "role": "content",
                "layout": None,
                "title": heading,
                "subtitle": "",
                "bullets": [{"text": b[:120], "refs": [f"{paper['rel_path']}#L{line_no}"]} for b in body] or [
                    {"text": f"{heading}（自动提纲，待补内容）", "refs": [f"{paper['rel_path']}#L{line_no}"]}
                ],
                "notes": "",
                "evidence": [f"{paper['rel_path']}#L{line_no}"],
            }
        )
    return pages, f"auto-from {paper['rel_path']}"


def normalize_materials(case, input_dir):
    materials = []
    seen = set()
    for i, raw in enumerate(case.get("materials") or []):
        if not isinstance(raw, dict) or not raw.get("path"):
            raise SkillError(f"materials[{i}] must be an object with a path")
        rel = str(raw["path"]).replace("\\", "/")
        if rel in seen:
            raise SkillError(f"duplicate material path: {rel}")
        seen.add(rel)
        abs_path = (input_dir / rel).resolve()
        try:
            abs_path.relative_to(input_dir.resolve())
        except ValueError:
            raise SkillError(f"material path escapes the input directory: {rel}")
        item = {
            "id": str(raw.get("id") or Path(rel).stem),
            "kind": infer_kind(raw),
            "role": raw.get("role") or "",
            "path": rel,
            "label": raw.get("label") or "",
            "caption": raw.get("caption") or "",
            "abs_path": str(abs_path),
            "exists": abs_path.is_file(),
        }
        if not item["exists"]:
            item["status"] = "missing"
        else:
            item["bytes"] = abs_path.stat().st_size
            item["sha256"] = sha256_file(abs_path)
            item["status"] = "ok"
        materials.append(item)
    return materials


def material_for(ref_path, materials):
    for material in materials:
        if ref_path in (material["id"], material["path"], f"./{material['path']}"):
            return material
    return None


def resolve_bullet_refs(refs, materials, input_dir, warnings, errors, where):
    resolved = []
    for raw in refs:
        if isinstance(raw, dict):
            raw = raw.get("ref") or raw.get("path") or ""
        text = str(raw).strip()
        if not text:
            errors.append(f"{where}: empty reference")
            continue
        parsed = parse_ref(text)
        path = parsed[0] if parsed else text
        material = material_for(path, materials)
        if material is None:
            errors.append(f"{where}: reference points at unknown material '{path}' ({text})")
            resolved.append({"raw": text, "status": "missing", "reason": "unknown-material"})
            continue
        if not material["exists"]:
            errors.append(f"{where}: material '{material['id']}' is missing on disk ({material['path']})")
            resolved.append({"raw": text, "status": "missing", "reason": "file-missing", "material": material["id"]})
            continue
        entry = {
            "raw": text,
            "material": material["id"],
            "path": material["path"],
            "status": "ok",
        }
        if parsed:
            _src, start, end = parsed
            try:
                ref_path, s, e, ref_lines = resolve_ref(
                    input_dir, f"{material['path']}#L{start}-L{end}"
                )
            except SkillError as exc:
                errors.append(f"{where}: {exc}")
                entry["status"] = "missing"
                resolved.append(entry)
                continue
            entry.update(
                {
                    "material": material["id"],
                    "path": material["path"],
                    "start_line": s,
                    "end_line": e,
                    "excerpt": excerpt(ref_lines),
                    "status": "ok",
                }
            )
        else:
            entry["excerpt"] = material.get("caption", "")
        resolved.append(entry)
    return resolved


EMBEDDABLE_IMAGE = {".png", ".jpg", ".jpeg", ".gif"}


def normalize_asset(raw, kind, materials, input_dir, page_id, errors):
    """Validate an inline figure declaration against the material tree."""
    if raw in (None, "", {}):
        return None
    if isinstance(raw, str):
        raw = {"path": raw}
    if not isinstance(raw, dict):
        errors.append(f"page {page_id}: {kind} must be an object with a path")
        return None
    rel = str(raw.get("path") or "").replace("\\", "/").strip()
    if not rel:
        errors.append(f"page {page_id}: {kind} has no path")
        return None
    target = (input_dir / rel).resolve()
    try:
        target.relative_to(input_dir.resolve())
    except ValueError:
        errors.append(f"page {page_id}: {kind} path escapes the input directory: {rel}")
        return None
    if not target.is_file():
        errors.append(f"page {page_id}: {kind} file is missing: {rel}")
        return None
    if target.suffix.lower() not in EMBEDDABLE_IMAGE:
        errors.append(f"page {page_id}: {kind} must be PNG/JPEG/GIF (cannot embed {target.suffix}): {rel}")
        return None
    known = next((m for m in materials if m["path"] == rel), None)
    return {
        "path": rel,
        "caption": str(raw.get("caption") or (known or {}).get("caption") or ""),
    }


def normalize_table(raw, page_id, errors):
    if raw in (None, "", {}):
        return None
    if not isinstance(raw, dict):
        errors.append(f"page {page_id}: table must be an object")
        return None
    header = raw.get("header")
    rows = raw.get("rows")
    if not isinstance(header, list) or not header:
        errors.append(f"page {page_id}: table.header must be a non-empty list")
        return None
    if not isinstance(rows, list) or not rows:
        errors.append(f"page {page_id}: table.rows must be a non-empty list")
        return None
    width = len(header)
    clean_rows = []
    for row_index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != width:
            errors.append(f"page {page_id}: table row {row_index + 1} does not have {width} cells")
            continue
        clean_rows.append([str(cell) for cell in row])
    if not clean_rows:
        return None
    return {"header": [str(cell) for cell in header], "rows": clean_rows, "caption": str(raw.get("caption") or "")}


def normalize_chart(raw, page_id, errors):
    if raw in (None, "", {}):
        return None
    if not isinstance(raw, dict):
        errors.append(f"page {page_id}: chart must be an object")
        return None
    items = raw.get("items")
    if not isinstance(items, list) or not items:
        errors.append(f"page {page_id}: chart.items must be a non-empty list")
        return None
    clean = []
    for item_index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"page {page_id}: chart item {item_index + 1} must be an object")
            continue
        label = str(item.get("label") or "").strip()
        try:
            value = float(item.get("value"))
        except (TypeError, ValueError):
            errors.append(f"page {page_id}: chart item {item_index + 1} has a non-numeric value")
            continue
        if not label:
            errors.append(f"page {page_id}: chart item {item_index + 1} has no label")
            continue
        clean.append({"label": label, "value": value})
    if not clean:
        return None
    return {"items": clean, "unit": str(raw.get("unit") or "")}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Extract a Playground PPT case into spec.json (materials + outline + evidence)."
    )
    parser.add_argument("--input", default=None, help="input directory containing case.json (default: /input or ./input)")
    parser.add_argument("--work", default=None, help="work directory for spec.json (default: /app/work or ./work)")
    parser.add_argument("--out", default="spec.json", help="spec file name inside the work directory")
    parser.add_argument("--task-file", default="task.md", help="optional task statement file (default task.md)")
    parser.add_argument("--quiet", action="store_true", help="only print errors")
    args = parser.parse_args(argv)

    input_dir = pick_dir(args.input, "PLAYGROUND_INPUT", ["/input", "input"], "input directory")
    work_dir = ensure_dir(pick_dir(args.work, "PLAYGROUND_WORK", ["/app/work", "work"], "work directory"))
    errors, warnings = [], []

    case = load_json(input_dir / "case.json")
    if not case:
        die("case.json is empty")
    task_text = ""
    task_path = input_dir / args.task_file
    if task_path.is_file():
        task_text = read_text(task_path)

    requirements = case.get("requirements") or {}
    if not isinstance(requirements, dict):
        raise SkillError("requirements must be an object")
    target = requirements.get("target_slides", requirements.get("slide_count", 10))
    try:
        target = int(target)
    except (TypeError, ValueError):
        raise SkillError(f"requirements.target_slides is not an integer: {target!r}")
    if not 1 <= target <= 60:
        raise SkillError("requirements.target_slides must be between 1 and 60")
    if case.get("case_id") is None:
        errors.append("case.json has no case_id")

    materials = normalize_materials(case, input_dir)
    if not materials:
        warnings.append("case.json lists no materials; evidence mapping will be empty")
    for material in materials:
        if material["status"] == "missing":
            rel = material["path"]
            if material["kind"] == "figure":
                errors.append(f"figure listed in case.json is missing: {rel}")
            else:
                errors.append(f"material listed in case.json is missing: {rel}")

    outline, outline_source = find_outline(case, input_dir)
    if outline is None:
        try:
            outline, outline_source = auto_outline(case, materials, target)
            warnings.append("no outline supplied; generated a skeleton from markdown headings")
        except SkillError as exc:
            raise SkillError(f"{exc}; add outline.json to the case")
    if len(outline) != target:
        warnings.append(
            f"outline has {len(outline)} pages but requirements.target_slides is {target}"
        )

    pages = []
    used_ids = set()
    for i, raw in enumerate(outline):
        if not isinstance(raw, dict):
            raise SkillError(f"outline[{i}] must be an object")
        title = str(raw.get("title") or "").strip()
        if not title:
            errors.append(f"outline[{i}] has no title")
            title = f"第{i + 1}页"
        page_id = str(raw.get("id") or f"s{i + 1}")
        if page_id in used_ids:
            raise SkillError(f"duplicate outline page id: {page_id}")
        used_ids.add(page_id)
        bullets = []
        raw_bullets = raw.get("bullets") or []
        if not isinstance(raw_bullets, list):
            raise SkillError(f"outline[{i}].bullets must be a list")
        for j, bullet in enumerate(raw_bullets):
            if isinstance(bullet, str):
                bullet = {"text": bullet, "refs": []}
            if not isinstance(bullet, dict):
                raise SkillError(f"outline[{i}].bullets[{j}] must be a string or object")
            text = str(bullet.get("text") or "").strip()
            if not text:
                errors.append(f"page {page_id}: bullet {j} has no text")
                continue
            where = f"page {page_id} bullet {j + 1}"
            refs = resolve_bullet_refs(bullet.get("refs") or [], materials, input_dir, warnings, errors, where)
            bullets.append(
                {
                    "id": str(bullet.get("id") or f"{page_id}.b{j + 1}"),
                    "text": text,
                    "level": int(bullet.get("level", 0) or 0),
                    "refs": refs,
                }
            )
        page_evidence = resolve_bullet_refs(
            raw.get("evidence") or [], materials, input_dir, warnings, errors, f"page {page_id} evidence"
        )
        columns = []
        raw_columns = raw.get("columns") or []
        if raw_columns and not isinstance(raw_columns, list):
            errors.append(f"page {page_id}: columns must be a list of lists")
            raw_columns = []
        for column_index, column in enumerate(raw_columns):
            if not isinstance(column, list):
                errors.append(f"page {page_id}: columns[{column_index}] must be a list")
                continue
            parsed_columns = []
            for item_index, item in enumerate(column):
                if isinstance(item, str):
                    item = {"text": item, "refs": []}
                if not isinstance(item, dict):
                    errors.append(f"page {page_id}: columns[{column_index}][{item_index}] must be a string or object")
                    continue
                text = str(item.get("text") or "").strip()
                if not text:
                    errors.append(f"page {page_id}: columns[{column_index}][{item_index}] has no text")
                    continue
                refs = resolve_bullet_refs(
                    item.get("refs") or [],
                    materials,
                    input_dir,
                    warnings,
                    errors,
                    f"page {page_id} columns[{column_index}] item {item_index + 1}",
                )
                parsed_columns.append(
                    {
                        "id": str(item.get("id") or f"{page_id}.c{column_index + 1}b{item_index + 1}"),
                        "text": text,
                        "level": int(item.get("level", 0) or 0),
                        "refs": refs,
                    }
                )
            columns.append(parsed_columns)
        figure = normalize_asset(raw.get("figure"), "figure", materials, input_dir, page_id, errors)
        table = normalize_table(raw.get("table"), page_id, errors)
        chart = normalize_chart(raw.get("chart"), page_id, errors)
        pages.append(
            {
                "index": i + 1,
                "id": page_id,
                "role": str(raw.get("role") or ("cover" if i == 0 else "content")),
                "layout": raw.get("layout"),
                "title": title,
                "subtitle": str(raw.get("subtitle") or ""),
                "bullets": bullets,
                "columns": columns,
                "notes": str(raw.get("notes") or ""),
                "evidence": page_evidence,
                "figure": figure,
                "table": table,
                "chart": chart,
            }
        )

    spec = {
        "schema": "playground.ppt.spec/1",
        "case_id": str(case.get("case_id") or "unknown"),
        "title": str(case.get("title") or (pages[0]["title"] if pages else "")),
        "task": str(case.get("task") or "")[:4000],
        "task_statement_excerpt": task_text[:2000],
        "generated_at": now_iso(),
        "input_root": str(input_dir.resolve()),
        "requirements": {
            "target_slides": target,
            "duration_min": requirements.get("duration_min"),
            "audience": requirements.get("audience", ""),
            "language": requirements.get("language", "zh-CN"),
            "notes_required": bool(requirements.get("notes_required", True)),
            "figure_required": requirements.get("figure_required"),
        },
        "output_contract": case.get("output_contract") or {},
        "template": case.get("template") or {"spec": "template-spec.json"},
        "materials": materials,
        "outline_source": outline_source,
        "pages": pages,
        "issues": errors,
        "warnings": warnings,
    }
    out_path = work_dir / args.out
    save_json(out_path, spec)

    if not args.quiet:
        log(f"spec written: {out_path}")
        log(f"case: {spec['case_id']}  pages: {len(pages)}  materials: {len(materials)}  issues: {len(errors)}")
        for warning in warnings:
            warn(warning)
        for issue in errors:
            log(f"ERROR: {issue}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
