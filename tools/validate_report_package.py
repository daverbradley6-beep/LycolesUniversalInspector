#!/usr/bin/env python3
"""Validate a report package directory against the centralized report format spec."""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from report_format_spec import (
    ReportFormatIssue,
    load_report_format_spec,
    load_report_mapping_from_directory,
    validate_report_mapping,
)


def validate_report_directory(
    report_root: pathlib.Path,
    spec_path: pathlib.Path | None = None,
) -> list[ReportFormatIssue]:
    spec = load_report_format_spec(spec_path) if spec_path is not None else load_report_format_spec()
    mapping = load_report_mapping_from_directory(report_root, spec=spec)
    return validate_report_mapping(mapping, spec=spec)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report_root", help="Directory containing report package files")
    parser.add_argument(
        "--spec",
        help="Optional alternate JSON spec path (defaults to docs/report-format-spec-v30.6.68.json)",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON result")
    args = parser.parse_args(argv)

    root = pathlib.Path(args.report_root)
    if not root.exists() or not root.is_dir():
        message = f"report root not found: {root}"
        if args.json:
            print(json.dumps({"ok": False, "error": message}, ensure_ascii=False))
        else:
            print("REPORT VALIDATION FAILED:", message, file=sys.stderr)
        return 2

    spec_path = pathlib.Path(args.spec) if args.spec else None
    issues = validate_report_directory(root, spec_path=spec_path)
    if args.json:
        print(json.dumps({
            "ok": not issues,
            "issueCount": len(issues),
            "issues": [{"path": issue.path, "message": issue.message} for issue in issues],
        }, ensure_ascii=False))
    elif issues:
        print("REPORT VALIDATION FAILED:", file=sys.stderr)
        for issue in issues:
            print(f"- {issue.path}: {issue.message}", file=sys.stderr)
    else:
        print("REPORT VALIDATION OK")

    return 0 if not issues else 2


if __name__ == "__main__":
    raise SystemExit(main())
