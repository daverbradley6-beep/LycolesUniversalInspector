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


def _encoded_byte_count(value: Any) -> int:
    if isinstance(value, str):
        return len(value.encode("utf-8"))
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _collect_raw_parts(report_files: Mapping[str, Any], pattern: re.Pattern[str]) -> list[tuple[str, int]]:
    parts: list[tuple[str, int]] = []
    for name in report_files:
        if not isinstance(name, str) or not pattern.fullmatch(name):
            continue
        match = re.search(r"part-(\d{4})\.json$", name)
        index = int(match.group(1)) if match else 0
        parts.append((name, index))
    parts.sort(key=lambda item: item[1])
    return parts


def _validate_schema_targets(
    report_files: Mapping[str, Any],
    loaded_spec: Mapping[str, Any],
    issues: list[ReportFormatIssue],
) -> dict[str, Any]:
    schema_targets = {
        "GameplaySystems": "GameplaySystems.json",
        "ObjectInventory": "ObjectInventory.json",
        "RuntimeObservations": "RuntimeObservations.json",
        "CanonicalRuntimeEvidence": "RawEvidence/runtime-observations-canonical.json",
        "CapabilityAssessment": "CapabilityAssessment.json",
        "EvidenceNavigation": "EvidenceNavigation.json",
        "ReportManifest": "ReportManifest.json",
        "RawEvidenceManifest": "RawEvidence/manifest.json",
    }

    parsed: dict[str, Any] = {}
    for schema_name, file_name in schema_targets.items():
        if file_name not in report_files:
            continue
        payload, parse_issue = _as_json(report_files[file_name], file_name)
        if parse_issue is not None:
            issues.append(parse_issue)
            continue
        parsed[file_name] = payload

        validator = _schema_validator(loaded_spec, schema_name)
        for error in validator.iter_errors(payload):
            relative_path = ".".join(str(part) for part in error.path)
            prefix = f"{file_name}:{relative_path}" if relative_path else file_name
            issues.append(ReportFormatIssue(path=prefix, message=error.message))
    return parsed


def _validate_raw_part_payloads(
    report_files: Mapping[str, Any],
    raw_parts: list[tuple[str, int]],
    issues: list[ReportFormatIssue],
) -> dict[str, Any]:
    scan_ids: set[str] = set()
    place_ids: set[int] = set()
    part_counts: set[int] = set()

    for file_name, expected_index in raw_parts:
        payload, parse_issue = _as_json(report_files[file_name], file_name)
        if parse_issue is not None:
            issues.append(parse_issue)
            continue
        if not isinstance(payload, dict):
            issues.append(ReportFormatIssue(path=file_name, message="raw part must decode to object"))
            continue

        part_index = payload.get("partIndex")
        if part_index is not None and (type(part_index) is not int or part_index <= 0):
            issues.append(ReportFormatIssue(path=f"{file_name}:partIndex", message="partIndex must be positive integer"))
        elif type(part_index) is int and expected_index > 0 and part_index != expected_index:
            issues.append(
                ReportFormatIssue(
                    path=f"{file_name}:partIndex",
                    message=f"partIndex {part_index} does not match filename index {expected_index}",
                )
            )

        part_count = payload.get("partCount")
        if part_count is not None and (type(part_count) is not int or part_count <= 0):
            issues.append(ReportFormatIssue(path=f"{file_name}:partCount", message="partCount must be positive integer"))
        elif type(part_count) is int:
            part_counts.add(part_count)

        scan_id = payload.get("scanId")
        if isinstance(scan_id, str) and scan_id:
            scan_ids.add(scan_id)

        place_id = payload.get("placeId")
        if type(place_id) is int and place_id > 0:
            place_ids.add(place_id)

    if len(part_counts) > 1:
        issues.append(ReportFormatIssue(path="RawEvidence/part-*.json:partCount", message="inconsistent partCount values"))

    return {
        "scanIds": scan_ids,
        "placeIds": place_ids,
        "partCounts": part_counts,
    }


def _validate_manifest_consistency(
    report_files: Mapping[str, Any],
    parsed: Mapping[str, Any],
    raw_parts: list[tuple[str, int]],
    raw_part_context: Mapping[str, Any],
    issues: list[ReportFormatIssue],
) -> None:
    manifest = parsed.get("ReportManifest.json")
    raw_manifest = parsed.get("RawEvidence/manifest.json")
    if not isinstance(manifest, dict):
        return

    manifest_game = manifest.get("game") if isinstance(manifest.get("game"), dict) else {}
    manifest_scan_id = manifest_game.get("scanId") if isinstance(manifest_game.get("scanId"), str) else None
    manifest_place_id = manifest_game.get("placeId") if type(manifest_game.get("placeId")) is int else None

    if isinstance(raw_manifest, dict):
        raw_scan_id = raw_manifest.get("scanId") if isinstance(raw_manifest.get("scanId"), str) else None
        raw_place_id = raw_manifest.get("placeId") if type(raw_manifest.get("placeId")) is int else None
        if manifest_scan_id and raw_scan_id and manifest_scan_id != raw_scan_id:
            issues.append(ReportFormatIssue(path="RawEvidence/manifest.json:scanId", message="scanId mismatches ReportManifest.game.scanId"))
        if manifest_place_id and raw_place_id and manifest_place_id != raw_place_id:
            issues.append(ReportFormatIssue(path="RawEvidence/manifest.json:placeId", message="placeId mismatches ReportManifest.game.placeId"))

    inspection = manifest.get("inspection") if isinstance(manifest.get("inspection"), dict) else {}
    expected_parts = inspection.get("expectedParts")
    if type(expected_parts) is int and expected_parts > 0:
        if len(raw_parts) != expected_parts:
            issues.append(
                ReportFormatIssue(
                    path="ReportManifest.json:inspection.expectedParts",
                    message=f"expectedParts={expected_parts} but discovered raw parts={len(raw_parts)}",
                )
            )
        if raw_part_context.get("partCounts") and expected_parts not in raw_part_context["partCounts"]:
            issues.append(
                ReportFormatIssue(
                    path="RawEvidence/part-*.json:partCount",
                    message="raw part partCount does not include ReportManifest inspection.expectedParts",
                )
            )

    file_entries = manifest.get("files")
    if not isinstance(file_entries, list):
        return
    by_path: dict[str, dict[str, Any]] = {}
    for index, entry in enumerate(file_entries):
        if not isinstance(entry, dict):
            issues.append(ReportFormatIssue(path=f"ReportManifest.json:files[{index}]", message="file entry must be object"))
            continue
        path = entry.get("path")
        if not isinstance(path, str) or not path:
            issues.append(ReportFormatIssue(path=f"ReportManifest.json:files[{index}].path", message="path must be non-empty string"))
            continue
        by_path[path] = entry

    required_files = [
        "AI_Instructions.md",
        "GameOverview.md",
        "GameplaySystems.json",
        "ObjectInventory.json",
        "RuntimeObservations.json",
        "CapabilityAssessment.json",
        "InspectionLimitations.md",
        "RawEvidence/manifest.json",
        "RawEvidence/runtime-observations-canonical.json",
    ]
    for required in required_files:
        if required not in by_path:
            issues.append(ReportFormatIssue(path="ReportManifest.json:files", message=f"missing manifest file entry for {required}"))

    for path, entry in by_path.items():
        bytes_value = entry.get("bytes")
        if type(bytes_value) is not int or bytes_value < 0:
            issues.append(ReportFormatIssue(path=f"ReportManifest.json:files.{path}.bytes", message="bytes must be non-negative integer"))
            continue
        if path in report_files:
            actual = _encoded_byte_count(report_files[path])
            if abs(actual - bytes_value) > 2:
                issues.append(
                    ReportFormatIssue(
                        path=f"ReportManifest.json:files.{path}.bytes",
                        message=f"declared bytes {bytes_value} differs from actual {actual}",
                    )
                )


def _reference_resolves(reference: str, report_files: Mapping[str, Any]) -> bool:
    if "*" not in reference:
        return reference in report_files
    pattern = re.compile("^" + re.escape(reference).replace("\\*", ".*") + "$")
    for path in report_files:
        if isinstance(path, str) and pattern.fullmatch(path):
            return True
    return False


def _validate_evidence_navigation(
    report_files: Mapping[str, Any],
    parsed: Mapping[str, Any],
    issues: list[ReportFormatIssue],
) -> None:
    navigation = parsed.get("EvidenceNavigation.json")
    if not isinstance(navigation, dict):
        return

    manifest = parsed.get("ReportManifest.json")
    if isinstance(manifest, dict):
        game = manifest.get("game") if isinstance(manifest.get("game"), dict) else {}
        manifest_scan = game.get("scanId") if isinstance(game.get("scanId"), str) else None
        manifest_place = game.get("placeId") if type(game.get("placeId")) is int else None
        identity = navigation.get("identity") if isinstance(navigation.get("identity"), dict) else {}
        nav_scan = identity.get("scanId") if isinstance(identity.get("scanId"), str) else None
        nav_place = identity.get("placeId") if type(identity.get("placeId")) is int else None
        if manifest_scan and nav_scan and manifest_scan != nav_scan:
            issues.append(ReportFormatIssue(path="EvidenceNavigation.json:identity.scanId", message="scanId mismatches ReportManifest.game.scanId"))
        if manifest_place and nav_place and manifest_place != nav_place:
            issues.append(ReportFormatIssue(path="EvidenceNavigation.json:identity.placeId", message="placeId mismatches ReportManifest.game.placeId"))

    refs = navigation.get("fileReferences")
    if isinstance(refs, dict):
        for key, value in refs.items():
            if not isinstance(value, str) or not value:
                continue
            if not _reference_resolves(value, report_files):
                issues.append(
                    ReportFormatIssue(
                        path=f"EvidenceNavigation.json:fileReferences.{key}",
                        message=f"unresolved file reference: {value}",
                    )
                )

    observed_ids: set[str] = set()
    inferred_ids: set[str] = set()

    observed = navigation.get("observedFacts") if isinstance(navigation.get("observedFacts"), list) else []
    for index, item in enumerate(observed):
        if not isinstance(item, dict):
            continue
        system_id = item.get("systemId")
        if isinstance(system_id, str) and system_id:
            observed_ids.add(system_id)
        source_files = item.get("sourceFiles") if isinstance(item.get("sourceFiles"), list) else []
        for ref_index, ref in enumerate(source_files):
            if isinstance(ref, str) and ref and not _reference_resolves(ref, report_files):
                issues.append(
                    ReportFormatIssue(
                        path=f"EvidenceNavigation.json:observedFacts[{index}].sourceFiles[{ref_index}]",
                        message=f"unresolved source file reference: {ref}",
                    )
                )

    inferred = navigation.get("inferredHypotheses") if isinstance(navigation.get("inferredHypotheses"), list) else []
    for index, item in enumerate(inferred):
        if not isinstance(item, dict):
            continue
        system_id = item.get("systemId")
        if isinstance(system_id, str) and system_id:
            inferred_ids.add(system_id)
        source_files = item.get("sourceFiles") if isinstance(item.get("sourceFiles"), list) else []
        for ref_index, ref in enumerate(source_files):
            if isinstance(ref, str) and ref and not _reference_resolves(ref, report_files):
                issues.append(
                    ReportFormatIssue(
                        path=f"EvidenceNavigation.json:inferredHypotheses[{index}].sourceFiles[{ref_index}]",
                        message=f"unresolved source file reference: {ref}",
                    )
                )

    overlap = sorted(observed_ids & inferred_ids)
    if overlap:
        issues.append(
            ReportFormatIssue(
                path="EvidenceNavigation.json",
                message=f"systems cannot be both observed and inferred: {', '.join(overlap)}",
            )
        )



def _validate_size_limits(
    report_files: Mapping[str, Any],
    loaded_spec: Mapping[str, Any],
    raw_parts: list[tuple[str, int]],
    issues: list[ReportFormatIssue],
) -> None:
    package = loaded_spec.get("package") if isinstance(loaded_spec.get("package"), Mapping) else {}
    max_file_bytes = package.get("maxFileBytes") if type(package.get("maxFileBytes")) is int else 8_000_000
    max_package_bytes = package.get("maxPackageBytes") if type(package.get("maxPackageBytes")) is int else 64_000_000
    max_raw_parts = package.get("maxRawParts") if type(package.get("maxRawParts")) is int else 2048

    total = 0
    for name, value in report_files.items():
        if not isinstance(name, str):
            continue
        size = _encoded_byte_count(value)
        total += size
        if size > max_file_bytes:
            issues.append(
                ReportFormatIssue(
                    path=name,
                    message=f"file exceeds max bytes ({size}>{max_file_bytes})",
                )
            )
    if total > max_package_bytes:
        issues.append(
            ReportFormatIssue(
                path="<package>",
                message=f"package exceeds max bytes ({total}>{max_package_bytes})",
            )
        )
    if len(raw_parts) > max_raw_parts:
        issues.append(
            ReportFormatIssue(
                path="RawEvidence/part-*.json",
                message=f"raw part count exceeds max ({len(raw_parts)}>{max_raw_parts})",
            )
        )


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

    raw_parts: list[tuple[str, int]] = []
    if raw_part_pattern:
        pattern = re.compile(raw_part_pattern)
        raw_parts = _collect_raw_parts(report_files, pattern)
        if not raw_parts:
            issues.append(
                ReportFormatIssue(
                    path="RawEvidence/part-XXXX.json",
                    message=f"missing raw part matching pattern {raw_part_pattern}",
                )
            )

    parsed = _validate_schema_targets(report_files, loaded_spec, issues)
    raw_part_context = _validate_raw_part_payloads(report_files, raw_parts, issues)
    _validate_manifest_consistency(report_files, parsed, raw_parts, raw_part_context, issues)
    _validate_evidence_navigation(report_files, parsed, issues)
    _validate_size_limits(report_files, loaded_spec, raw_parts, issues)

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
        raw_root = report_root / "RawEvidence"
        if raw_root.exists():
            for target in sorted(raw_root.glob("part-*.json")):
                relative = str(target.relative_to(report_root)).replace("\\", "/")
                if pattern.fullmatch(relative):
                    files[relative] = target.read_text(encoding="utf-8")

    return files
