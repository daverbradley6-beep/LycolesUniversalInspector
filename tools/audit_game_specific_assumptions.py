#!/usr/bin/env python3
"""Audit remaining game-specific lexical assumptions in repository code."""
from __future__ import annotations

import argparse
import json
import pathlib
import re
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]

DEFAULT_GLOBS = [
    "LycolesUniversalInspector.lua",
    "tools/*.py",
    "tests/*.py",
]

KEYWORDS = {
    "egg_hatching": ["egg", "hatch", "hatching"],
    "economy": ["shop", "store", "sell", "currency", "coin", "gem", "rebirth"],
    "combat": ["combat", "weapon", "gun", "reload", "ammo", "fight"],
    "questing": ["quest", "mission", "objective"],
    "companions": ["pet", "companion"],
    "travel": ["travel", "teleport", "portal"],
}


def _iter_files(globs: list[str]) -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    for pattern in globs:
        for candidate in ROOT.glob(pattern):
            if candidate.is_file():
                files.append(candidate)
    return sorted(set(files))


def _audit(files: list[pathlib.Path]) -> dict[str, Any]:
    payload = {
        "schemaVersion": "30.6.game-specific-assumption-audit.1",
        "summary": {},
        "matches": [],
    }

    category_counts = {name: 0 for name in KEYWORDS}
    for path in files:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        for index, line in enumerate(lines, start=1):
            lowered = line.lower()
            for category, words in KEYWORDS.items():
                matched = [word for word in words if re.search(rf"\b{re.escape(word)}\b", lowered)]
                if not matched:
                    continue
                category_counts[category] += len(matched)
                try:
                    relative_path = str(path.relative_to(ROOT)).replace("\\", "/")
                except ValueError:
                    relative_path = str(path)
                payload["matches"].append({
                    "file": relative_path,
                    "line": index,
                    "category": category,
                    "keywords": matched,
                    "snippet": line.strip()[:220],
                })

    payload["summary"] = {
        "filesScanned": len(files),
        "matchCount": len(payload["matches"]),
        "categoryCounts": category_counts,
    }
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--glob", action="append", default=None, help="Additional glob patterns relative to repository root")
    parser.add_argument("--output", default=None)
    args = parser.parse_args(argv)

    patterns = list(DEFAULT_GLOBS)
    if args.glob:
        patterns.extend(args.glob)
    files = _iter_files(patterns)
    payload = _audit(files)
    encoded = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        pathlib.Path(args.output).write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
