#!/usr/bin/env python3
"""Preflight: verify the skill package before touching a case.

Checks Python version, required files, SKILL.md frontmatter, JSON
resources parse, scripts compile, GITHUB_URL.txt shape, and the platform
resource limits (<=50 UTF-8 text files, <=500KB each, <=2MB total, no
symlinks, text extensions only). Exit 0 = go; exit 1 = fix listed errors.
"""
import argparse
import json
import os
import py_compile
import sys

ALLOWED_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv",
               ".tex", ".py", ".sh", ".js", ".html", ".css", ".svg"}
REQUIRED = ["SKILL.md", "README.md", "SUBMISSION.md", "GITHUB_URL.txt",
            "scripts/pipeline.py", "scripts/contracts.py",
            "scripts/lineage.py", "scripts/report.py", "scripts/stats.py",
            "scripts/charts.py"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    args = ap.parse_args(argv)
    root = args.root
    errors, warnings = [], []
    if sys.version_info < (3, 8):
        errors.append("Python >= 3.8 required, found %s" % sys.version)
    for rel in REQUIRED:
        if not os.path.isfile(os.path.join(root, rel)):
            errors.append("missing required file %s" % rel)
    skill = os.path.join(root, "SKILL.md")
    if os.path.isfile(skill):
        head = open(skill, encoding="utf-8").read(2000)
        if not head.startswith("---") or "name:" not in head \
                or "description:" not in head:
            errors.append("SKILL.md lacks name/description frontmatter")
    gh = os.path.join(root, "GITHUB_URL.txt")
    if os.path.isfile(gh):
        first = open(gh, encoding="utf-8").read().strip().splitlines()
        if not first or not first[0].startswith("https://github.com/"):
            errors.append("GITHUB_URL.txt first line must be a GitHub URL")
    total, count = 0, 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root)
            if os.path.islink(path):
                errors.append("symlink not allowed: %s" % rel)
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in ALLOWED_EXT and name != "LICENSE":
                errors.append("non-text file in package: %s" % rel)
            size = os.path.getsize(path)
            total += size
            count += 1
            if size > 500 * 1024:
                errors.append("%s exceeds 500KB" % rel)
            try:
                open(path, encoding="utf-8").read()
            except UnicodeDecodeError:
                errors.append("%s is not valid UTF-8 text" % rel)
            if ext == ".json":
                try:
                    json.load(open(path, encoding="utf-8"))
                except ValueError as exc:
                    errors.append("%s invalid JSON: %s" % (rel, exc))
            if ext == ".py":
                try:
                    py_compile.compile(path, doraise=True)
                except py_compile.PyCompileError as exc:
                    errors.append("%s does not compile: %s" % (rel, exc))
    if count > 50:
        errors.append("%d files exceeds the 50-file limit" % count)
    if total > 2 * 1024 * 1024:
        errors.append("package %d bytes exceeds 2MB" % total)
    print(json.dumps({"ok": not errors, "files": count,
                      "total_bytes": total, "errors": errors,
                      "warnings": warnings}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
