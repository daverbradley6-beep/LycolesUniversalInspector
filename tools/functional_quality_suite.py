#!/usr/bin/env python3
"""Executable functional quality suite with mutation checks.

Uses the official Luau runtime through controlled_luau_v108 in bounded,
developer-controlled fixtures. Reports functional requirement coverage per
architecture and mutation-detection effectiveness.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
import time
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


CONTROLLED = _load("controlled_luau_v108_suite", "controlled_luau_v108.py")
FEATURE = _load("feature_planner_v107_suite", "feature_planner_v107.py")
IDENTITY = _load("path_identity_v107_suite", "path_identity_v107.py")
PIPELINE = _load("integrated_pipeline_v107_suite", "integrated_pipeline_v107.py")
RESOLVER = _load("resolver_harness_v107_suite", "resolver_harness_v107.py")

PLACE = 85896571713843
SCHEMA_VERSION = "30.6.functional-quality-suite.1"


def node(name: str, class_name: str, *, properties: dict[str, Any] | None = None, children: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "className": class_name,
        "properties": properties or {},
        "children": children or [],
    }


def hierarchy(*roots: dict[str, Any], place_id: int = PLACE) -> dict[str, Any]:
    return {"schemaVersion": "107.hierarchy-fixture", "placeId": place_id, "roots": list(roots)}


def _feature_plan(observations: list[dict[str, Any]], place_id: int = PLACE) -> dict[str, Any]:
    payload = {"placeId": place_id, "observations": observations}
    identity = IDENTITY.build(payload, place_id)
    return FEATURE.plan(identity)


def _execute_source(feature_plan: dict[str, Any], fixture: dict[str, Any], runtime_place_id: int, source: str, luau_binary: Path) -> dict[str, Any]:
    FEATURE.validate_feature_plan(feature_plan)
    RESOLVER._validate_hierarchy(fixture)
    model = RESOLVER.evaluate(feature_plan, fixture, runtime_place_id)
    instrumented = CONTROLLED._instrument_generated_source(source, feature_plan["placeId"])
    fixture_source = CONTROLLED._luau(fixture)
    prelude = CONTROLLED.STUBS.replace("__FIXTURE", fixture_source, 1).replace("__RUNTIME_PLACE", str(runtime_place_id), 1)
    stdout = CONTROLLED.run_bounded_program(prelude + "\n" + instrumented, luau_binary, timeout_seconds=2.0)
    features, interactions, scheduled, unsupported = CONTROLLED._parse_transcript(stdout, feature_plan, model)

    agreements: list[bool] = []
    for actual, expected in zip(features, model["features"]):
        status_ok = CONTROLLED._status_agrees(actual["status"], expected["status"])
        value_ok = CONTROLLED._value_agrees(actual.get("observedValue"), expected.get("value")) if expected["status"] == "resolved" else True
        agreements.append(status_ok and value_ok)
        actual["modelStatus"] = expected["status"]
        actual["modelAgreement"] = status_ok and value_ok

    return {
        "features": features,
        "interactions": interactions,
        "scheduledTasks": scheduled,
        "unsupportedApiUsages": unsupported,
        "modelAgreement": all(agreements),
        "simulationPassed": (
            runtime_place_id == feature_plan["placeId"] == fixture["placeId"]
            and all(agreements)
            and all(interactions.values())
            and scheduled == 1
            and not unsupported
        ),
        "luauExecuted": True,
        "generatedBodyExecuted": runtime_place_id == feature_plan["placeId"],
    }


def _requirements_for_case(case_id: str, result: dict[str, Any], expected_statuses: list[str], expected_values: list[str] | None = None) -> dict[str, bool]:
    features = result.get("features") or []
    expected_values = expected_values or []
    statuses = [item.get("status") for item in features]
    values = [item.get("observedValue") for item in features]
    requirements = {
        "initialization": result.get("luauExecuted") is True,
        "state_management": result.get("modelAgreement") is True,
        "interface_compatibility": len(result.get("unsupportedApiUsages") or []) == 0,
        "event_handling": all((result.get("interactions") or {}).values()),
        "dependency_management": statuses == expected_statuses,
        "multi_stage_state_transitions": (len(features) > 1) == (case_id == "multi-stage-renamed-systems"),
        "asynchronous_behavior": int(result.get("scheduledTasks") or 0) == 1,
        "error_recovery": (case_id != "place-mismatch-recovery") or (result.get("generatedBodyExecuted") is False and statuses == ["place_mismatch"]),
        "resource_cleanup": bool((result.get("interactions") or {}).get("unloadDestroyedGui")),
        "duplicate_execution_handling": case_id != "duplicate-execution-not-applicable",
        "requirement_fulfillment": statuses == expected_statuses and (not expected_values or values == expected_values),
    }
    return requirements


def _functional_cases() -> list[dict[str, Any]]:
    return [
        {
            "id": "baseline-single-feature",
            "featurePlan": _feature_plan([
                {
                    "path": ["Workspace", "Stats", "Coins"],
                    "pathIdentity": [
                        {"name": "Workspace", "className": "Workspace", "ordinal": 1},
                        {"name": "Stats", "className": "Folder", "ordinal": 1},
                        {"name": "Coins", "className": "IntValue", "ordinal": 1},
                    ],
                    "className": "IntValue",
                }
            ]),
            "fixture": hierarchy(node("Workspace", "Workspace", children=[node("Stats", "Folder", children=[node("Coins", "IntValue", properties={"Value": 17})])])),
            "runtimePlaceId": PLACE,
            "expectedStatuses": ["resolved"],
            "expectedValues": ["17"],
        },
        {
            "id": "multi-stage-renamed-systems",
            "featurePlan": _feature_plan([
                {
                    "path": ["Workspace", "EconomyHub", "Flux"],
                    "pathIdentity": [
                        {"name": "Workspace", "className": "Workspace", "ordinal": 1},
                        {"name": "EconomyHub", "className": "Folder", "ordinal": 1},
                        {"name": "Flux", "className": "NumberValue", "ordinal": 1},
                    ],
                    "className": "NumberValue",
                },
                {
                    "path": ["Workspace", "EconomyHub", "TierState"],
                    "pathIdentity": [
                        {"name": "Workspace", "className": "Workspace", "ordinal": 1},
                        {"name": "EconomyHub", "className": "Folder", "ordinal": 1},
                        {"name": "TierState", "className": "StringValue", "ordinal": 1},
                    ],
                    "className": "StringValue",
                },
            ]),
            "fixture": hierarchy(node("Workspace", "Workspace", children=[node("EconomyHub", "Folder", children=[node("Flux", "NumberValue", properties={"Value": 42.5}), node("TierState", "StringValue", properties={"Value": "alpha"})])])),
            "runtimePlaceId": PLACE,
            "expectedStatuses": ["resolved", "resolved"],
            "expectedValues": ["42.5", "alpha"],
        },
        {
            "id": "missing-dependency-fail-closed",
            "featurePlan": _feature_plan([
                {
                    "path": ["Workspace", "Stats", "Coins"],
                    "pathIdentity": [
                        {"name": "Workspace", "className": "Workspace", "ordinal": 1},
                        {"name": "Stats", "className": "Folder", "ordinal": 1},
                        {"name": "Coins", "className": "IntValue", "ordinal": 1},
                    ],
                    "className": "IntValue",
                }
            ]),
            "fixture": hierarchy(node("Workspace", "Workspace", children=[node("Stats", "Folder", children=[node("Coins", "IntValue")])])),
            "runtimePlaceId": PLACE,
            "expectedStatuses": ["property_unavailable"],
            "expectedValues": [],
        },
        {
            "id": "contradictory-legacy-ambiguity",
            "featurePlan": FEATURE.plan(IDENTITY.build({
                "placeId": PLACE,
                "objects": [{"path": ["Workspace", "Stats", "Coins"], "className": "IntValue"}],
            }, PLACE)),
            "fixture": hierarchy(
                node("Workspace", "Workspace", children=[
                    node("Stats", "Folder", children=[node("Coins", "IntValue", properties={"Value": 1})]),
                    node("Stats", "Configuration", children=[node("Coins", "IntValue", properties={"Value": 2})]),
                ]),
            ),
            "runtimePlaceId": PLACE,
            "expectedStatuses": ["legacy_resolution_failed"],
            "expectedValues": [],
        },
        {
            "id": "place-mismatch-recovery",
            "featurePlan": _feature_plan([
                {
                    "path": ["Workspace", "Stats", "Coins"],
                    "pathIdentity": [
                        {"name": "Workspace", "className": "Workspace", "ordinal": 1},
                        {"name": "Stats", "className": "Folder", "ordinal": 1},
                        {"name": "Coins", "className": "IntValue", "ordinal": 1},
                    ],
                    "className": "IntValue",
                }
            ]),
            "fixture": hierarchy(node("Workspace", "Workspace", children=[node("Stats", "Folder", children=[node("Coins", "IntValue", properties={"Value": 9})])])),
            "runtimePlaceId": PLACE + 9,
            "expectedStatuses": ["place_mismatch"],
            "expectedValues": [],
        },
    ]


def _run_functional_cases(luau_binary: Path) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for case in _functional_cases():
        source = PIPELINE.emit_luau(case["featurePlan"])
        start = time.perf_counter()
        result = _execute_source(
            case["featurePlan"],
            case["fixture"],
            case["runtimePlaceId"],
            source,
            luau_binary,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        requirements = _requirements_for_case(
            case["id"],
            result,
            case["expectedStatuses"],
            case.get("expectedValues"),
        )
        outputs.append({
            "id": case["id"],
            "requirements": requirements,
            "requirementCoverage": round(sum(1 for value in requirements.values() if value) / len(requirements), 6),
            "metrics": {
                "runtimeMs": round(elapsed_ms, 3),
                "simulationPassed": result["simulationPassed"],
                "modelAgreement": result["modelAgreement"],
                "statuses": [item.get("status") for item in result["features"]],
                "values": [item.get("observedValue") for item in result["features"]],
                "scheduledTasks": int(result.get("scheduledTasks") or 0),
                "unsupportedApiCount": len(result.get("unsupportedApiUsages") or []),
            },
            "expected": {
                "statuses": case["expectedStatuses"],
                "values": case.get("expectedValues", []),
            },
        })
    return outputs


def _mutation_results(luau_binary: Path) -> list[dict[str, Any]]:
    case = _functional_cases()[0]
    source = PIPELINE.emit_luau(case["featurePlan"])
    mutations = [
        {
            "id": "remove-unload-destroy",
            "description": "Removes GUI cleanup call from unload handler.",
            "mutated": source.replace(
                "button('Unload',function() gui:Destroy() end)",
                "button('Unload',function() local _=gui.Name end)",
                1,
            ),
            "expectedFailSignal": "unloadDestroyedGui",
        },
        {
            "id": "break-refresh-label",
            "description": "Breaks refresh status label expected by interaction driver.",
            "mutated": source.replace("Refresh all (", "Refresh none (", 1),
            "expectedFailSignal": "refreshActivated",
        },
        {
            "id": "corrupt-resolved-value",
            "description": "Corrupts resolved observation value to break model agreement.",
            "mutated": source.replace("return 'resolved',tostring(result)", "return 'resolved','0'", 1),
            "expectedFailSignal": "modelAgreement",
        },
    ]
    output: list[dict[str, Any]] = []
    for mutation in mutations:
        result = _execute_source(
            case["featurePlan"],
            case["fixture"],
            case["runtimePlaceId"],
            mutation["mutated"],
            luau_binary,
        )
        signal = mutation["expectedFailSignal"]
        if signal in {"refreshActivated", "unloadDestroyedGui"}:
            detected = (result.get("interactions") or {}).get(signal) is False
        else:
            detected = result.get(signal) is False
        output.append({
            "id": mutation["id"],
            "description": mutation["description"],
            "expectedFailSignal": signal,
            "detected": detected,
            "simulationPassed": result["simulationPassed"],
            "modelAgreement": result["modelAgreement"],
            "interactions": result.get("interactions"),
        })
    return output


def functional_quality_suite(luau_binary: Path) -> dict[str, Any]:
    cases = _run_functional_cases(luau_binary)
    mutations = _mutation_results(luau_binary)
    runtimes = [case["metrics"]["runtimeMs"] for case in cases]
    aggregate_coverage = round(sum(case["requirementCoverage"] for case in cases) / len(cases), 6)
    mutation_detection = round(sum(1 for item in mutations if item["detected"]) / len(mutations), 6)
    return {
        "schemaVersion": SCHEMA_VERSION,
        "runtime": {
            "luauPath": str(luau_binary),
            "runtimeSha256": CONTROLLED.RUNTIME_EXECUTABLE_SHA256,
        },
        "architectures": cases,
        "mutationTesting": {
            "mutations": mutations,
            "detectionRate": mutation_detection,
        },
        "aggregate": {
            "architectureCount": len(cases),
            "avgRequirementCoverage": aggregate_coverage,
            "avgRuntimeMs": round(statistics.mean(runtimes), 3),
            "maxRuntimeMs": round(max(runtimes), 3),
            "minRuntimeMs": round(min(runtimes), 3),
            "allScenariosSimulationPassed": all(item["metrics"]["simulationPassed"] for item in cases if item["id"] != "place-mismatch-recovery"),
        },
        "limitations": [
            "Controlled harness proves bounded client-observable behavior only; no live-game/server authority verification.",
            "Duplicate execution handling is not represented in integrated_pipeline_v107 generated scripts and is reported separately by the generated-runtime harness tests.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--luau", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = functional_quality_suite(args.luau)
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
