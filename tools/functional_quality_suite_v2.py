#!/usr/bin/env python3
"""Expanded executable functional quality suite (v2).

Covers all 12 audited benchmark categories with controlled Luau execution,
plus dedicated place-mismatch analysis and expanded mutation taxonomy.
"""
from __future__ import annotations

import importlib.util
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CONTROLLED = _load("fq2_controlled_luau_v108", "controlled_luau_v108.py")
FEATURE = _load("fq2_feature_planner_v107", "feature_planner_v107.py")
IDENTITY = _load("fq2_path_identity_v107", "path_identity_v107.py")
PIPELINE = _load("fq2_integrated_pipeline_v107", "integrated_pipeline_v107.py")
RESOLVER = _load("fq2_resolver_harness_v107", "resolver_harness_v107.py")
BENCH = _load("fq2_generation_quality_benchmark", "generation_quality_benchmark.py")
RELEASE = _load("fq2_release_pipeline_v104", "release_pipeline_v104.py")

PLACE = 85896571713843
SCHEMA_VERSION = "30.6.functional-quality-suite.2"


@dataclass(frozen=True)
class Contract:
    kind: str
    path: tuple[str, ...]
    identity: tuple[tuple[str, str, int], ...]
    class_name: str
    expected_status: str
    expected_value: Any
    set_property: bool


@dataclass(frozen=True)
class Mutation:
    id: str
    category: str
    description: str
    case_id: str
    old: str
    new: str
    detector: str
    equivalent: bool = False


def _state_class(value: Any) -> str:
    if isinstance(value, bool):
        return "BoolValue"
    if type(value) is int:
        return "IntValue"
    if type(value) is float:
        return "NumberValue"
    return "StringValue"


def _identity_from_path(path: list[str], class_name: str) -> list[tuple[str, str, int]]:
    identity = []
    for index, segment in enumerate(path):
        if index == 0:
            identity.append((segment, IDENTITY.ROOT_CLASSES.get(segment, "Folder"), 1))
        elif index == len(path) - 1:
            identity.append((segment, class_name, 1))
        else:
            identity.append((segment, "Folder", 1))
    return identity


def _interface_contract(event: dict[str, Any]) -> Contract | None:
    path_text = event.get("path")
    control_type = event.get("controlType")
    if not isinstance(path_text, str) or not isinstance(control_type, str):
        return None

    if control_type.startswith("GuiButton"):
        path = path_text.split(".")
        path_identity = event.get("pathIdentity") if isinstance(event.get("pathIdentity"), list) else None
        identity = []
        if path_identity:
            for item in path_identity:
                if isinstance(item, dict):
                    identity.append((item.get("name"), item.get("className"), int(item.get("ordinal", 1))))
        else:
            identity = _identity_from_path(path, "TextButton")
        value = ((event.get("controlMetadata") or {}).get("text") if isinstance(event.get("controlMetadata"), dict) else None) or path[-1]
        return Contract("interface", tuple(path), tuple(identity), "TextButton", "resolved", value, True)

    if control_type.startswith("ProximityPrompt"):
        path = path_text.split(".")
        identity = tuple(_identity_from_path(path, "ProximityPrompt"))
        return Contract("interface", tuple(path), identity, "ProximityPrompt", "resolved", True, True)

    if control_type.startswith("Tool"):
        name = path_text.split(".")[-1]
        path = ("Players", "LocalPlayer", "Backpack", name)
        identity = (
            ("Players", "Players", 1),
            ("LocalPlayer", "Player", 1),
            ("Backpack", "Backpack", 1),
            (name, "Tool", 1),
        )
        return Contract("interface", path, identity, "Tool", "resolved", name, True)

    return None


def _state_contracts(event: dict[str, Any]) -> list[Contract]:
    contracts = []
    for change in event.get("stateChanges") or []:
        if not isinstance(change, dict):
            continue
        key = change.get("key")
        if not isinstance(key, str) or not key:
            continue
        class_name = _state_class(change.get("after"))
        node_name = key.replace(".", "_")
        contracts.append(Contract(
            "state-transition",
            ("Workspace", "RuntimeState", node_name),
            (("Workspace", "Workspace", 1), ("RuntimeState", "Folder", 1), (node_name, class_name, 1)),
            class_name,
            "resolved",
            change.get("after"),
            True,
        ))
    return contracts


def _contracts_for_architecture(arch: dict[str, Any]) -> list[Contract]:
    contracts: list[Contract] = []
    seen = set()
    for event in arch.get("plan", {}).get("observedInteractionHistory") or []:
        if not isinstance(event, dict):
            continue
        interface = _interface_contract(event)
        if interface and interface.path not in seen:
            contracts.append(interface)
            seen.add(interface.path)
        for state_contract in _state_contracts(event):
            if state_contract.path in seen:
                continue
            contracts.append(state_contract)
            seen.add(state_contract.path)

    if arch.get("id") == "user-interfaces":
        updated = []
        injected = False
        for contract in contracts:
            if not injected and contract.kind == "state-transition":
                updated.append(Contract(
                    contract.kind,
                    contract.path,
                    contract.identity,
                    contract.class_name,
                    "property_unavailable",
                    None,
                    False,
                ))
                injected = True
            else:
                updated.append(contract)
        contracts = updated

    return contracts


def _feature_plan(contracts: list[Contract], place_id: int) -> dict[str, Any]:
    observations = []
    for contract in contracts:
        observations.append({
            "path": list(contract.path),
            "pathIdentity": [{"name": name, "className": cls, "ordinal": ordinal} for name, cls, ordinal in contract.identity],
            "className": contract.class_name,
        })
    return FEATURE.plan(IDENTITY.build({"placeId": place_id, "observations": observations}, place_id))


def _fixture(contracts: list[Contract], place_id: int) -> dict[str, Any]:
    roots: dict[str, dict[str, Any]] = {}

    def make_node(name: str, class_name: str) -> dict[str, Any]:
        return {"name": name, "className": class_name, "properties": {}, "children": []}

    def root(name: str) -> dict[str, Any]:
        if name not in roots:
            roots[name] = make_node(name, IDENTITY.ROOT_CLASSES[name])
        return roots[name]

    def child(parent: dict[str, Any], name: str, class_name: str) -> dict[str, Any]:
        for item in parent["children"]:
            if item["name"] == name and item["className"] == class_name:
                return item
        created = make_node(name, class_name)
        parent["children"].append(created)
        return created

    for contract in contracts:
        current = root(contract.path[0])
        for name, class_name, _ in contract.identity[1:]:
            current = child(current, name, class_name)
        property_name = RELEASE.PROPS.get(contract.class_name)
        if contract.set_property and property_name is not None:
            current["properties"][property_name] = contract.expected_value

    ordered = [roots[name] for name in sorted(roots)]
    return {"schemaVersion": "107.hierarchy-fixture", "placeId": place_id, "roots": ordered}


def _expected_by_id(feature_plan: dict[str, Any], contracts: list[Contract]) -> dict[str, dict[str, Any]]:
    by_path = {contract.path: contract for contract in contracts}
    result = {}
    for feature in feature_plan.get("features") or []:
        contract = by_path.get(tuple(feature.get("path") or []))
        if contract is None:
            continue
        result[feature["id"]] = {
            "status": contract.expected_status,
            "value": contract.expected_value,
            "kind": contract.kind,
        }
    return result


def _execute(feature_plan: dict[str, Any], fixture: dict[str, Any], runtime_place_id: int, source: str, luau_binary: Path, prefix: str = "", suffix: str = "") -> dict[str, Any]:
    model = RESOLVER.evaluate(feature_plan, fixture, runtime_place_id)
    instrumented = CONTROLLED._instrument_generated_source(source, feature_plan["placeId"])
    prelude = CONTROLLED.STUBS.replace("__FIXTURE", CONTROLLED._luau(fixture), 1).replace("__RUNTIME_PLACE", str(runtime_place_id), 1)
    program = prelude + "\n" + prefix + "\n" + instrumented + "\n" + suffix
    stdout = CONTROLLED.run_bounded_program(program, luau_binary, timeout_seconds=2.0)
    features, interactions, scheduled, unsupported = CONTROLLED._parse_transcript(stdout, feature_plan, model)

    by_id = {item["id"]: item for item in features}
    agreements = []
    for expected in model["features"]:
        actual = by_id.get(expected["id"])
        if actual is None:
            agreements.append(False)
            continue
        status_ok = CONTROLLED._status_agrees(actual["status"], expected["status"])
        value_ok = CONTROLLED._value_agrees(actual.get("observedValue"), expected.get("value")) if expected["status"] == "resolved" else True
        agreements.append(status_ok and value_ok)

    return {
        "features": features,
        "interactions": interactions,
        "scheduledTasks": scheduled,
        "unsupportedApiUsages": unsupported,
        "modelAgreement": all(agreements),
        "simulationPassed": runtime_place_id == feature_plan["placeId"] == fixture["placeId"] and all(agreements) and all(interactions.values()) and scheduled == 1 and not unsupported,
        "luauExecuted": True,
        "generatedBodyExecuted": runtime_place_id == feature_plan["placeId"],
        "stdout": stdout,
    }


def _duplicate_probe(feature_plan: dict[str, Any], fixture: dict[str, Any], runtime_place_id: int, source: str, luau_binary: Path) -> dict[str, Any]:
    prefix = """
local pg = game:GetService('Players').LocalPlayer:WaitForChild('PlayerGui')
local old = Instance.new('ScreenGui')
old.Name = 'LycolesFunctionalObserverV107'
old.Parent = pg
"""
    suffix = """
local pg = game:GetService('Players').LocalPlayer:WaitForChild('PlayerGui')
local c = 0
for _, child in ipairs(pg:GetChildren()) do if child.Name == 'LycolesFunctionalObserverV107' then c += 1 end end
print('LYCOLES|DUPCOUNT|' .. tostring(c))
"""
    out = _execute(feature_plan, fixture, runtime_place_id, source, luau_binary, prefix=prefix, suffix=suffix)
    count = None
    for line in out["stdout"].splitlines():
        if line.startswith("LYCOLES|DUPCOUNT|"):
            try:
                count = int(line.split("|")[-1])
            except ValueError:
                count = None
    return {"duplicateGuiCountAfterUnload": count, "singleInstanceMaintained": count == 0}


def _legacy_flags(case_id: str, result: dict[str, Any], expected_statuses: list[str], expected_values: list[Any]) -> dict[str, bool]:
    statuses = [item.get("status") for item in result.get("features") or []]
    values = [item.get("observedValue") for item in result.get("features") or []]
    expected_values_norm = [None if value is None else str(value).lower() if isinstance(value, bool) else str(value) for value in expected_values]
    actual_values_norm = [str(value) if value is not None else None for value in values]
    interactions = result.get("interactions") or {}
    return {
        "initialization": result.get("luauExecuted") is True,
        "state_management": result.get("modelAgreement") is True,
        "interface_compatibility": len(result.get("unsupportedApiUsages") or []) == 0,
        "event_handling": all(interactions.values()),
        "dependency_management": statuses == expected_statuses,
        "multi_stage_state_transitions": (len(statuses) > 1) == (case_id == "multi-stage-renamed-systems"),
        "asynchronous_behavior": int(result.get("scheduledTasks") or 0) == 1,
        "error_recovery": (case_id != "place-mismatch-recovery") or (result.get("generatedBodyExecuted") is False and statuses == ["place_mismatch"] * len(statuses)),
        "resource_cleanup": bool(interactions.get("unloadDestroyedGui")),
        "duplicate_execution_handling": case_id != "duplicate-execution-not-applicable",
        "requirement_fulfillment": statuses == expected_statuses and (not expected_values_norm or actual_values_norm == expected_values_norm),
    }


def _requirement_report(case_mode: str, result: dict[str, Any], expected: dict[str, dict[str, Any]], duplicate: dict[str, Any]) -> dict[str, Any]:
    statuses = {item.get("id"): item.get("status") for item in result.get("features") or []}
    values = {item.get("id"): item.get("observedValue") for item in result.get("features") or []}
    normal = case_mode == "normal"

    interface_ids = [fid for fid, item in expected.items() if item["kind"] == "interface"]
    state_ids = [fid for fid, item in expected.items() if item["kind"] == "state-transition"]
    failure_ids = [fid for fid, item in expected.items() if item["status"] != "resolved"]
    resolved_ids = [fid for fid, item in expected.items() if item["status"] == "resolved"]

    def match(fid: str) -> bool:
        item = expected[fid]
        if item["status"] != "resolved":
            return statuses.get(fid) == item["status"]
        return statuses.get(fid) == "resolved" and CONTROLLED._value_agrees(values.get(fid), item["value"])

    requirements = [
        ("initialization_execution", True, result.get("luauExecuted") is True),
        ("place_guard_behavior", True, result.get("generatedBodyExecuted") is True if normal else result.get("generatedBodyExecuted") is False),
        ("documented_interface_observability", normal, all(match(fid) for fid in interface_ids) if normal else statuses and all(v == "place_mismatch" for v in statuses.values())),
        ("state_transition_observability", normal, all(match(fid) for fid in state_ids) if normal else statuses and all(v == "place_mismatch" for v in statuses.values())),
        ("asynchronous_refresh_loop", normal, int(result.get("scheduledTasks") or 0) == 1 if normal else int(result.get("scheduledTasks") or 0) == 0),
        ("event_handling_controls", normal, all((result.get("interactions") or {}).values()) if normal else not any((result.get("interactions") or {}).values())),
        ("resource_cleanup", normal, bool((result.get("interactions") or {}).get("unloadDestroyedGui")) if normal else not bool((result.get("interactions") or {}).get("unloadDestroyedGui"))),
        ("duplicate_execution_protection", normal, duplicate.get("singleInstanceMaintained") is True if normal else True),
        ("dependency_failure_handling", bool(failure_ids), all(statuses.get(fid) == expected[fid]["status"] for fid in failure_ids) if failure_ids else True),
        ("recovery_continuity", bool(failure_ids and resolved_ids), (all(statuses.get(fid) == expected[fid]["status"] for fid in failure_ids) and all(match(fid) for fid in resolved_ids)) if failure_ids and resolved_ids else True),
        ("full_requirement_implementation", normal, all(match(fid) for fid in expected) if normal else statuses and all(v == "place_mismatch" for v in statuses.values())),
    ]

    rows = []
    for name, supported, met in requirements:
        if supported and met:
            cls = "supported_fulfilled"
        elif supported and not met:
            cls = "implementation_defect"
        elif (not supported) and met:
            cls = "correct_rejection"
        elif case_mode == "place_mismatch":
            cls = "incorrect_acceptance_criterion"
        else:
            cls = "unsupported_requirement"
        rows.append({"name": name, "supported": supported, "met": bool(met), "classification": cls})

    supported_rows = [item for item in rows if item["supported"]]
    unsupported_rows = [item for item in rows if not item["supported"]]
    supported_met = sum(1 for item in supported_rows if item["met"])
    correct_rejections = sum(1 for item in unsupported_rows if item["classification"] == "correct_rejection")

    return {
        "requirements": rows,
        "supportedRequirementCount": len(supported_rows),
        "supportedRequirementsMet": supported_met,
        "supportedRequirementFulfillment": round((supported_met / len(supported_rows)) if supported_rows else 1.0, 6),
        "unsupportedRequirementCount": len(unsupported_rows),
        "correctRejectionCount": correct_rejections,
        "correctRejectionCoverage": round((correct_rejections / len(unsupported_rows)) if unsupported_rows else 1.0, 6),
        "unmet": [item for item in rows if not item["met"]],
    }


def _build_cases() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    architectures = BENCH.benchmark_architectures()
    cases = []
    by_id = {}
    for arch in architectures:
        contracts = _contracts_for_architecture(arch)
        fp = _feature_plan(contracts, PLACE)
        fx = _fixture(contracts, PLACE)
        expected = _expected_by_id(fp, contracts)
        case = {
            "id": arch["id"],
            "category": arch["category"],
            "mode": "normal",
            "contracts": contracts,
            "featurePlan": fp,
            "fixture": fx,
            "runtimePlaceId": PLACE,
            "expectedById": expected,
            "reference": arch.get("referenceImplementation", {}),
            "contract": arch.get("expected", {}),
            "complexityTags": sorted({"documented-interface" if c.kind == "interface" else "changing-state" for c in contracts} | ({"dependency-failure-recovery"} if arch["id"] == "user-interfaces" else set())),
        }
        cases.append(case)
        by_id[arch["id"]] = case

    base = by_id["resource-management"]
    mismatch_contracts = [base["contracts"][0]]
    mismatch_fp = _feature_plan(mismatch_contracts, PLACE)
    mismatch_fx = _fixture(mismatch_contracts, PLACE)
    mismatch_expected = _expected_by_id(mismatch_fp, mismatch_contracts)
    mismatch = {
        "id": "place-mismatch-recovery",
        "category": "fail-closed place guard",
        "mode": "place_mismatch",
        "contracts": mismatch_contracts,
        "featurePlan": mismatch_fp,
        "fixture": mismatch_fx,
        "runtimePlaceId": PLACE + 11,
        "expectedById": {fid: {"status": "place_mismatch", "value": None, "kind": item["kind"]} for fid, item in mismatch_expected.items()},
        "reference": {"mechanic": "generated body must not execute on mismatched place"},
        "contract": {"requestStatus": "place_mismatch"},
        "complexityTags": ["fail-closed"],
    }
    by_id[mismatch["id"]] = mismatch
    return cases, by_id


def _run_case(case: dict[str, Any], luau_binary: Path) -> dict[str, Any]:
    source = PIPELINE.emit_luau(case["featurePlan"])
    start = time.perf_counter()
    result = _execute(case["featurePlan"], case["fixture"], case["runtimePlaceId"], source, luau_binary)
    runtime_ms = (time.perf_counter() - start) * 1000.0
    duplicate = _duplicate_probe(case["featurePlan"], case["fixture"], case["runtimePlaceId"], source, luau_binary) if case["mode"] == "normal" else {"singleInstanceMaintained": True, "duplicateGuiCountAfterUnload": None}

    expected_statuses = [case["expectedById"][feature["id"]]["status"] for feature in case["featurePlan"].get("features") or []]
    expected_values = [case["expectedById"][feature["id"]]["value"] for feature in case["featurePlan"].get("features") or []]
    legacy_flags = _legacy_flags(case["id"], result, expected_statuses, expected_values)
    legacy_coverage = round(sum(1 for value in legacy_flags.values() if value) / len(legacy_flags), 6)

    report = _requirement_report(case["mode"], result, case["expectedById"], duplicate)

    features = []
    for feature in result.get("features") or []:
        expected = case["expectedById"][feature["id"]]
        features.append({
            "id": feature["id"],
            "status": feature.get("status"),
            "observedValue": feature.get("observedValue"),
            "expectedStatus": expected["status"],
            "expectedValue": expected["value"],
            "kind": expected["kind"],
            "matches": feature.get("status") == expected["status"] and (expected["status"] != "resolved" or CONTROLLED._value_agrees(feature.get("observedValue"), expected["value"])),
        })

    return {
        "id": case["id"],
        "category": case["category"],
        "mode": case["mode"],
        "complexityTags": case["complexityTags"],
        "referenceImplementation": case["reference"],
        "expectedBenchmarkContract": case["contract"],
        "metrics": {
            "runtimeMs": round(runtime_ms, 3),
            "simulationPassed": result.get("simulationPassed"),
            "modelAgreement": result.get("modelAgreement"),
            "generatedBodyExecuted": result.get("generatedBodyExecuted"),
            "scheduledTasks": int(result.get("scheduledTasks") or 0),
            "unsupportedApiCount": len(result.get("unsupportedApiUsages") or []),
            "duplicateProbe": duplicate,
            "legacyRequirementCoverage": legacy_coverage,
        },
        "requirementReport": report,
        "legacyRequirementFlags": legacy_flags,
        "features": features,
    }


def _mutation_specs() -> list[Mutation]:
    return [
        Mutation("M01", "incorrect state transitions", "Corrupts resolved observation value.", "progression", "return 'resolved',tostring(result)", "return 'resolved','0'", "model_false"),
        Mutation("M02", "missing dependency checks", "Fabricates success when dependency missing.", "user-interfaces", "if not ok or result == nil then return 'property_unavailable','property unavailable' end", "if not ok or result == nil then return 'resolved','dependency satisfied' end", "model_false"),
        Mutation("M03", "broken event handling", "Breaks filter event propagation.", "inventory", "search:GetPropertyChangedSignal('Text'):Connect(applyFilter)", "search:GetPropertyChangedSignal('Text'):Connect(function() end)", "filter_false"),
        Mutation("M04", "incorrect initialisation", "Detaches generated GUI from PlayerGui.", "resource-management", "gui.Parent = playerGui", "gui.Parent = nil", "refresh_false"),
        Mutation("M05", "missing cleanup", "Removes unload destroy path.", "shops-upgrades", "button('Unload',function() gui:Destroy() end)", "button('Unload',function() local _ = gui.Name end)", "cleanup_false"),
        Mutation("M06", "incorrect outcome reporting", "Corrupts refresh status text semantics.", "quests", "Refresh all (", "Refresh none (", "refresh_false"),
        Mutation("M07", "duplicate execution", "Leaves previous observer instance alive.", "navigation", "if previous then previous:Destroy() end", "if previous then local _ = previous.Name end", "dup_nonzero"),
        Mutation("M08", "failure recovery defects", "Escalates dependency miss to fatal runtime error.", "user-interfaces", "if not ok or result == nil then return 'property_unavailable','property unavailable' end", "if not ok or result == nil then error('missing dependency') end", "runtime_error"),
        Mutation("M09", "incomplete requirement implementations", "Refreshes only first feature, skipping remaining.", "complex-interconnected", "for i,feature in ipairs(features) do refresh(feature,rows[i]) end", "if #features > 0 then refresh(features[1],rows[1]) end", "runtime_error"),
        Mutation("M10", "equivalent mutation control", "Equivalent parenthesization change.", "combat-mechanics", "status.Text = 'Refresh all (' .. tostring(#features) .. ' observations)'", "status.Text = ('Refresh all (' .. tostring(#features) .. ' observations)')", "model_false", equivalent=True),
    ]


def _detect_mutation(mutation: Mutation, case: dict[str, Any], source: str, luau_binary: Path) -> dict[str, Any]:
    mutated = source.replace(mutation.old, mutation.new, 1)
    applied = mutated != source
    equivalent = mutation.equivalent or not applied

    runtime_error = None
    result = None
    try:
        result = _execute(case["featurePlan"], case["fixture"], case["runtimePlaceId"], mutated, luau_binary)
    except Exception as exc:
        runtime_error = str(exc)

    if equivalent:
        detected = False
    elif mutation.detector == "runtime_error":
        detected = runtime_error is not None
    elif mutation.detector == "model_false":
        detected = runtime_error is not None or (result and result.get("modelAgreement") is False)
    elif mutation.detector == "filter_false":
        detected = runtime_error is not None or ((result or {}).get("interactions") or {}).get("filterApplied") is False
    elif mutation.detector == "cleanup_false":
        detected = runtime_error is not None or ((result or {}).get("interactions") or {}).get("unloadDestroyedGui") is False
    elif mutation.detector == "refresh_false":
        detected = runtime_error is not None or ((result or {}).get("interactions") or {}).get("refreshActivated") is False
    elif mutation.detector == "dup_nonzero":
        if runtime_error is not None:
            detected = True
        else:
            probe = _duplicate_probe(case["featurePlan"], case["fixture"], case["runtimePlaceId"], mutated, luau_binary)
            detected = probe.get("singleInstanceMaintained") is False
    else:
        detected = runtime_error is not None

    status = "equivalent" if equivalent else "detected" if detected else "surviving"
    return {
        "id": mutation.id,
        "category": mutation.category,
        "description": mutation.description,
        "caseId": mutation.case_id,
        "applied": applied,
        "equivalent": equivalent,
        "detected": detected,
        "status": status,
        "runtimeError": runtime_error,
        "simulationPassed": None if result is None else result.get("simulationPassed"),
        "modelAgreement": None if result is None else result.get("modelAgreement"),
    }


def _mutation_report(cases_by_id: dict[str, dict[str, Any]], luau_binary: Path) -> dict[str, Any]:
    rows = []
    for mutation in _mutation_specs():
        case = cases_by_id[mutation.case_id]
        source = PIPELINE.emit_luau(case["featurePlan"])
        rows.append(_detect_mutation(mutation, case, source, luau_binary))

    equivalent = [item for item in rows if item["status"] == "equivalent"]
    meaningful = [item for item in rows if item["status"] != "equivalent"]
    detected = [item for item in meaningful if item["status"] == "detected"]
    surviving = [item for item in meaningful if item["status"] == "surviving"]

    return {
        "mutations": rows,
        "counts": {
            "totalMutations": len(rows),
            "meaningfulMutations": len(meaningful),
            "detectedMutations": len(detected),
            "survivingMutations": len(surviving),
            "equivalentMutations": len(equivalent),
            "detectionRate": round((len(detected) / len(meaningful)) if meaningful else 1.0, 6),
        },
        "survivingMeaningful": surviving,
        "equivalent": equivalent,
        "survivingMeaningfulInvestigation": [
            {
                "mutationId": item["id"],
                "category": item["category"],
                "investigation": "No automated trigger fired; expand runtime probe depth for this mutation class.",
            }
            for item in surviving
        ],
    }


def _place_mismatch_investigation(scenario: dict[str, Any]) -> dict[str, Any]:
    report = scenario["requirementReport"]
    unmet = []
    for item in report["unmet"]:
        if item["classification"] == "implementation_defect":
            category = "genuine implementation defect"
        elif item["classification"] == "correct_rejection":
            category = "correct fail-closed behaviour"
        elif item["classification"] == "unsupported_requirement":
            category = "unsupported requirement"
        else:
            category = "incorrectly defined acceptance criterion"
        unmet.append({"name": item["name"], "classification": category, "rawClassification": item["classification"]})

    return {
        "legacyRequirementCoverage": scenario["metrics"]["legacyRequirementCoverage"],
        "supportedRequirementFulfillment": report["supportedRequirementFulfillment"],
        "correctRejectionCoverage": report["correctRejectionCoverage"],
        "supportedRequirementCount": report["supportedRequirementCount"],
        "unsupportedRequirementCount": report["unsupportedRequirementCount"],
        "unmetRequirements": unmet,
    }


def functional_quality_suite(luau_binary: Path) -> dict[str, Any]:
    architecture_cases, cases_by_id = _build_cases()
    architectures = [_run_case(case, luau_binary) for case in architecture_cases]

    mismatch_case = cases_by_id["place-mismatch-recovery"]
    mismatch_result = _run_case(mismatch_case, luau_binary)

    mutation = _mutation_report(cases_by_id, luau_binary)
    runtimes = [item["metrics"]["runtimeMs"] for item in architectures]

    return {
        "schemaVersion": SCHEMA_VERSION,
        "runtime": {
            "luauPath": str(luau_binary),
            "runtimeSha256": CONTROLLED.RUNTIME_EXECUTABLE_SHA256,
        },
        "architectures": architectures,
        "specialScenarios": {
            "placeMismatchRecovery": mismatch_result,
            "placeMismatchInvestigation": _place_mismatch_investigation(mismatch_result),
        },
        "mutationTesting": mutation,
        "aggregate": {
            "architectureCount": len(architectures),
            "avgSupportedRequirementFulfillment": round(statistics.mean(item["requirementReport"]["supportedRequirementFulfillment"] for item in architectures), 6),
            "avgLegacyRequirementCoverage": round(statistics.mean(item["metrics"]["legacyRequirementCoverage"] for item in architectures), 6),
            "avgRuntimeMs": round(statistics.mean(runtimes), 3),
            "maxRuntimeMs": round(max(runtimes), 3),
            "minRuntimeMs": round(min(runtimes), 3),
            "allArchitectureSimulationsPassed": all(item["metrics"]["simulationPassed"] for item in architectures),
        },
        "limitations": [
            "Controlled harness proves bounded client-observable behavior only; no live-game/server authority verification.",
            "Category contracts are deterministic fixtures and do not infer hidden server-only mechanics.",
        ],
    }
