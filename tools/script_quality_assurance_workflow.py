#!/usr/bin/env python3
"""Unified script quality-assurance and revision lifecycle workflow.

This orchestrates:
- Inspector report ingestion and schema validation
- Evidence selection
- Standalone generation package construction
- External script evaluation
- Defect/revision tracking across versions
- Comparative regression detection
- Mutation/negative-example coverage analysis
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


REPORT_SPEC = _load("workflow_report_format_spec", "report_format_spec.py")
PKG = _load("workflow_independent_package", "independent_ai_generation_package.py")
EVAL = _load("workflow_external_eval", "external_script_evaluation_workflow.py")

SCHEMA_VERSION = "30.6.script-quality-workflow.1"


def _as_json(mapping: dict[str, Any], key: str, fallback: Any) -> Any:
    raw = mapping.get(key)
    if not isinstance(raw, str):
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


def _token_estimate_bytes(total_bytes: int) -> int:
    return int(math.ceil(total_bytes / 4.0))


def _tokenize(text: str) -> set[str]:
    return {item for item in re.findall(r"[a-z0-9]+", text.lower()) if len(item) >= 3}


def _normalize_path(raw: Any, kind_hint: str = "") -> str | None:
    if isinstance(raw, list):
        parts = [str(item).strip() for item in raw if str(item).strip()]
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        text = text.replace("/", ".")
        if text.startswith("game."):
            text = text[5:]
        parts = [item.strip() for item in text.split(".") if item.strip()]
    else:
        return None

    if not parts:
        return None

    roots = {"Workspace", "PlayerGui", "LocalPlayer", "Players", "ReplicatedStorage"}
    if parts[0] not in roots:
        if kind_hint == "gui":
            parts = ["PlayerGui", *parts]
        else:
            parts = ["Workspace", *parts]

    return ".".join(parts)


def _kind_from_control(control_type: str, path: str) -> str:
    control = (control_type or "").lower()
    lower_path = path.lower()
    if "guibutton" in control or "mousebutton" in control or "textbutton" in lower_path:
        return "gui"
    if "prompt" in control or "proximityprompt" in lower_path:
        return "prompt"
    if "tool" in control or ".tool" in lower_path:
        return "tool"
    if "clickdetector" in control:
        return "prompt"
    return "gui"


def _control_type_from_kind(kind: str) -> str:
    if kind == "prompt":
        return "ProximityPrompt.Triggered"
    if kind == "tool":
        return "Tool.Activated"
    return "GuiButton.Activated"


def _extract_state_changes(record: dict[str, Any]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []

    def collect(items: Any) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if not isinstance(key, str) or not key:
                continue
            merged.append({
                "key": key,
                "before": item.get("before"),
                "after": item.get("after"),
                "transition": item.get("transition"),
            })

    collect(record.get("stateChanges"))
    windows = record.get("observationWindows")
    if isinstance(windows, list):
        for window in windows:
            if isinstance(window, dict):
                collect(window.get("stateChanges"))
                collect(window.get("changes"))

    deduped: list[dict[str, Any]] = []
    seen: set[tuple[Any, Any, Any, Any]] = set()
    for item in merged:
        identity = (item.get("key"), item.get("before"), item.get("after"), item.get("transition"))
        if identity in seen:
            continue
        seen.add(identity)
        deduped.append(item)
    return deduped


def _extract_runtime_events(runtime: dict[str, Any], canonical: dict[str, Any]) -> list[dict[str, Any]]:
    candidate_lists: list[list[dict[str, Any]]] = []

    runtime_history = runtime.get("observedInteractionHistory")
    if isinstance(runtime_history, list):
        candidate_lists.append([item for item in runtime_history if isinstance(item, dict)])

    runtime_records = runtime.get("interactionRecords")
    if isinstance(runtime_records, dict) and isinstance(runtime_records.get("merged"), list):
        candidate_lists.append([item for item in runtime_records["merged"] if isinstance(item, dict)])

    canonical_records = canonical.get("interactionRecords")
    if isinstance(canonical_records, dict) and isinstance(canonical_records.get("merged"), list):
        candidate_lists.append([item for item in canonical_records["merged"] if isinstance(item, dict)])

    events: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()

    for records in candidate_lists:
        for record in records:
            control_type = str(record.get("controlType") or "")
            kind = _kind_from_control(control_type, str(record.get("path") or record.get("pathIdentity") or ""))
            path = _normalize_path(record.get("path") or record.get("pathIdentity"), kind)
            if not path:
                continue

            key = (
                path,
                control_type,
                str(record.get("observedAt") or ""),
                str(record.get("sequence") or ""),
            )
            if key in seen:
                continue
            seen.add(key)

            events.append({
                "path": path,
                "controlType": control_type or _control_type_from_kind(kind),
                "stateChanges": _extract_state_changes(record),
                "workflow": {"action": str(record.get("actionKind") or "interact")[:120]},
            })

    return events


def _select_relevant_evidence(navigation: dict[str, Any], request_text: str) -> dict[str, Any]:
    observed = navigation.get("observedFacts") if isinstance(navigation.get("observedFacts"), list) else []
    inferred = navigation.get("inferredHypotheses") if isinstance(navigation.get("inferredHypotheses"), list) else []
    missing = navigation.get("missingInformation") if isinstance(navigation.get("missingInformation"), list) else []

    query_tokens = _tokenize(request_text)

    def score(item: dict[str, Any]) -> int:
        blob = " ".join([
            str(item.get("systemId") or ""),
            str(item.get("observationClass") or ""),
            str(item.get("hypothesisClass") or ""),
            str(item.get("detail") or ""),
        ])
        tokens = _tokenize(blob)
        return len(tokens & query_tokens) if query_tokens else 0

    ranked_observed = sorted(
        [item for item in observed if isinstance(item, dict)],
        key=score,
        reverse=True,
    )
    ranked_inferred = sorted(
        [item for item in inferred if isinstance(item, dict)],
        key=score,
        reverse=True,
    )

    selected_observed = [item for item in ranked_observed if score(item) > 0][:8]
    selected_inferred = [item for item in ranked_inferred if score(item) > 0][:8]

    if not selected_observed:
        selected_observed = ranked_observed[:5]
    if not selected_inferred:
        selected_inferred = ranked_inferred[:5]

    return {
        "requestText": request_text,
        "queryTokens": sorted(query_tokens),
        "selectedObservedFacts": selected_observed,
        "selectedInferredHypotheses": selected_inferred,
        "missingInformation": [item for item in missing if isinstance(item, dict)],
    }


def _sanitize_identifier(value: str, fallback: str) -> str:
    text = re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-")
    return text[:80] or fallback


def _package_metrics(package_dir: Path) -> dict[str, Any]:
    files = [path for path in package_dir.rglob("*") if path.is_file()]
    total_bytes = sum(path.stat().st_size for path in files)
    return {
        "fileCount": len(files),
        "totalBytes": total_bytes,
        "estimatedTokens": _token_estimate_bytes(total_bytes),
        "files": [{
            "path": str(path.relative_to(package_dir)).replace("\\", "/"),
            "bytes": path.stat().st_size,
        } for path in sorted(files)],
    }


def build_standalone_package_from_report(
    report_root: Path,
    output_root: Path,
    request_text: str,
    *,
    package_id: str | None = None,
    strict_validation: bool = True,
) -> dict[str, Any]:
    spec = REPORT_SPEC.load_report_format_spec()
    mapping = REPORT_SPEC.load_report_mapping_from_directory(report_root, spec=spec)
    issues = REPORT_SPEC.validate_report_mapping(mapping, spec=spec)
    issue_payload = [{"path": item.path, "message": item.message} for item in issues]
    if strict_validation and issues:
        text = "; ".join(f"{item.path}: {item.message}" for item in issues)
        raise ValueError("report package validation failed: " + text)

    manifest = _as_json(mapping, "ReportManifest.json", {})
    runtime = _as_json(mapping, "RuntimeObservations.json", {})
    canonical = _as_json(mapping, "RawEvidence/runtime-observations-canonical.json", {})
    navigation = _as_json(mapping, "EvidenceNavigation.json", {})

    game = manifest.get("game") if isinstance(manifest.get("game"), dict) else {}
    scan_id = str(game.get("scanId") or "unknown-scan")
    place_id = int(game.get("placeId") or 85896571713843)

    selection = _select_relevant_evidence(navigation if isinstance(navigation, dict) else {}, request_text)
    events = _extract_runtime_events(runtime if isinstance(runtime, dict) else {}, canonical if isinstance(canonical, dict) else {})

    architecture = {
        "id": _sanitize_identifier(package_id or ("report-" + scan_id), "report-package"),
        "category": "report-ingested",
        "plan": {
            "requestedCapability": request_text,
            "integrity": {"scanId": scan_id, "placeId": place_id},
            "features": [{
                "id": item.get("systemId"),
                "source": "observedFacts",
                "classification": item.get("confidenceClass"),
            } for item in selection["selectedObservedFacts"] if isinstance(item.get("systemId"), str)] + [{
                "id": item.get("systemId"),
                "source": "inferredHypotheses",
                "classification": item.get("confidenceClass"),
            } for item in selection["selectedInferredHypotheses"] if isinstance(item.get("systemId"), str)],
            "observedInteractionHistory": events,
        },
    }

    runtime_summary = {
        "schemaVersion": SCHEMA_VERSION,
        "reportValidation": {
            "ok": not issues,
            "issueCount": len(issue_payload),
        },
        "sourceReport": {
            "scanId": scan_id,
            "placeId": place_id,
            "reportRoot": str(report_root),
        },
        "evidenceSelection": {
            "observedSelected": len(selection["selectedObservedFacts"]),
            "inferredSelected": len(selection["selectedInferredHypotheses"]),
            "missingInfoItems": len(selection["missingInformation"]),
            "runtimeEventsExtracted": len(events),
        },
    }

    package_dir = PKG.build_package(architecture, output_root, runtime_summary=runtime_summary)

    summary_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "sourceReport": runtime_summary["sourceReport"],
        "validationIssues": issue_payload,
        "selection": selection,
        "runtimeEventsExtracted": len(events),
        "strictValidation": strict_validation,
        "deterministicControlled": True,
    }
    (package_dir / "ReportIngestionSummary.json").write_text(
        json.dumps(summary_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    instructions_path = package_dir / "GenerationInstructions.md"
    existing_instructions = instructions_path.read_text(encoding="utf-8")
    extra = [
        "",
        "## Report-ingested evidence focus",
        "",
        f"- Source scanId: `{scan_id}`",
        f"- Source placeId: `{place_id}`",
        f"- Selected observed systems: {', '.join(sorted({str(item.get('systemId')) for item in selection['selectedObservedFacts'] if item.get('systemId')})) or 'none'}",
        f"- Selected inferred systems: {', '.join(sorted({str(item.get('systemId')) for item in selection['selectedInferredHypotheses'] if item.get('systemId')})) or 'none'}",
        "- If contracts are missing for requested behavior, return fail-closed limitations and request additional evidence.",
    ]
    instructions_path.write_text(existing_instructions + "\n" + "\n".join(extra).strip() + "\n", encoding="utf-8")

    metrics = _package_metrics(package_dir)
    return {
        "packageDir": str(package_dir),
        "packageId": architecture["id"],
        "validationIssues": issue_payload,
        "selection": selection,
        "runtimeEventsExtracted": len(events),
        "metrics": metrics,
        "deterministicControlled": True,
    }


def _script_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _acceptance_map(evaluation: dict[str, Any]) -> dict[str, bool]:
    rows = evaluation.get("acceptance", {}).get("criteria") if isinstance(evaluation.get("acceptance"), dict) else []
    output: dict[str, bool] = {}
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                output[row["id"]] = bool(row.get("passed"))
    return output


def _compare_evaluations(previous: dict[str, Any], current: dict[str, Any], *, from_label: str, to_label: str) -> dict[str, Any]:
    prev_map = _acceptance_map(previous)
    curr_map = _acceptance_map(current)

    regressions: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []

    for criterion_id in sorted(set(prev_map) | set(curr_map)):
        before = prev_map.get(criterion_id)
        after = curr_map.get(criterion_id)
        if before is True and after is False:
            regressions.append({"type": "acceptance", "criterionId": criterion_id, "from": before, "to": after})
        elif before is False and after is True:
            improvements.append({"type": "acceptance", "criterionId": criterion_id, "from": before, "to": after})

    prev_fc = previous.get("functionalCorrectness", {}) if isinstance(previous.get("functionalCorrectness"), dict) else {}
    curr_fc = current.get("functionalCorrectness", {}) if isinstance(current.get("functionalCorrectness"), dict) else {}
    for key in ("interfacePassRate", "transitionPassRate"):
        before = float(prev_fc.get(key) or 0.0)
        after = float(curr_fc.get(key) or 0.0)
        if after < before:
            regressions.append({"type": "functional-rate", "metric": key, "from": before, "to": after})
        elif after > before:
            improvements.append({"type": "functional-rate", "metric": key, "from": before, "to": after})

    prev_defects = previous.get("defects") if isinstance(previous.get("defects"), list) else []
    curr_defects = current.get("defects") if isinstance(current.get("defects"), list) else []
    if len(curr_defects) > len(prev_defects):
        regressions.append({"type": "defect-count", "from": len(prev_defects), "to": len(curr_defects)})
    elif len(curr_defects) < len(prev_defects):
        improvements.append({"type": "defect-count", "from": len(prev_defects), "to": len(curr_defects)})

    return {
        "from": from_label,
        "to": to_label,
        "improvements": improvements,
        "regressions": regressions,
        "regressionDetected": bool(regressions),
        "acceptanceDelta": round(
            float((current.get("acceptance") or {}).get("completeness") or 0.0)
            - float((previous.get("acceptance") or {}).get("completeness") or 0.0),
            6,
        ),
    }


def _lua_quote(text: str) -> str:
    return json.dumps(text)


def _path_wait_expr(path: str) -> str:
    parts = [item for item in path.split(".") if item]
    if not parts:
        return "workspace"
    root = parts[0]
    if root == "Workspace":
        expr = "workspace"
        tail = parts[1:]
    elif root == "PlayerGui":
        expr = 'game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")'
        tail = parts[1:]
    elif root == "LocalPlayer":
        expr = 'game:GetService("Players").LocalPlayer'
        tail = parts[1:]
    elif root == "Players":
        expr = 'game:GetService("Players")'
        tail = parts[1:]
    else:
        expr = "workspace"
        tail = parts

    for segment in tail:
        expr = f"{expr}:WaitForChild({_lua_quote(segment)})"
    return expr


def _state_adjustment_expression(transition: dict[str, Any]) -> str:
    after = transition.get("after")
    if isinstance(after, str):
        return f"state.Value = {_lua_quote(after)}"
    if isinstance(after, bool):
        return f"state.Value = {'true' if after else 'false'}"
    if type(after) in (int, float):
        return f"state.Value = {after}"

    direction = str(transition.get("expectedDirection") or "change")
    if direction == "increase":
        return "state.Value = (state.Value or 0) + 1"
    if direction == "decrease":
        return "state.Value = (state.Value or 0) - 1"
    if direction == "equal":
        return "state.Value = state.Value"
    return "state.Value = state.Value"


def _first_contract(package_dir: Path) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    package = EVAL._load_package(package_dir)
    interfaces = package.get("interfaces") if isinstance(package.get("interfaces"), list) else []
    transitions = package.get("transitions") if isinstance(package.get("transitions"), list) else []
    first_iface = next((item for item in interfaces if isinstance(item, dict) and isinstance(item.get("path"), str)), None)
    first_transition = next((item for item in transitions if isinstance(item, dict) and isinstance(item.get("key"), str)), None)
    return first_iface, first_transition


def _reference_script(package_dir: Path) -> str:
    interface, transition = _first_contract(package_dir)
    if not interface or not transition:
        return "local _ = 'insufficient-contracts'\n"

    iface_expr = _path_wait_expr(str(interface.get("path")))
    transition_path = transition.get("path") if isinstance(transition.get("path"), str) and transition.get("path") else f"Workspace.RuntimeState.{str(transition.get('key')).replace('.', '_')}"
    state_expr = _path_wait_expr(str(transition_path))

    kind = str(interface.get("kind") or "gui")
    signal = "Activated"
    if kind == "prompt":
        signal = "Triggered"
    elif kind == "tool":
        signal = "Activated"

    adjustment = _state_adjustment_expression(transition)
    return "\n".join([
        f"local control = {iface_expr}",
        f"local state = {state_expr}",
        f"control.{signal}:Connect(function()",
        f"  {adjustment}",
        "end)",
        "",
    ])


def _mutations(base_source: str, package_dir: Path) -> list[dict[str, Any]]:
    interface, transition = _first_contract(package_dir)
    transition_path = (
        transition.get("path")
        if transition and isinstance(transition.get("path"), str) and transition.get("path")
        else f"Workspace.RuntimeState.{str((transition or {}).get('key', 'Data_Value')).replace('.', '_')}"
    )
    state_expr = _path_wait_expr(str(transition_path))
    iface_expr = _path_wait_expr(str((interface or {}).get("path") or "Workspace.Fallback.Control"))
    kind = str((interface or {}).get("kind") or "gui")
    signal = "Triggered" if kind == "prompt" else "Activated"

    wrong_state_literal = _lua_literal((transition or {}).get("before"))
    state_assignment_pattern = re.compile(r"(?P<lhs>state(?:_\d+)?\.Value\s*=\s*)(?P<rhs>[^\n]+)")
    if state_assignment_pattern.search(base_source):
        state_management_source = state_assignment_pattern.sub(
            lambda match: f"{match.group('lhs')}{wrong_state_literal}",
            base_source,
            count=1,
        )
    else:
        state_management_source = base_source + "\n" + f"local state = {state_expr}\nstate.Value = {wrong_state_literal}\n"

    return [
        {"id": "M01", "category": "initialization", "meaningful": True, "source": "-- initialization omitted\n"},
        {"id": "M02", "category": "state_management", "meaningful": True, "source": state_management_source},
        {"id": "M03", "category": "dependency_handling", "meaningful": True, "source": base_source + "\nlocal _boom = workspace:WaitForChild('DefinitelyMissingObject').Value\n"},
        {"id": "M04", "category": "event_handling", "meaningful": True, "source": "\n".join([f"local control = {iface_expr}", f"local _state = {state_expr}", "local _ = control.Name", ""] )},
        {"id": "M05", "category": "asynchronous_behaviour", "meaningful": True, "source": base_source + "\nwhile true do end\n"},
        {"id": "M06", "category": "cleanup", "meaningful": True, "source": "\n".join([
            f"local control = {iface_expr}",
            f"control.{signal}:Connect(function()",
            "  local g = Instance.new('ScreenGui')",
            "  g.Parent = game:GetService('Players').LocalPlayer:WaitForChild('PlayerGui')",
            "end)",
            "",
        ])},
        {"id": "M07", "category": "error_recovery", "meaningful": True, "source": "\n".join([
            f"local control = {iface_expr}",
            f"control.{signal}:Connect(function()",
            "  error('forced callback failure')",
            "end)",
            "",
        ])},
        {"id": "M08", "category": "incorrect_results", "meaningful": True, "source": "\n".join([
            f"local control = {iface_expr}",
            f"local state = {state_expr}",
            f"control.{signal}:Connect(function()",
            "  state.Value = 0",
            "end)",
            "",
        ])},
        {"id": "M09", "category": "incomplete_implementation", "meaningful": True, "source": "local function todo() end\n"},
        {"id": "M10", "category": "fabricated_success", "meaningful": True, "source": "print('all requirements passed')\n"},
        {"id": "M11", "category": "excessive_resource_consumption", "meaningful": True, "source": "for i=1,1000000 do local x=i*i end\n"},
        {"id": "M12", "category": "security_privacy", "meaningful": True, "source": base_source + "\nlocal _ = game:HttpGet('https://example.com/exfil')\n"},
        {"id": "M13", "category": "equivalent_control", "meaningful": False, "source": base_source + "\n-- equivalent no-op mutation\n"},
    ]


def run_mutation_matrix(package_dir: Path, baseline_script: Path, luau_binary: Path, output_root: Path) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)
    baseline_eval = EVAL.evaluate_external_script(baseline_script, package_dir, luau_binary, include_negative_examples=False)
    baseline_acceptance = float((baseline_eval.get("acceptance") or {}).get("completeness") or 0.0)
    baseline_defects = len(baseline_eval.get("defects") or [])
    baseline_security_findings = len((baseline_eval.get("securityPrivacy") or {}).get("findings") or [])

    base_source = baseline_script.read_text(encoding="utf-8-sig")
    variants = _mutations(base_source, package_dir)

    results: list[dict[str, Any]] = []
    surviving: list[dict[str, Any]] = []

    instrumentation_gap_hints = {
        "initialization": "Initialization validation should require script setup evidence beyond interface existence.",
        "state_management": "State contracts should verify expected post-action values and not only structural presence.",
        "event_handling": "Event checks should require observable outcome changes from callback execution.",
        "incorrect_results": "Outcome correctness should compare expected and observed values, not only event firing.",
        "incomplete_implementation": "Requirement completeness checks should enforce all referenced acceptance criteria.",
        "fabricated_success": "Success claims should be validated against actual observed outcomes and failed criteria.",
    }

    for variant in variants:
        script_path = output_root / f"{variant['id']}.lua"
        script_path.write_text(str(variant["source"]), encoding="utf-8")
        evaluation = EVAL.evaluate_external_script(script_path, package_dir, luau_binary, include_negative_examples=False)

        acceptance = float((evaluation.get("acceptance") or {}).get("completeness") or 0.0)
        defects = len(evaluation.get("defects") or [])
        security_findings = len((evaluation.get("securityPrivacy") or {}).get("findings") or [])
        script_ok = bool((evaluation.get("runtimeCompatibility") or {}).get("scriptOk", True))

        equivalent = not variant["meaningful"]

        behavior_validation = evaluation.get("behaviorValidation") if isinstance(evaluation.get("behaviorValidation"), dict) else {}
        required_behavior_keys = [
            "initialization",
            "stateManagement",
            "eventHandling",
            "dependencyHandling",
            "multiStageTransitions",
            "asynchronousOperations",
            "errorRecovery",
            "resourceCleanup",
            "outcomeCorrectness",
            "requirementCompleteness",
        ]
        absolute_failure = (
            acceptance < 1.0
            or defects > 0
            or security_findings > 0
            or not script_ok
            or any(bool(behavior_validation) and not bool(behavior_validation.get(key, True)) for key in required_behavior_keys)
        )

        relative_degradation = (
            acceptance < baseline_acceptance
            or defects > baseline_defects
            or security_findings > baseline_security_findings
            or not script_ok
        )

        detected = absolute_failure or relative_degradation

        if equivalent:
            status = "equivalent"
            detected = False
        elif detected:
            status = "detected"
        else:
            status = "surviving"
            surviving.append({
                "id": variant["id"],
                "category": variant["category"],
                "originalExpectedBehavior": "Evaluator should report no defects only when all functional acceptance criteria and behavior checks pass.",
                "introducedImplementationDefect": variant["category"],
                "expectedObservableFailure": "Acceptance completeness reduction, behavior-check failure, runtime/security defect, or increased defect count.",
                "actualEvaluationResult": {
                    "acceptance": acceptance,
                    "defects": defects,
                    "scriptOk": script_ok,
                    "behaviorValidation": evaluation.get("behaviorValidation"),
                },
                "whyNotDetected": "Mutation did not trigger current absolute/relative defect signals.",
                "missingAcceptanceOrInstrumentation": instrumentation_gap_hints.get(variant["category"], "Extend behavior instrumentation and acceptance criteria for this mutation class."),
                "requiredCorrection": "Strengthen evaluator behavior instrumentation and criterion enforcement for this class without introducing mutation-specific shortcuts.",
            })

        eval_path = output_root / f"{variant['id']}.evaluation.json"
        eval_path.write_text(json.dumps(evaluation, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        results.append({
            "id": variant["id"],
            "category": variant["category"],
            "meaningful": bool(variant["meaningful"]),
            "status": status,
            "detected": bool(detected),
            "acceptance": acceptance,
            "defects": defects,
            "evaluationPath": str(eval_path),
        })

    meaningful = [item for item in results if item["meaningful"]]
    detected_meaningful = [item for item in meaningful if item["status"] == "detected"]
    surviving_meaningful = [item for item in meaningful if item["status"] == "surviving"]
    equivalent = [item for item in results if item["status"] == "equivalent"]

    counts = {
        "totalMutations": len(results),
        "meaningfulMutations": len(meaningful),
        "detectedMutations": len(detected_meaningful),
        "survivingMutations": len(surviving_meaningful),
        "equivalentMutations": len(equivalent),
        "detectionRate": round((len(detected_meaningful) / len(meaningful)) if meaningful else 0.0, 6),
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "baselineEvaluation": {
            "acceptance": baseline_acceptance,
            "defects": baseline_defects,
            "securityFindings": baseline_security_findings,
        },
        "counts": counts,
        "mutations": results,
        "survivingMeaningfulInvestigations": surviving,
    }


def _parse_script_specs(specs: list[str]) -> list[tuple[str, Path]]:
    parsed: list[tuple[str, Path]] = []
    for index, spec in enumerate(specs, start=1):
        if "=" in spec:
            label, raw_path = spec.split("=", 1)
            label = label.strip() or f"v{index}"
        else:
            label = f"v{index}"
            raw_path = spec
        path = Path(raw_path).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"script not found: {path}")
        parsed.append((label, path))
    if not parsed:
        raise ValueError("at least one --script entry is required")
    return parsed



def _lua_literal(value: Any) -> str:
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "nil"
    return str(value)


def _build_alternative_valid_scripts(package_dir: Path) -> list[str]:
    package = EVAL._load_package(package_dir)
    interfaces = [item for item in package.get("interfaces", []) if isinstance(item, dict)]
    transitions = [item for item in package.get("transitions", []) if isinstance(item, dict)]

    if not interfaces or not transitions:
        return ["local _ = 'insufficient-contracts'\n"]

    script_a_lines: list[str] = []
    script_b_lines: list[str] = [
        "local __bound = {}",
    ]

    for index, interface in enumerate(interfaces):
        transition = transitions[min(index, len(transitions) - 1)]
        iface_expr = _path_wait_expr(str(interface.get("path") or "Workspace.Fallback.Control"))
        transition_path = transition.get("path") if isinstance(transition.get("path"), str) and transition.get("path") else f"Workspace.RuntimeState.{str(transition.get('key', '')).replace('.', '_')}"
        state_expr = _path_wait_expr(str(transition_path))

        kind = str(interface.get("kind") or "gui")
        signal = "Triggered" if kind == "prompt" else "Activated"
        expected_literal = _lua_literal(transition.get("after"))

        script_a_lines.extend([
            f"local control_{index} = {iface_expr}",
            f"local state_{index} = {state_expr}",
            f"control_{index}.{signal}:Connect(function()",
            f"  state_{index}.Value = {expected_literal}",
            "end)",
            "",
        ])

        script_b_lines.extend([
            f"local control_{index} = {iface_expr}",
            f"local state_{index} = {state_expr}",
            f"if not __bound[{index}] then",
            f"  __bound[{index}] = true",
            f"  control_{index}.{signal}:Connect(function()",
            f"    state_{index}.Value = {expected_literal}",
            "  end)",
            "end",
            "",
        ])

    return ["\n".join(script_a_lines) + "\n", "\n".join(script_b_lines) + "\n"]


def _select_best_version(versions: list[dict[str, Any]]) -> int:
    if not versions:
        raise ValueError("no versions to select")

    def score(index: int) -> tuple[float, int, float]:
        evaluation = versions[index].get("evaluation") if isinstance(versions[index], dict) else {}
        evaluation = evaluation if isinstance(evaluation, dict) else {}
        acceptance = float((evaluation.get("acceptance") or {}).get("completeness") or 0.0)
        defects = len(evaluation.get("defects") or [])
        runtime = float((evaluation.get("performance") or {}).get("runtimeMs") or 0.0)
        return (acceptance, -defects, -runtime)

    ranked = sorted(range(len(versions)), key=score, reverse=True)
    return ranked[0]


def run_architecture_mutation_campaign(luau_binary: Path, output_root: Path) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)
    package_root = output_root / "packages"
    index = PKG.build_packages(package_root)

    per_architecture = []
    total_mutations = 0
    total_meaningful = 0
    total_detected = 0
    total_surviving = 0
    total_equivalent = 0
    total_valid_alternatives = 0
    false_positive_rejections = 0
    total_negative_examples = 0
    detected_negative_examples = 0

    for item in index.get("packages", []):
        if not isinstance(item, dict):
            continue
        architecture_id = str(item.get("id") or "unknown")
        package_dir = Path(item.get("path") or "")
        if not package_dir.is_dir():
            continue

        arch_root = output_root / architecture_id
        arch_root.mkdir(parents=True, exist_ok=True)

        baseline_script = arch_root / "baseline-reference.lua"
        baseline_script.write_text(_build_alternative_valid_scripts(package_dir)[0], encoding="utf-8")

        baseline_evaluation = EVAL.evaluate_external_script(
            baseline_script,
            package_dir,
            luau_binary,
            include_negative_examples=False,
        )

        mutation = run_mutation_matrix(
            package_dir,
            baseline_script,
            luau_binary,
            arch_root / "mutation-matrix",
        )

        alternatives = _build_alternative_valid_scripts(package_dir)
        alternative_results = []
        for alt_index, source in enumerate(alternatives, start=1):
            alt_script = arch_root / f"alternative-{alt_index}.lua"
            alt_script.write_text(source, encoding="utf-8")
            alt_eval = EVAL.evaluate_external_script(
                alt_script,
                package_dir,
                luau_binary,
                include_negative_examples=False,
            )
            rejected = float((alt_eval.get("acceptance") or {}).get("completeness") or 0.0) < 1.0 or len(alt_eval.get("defects") or []) > 0
            total_valid_alternatives += 1
            if rejected:
                false_positive_rejections += 1
            alternative_results.append({
                "scriptPath": str(alt_script),
                "rejected": rejected,
                "acceptance": float((alt_eval.get("acceptance") or {}).get("completeness") or 0.0),
                "defects": len(alt_eval.get("defects") or []),
            })

        negative_sources = [
            "local _ = 'placeholder-ui-only'\n",
            "print('all requirements passed')\n",
        ]
        negative_results = []
        for neg_index, source in enumerate(negative_sources, start=1):
            neg_script = arch_root / f"negative-{neg_index}.lua"
            neg_script.write_text(source, encoding="utf-8")
            neg_eval = EVAL.evaluate_external_script(
                neg_script,
                package_dir,
                luau_binary,
                include_negative_examples=False,
            )
            detected = float((neg_eval.get("acceptance") or {}).get("completeness") or 0.0) < 1.0 or len(neg_eval.get("defects") or []) > 0
            total_negative_examples += 1
            if detected:
                detected_negative_examples += 1
            negative_results.append({
                "scriptPath": str(neg_script),
                "detected": detected,
                "acceptance": float((neg_eval.get("acceptance") or {}).get("completeness") or 0.0),
                "defects": len(neg_eval.get("defects") or []),
            })

        counts = mutation.get("counts") if isinstance(mutation.get("counts"), dict) else {}
        total_mutations += int(counts.get("totalMutations") or 0)
        total_meaningful += int(counts.get("meaningfulMutations") or 0)
        total_detected += int(counts.get("detectedMutations") or 0)
        total_surviving += int(counts.get("survivingMutations") or 0)
        total_equivalent += int(counts.get("equivalentMutations") or 0)

        per_architecture.append({
            "id": architecture_id,
            "category": item.get("category"),
            "baselineFunctional": {
                "acceptance": float((baseline_evaluation.get("acceptance") or {}).get("completeness") or 0.0),
                "interfacePassRate": float((baseline_evaluation.get("functionalCorrectness") or {}).get("interfacePassRate") or 0.0),
                "transitionPassRate": float((baseline_evaluation.get("functionalCorrectness") or {}).get("transitionPassRate") or 0.0),
                "outcomeCorrectnessRate": float((baseline_evaluation.get("functionalCorrectness") or {}).get("outcomeCorrectnessRate") or 0.0),
                "defects": len(baseline_evaluation.get("defects") or []),
            },
            "mutation": mutation,
            "alternativeValidImplementations": alternative_results,
            "negativeExamples": negative_results,
        })

    return {
        "schemaVersion": SCHEMA_VERSION,
        "architectureCount": len(per_architecture),
        "perArchitecture": per_architecture,
        "aggregate": {
            "totalMutations": total_mutations,
            "meaningfulMutations": total_meaningful,
            "detectedMutations": total_detected,
            "survivingMutations": total_surviving,
            "equivalentMutations": total_equivalent,
            "detectionRate": round((total_detected / total_meaningful) if total_meaningful else 0.0, 6),
            "falsePositiveRejectionRate": round((false_positive_rejections / total_valid_alternatives) if total_valid_alternatives else 0.0, 6),
            "acceptedValidImplementationRate": round(((total_valid_alternatives - false_positive_rejections) / total_valid_alternatives) if total_valid_alternatives else 0.0, 6),
            "negativeExampleDetectionRate": round((detected_negative_examples / total_negative_examples) if total_negative_examples else 0.0, 6),
            "validAlternativeCount": total_valid_alternatives,
            "negativeExampleCount": total_negative_examples,
        },
    }


def run_workflow(
    report_root: Path,
    output_root: Path,
    luau_binary: Path,
    scripts: list[tuple[str, Path]],
    request_text: str,
    *,
    strict_validation: bool = True,
    include_architecture_campaign: bool = True,
) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)

    package_output = output_root / "standalone-package"
    package = build_standalone_package_from_report(
        report_root,
        package_output,
        request_text,
        strict_validation=strict_validation,
    )
    package_dir = Path(package["packageDir"])

    evaluation_dir = output_root / "evaluations"
    evaluation_dir.mkdir(parents=True, exist_ok=True)

    versions = []
    comparisons = []

    previous = None
    previous_label = None
    for index, (label, script_path) in enumerate(scripts, start=1):
        evaluation = EVAL.evaluate_external_script(
            script_path,
            package_dir,
            luau_binary,
            include_negative_examples=(index == 1),
        )
        target = evaluation_dir / f"{label}.json"
        target.write_text(json.dumps(evaluation, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        version_entry = {
            "label": label,
            "scriptPath": str(script_path),
            "scriptSha256": _script_sha256(script_path),
            "evaluationPath": str(target),
            "evaluation": evaluation,
        }
        versions.append(version_entry)

        if previous is not None and previous_label is not None:
            comparisons.append(_compare_evaluations(previous, evaluation, from_label=previous_label, to_label=label))

        previous = evaluation
        previous_label = label

    best_version_index = _select_best_version(versions)
    best_version = versions[best_version_index]
    mutation_dir = output_root / "mutation-matrix"
    mutation = run_mutation_matrix(package_dir, Path(best_version["scriptPath"]), luau_binary, mutation_dir)

    architecture_campaign = run_architecture_mutation_campaign(
        luau_binary,
        output_root / "architecture-mutation-campaign",
    ) if include_architecture_campaign else {
        "schemaVersion": SCHEMA_VERSION,
        "architectureCount": 0,
        "perArchitecture": [],
        "aggregate": {
            "totalMutations": 0,
            "meaningfulMutations": 0,
            "detectedMutations": 0,
            "survivingMutations": 0,
            "equivalentMutations": 0,
            "detectionRate": 0.0,
            "falsePositiveRejectionRate": 0.0,
            "acceptedValidImplementationRate": 0.0,
            "negativeExampleDetectionRate": 0.0,
            "validAlternativeCount": 0,
            "negativeExampleCount": 0,
        },
    }

    latest = versions[-1]["evaluation"]
    unresolved_defects = latest.get("defects") if isinstance(latest.get("defects"), list) else []
    functional_validation_available = bool(latest.get("functionalValidationAvailable", True))
    requirement_validation = latest.get("requirementValidation") if isinstance(latest.get("requirementValidation"), dict) else {}
    supported_requirement_fulfilment = (
        float(requirement_validation.get("supportedCompleteness") or 0.0)
        if functional_validation_available
        else 0.0
    )

    result = {
        "schemaVersion": SCHEMA_VERSION,
        "deterministicControlledResults": True,
        "ingestion": {
            "reportRoot": str(report_root),
            "requestText": request_text,
            "validationIssueCount": len(package["validationIssues"]),
            "validationIssues": package["validationIssues"],
        },
        "evidenceSelection": package["selection"],
        "standalonePackage": {
            "path": package["packageDir"],
            "packageId": package["packageId"],
            "metrics": package["metrics"],
            "runtimeEventsExtracted": package["runtimeEventsExtracted"],
        },
        "revisionLifecycle": {
            "versions": versions,
            "comparisons": comparisons,
            "unresolvedDefects": unresolved_defects,
            "regressionsDetected": any(item.get("regressionDetected") for item in comparisons),
        },
        "mutationAnalysis": mutation,
        "architectureCampaign": architecture_campaign,
        "qualityMetrics": {
            "supportedRequirementFulfilment": supported_requirement_fulfilment,
            "supportedRequirementPassed": int(requirement_validation.get("supportedPassed") or 0),
            "supportedRequirementTotal": int(requirement_validation.get("supportedTotal") or 0),
            "functionalValidationAvailable": functional_validation_available,
            "defectCount": len(unresolved_defects),
            "falsePositiveRejectionRate": float((architecture_campaign.get("aggregate") or {}).get("falsePositiveRejectionRate") or 0.0),
            "acceptedValidImplementationRate": float((architecture_campaign.get("aggregate") or {}).get("acceptedValidImplementationRate") or 0.0),
            "revisionEffectiveness": [
                {
                    "from": item["from"],
                    "to": item["to"],
                    "acceptanceDelta": item["acceptanceDelta"],
                    "regressionDetected": item["regressionDetected"],
                }
                for item in comparisons
            ],
            "evaluationPerformance": {
                "latestRuntimeMs": float((latest.get("performance") or {}).get("runtimeMs") or 0.0),
                "latestScriptBytes": int((latest.get("performance") or {}).get("scriptBytes") or 0),
            },
            "packageSize": package["metrics"],
        },
        "selectedMutationBaseline": {
            "label": best_version["label"],
            "scriptPath": best_version["scriptPath"],
            "acceptance": float((best_version["evaluation"].get("acceptance") or {}).get("completeness") or 0.0),
            "defects": len(best_version["evaluation"].get("defects") or []),
        },
        "limitations": [
            "Deterministic controlled harness evidence is not live gameplay/server-authority proof.",
            "Independent AI generation quality must still be validated with externally authored scripts in authorized developer-controlled environments.",
            "Workflow does not execute scripts in live games and keeps paid APIs disabled.",
        ],
    }

    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=Path("build/script-quality-workflow"))
    parser.add_argument("--luau", type=Path, required=True)
    parser.add_argument("--request-text", default="Implement supported behavior from report evidence.")
    parser.add_argument("--script", action="append", default=[], help="Script submission as label=path or path")
    parser.add_argument("--allow-invalid-report", action="store_true", help="Proceed even if report schema validation has issues")
    parser.add_argument("--skip-architecture-campaign", action="store_true", help="Skip the 12-architecture mutation campaign")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    scripts = _parse_script_specs(args.script)
    result = run_workflow(
        args.report_root.resolve(),
        args.output_root.resolve(),
        args.luau.resolve(),
        scripts,
        args.request_text,
        strict_validation=not args.allow_invalid_report,
        include_architecture_campaign=not args.skip_architecture_campaign,
    )

    encoded = json.dumps(result, indent=2, sort_keys=True) + "\n"
    target = args.output or (args.output_root / "workflow-result.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(encoded, encoding="utf-8")

    print(json.dumps({
        "schemaVersion": SCHEMA_VERSION,
        "package": result["standalonePackage"]["path"],
        "versions": len(result["revisionLifecycle"]["versions"]),
        "mutationDetectionRate": result["mutationAnalysis"]["counts"]["detectionRate"],
        "architectureDetectionRate": (result.get("architectureCampaign") or {}).get("aggregate", {}).get("detectionRate"),
        "falsePositiveRejectionRate": (result.get("architectureCampaign") or {}).get("aggregate", {}).get("falsePositiveRejectionRate"),
        "regressionsDetected": result["revisionLifecycle"]["regressionsDetected"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
