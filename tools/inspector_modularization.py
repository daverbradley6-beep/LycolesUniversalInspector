#!/usr/bin/env python3
"""Incremental modularization utilities for the monolithic inspector artifact.

This tool keeps LycolesUniversalInspector.lua as the single runtime artifact while
providing deterministic section boundaries for modular development workflows.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import pathlib
import re
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "LycolesUniversalInspector.lua"
DEFAULT_LAYOUT = ROOT / "tools" / "inspector_modularization_layout.json"
LAYOUT_SCHEMA = "30.6.inspector-modularization-layout.1"


@dataclasses.dataclass(frozen=True)
class ModuleSlice:
    index: int
    name: str
    category: str
    start: int
    end: int
    text: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    @property
    def byte_count(self) -> int:
        return len(self.text.encode("utf-8"))

    @property
    def line_count(self) -> int:
        return self.text.count("\n")


def _load_layout(path: pathlib.Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schemaVersion") != LAYOUT_SCHEMA:
        raise ValueError(f"invalid modularization layout schema in {path}")
    modules = payload.get("modules")
    if not isinstance(modules, list) or not modules:
        raise ValueError("layout requires non-empty modules list")
    return payload


def _anchor_index(source: str, cursor: int, marker: dict[str, Any], label: str) -> int:
    marker_type = marker.get("type")
    if marker_type == "start_of_file":
        return 0
    if marker_type == "end_of_file":
        return len(source)
    if marker_type != "anchor":
        raise ValueError(f"{label}: unsupported marker type {marker_type}")
    value = marker.get("value")
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label}: anchor value missing")
    index = source.find(value, cursor)
    if index < 0:
        raise ValueError(f"{label}: anchor not found after cursor: {value}")
    return index


def compute_slices(
    source_text: str,
    layout_payload: dict[str, Any],
) -> list[ModuleSlice]:
    modules = layout_payload["modules"]
    cursor = 0
    output: list[ModuleSlice] = []
    for index, module in enumerate(modules):
        if not isinstance(module, dict):
            raise ValueError(f"module {index}: expected object")
        name = module.get("name")
        category = module.get("category")
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9_\-]+", name):
            raise ValueError(f"module {index}: invalid name")
        if not isinstance(category, str) or not category:
            raise ValueError(f"module {index}: invalid category")
        start_marker = module.get("start")
        end_marker = module.get("end")
        if not isinstance(start_marker, dict) or not isinstance(end_marker, dict):
            raise ValueError(f"module {name}: start/end markers required")

        start = _anchor_index(source_text, cursor, start_marker, f"{name}.start")
        end = _anchor_index(source_text, start, end_marker, f"{name}.end")
        if start < cursor:
            raise ValueError(f"module {name}: start moved backwards")
        if end < start:
            raise ValueError(f"module {name}: end before start")

        segment = source_text[start:end]
        output.append(ModuleSlice(index=index, name=name, category=category, start=start, end=end, text=segment))
        cursor = end

    if output[0].start != 0:
        raise ValueError("first module must start at file beginning")
    if output[-1].end != len(source_text):
        raise ValueError("last module must end at file end")
    for left, right in zip(output, output[1:]):
        if left.end != right.start:
            raise ValueError(f"gap or overlap between {left.name} and {right.name}")
    return output


def slices_manifest(
    source_path: pathlib.Path,
    layout_path: pathlib.Path,
    slices: list[ModuleSlice],
) -> dict[str, Any]:
    source_text = source_path.read_text(encoding="utf-8")
    return {
        "schemaVersion": "30.6.inspector-modularization-manifest.1",
        "source": str(source_path.relative_to(ROOT)).replace("\\", "/"),
        "layout": str(layout_path.relative_to(ROOT)).replace("\\", "/"),
        "sourceSHA256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
        "moduleCount": len(slices),
        "modules": [
            {
                "index": item.index,
                "name": item.name,
                "category": item.category,
                "start": item.start,
                "end": item.end,
                "byteCount": item.byte_count,
                "lineCount": item.line_count,
                "sha256": item.sha256,
                "file": f"{item.index:02d}_{item.name}.lua",
            }
            for item in slices
        ],
    }


def export_modules(
    source_path: pathlib.Path,
    layout_path: pathlib.Path,
    output_dir: pathlib.Path,
) -> dict[str, Any]:
    source_text = source_path.read_text(encoding="utf-8")
    layout_payload = _load_layout(layout_path)
    slices = compute_slices(source_text, layout_payload)
    output_dir.mkdir(parents=True, exist_ok=True)
    for item in slices:
        target = output_dir / f"{item.index:02d}_{item.name}.lua"
        target.write_text(item.text, encoding="utf-8")
    manifest = slices_manifest(source_path, layout_path, slices)
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def bundle_modules(
    modules_dir: pathlib.Path,
    output_path: pathlib.Path,
    source_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    manifest_path = modules_dir / "manifest.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    modules = payload.get("modules")
    if not isinstance(modules, list) or not modules:
        raise ValueError("invalid module manifest")

    chunks: list[str] = []
    for module in modules:
        file_name = module.get("file")
        expected_hash = module.get("sha256")
        if not isinstance(file_name, str) or not isinstance(expected_hash, str):
            raise ValueError("invalid module manifest entry")
        text = (modules_dir / file_name).read_text(encoding="utf-8")
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if digest != expected_hash:
            raise ValueError(f"module hash mismatch for {file_name}")
        chunks.append(text)

    bundled = "".join(chunks)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(bundled, encoding="utf-8")

    source_match = None
    if source_path is not None:
        source_text = source_path.read_text(encoding="utf-8")
        source_match = source_text == bundled

    return {
        "bundledSHA256": hashlib.sha256(bundled.encode("utf-8")).hexdigest(),
        "byteCount": len(bundled.encode("utf-8")),
        "sourceMatch": source_match,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    plan_cmd = sub.add_parser("plan", help="Print module boundary plan summary")
    plan_cmd.add_argument("--source", default=str(DEFAULT_SOURCE))
    plan_cmd.add_argument("--layout", default=str(DEFAULT_LAYOUT))
    plan_cmd.add_argument("--json", action="store_true")

    export_cmd = sub.add_parser("export", help="Export module slice files and manifest")
    export_cmd.add_argument("output_dir")
    export_cmd.add_argument("--source", default=str(DEFAULT_SOURCE))
    export_cmd.add_argument("--layout", default=str(DEFAULT_LAYOUT))

    bundle_cmd = sub.add_parser("bundle", help="Rebuild monolithic file from exported modules")
    bundle_cmd.add_argument("modules_dir")
    bundle_cmd.add_argument("output_path")
    bundle_cmd.add_argument("--source-compare", default=None)

    args = parser.parse_args(argv)

    if args.command == "plan":
        source_path = pathlib.Path(args.source)
        layout_path = pathlib.Path(args.layout)
        source_text = source_path.read_text(encoding="utf-8")
        layout_payload = _load_layout(layout_path)
        slices = compute_slices(source_text, layout_payload)
        manifest = slices_manifest(source_path, layout_path, slices)
        if args.json:
            print(json.dumps(manifest, indent=2, ensure_ascii=False))
        else:
            print("Inspector modularization plan")
            print("- source:", manifest["source"])
            print("- layout:", manifest["layout"])
            print("- modules:", manifest["moduleCount"])
            print("- source sha:", manifest["sourceSHA256"])
            for module in manifest["modules"]:
                print(
                    f"  - {module['index']:02d} {module['name']} "
                    f"[{module['category']}] bytes={module['byteCount']} sha={module['sha256'][:12]}"
                )
        return 0

    if args.command == "export":
        source_path = pathlib.Path(args.source)
        layout_path = pathlib.Path(args.layout)
        manifest = export_modules(source_path, layout_path, pathlib.Path(args.output_dir))
        print(json.dumps({
            "ok": True,
            "moduleCount": manifest["moduleCount"],
            "sourceSHA256": manifest["sourceSHA256"],
            "outputDir": str(pathlib.Path(args.output_dir)),
        }, ensure_ascii=False))
        return 0

    if args.command == "bundle":
        source_compare = pathlib.Path(args.source_compare) if args.source_compare else None
        result = bundle_modules(pathlib.Path(args.modules_dir), pathlib.Path(args.output_path), source_compare)
        print(json.dumps({"ok": True, **result}, ensure_ascii=False))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
