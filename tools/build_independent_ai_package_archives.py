#!/usr/bin/env python3
"""Build standalone ZIP archives for AI-facing package distribution with integrity audits."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile
from typing import Any

SCHEMA_VERSION = "30.6.independent-ai-package-archives.1"

ARCHIVE_PLAN = [
    ("simple-resource-management", "Lycoles-Test-01-Simple.zip"),
    ("intermediate-event-driven-systems", "Lycoles-Test-02-Intermediate.zip"),
    ("complex-interconnected-systems", "Lycoles-Test-03-Complex.zip"),
]

INTERNAL_MARKERS = (
    "evaluation_answers",
    "reference_implementations",
    "external_submissions",
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _build_archive(package_dir: Path, archive_path: Path) -> dict[str, Any]:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    inventory: list[dict[str, Any]] = []

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for source in sorted(package_dir.rglob("*")):
            if not source.is_file():
                continue
            rel = source.relative_to(package_dir).as_posix()
            zf.write(source, arcname=rel)
            inventory.append(
                {
                    "path": rel,
                    "size": source.stat().st_size,
                    "sha256": _sha256_file(source),
                }
            )

    with zipfile.ZipFile(archive_path, "r") as zf:
        zip_paths = sorted(zf.namelist())
        bad_entries = [
            item
            for item in zip_paths
            if any(marker in item for marker in INTERNAL_MARKERS)
        ]
        zip_crc_errors = zf.testzip()

    return {
        "archive": str(archive_path),
        "archiveSha256": _sha256_file(archive_path),
        "archiveSize": archive_path.stat().st_size,
        "fileCount": len(inventory),
        "inventory": inventory,
        "zipInventory": zip_paths,
        "containsInternalEvaluationAnswers": bool(bad_entries),
        "internalMarkerMatches": bad_entries,
        "integrity": {
            "zipCrcOk": zip_crc_errors is None,
            "zipCrcErrorEntry": zip_crc_errors,
        },
    }


def build_archives(packages_root: Path, output_root: Path) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)

    rows = []
    for package_name, archive_name in ARCHIVE_PLAN:
        package_dir = packages_root / package_name
        archive_path = output_root / archive_name
        row = _build_archive(package_dir, archive_path)
        row["packageName"] = package_name
        rows.append(row)

    summary = {
        "schemaVersion": SCHEMA_VERSION,
        "packagesRoot": str(packages_root),
        "outputRoot": str(output_root),
        "archives": rows,
        "allCrcChecksPassed": all(item["integrity"]["zipCrcOk"] for item in rows),
        "allInternalExclusionChecksPassed": all(not item["containsInternalEvaluationAnswers"] for item in rows),
    }
    summary["overallPass"] = summary["allCrcChecksPassed"] and summary["allInternalExclusionChecksPassed"]

    (output_root / "archive_manifest.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages-root", type=Path, default=Path("independent_ai_test_packages") / "ai_facing_packages")
    parser.add_argument("--output-root", type=Path, default=Path("independent_ai_test_packages") / "download_archives")
    parser.add_argument("--report", type=Path, default=Path("build") / "final-readiness" / "package_archive_report.json")
    args = parser.parse_args()

    summary = build_archives(args.packages_root, args.output_root)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "schemaVersion": summary["schemaVersion"],
        "overallPass": summary["overallPass"],
        "archives": len(summary["archives"]),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
