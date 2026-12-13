#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Print the submission file tree with byte sizes and package totals.

This is the self-check the acceptance checklist asks for: no manual counting.
It walks the package (default: the directory that contains ``scripts/``),
reports every file, flags anything above 500 KB or any binary-looking byte
sequence, and prints the totals that must stay below 2 MB.

Exit codes: 0 = tree within limits, 3 = a limit or content rule is violated,
2 = usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

MAX_FILE = 500 * 1024
MAX_TOTAL = 2 * 1024 * 1024
TEXT_SUFFIXES = {".py", ".md", ".json", ".csv", ".txt", ".svg", ".yaml", ".yml"}
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", "out", "work", "_scratch"}


def is_probably_text(path: Path) -> bool:
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return False
    try:
        path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return False
    except OSError:
        return False
    return True


def inventory(root: Path) -> Dict[str, Any]:
    files: List[Dict[str, Any]] = []
    problems: List[str] = []
    total = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        size = path.stat().st_size
        total += size
        text = is_probably_text(path)
        files.append({"path": rel, "bytes": size, "text": text})
        if not text:
            problems.append(f"not a UTF-8 text artefact: {rel}")
        if size > MAX_FILE:
            problems.append(f"file over 500 KB: {rel} ({size} bytes)")
    dirs = sorted({str(Path(f["path"]).parent).replace("\\", "/") for f in files}
                  - {""})
    if total > MAX_TOTAL:
        problems.append(f"package total {total} bytes exceeds 2 MB")
    return {"root": str(root), "files": files, "dirs": dirs,
            "n_files": len(files), "total_bytes": total,
            "max_file_bytes": max((f["bytes"] for f in files), default=0),
            "problems": problems}


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Inventory a submission package (sizes, text-ness, totals).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--root", default=None,
                    help="package root (default: the folder above scripts/)")
    ap.add_argument("--json", dest="json_out", default=None,
                    help="write the inventory also as JSON to this path")
    args = ap.parse_args(argv)
    root = Path(args.root) if args.root else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"[inventory] error: not a directory: {root}", file=sys.stderr)
        return 2
    inv = inventory(root)
    for f in inv["files"]:
        print(f"{f['bytes']:>8}  {f['path']}")
    print(f"{'-' * 8}  {'-' * 40}")
    print(f"{inv['total_bytes']:>8}  total over {inv['n_files']} files "
          f"(max file {inv['max_file_bytes']} bytes)")
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(inv, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        print(f"[inventory] json: {out}")
    if inv["problems"]:
        for p in inv["problems"]:
            print(f"[inventory] FAIL {p}", file=sys.stderr)
        return 3
    print("[inventory] ok: all files are UTF-8 text and within the size budget")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
