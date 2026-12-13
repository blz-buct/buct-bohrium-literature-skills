#!/usr/bin/env python3
"""Pre-run check: dependencies, required files, platform limits.

Catches a missing python-pptx or a stray binary file in the package
before any model budget is spent. Exit 0 = go, 1 = fix listed errors.
"""
import argparse, json, py_compile, shutil, sys
from pathlib import Path

TEXT_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv",
            ".tex", ".py", ".sh", ".js", ".html", ".css", ".svg"}
REQUIRED = ["SKILL.md", "README.md", "SUBMISSION.md", "GITHUB_URL.txt",
            "scripts/extract_paper.py", "scripts/validate_outline.py",
            "scripts/build_pptx.py", "scripts/verify_pptx.py",
            "scripts/render_preview.py", "scripts/assemble_result.py",
            "resources/outline-schema.json", "resources/narrative-playbook.md"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    a = ap.parse_args()
    root = Path(a.root)
    errors, warnings = [], []
    if sys.version_info < (3, 8):
        errors.append(f"Python {sys.version} < 3.8")
    try:
        import pptx  # noqa
    except ImportError:
        errors.append("python-pptx missing: pip install python-pptx")
    if not shutil.which("soffice"):
        warnings.append("soffice not found: rendered preview unavailable; "
                        "record as limitation, do not claim a render check")
    if not shutil.which("pdftotext"):
        warnings.append("pdftotext not found: PDF extraction will fail; "
                        "use text input or OCR route")
    for rel in REQUIRED:
        if not (root / rel).exists():
            errors.append(f"required file missing: {rel}")
    skill = root / "SKILL.md"
    if skill.exists():
        head = skill.read_text(encoding="utf-8")[:600]
        if not (head.startswith("---") and "name:" in head
                and "description:" in head):
            errors.append("SKILL.md lacks name/description frontmatter")
    files = [p for p in root.rglob("*") if p.is_file()
             and "__pycache__" not in p.parts]
    total = sum(p.stat().st_size for p in files)
    if len(files) > 50:
        errors.append(f"{len(files)} files > platform limit 50")
    if total > 2 * 1024 * 1024:
        errors.append(f"package {total} bytes > 2MB limit")
    for p in files:
        if p.stat().st_size > 500 * 1024:
            errors.append(f"{p.relative_to(root)} > 500KB")
        if p.suffix.lower() not in TEXT_EXT and p.name != "LICENSE":
            errors.append(f"non-text file in package: {p.relative_to(root)}")
        if p.is_symlink():
            errors.append(f"symlink in package: {p.relative_to(root)}")
        if p.suffix == ".json":
            try:
                json.loads(p.read_text(encoding="utf-8"))
            except Exception as e:
                errors.append(f"invalid JSON {p.relative_to(root)}: {e}")
        if p.suffix == ".py":
            try:
                import tempfile, os
                with tempfile.NamedTemporaryFile(suffix=".pyc", delete=False) as tf:
                    tmp = tf.name
                py_compile.compile(str(p), cfile=tmp, doraise=True)
                os.unlink(tmp)
            except Exception as e:
                errors.append(f"script does not compile {p.name}: {e}")
    gh = root / "GITHUB_URL.txt"
    if gh.exists() and not gh.read_text(encoding="utf-8").startswith("https://"):
        errors.append("GITHUB_URL.txt first line is not an https URL")
    for w in warnings:
        print(f"WARN {w}")
    for e in errors:
        print(f"ERROR {e}")
    print(f"PREFLIGHT {'FAIL' if errors else 'PASS'} files={len(files)} "
          f"bytes={total} warnings={len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
