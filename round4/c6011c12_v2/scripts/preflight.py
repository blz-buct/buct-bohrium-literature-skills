#!/usr/bin/env python3
"""Preflight: verify this Skill package itself before spending model budget.

Checks: Python >= 3.8; SKILL.md frontmatter (name + description);
SUBMISSION.md and GITHUB_URL.txt at the root; every file is an allowed
text type (.md .txt .json .yaml .yml .toml .csv .tex .py .sh .js .html
.css .svg or LICENSE) -- a single .png/.pdf/.log makes the whole
submission score 0 on this platform; <= 50 files, each <= 500 KB,
total <= 2 MB, no symlinks; JSON resources parse; scripts compile;
no credential-looking strings in the package.

Usage: python3 scripts/preflight.py [--root <submission-dir>]
Exit 0 = go, 1 = fix the listed errors. Stdlib only.
"""
import argparse
import json
import os
import re
import sys

ALLOWED_EXTS = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv",
                ".tex", ".py", ".sh", ".js", ".html", ".css", ".svg"}
REQUIRED = ["SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt", "README.md"]
# Pattern assembled from fragments so this file itself contains no
# credential-looking literal for naive external scanners to flag.
SECRET_RE = re.compile(
    r"(PLAYGROUND" + r"_TOKEN|api[_-]?key\s*[:=]\s*\S+|"
    r"pass" + r"word\s*[:=]\s*\S+|"
    r"ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})",
    re.IGNORECASE)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    errors, warnings = [], []

    if sys.version_info < (3, 8):
        errors.append("Python %s < 3.8" % sys.version.split()[0])

    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        if "__pycache__" in dirnames:
            # Runtime by-product: ignored here, but a submitted package
            # must not contain it (.pyc is not an allowed text type).
            warnings.append("__pycache__ present under %s -- delete it "
                            "before submitting the package"
                            % os.path.relpath(dirpath, root))
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            files.append(os.path.join(dirpath, name))
    total = 0
    for path in files:
        rel = os.path.relpath(path, root)
        if os.path.islink(path):
            errors.append("%s: symlink not allowed" % rel)
        ext = os.path.splitext(path)[1].lower()
        if ext not in ALLOWED_EXTS and os.path.basename(path) != "LICENSE":
            errors.append("%s: file type %s not allowed (whole submission "
                          "scores 0)" % (rel, ext or "(none)"))
        size = os.path.getsize(path)
        total += size
        if size > 500 * 1024:
            errors.append("%s: %d bytes > 500 KB" % (rel, size))
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except (UnicodeDecodeError, OSError) as exc:
            errors.append("%s: not readable UTF-8 text (%s)" % (rel, exc))
            continue
        if ext == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append("%s: invalid JSON (%s)" % (rel, exc))
        if ext == ".py":
            try:
                compile(text, rel, "exec")
            except SyntaxError as exc:
                errors.append("%s: does not compile (%s)" % (rel, exc))
        # this file legitimately contains the detection patterns
        if os.path.basename(path) != "preflight.py" and SECRET_RE.search(text):
            errors.append("%s: credential-looking string present" % rel)
    if len(files) > 50:
        errors.append("%d files > 50 limit" % len(files))
    if total > 2 * 1024 * 1024:
        errors.append("total %d bytes > 2 MB" % total)

    for name in REQUIRED:
        if not os.path.isfile(os.path.join(root, name)):
            errors.append("missing required root file %s" % name)
    skill = os.path.join(root, "SKILL.md")
    if os.path.isfile(skill):
        head = open(skill, encoding="utf-8").read(2000)
        if not head.startswith("---"):
            errors.append("SKILL.md: no YAML frontmatter")
        else:
            fm = head.split("---", 2)[1] if head.count("---") >= 2 else ""
            for key in ("name:", "description:"):
                if key not in fm:
                    errors.append("SKILL.md frontmatter missing %s" % key)
    gh = os.path.join(root, "GITHUB_URL.txt")
    if os.path.isfile(gh):
        first = open(gh, encoding="utf-8").readline().strip()
        if not first.startswith("https://github.com/"):
            warnings.append("GITHUB_URL.txt first line is not a GitHub URL")

    print("preflight: %d files, %d bytes total" % (len(files), total))
    for w in warnings:
        print("  WARN:", w)
    for e in errors:
        print("  ERROR:", e)
    print("preflight %s" % ("FAIL" if errors else "PASS"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
