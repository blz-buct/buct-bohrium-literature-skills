#!/usr/bin/env python3
"""Flat, evaluator-facing entrypoint for note-anchor.

``src/run_case.py`` (the shared evaluator contract) invokes a skill as

    <entry> --in <material> --out <path> --json <path> --timeout <seconds>

note-anchor's human-facing CLI is subcommand based (``build`` / ``check``), so a
flat invocation would die in argparse.  This shim maps the flat form onto the
skill's own stages -- ``build`` for a paper, ``check`` when a notes draft is also
given -- and writes the typed ``--json`` payload that run_case.py maps.  It calls
the very functions the subcommands call, so numbers are identical to the normal
CLI path; only the argument spelling differs.

Exit codes follow the skill: 0 ok, 1 fail (2 under --strict), 2 usage/input
error, 3 internal.
"""
import argparse
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import notes  # noqa: E402  (the skill's own module, next to this file)


def _paths(out, json_path):
    """Resolve (artifact_dir, payload_path).

    run_case.py passes the same path for --out and --json, meaning "payload
    only"; a human may pass a directory for --out and a file for --json.
    """
    out = Path(out)
    payload_path = Path(json_path) if json_path else out
    if payload_path == out:
        artifacts = out.parent
    else:
        artifacts = out
    artifacts.mkdir(parents=True, exist_ok=True)
    return artifacts, payload_path


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="note-anchor", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", "--paper", dest="paper", default="")
    ap.add_argument("--notes", default="", help="optional notes draft JSON")
    ap.add_argument("--out", default="", help="artifact dir, or the payload path")
    ap.add_argument("--json", dest="json_path", default="", help="payload JSON path")
    ap.add_argument("--md", default="", help="notes.md path for the check stage")
    ap.add_argument("--timeout", type=float, default=notes.DEFAULT_TIMEOUT,
                    help="wall-clock budget in seconds (0 disables)")
    ap.add_argument("--strict", action="store_true",
                    help="treat a partial report as a hard failure (exit 2)")
    ap.add_argument("--allow-fail", action="store_true",
                    help="report status=fail but exit 0")
    ap.add_argument("--validate", action="store_true",
                    help="re-validate the payload against schema/result.schema.json")
    ap.add_argument("--review", action="store_true",
                    help="print a read-only five-dimension self-assessment; "
                         "with no --in it delegates to notes.py --review and writes nothing")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--scaffold", action="store_true",
                    help="write an empty result skeleton with every payload field plus "
                         "_todo, then print one `scaffold: <path> (fields=N todo=M)` line; "
                         "delegates to notes.py (needs an explicit --out FILE)")
    ap.add_argument("--case", dest="case_path", default="",
                    help="with --scaffold: read the output_contract field names here")
    args = ap.parse_args(argv)

    if args.scaffold:
        target = args.out or args.json_path
        if not target:
            ap.error("--scaffold needs an explicit --out FILE (e.g. --out draft.json)")
        return notes.scaffold_write(target, args.case_path or None)
    if args.review and not args.paper:
        return notes.review_fixture()
    if not args.out:
        ap.error("--out is required")

    started = time.perf_counter()
    deadline = notes.Deadline(args.timeout, started)
    artifacts, payload_path = _paths(args.out, args.json_path)

    paper, paper_text = notes.load_json(args.paper, "paper JSON")
    deadline.check()
    notes.validate_paper(paper)

    if args.notes:
        draft, notes_text = notes.load_json(args.notes, "notes JSON")
        deadline.check()
        notes.validate_notes(draft)
        report = notes.check_notes(paper, draft, deadline)
        code = notes.exit_code_for(report, strict=args.strict)
        if args.allow_fail and report["status"] == "fail":
            code = 0
        payload = notes.check_payload(report, paper_text, notes_text,
                                      strict=args.strict,
                                      allow_fail=args.allow_fail, code=code)
        notes.dump(report, artifacts / "report.json")
        md_path = Path(args.md) if args.md else artifacts / "notes.md"
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(notes.render_md(report), encoding="utf-8")
        mode = "check"
    else:
        outline = notes.build_outline(paper, deadline)
        payload = notes.build_payload(outline, paper_text, strict=args.strict, code=0)
        notes.dump(outline, artifacts / "outline.json")
        mode = "build"
        code = 0

    if args.validate:
        notes.validate_payload(payload)
    notes.dump(payload, payload_path)
    if not args.quiet:
        print("%s %s -> %s (status=%s, %.1f ms)"
              % (mode, payload["paper_id"], payload_path, payload["status"],
                 (time.perf_counter() - started) * 1000.0))
    if args.review and mode == "check":
        notes.print_review(payload, report)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except notes.CliError as exc:
        print("error: %s: %s" % (exc.code, exc.message), file=sys.stderr)
        sys.exit(2)
