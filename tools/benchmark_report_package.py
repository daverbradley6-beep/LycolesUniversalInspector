#!/usr/bin/env python3
"""Benchmark AI report package characteristics versus pre-navigation baseline.

The baseline is computed from the same package after removing
`EvidenceNavigation.json`, approximating the prior format before navigation
companion export.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
from typing import Any

from report_format_spec import _encoded_byte_count


def _load_mapping(report_root: pathlib.Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for path in sorted(report_root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in (".json", ".md"):
            continue
        relative = str(path.relative_to(report_root)).replace("\\", "/")
        mapping[relative] = path.read_text(encoding="utf-8")
    return mapping


def _resolve_reference(reference: str, mapping: dict[str, str]) -> bool:
    if "*" not in reference:
        return reference in mapping
    pattern = re.compile("^" + re.escape(reference).replace("\\*", ".*") + "$")
    return any(pattern.fullmatch(path) for path in mapping)


def _navigation_accuracy(mapping: dict[str, str]) -> dict[str, Any]:
    raw = mapping.get("EvidenceNavigation.json")
    if not isinstance(raw, str):
        return {
            "present": False,
            "referenceResolutionRatio": 0.0,
            "distinctionSignals": 0,
            "accuracyProxy": 0.0,
        }
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {
            "present": True,
            "referenceResolutionRatio": 0.0,
            "distinctionSignals": 0,
            "accuracyProxy": 0.0,
        }

    references: list[str] = []
    file_refs = payload.get("fileReferences")
    if isinstance(file_refs, dict):
        for value in file_refs.values():
            if isinstance(value, str) and value:
                references.append(value)

    for key in ("observedFacts", "inferredHypotheses"):
        records = payload.get(key)
        if isinstance(records, list):
            for item in records:
                if not isinstance(item, dict):
                    continue
                source_files = item.get("sourceFiles")
                if isinstance(source_files, list):
                    for ref in source_files:
                        if isinstance(ref, str) and ref:
                            references.append(ref)

    resolved = 0
    for reference in references:
        if _resolve_reference(reference, mapping):
            resolved += 1

    resolution_ratio = float(resolved) / float(len(references)) if references else 1.0

    distinction_signals = 0
    if isinstance(payload.get("observedFacts"), list) and isinstance(payload.get("inferredHypotheses"), list):
        distinction_signals += 1
    if isinstance(payload.get("missingInformation"), list):
        distinction_signals += 1
    if isinstance(payload.get("distinctionPolicy"), dict):
        distinction_signals += 1
    if isinstance(payload.get("confidenceSummary"), dict):
        distinction_signals += 1

    accuracy = (resolution_ratio + float(distinction_signals) / 4.0) / 2.0
    return {
        "present": True,
        "referenceResolutionRatio": round(resolution_ratio, 4),
        "distinctionSignals": distinction_signals,
        "accuracyProxy": round(accuracy, 4),
    }


def _stats(mapping: dict[str, str]) -> dict[str, Any]:
    total_bytes = sum(_encoded_byte_count(value) for value in mapping.values())
    nav = _navigation_accuracy(mapping)
    return {
        "fileCount": len(mapping),
        "totalBytes": total_bytes,
        "estimatedTokens": int(math.ceil(total_bytes / 4.0)),
        "navigation": nav,
    }


def benchmark(mapping: dict[str, str]) -> dict[str, Any]:
    current = _stats(mapping)
    baseline = dict(mapping)
    baseline.pop("EvidenceNavigation.json", None)
    previous = _stats(baseline)

    return {
        "schemaVersion": "30.6.report-benchmark.1",
        "current": current,
        "previousApproximation": previous,
        "delta": {
            "bytes": current["totalBytes"] - previous["totalBytes"],
            "estimatedTokens": current["estimatedTokens"] - previous["estimatedTokens"],
            "accuracyProxy": round(
                current["navigation"]["accuracyProxy"] - previous["navigation"]["accuracyProxy"],
                4,
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report_root")
    parser.add_argument("--output", default=None)
    args = parser.parse_args(argv)

    mapping = _load_mapping(pathlib.Path(args.report_root))
    payload = benchmark(mapping)
    encoded = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        pathlib.Path(args.output).write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
