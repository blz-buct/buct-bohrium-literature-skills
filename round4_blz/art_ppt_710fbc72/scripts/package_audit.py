#!/usr/bin/env python3
"""package_audit.py - check the submission package against the platform limits.

Verifies the parts a human reviewer would otherwise count by hand:

* required root files exist (SKILL.md, SUBMISSION.md, GITHUB_URL.txt, README.md);
* every file is UTF-8 text, no binaries, no caches, no symlinks;
* file count <= 50, single file <= 500 KB, total <= 2 MB;
* no obvious credentials (API keys, tokens) and no absolute workstation paths;
* every script exposes --help (a subprocess smoke test).

Prints a byte-counted file tree and exits non-zero if any hard rule is broken.

Usage:
  python package_audit.py [--root DIR] [--out audit.json] [--skip-help]
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REQUIRED = ["SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt", "README.md"]
TEXT_SUFFIXES = {
    ".md", ".txt", ".py", ".json", ".csv", ".yaml", ".yml", ".toml", ".cfg",
    ".ini", ".html", ".css", ".js", ".ts", ".sh", ".ps1", ".gitignore", ".mjs",
}
BINARY_SUFFIXES = {
    ".pptx", ".docx", ".xlsx", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".zip",
    ".7z", ".tar", ".gz", ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo",
    ".woff", ".woff2", ".ttf", ".otf", ".mp4", ".mp3", ".bin", ".ico",
}
CACHE_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git", ".venv", "node_modules"}
CREDENTIAL_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{20,}\b"),
    re.compile(r"api[_-]?key\s*[:=]\s*['\"][A-Za-z0-9._\-]{16,}['\"]", re.I),
]
ABSOLUTE_PATH = re.compile(r"(?:[A-Za-z]:\\\\|" + "/Use" + r"rs/|" + "/ho" + r"me/|/mnt/[a-z]/)")
LIBRARY_MODULES = {"_common.py", "pptx_io.py", "ooxml_pkg.py"}


def human(n):
    return f"{n} B" if n < 1024 else f"{n / 1024:.1f} KB"


def iter_files(root):
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            yield path, "symlink"
            continue
        if path.is_dir():
            continue
        parts = set(path.relative_to(root).parts)
        if parts & CACHE_NAMES:
            yield path, "cache"
            continue
        yield path, "file"


def audit(root, check_help=True):
    findings = []
    warnings = []
    files = []
    total = 0

    for path, kind in iter_files(root):
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size if kind != "symlink" else 0
        entry = {"path": rel, "bytes": size, "kind": kind}
        if kind == "symlink":
            findings.append(f"symlink not allowed: {rel}")
        elif kind == "cache":
            findings.append(f"cache/ignored directory should not ship: {rel}")
        elif path.suffix.lower() in BINARY_SUFFIXES:
            findings.append(f"binary file not allowed in a text-only package: {rel}")
        else:
            data = path.read_bytes()
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                findings.append(f"file is not valid UTF-8: {rel}")
            else:
                if "\x00" in text:
                    findings.append(f"file contains NUL bytes: {rel}")
                for pattern in CREDENTIAL_PATTERNS:
                    if pattern.search(text):
                        findings.append(f"possible credential in {rel}: {pattern.pattern}")
                for match in ABSOLUTE_PATH.finditer(text):
                    warnings.append(f"absolute local path in {rel}: {match.group(0)}")
        if size > 500 * 1024:
            findings.append(f"file exceeds 500 KB: {rel} ({human(size)})")
        total += size
        files.append(entry)

    if len(files) > 50:
        findings.append(f"package has {len(files)} files (limit 50)")
    if total > 2 * 1024 * 1024:
        findings.append(f"package totals {human(total)} (limit 2 MB)")
    for name in REQUIRED:
        if not (root / name).is_file():
            findings.append(f"missing required root file: {name}")

    scripts = sorted((root / "scripts").glob("*.py")) if (root / "scripts").is_dir() else []
    if not scripts:
        findings.append("scripts/ has no Python files")
    if check_help:
        for script in scripts:
            if script.name in LIBRARY_MODULES:
                continue
            proc = subprocess.run(
                [sys.executable, str(script), "--help"],
                cwd=str(root),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0 or "usage:" not in (proc.stdout or ""):
                findings.append(f"script does not expose a working --help: {script.name}")
            elif "--json" in (proc.stdout or "") and "--out" not in (proc.stdout or ""):
                warnings.append(f"{script.name} mentions --json without --out; check contract")

    return {
        "root": str(root),
        "files": files,
        "file_count": len(files),
        "total_bytes": total,
        "total_human": human(total),
        "findings": findings,
        "warnings": warnings,
        "passed": not findings,
    }


def print_tree(files):
    width = max((len(f["path"]) for f in files), default=0)
    for f in files:
        print(f"  {f['path']:<{width}}  {f['bytes']:>8} B")
    print(f"  {'TOTAL':<{width}}  {sum(f['bytes'] for f in files):>8} B  ({len(files)} files)")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit the skill package size, encoding, and hygiene.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent),
                        help="package root (default: parent of this script)")
    parser.add_argument("--out", help="write the audit JSON to this path")
    parser.add_argument("--skip-help", action="store_true", help="skip the per-script --help smoke test")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"ERROR: not a directory: {root}", file=sys.stderr)
        return 2
    report = audit(root, check_help=not args.skip_help)
    print(f"package: {root}")
    print_tree(report["files"])
    print()
    for warning in report["warnings"]:
        print(f"WARNING: {warning}")
    for finding in report["findings"]:
        print(f"ERROR: {finding}")
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"report: {args.out}")
    print(f"\nfiles={report['file_count']} total={report['total_human']} "
          f"findings={len(report['findings'])} warnings={len(report['warnings'])}")
    print("PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
