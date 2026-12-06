"""Central report-format schema validation utilities.

This module provides a single validation path for the AI report package
contract documented in docs/report-format-spec-v30.6.68.json.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SPEC_PATH = ROOT / "docs" / "report-format-spec-v30.6.68.json"


@dataclass(frozen=True)
class ReportFormatIssue:
    path: str
    message: str


def load_report_format_spec(path: Path = DEFAULT_SPEC_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _schema_validator(spec: Mapping[str, Any], schema_name: str) -> Draft202012Validator:
    schema_map = spec.get("schemas")
    if not isinstance(schema_map, Mapping) or schema_name not in schema_map:
        raise ValueError(f"missing schema entry: {schema_name}")
    schema = dict(schema_map[schema_name])
    if "$schema" not in schema and isinstance(spec.get("$schema"), str):
        schema["$schema"] = spec["$schema"]
    if "$defs" not in schema and isinstance(spec.get("$defs"), Mapping):
        schema["$defs"] = spec["$defs"]
    return Draft202012Validator(schema)


def _as_json(value: Any, path: str) -> tuple[Any | None, ReportFormatIssue | None]:
    if isinstance(value, (dict, list)):
        return value, None
    if not isinstance(value, str):
        return None, ReportFormatIssue(path=path, message="expected JSON string/object payload")
    try:
        return json.loads(value), None
    except json.JSONDecodeError as exc:
        return None, ReportFormatIssue(path=path, message=f"invalid JSON: {exc}")


def validate_report_mapping(
    report_files: Mapping[str, Any],
    spec: Mapping[str, Any] | None = None,
) -> list[ReportFormatIssue]:
    loaded_spec = dict(spec) if spec is not None else load_report_format_spec()
    package = loaded_spec.get("package") if isinstance(loaded_spec.get("package"), Mapping) else {}
    required_files = package.get("requiredFiles") if isinstance(package.get("requiredFiles"), list) else []
    raw_part_pattern = package.get("rawPartPattern") if isinstance(package.get("rawPartPattern"), str) else None

    issues: list[ReportFormatIssue] = []

    for required in required_files:
        if isinstance(required, str) and required not in report_files:
            issues.append(ReportFormatIssue(path=required, message="missing required file"))

    if raw_part_pattern:
        pattern = re.compile(raw_part_pattern)
        if not any(pattern.fullmatch(name) for name in report_files if isinstance(name, str)):
            issues.append(
                ReportFormatIssue(
                    path="RawEvidence/part-XXXX.json",
                    message=f"missing raw part matching pattern {raw_part_pattern}",
                )
            )

    schema_targets = {
        "RuntimeObservations": "RuntimeObservations.json",
        "CanonicalRuntimeEvidence": "RawEvidence/runtime-observations-canonical.json",
        "ReportManifest": "ReportManifest.json",
    }

    for schema_name, file_name in schema_targets.items():
        if file_name not in report_files:
            continue
        payload, parse_issue = _as_json(report_files[file_name], file_name)
        if parse_issue is not None:
            issues.append(parse_issue)
            continue
        validator = _schema_validator(loaded_spec, schema_name)
        for error in validator.iter_errors(payload):
            relative_path = ".".join(str(part) for part in error.path)
            prefix = f"{file_name}:{relative_path}" if relative_path else file_name
            issues.append(ReportFormatIssue(path=prefix, message=error.message))

    return issues


def assert_valid_report_mapping(
    report_files: Mapping[str, Any],
    spec: Mapping[str, Any] | None = None,
) -> None:
    issues = validate_report_mapping(report_files, spec=spec)
    if not issues:
        return
    raise ValueError("; ".join(f"{issue.path}: {issue.message}" for issue in issues))


def load_report_mapping_from_directory(
    report_root: Path,
    spec: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    loaded_spec = dict(spec) if spec is not None else load_report_format_spec()
    package = loaded_spec.get("package") if isinstance(loaded_spec.get("package"), Mapping) else {}
    required_files = package.get("requiredFiles") if isinstance(package.get("requiredFiles"), list) else []
    raw_part_pattern = package.get("rawPartPattern") if isinstance(package.get("rawPartPattern"), str) else None

    files: dict[str, Any] = {}
    for relative in required_files:
        if isinstance(relative, str):
            target = report_root / relative
            if target.exists():
                files[relative] = target.read_text(encoding="utf-8")

    if raw_part_pattern:
        pattern = re.compile(raw_part_pattern)
        for target in sorted((report_root / "RawEvidence").glob("part-*.json")):
            relative = str(target.relative_to(report_root)).replace("\\", "/")
            if pattern.fullmatch(relative):
                files[relative] = target.read_text(encoding="utf-8")

    return files
