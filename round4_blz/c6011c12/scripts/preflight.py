"""Package preflight for the figure-series Skill.

Checks the submission constraints before the package is handed to a grader:
YAML frontmatter, mandatory root files, text-only payload, size/count budgets,
JSON validity, Python syntax and obvious credential leaks.

Usage:
    python preflight.py [--root DIR] [--quiet]

Exit 0 only when no FAIL is reported.
"""

import argparse
import ast
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except Exception:
        pass

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
ROOT_FILES = ("SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt", "README.md")
SCRIPT_FILES = ("common.py", "inventory.py", "style_tokens.py",
                "apply_style.py", "check_consistency.py",
                "assemble_result.py", "preflight.py")
RESOURCE_FILES = ("style-spec-template.json", "asset-mapping-template.json",
                  "palettes.json", "prompt-templates.md",
                  "figure-brief-template.md", "verification-checklist.md")
TEXT_EXT = {".md", ".txt", ".json", ".py", ".svg", ".css", ".html", ".yml",
            ".yaml", ".csv", ".tsv", ".sh", ".cff", ""}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache",
             "node_modules", ".venv", "venv"}
EXPECTED_GITHUB = ("https://github.com/blz-buct/"
                   "buct-bohrium-literature-skills/tree/main/c6011c12")
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"(?i)(api[_-]?key|secret|token)\s*[:=]\s*['\"]"
               r"(?!YOUR_|your_|<|\.\.\.|xxx|\$)[^'\"]{12,}['\"]"),
)


class Report(object):
    def __init__(self):
        self.failures = []
        self.warnings = []
        self.passes = []

    def fail(self, message):
        self.failures.append(message)
        print("FAIL  " + message)

    def warn(self, message):
        self.warnings.append(message)
        print("WARN  " + message)

    def ok(self, message):
        self.passes.append(message)
        print("ok    " + message)


def walk_files(root):
    files = []
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            files.append(os.path.join(base, name))
    return files


def rel(root, path):
    return os.path.relpath(path, root).replace("\\", "/")


def check_frontmatter(report, root):
    path = os.path.join(root, "SKILL.md")
    if not os.path.isfile(path):
        report.fail("SKILL.md is missing")
        return
    lines = open(path, "r", encoding="utf-8", errors="replace").read().splitlines()
    if not lines or lines[0].strip() != "---":
        report.fail("SKILL.md must start with a YAML frontmatter '---' line")
        return
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        report.fail("SKILL.md frontmatter is not closed with '---'")
        return
    block = "\n".join(lines[1:end])
    fields = {}
    for line in block.splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if match:
            fields[match.group(1)] = match.group(2).strip().strip("'\"")
    for key in ("name", "description"):
        if not fields.get(key):
            report.fail("SKILL.md frontmatter is missing a non-empty '%s'" % key)
    if fields.get("name") and not re.match(r"^[a-z0-9][a-z0-9-]*$",
                                           fields["name"]):
        report.warn("SKILL.md name '%s' is not lower-case kebab-case"
                    % fields["name"])
    if fields.get("description") and len(fields["description"]) < 40:
        report.warn("SKILL.md description is very short")
    if fields.get("description"):
        report.ok("SKILL.md frontmatter has name/description")


def check_root_files(report, root):
    for name in ROOT_FILES:
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            report.fail("required root file missing: %s" % name)
        elif os.path.getsize(path) == 0:
            report.fail("required root file is empty: %s" % name)
    github = os.path.join(root, "GITHUB_URL.txt")
    if os.path.isfile(github):
        lines = open(github, "r", encoding="utf-8",
                     errors="replace").read().splitlines()
        first = lines[0].strip() if lines else ""
        second = lines[1].strip() if len(lines) > 1 else ""
        if first != EXPECTED_GITHUB:
            report.fail("GITHUB_URL.txt line 1 must be %r (got %r)"
                        % (EXPECTED_GITHUB, first))
        else:
            report.ok("GITHUB_URL.txt first line")
        if second != "SKILL.md":
            report.fail("GITHUB_URL.txt line 2 must be 'SKILL.md' (got %r)"
                        % second)
        else:
            report.ok("GITHUB_URL.txt second line")


def check_scripts(report, root):
    scripts = os.path.join(root, "scripts")
    if not os.path.isdir(scripts):
        report.fail("scripts/ directory is missing")
        return
    for name in SCRIPT_FILES:
        path = os.path.join(scripts, name)
        if not os.path.isfile(path):
            report.fail("scripts/%s is missing" % name)
            continue
        source = open(path, "r", encoding="utf-8", errors="replace").read()
        try:
            ast.parse(source, filename=path)
        except SyntaxError as exc:
            report.fail("scripts/%s has a syntax error: %s" % (name, exc))
        else:
            report.ok("scripts/%s compiles" % name)
        if "from __future__" in source and sys.version_info < (3, 8):
            report.warn("scripts/%s requires Python 3.8+" % name)
        if re.search(r"^\s*(?:import|from)\s+"
                     r"(requests|httpx|pandas|numpy|cairo)\b",
                     source, re.MULTILINE):
            report.warn("scripts/%s imports a non-stdlib module" % name)


def check_resources(report, root):
    resources = os.path.join(root, "resources")
    if not os.path.isdir(resources):
        report.fail("resources/ directory is missing")
        return
    for name in RESOURCE_FILES:
        path = os.path.join(resources, name)
        if not os.path.isfile(path):
            report.fail("resources/%s is missing" % name)
            continue
        if name.endswith(".json"):
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    json.load(handle)
            except Exception as exc:
                report.fail("resources/%s is not valid JSON: %s" % (name, exc))
            else:
                report.ok("resources/%s is valid JSON" % name)
    palettes = os.path.join(resources, "palettes.json")
    if os.path.isfile(palettes):
        try:
            data = json.load(open(palettes, "r", encoding="utf-8"))
            nested = data.get("palettes") if isinstance(data, dict) else {}
            names = list(nested) if isinstance(nested, dict) else []
            if not any("okabe" in str(key).lower() for key in
                       list(data) + names):
                report.warn("palettes.json has no Okabe-Ito entry")
        except Exception:
            pass


def check_examples(report, root):
    example = os.path.join(root, "examples", "input")
    if not os.path.isdir(example):
        report.fail("examples/input/ directory is missing")
        return
    svgs = [f for f in os.listdir(example) if f.lower().endswith(".svg")]
    if len(svgs) < 2:
        report.fail("examples/input must ship at least two SVG figures (found %d)"
                    % len(svgs))
    if not os.path.isfile(os.path.join(example, "case.json")):
        report.fail("examples/input/case.json is missing")
    if not os.path.isfile(os.path.join(example, "style-brief.json")):
        report.warn("examples/input/style-brief.json is missing")
    if svgs and os.path.isfile(os.path.join(example, "case.json")):
        report.ok("examples/input has %d SVG figure(s), case.json and brief"
                  % len(svgs))


def check_text(report, root, files):
    binary = []
    for path in files:
        ext = os.path.splitext(path)[1].lower()
        if ext not in TEXT_EXT:
            binary.append(rel(root, path))
            continue
        try:
            with open(path, "rb") as handle:
                chunk = handle.read(4096)
            if b"\x00" in chunk:
                binary.append(rel(root, path))
                continue
            with open(path, "r", encoding="utf-8") as handle:
                handle.read()
        except UnicodeDecodeError:
            binary.append(rel(root, path))
        except OSError as exc:
            report.fail("cannot read %s: %s" % (rel(root, path), exc))
    if binary:
        report.fail("non-text or non-UTF-8 files are not allowed: %s"
                    % ", ".join(binary))
    else:
        report.ok("all %d files are UTF-8 text" % len(files))


def check_budget(report, root, files):
    if len(files) > MAX_FILES:
        report.fail("too many files: %d (limit %d)" % (len(files), MAX_FILES))
    else:
        report.ok("file count %d <= %d" % (len(files), MAX_FILES))
    total = 0
    oversize = []
    for path in files:
        size = os.path.getsize(path)
        total += size
        if size > MAX_FILE_BYTES:
            oversize.append("%s (%d bytes)" % (rel(root, path), size))
    if oversize:
        report.fail("file(s) over 500KB: %s" % ", ".join(oversize))
    if total > MAX_TOTAL_BYTES:
        report.fail("package is %.1fKB, over the 2MB limit" % (total / 1024.0))
    else:
        report.ok("total size %.1fKB <= 2048KB" % (total / 1024.0))


def check_secrets(report, files):
    hits = []
    for path in files:
        if os.path.splitext(path)[1].lower() not in (".md", ".txt", ".json",
                                                     ".py", ".yaml", ".yml"):
            continue
        try:
            text = open(path, "r", encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                hits.append(os.path.basename(path))
                break
    if hits:
        report.fail("possible credential strings in: %s" % ", ".join(sorted(
            set(hits))))
    else:
        report.ok("no obvious credentials")


def check_extra(report, root, files):
    pycache = [rel(root, p) for p in files
               if os.path.basename(os.path.dirname(p)) == "__pycache__"]
    if pycache:
        report.warn("__pycache__ files present (excluded from count): %s"
                    % ", ".join(pycache[:5]))
    outputs = [rel(root, p) for p in files
               if rel(root, p).startswith(("examples/output/", "output/"))]
    if outputs:
        report.warn("generated output files are inside the package: %s"
                    % ", ".join(outputs[:5]))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Skill package preflight.")
    parser.add_argument("--root", default=None,
                        help="package root (default: parent of scripts/)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    print("preflight root: %s" % root)
    report = Report()
    check_frontmatter(report, root)
    check_root_files(report, root)
    check_scripts(report, root)
    check_resources(report, root)
    check_examples(report, root)
    files = walk_files(root)
    check_text(report, root, files)
    check_budget(report, root, files)
    check_secrets(report, files)
    check_extra(report, root, files)
    print("")
    print("preflight: %d ok, %d warning(s), %d failure(s)"
          % (len(report.passes), len(report.warnings), len(report.failures)))
    if report.failures:
        return 1
    print("PREFLIGHT PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
