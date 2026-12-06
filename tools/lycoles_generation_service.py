"""Dedicated Lycoles generation service with async job orchestration."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlsplit
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

FALSE_CLAIMS = {
    "sourceAuthenticityVerified": False,
    "causalityProven": False,
    "serverAuthorityVerified": False,
    "runtimeVerified": False,
    "gameplayVerified": False,
    "actionOutcomesVerified": False,
}

_SESSION_SCHEMA_VERSION = "30.6.inspection-session.1"
_SESSION_ANALYSIS_SCHEMA_VERSION = "30.6.session-analysis.1"
_SESSION_RECOMMENDATIONS_SCHEMA_VERSION = "30.6.feature-recommendations.1"
_SESSION_GENERATED_RESULT_SCHEMA_VERSION = "30.6.session-generated-result.1"

_MAX_SESSION_FEATURES = 128
_MAX_SESSION_RECOMMENDATIONS = 96
_MAX_SESSION_CUSTOM_REQUEST = 1200


def _paid_llm_enabled_from_env() -> bool:
    return (os.environ.get("LYCOLES_ENABLE_PAID_LLM") or "").strip().lower() in {"1", "true", "yes", "on"}


def _sanitize_free_text(value: Any, *, max_len: int) -> Optional[str]:
    if not isinstance(value, str):
        return None
    collapsed = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    collapsed = re.sub(r"\s+", " ", collapsed).strip()
    if not collapsed:
        return None
    return collapsed[:max_len]


def _sanitize_identifier(value: Any, *, max_len: int = 80) -> Optional[str]:
    text = _sanitize_free_text(value, max_len=max_len)
    if not text:
        return None
    token = re.sub(r"[^A-Za-z0-9_-]+", "_", text)
    token = re.sub(r"_+", "_", token).strip("_")
    return token[:max_len] if token else None


def _normalize_feature_evidence(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw_evidence = snapshot.get("featureEvidence")
    if not isinstance(raw_evidence, dict):
        return {}
    normalized: dict[str, dict[str, Any]] = {}
    for key, payload in raw_evidence.items():
        feature_name = _sanitize_free_text(key, max_len=64)
        if not feature_name:
            continue
        if len(normalized) >= _MAX_SESSION_FEATURES:
            break
        details = payload if isinstance(payload, dict) else {}
        count = int(
            details.get("interactionEvents")
            or details.get("observedEvents")
            or details.get("count")
            or 0
        )
        if count < 0:
            count = 0
        normalized[feature_name] = {
            "interactionEvents": min(count, 1000000),
            "evidenceLevel": _sanitize_free_text(details.get("evidenceLevel"), max_len=80) or "observed",
        }
    return normalized


def _sanitize_requested_capability_assessment(value: Any) -> Optional[dict[str, Any]]:
    if not isinstance(value, dict):
        return None
    blockers = _coerce_text_list(value.get("blockers"), max_items=32, max_len=120)
    return {
        "status": _sanitize_free_text(value.get("status"), max_len=80) or "unknown",
        "implementationReady": value.get("implementationReady") is True,
        "runtimeVerified": False,
        "gameplayVerified": False,
        "evidenceTier": _sanitize_free_text(value.get("evidenceTier"), max_len=80) or "unknown",
        "blockers": blockers,
    }


def _sanitize_inspection_snapshot(snapshot: Any) -> dict[str, Any]:
    if not isinstance(snapshot, dict):
        raise ValueError("inspectionSnapshot must be an object")
    place_id = snapshot.get("placeId")
    if isinstance(place_id, bool):
        place_id = None
    if isinstance(place_id, (int, float)):
        place_id = int(place_id)
    else:
        place_id = None
    if place_id is not None and place_id <= 0:
        raise ValueError("inspectionSnapshot.placeId must be a positive integer")

    scan_id = _sanitize_identifier(snapshot.get("scanId"), max_len=120) or f"scan-{uuid.uuid4().hex[:12]}"
    feature_evidence = _normalize_feature_evidence(snapshot)
    if not feature_evidence:
        raise ValueError("inspectionSnapshot.featureEvidence must include at least one feature")

    interaction_diagnostics = snapshot.get("interactionDiagnostics") if isinstance(snapshot.get("interactionDiagnostics"), dict) else {}
    capability_assessment = _sanitize_requested_capability_assessment(interaction_diagnostics.get("requestedCapabilityAssessment"))

    sanitized = {
        "schemaVersion": _SESSION_SCHEMA_VERSION,
        "scanId": scan_id,
        "placeId": place_id,
        "gameName": _sanitize_free_text(snapshot.get("gameName"), max_len=120) or "Unknown",
        "capturedAt": _sanitize_free_text(snapshot.get("capturedAt"), max_len=64) or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "requestedCapability": _sanitize_free_text(snapshot.get("requestedCapability"), max_len=280),
        "featureEvidence": feature_evidence,
        "interactionDiagnostics": {
            "requestedCapabilityAssessment": capability_assessment,
        },
        "claims": dict(FALSE_CLAIMS),
    }
    return sanitized


def _snapshot_digest(snapshot: dict[str, Any]) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _recommendation_id(feature_name: str) -> str:
    key = _sanitize_identifier(feature_name, max_len=64) or "feature"
    return f"recommendation_{key.lower()}"


def _derive_session_analysis(snapshot: dict[str, Any]) -> dict[str, Any]:
    feature_evidence = snapshot.get("featureEvidence") if isinstance(snapshot.get("featureEvidence"), dict) else {}
    mechanics: list[dict[str, Any]] = []
    for feature_name, info in sorted(feature_evidence.items(), key=lambda item: item[0].lower()):
        if not isinstance(info, dict):
            continue
        mechanics.append({
            "feature": feature_name,
            "observedEvents": int(info.get("interactionEvents") or 0),
            "evidenceLevel": _sanitize_free_text(info.get("evidenceLevel"), max_len=80) or "observed",
            "runtimeVerified": False,
            "gameplayVerified": False,
        })

    blockers = []
    diagnostics = snapshot.get("interactionDiagnostics") if isinstance(snapshot.get("interactionDiagnostics"), dict) else {}
    capability_assessment = diagnostics.get("requestedCapabilityAssessment") if isinstance(diagnostics.get("requestedCapabilityAssessment"), dict) else {}
    if isinstance(capability_assessment.get("blockers"), list):
        blockers = [item for item in capability_assessment.get("blockers") if isinstance(item, str)]

    return {
        "schemaVersion": _SESSION_ANALYSIS_SCHEMA_VERSION,
        "status": "analysis-complete",
        "summary": f"Identified {len(mechanics)} evidence-backed feature families from inspection snapshot.",
        "mechanics": mechanics,
        "blockers": blockers,
        "runtimeVerified": False,
        "gameplayVerified": False,
        "claims": dict(FALSE_CLAIMS),
    }


def _derive_session_recommendations(snapshot: dict[str, Any], analysis: dict[str, Any]) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    feature_evidence = snapshot.get("featureEvidence") if isinstance(snapshot.get("featureEvidence"), dict) else {}
    for feature_name, info in sorted(feature_evidence.items(), key=lambda item: item[0].lower()):
        details = info if isinstance(info, dict) else {}
        count = int(details.get("interactionEvents") or 0)
        recommendations.append({
            "id": _recommendation_id(feature_name),
            "label": f"{feature_name.title()} utility controls",
            "supported": True,
            "confidence": "evidence-backed-candidate",
            "reason": f"Observed interaction events: {count}",
            "evidence": {
                "feature": feature_name,
                "observedEvents": count,
            },
            "runtimeVerified": False,
            "gameplayVerified": False,
        })
        if len(recommendations) >= _MAX_SESSION_RECOMMENDATIONS:
            break

    blockers = analysis.get("blockers") if isinstance(analysis.get("blockers"), list) else []
    if blockers:
        recommendations.append({
            "id": "recommendation_resolve_blockers",
            "label": "Resolve observed workflow blockers",
            "supported": False,
            "confidence": "uncertain",
            "reason": "Inspection diagnostics report unresolved blockers before full automation.",
            "evidence": {"blockers": blockers[:8]},
            "runtimeVerified": False,
            "gameplayVerified": False,
        })

    if not recommendations:
        recommendations = [{
            "id": "recommendation_custom_request",
            "label": "Custom request from available evidence",
            "supported": False,
            "confidence": "uncertain",
            "reason": "No evidence-backed feature families were detected.",
            "evidence": {},
            "runtimeVerified": False,
            "gameplayVerified": False,
        }]
    return recommendations

_AUTOMATIC_REQUEST_TERMS = {

    "auto",
    "automate",
    "automatic",
    "automatically",
    "autofarm",
    "farm",
    "loop",
    "repeat",
    "grind",
    "afk",
}

_FEATURE_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "pickup-reward-farming": (
        "pickup", "collect", "reward", "coin", "coins", "currency", "gem", "gems",
        "orb", "token", "loot", "drop", "resource", "farm",
    ),
    "training-progression": (
        "train", "training", "progress", "xp", "exp", "experience", "level", "strength",
        "power", "rank", "skill",
    ),
    "shop-purchase": (
        "shop", "merchant", "buy", "purchase", "sell", "upgrade", "vendor",
    ),
    "inventory-equipment": (
        "inventory", "backpack", "equip", "unequip", "tool", "item", "loadout",
    ),
    "pets-companions": (
        "pet", "pets", "egg", "hatch", "companion", "mount",
    ),
    "teleport-navigation": (
        "teleport", "portal", "travel", "navigate", "navigation", "move", "path", "zone", "island", "world",
    ),
}

_CATEGORY_FALLBACK = "general-interaction"

_CATEGORY_STRATEGY_ORDER: dict[str, tuple[str, ...]] = {
    "pickup-reward-farming": (
        "strategy-a-bring-pickups-to-player",
        "strategy-b-navigate-player-to-target",
        "strategy-c-direct-interaction",
    ),
    "training-progression": (
        "strategy-c-direct-interaction",
        "strategy-b-navigate-player-to-target",
        "strategy-a-bring-pickups-to-player",
    ),
    "shop-purchase": (
        "strategy-c-direct-interaction",
        "strategy-b-navigate-player-to-target",
    ),
    "inventory-equipment": (
        "strategy-c-direct-interaction",
        "strategy-b-navigate-player-to-target",
    ),
    "pets-companions": (
        "strategy-c-direct-interaction",
        "strategy-b-navigate-player-to-target",
        "strategy-a-bring-pickups-to-player",
    ),
    "teleport-navigation": (
        "strategy-b-navigate-player-to-target",
        "strategy-c-direct-interaction",
    ),
    "general-interaction": (
        "strategy-c-direct-interaction",
        "strategy-b-navigate-player-to-target",
    ),
}

_STRATEGY_LABELS: dict[str, str] = {
    "strategy-a-bring-pickups-to-player": "Strategy A — Bring pickups to the player",
    "strategy-b-navigate-player-to-target": "Strategy B — Navigate the player to targets",
    "strategy-c-direct-interaction": "Strategy C — Direct interaction with evidence-backed controls",
}

_STRATEGY_SUMMARY: dict[str, str] = {
    "strategy-a-bring-pickups-to-player": (
        "Prefer only when evidence suggests collectible instances can be safely manipulated client-side "
        "without inventing server outcomes."
    ),
    "strategy-b-navigate-player-to-target": (
        "Use observed positions, interaction range hints, and bounded movement loops to reach targets."
    ),
    "strategy-c-direct-interaction": (
        "Invoke GUI, proximity prompts, tool activation, or observed control pathways with runtime guards."
    ),
}

_VERIFICATION_STATE_ORDER = (
    "discovered",
    "generation-ready",
    "generated",
    "syntax-validated",
    "runtime-tested",
    "gameplay-verified",
    "server-outcome-verified",
)


def _safe_feature_id(prefix: str, *parts: str) -> str:
    joined = "|".join(part.strip() for part in parts if isinstance(part, str) and part.strip())
    if not joined:
        joined = prefix
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:14]
    return f"{prefix}-{digest}"


def _tokenize_text(value: Optional[str]) -> set[str]:
    if not isinstance(value, str):
        return set()
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def _coerce_text_list(values: Any, *, max_items: int = 32, max_len: int = 240) -> list[str]:
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for item in values:
        if isinstance(item, str):
            text = item.strip()
            if text:
                out.append(text[:max_len])
        if len(out) >= max_items:
            break
    return out


def _request_requires_automatic_execution(request_text: Optional[str]) -> bool:
    if not isinstance(request_text, str):
        return False
    tokens = set(re.findall(r"[a-z0-9]+", request_text.casefold()))
    return bool(tokens & _AUTOMATIC_REQUEST_TERMS)



_LOADOUT_REQUEST_TERMS = {
    "loadout", "weapon", "weapons", "inventory", "backpack", "equip", "equipped", "hud", "tool", "tools",
}

_MOVEMENT_REQUEST_TERMS = {
    "movement", "speed", "grounded", "airborne", "jump", "sprint", "telemetry", "navigation", "velocity", "move",
}

_PASSIVE_TELEMETRY_TERMS = {
    "telemetry", "diagnostic", "diagnostics", "status", "monitor", "observe", "observation", "counts",
}

_ACTIVE_FEATURE_REQUEST_TERMS = {
    "feature", "functional", "functionality", "utility", "assist", "action", "activate", "toggle", "automation", "gameplay",
}

_LOADOUT_REQUIRED_BEHAVIORS = (
    "loadout.detect_equipped_tools",
    "loadout.track_backpack_changes",
    "loadout.detect_weapon_changes",
    "loadout.display_information",
    "loadout.read_hud_indicators",
    "loadout.periodic_updates",
    "loadout.respawn_recovery",
    "loadout.missing_info_handling",
    "loadout.configurable_refresh",
    "loadout.enable_disable",
    "loadout.keybind_toggle",
    "loadout.cleanup_connections",
)

_MOVEMENT_PASSIVE_REQUIRED_BEHAVIORS = (
    "movement.speed_diagnostics",
    "movement.state_diagnostics",
    "movement.grounded_airborne_status",
    "movement.telemetry_updates",
    "movement.configurable_refresh",
    "movement.enable_disable",
    "movement.respawn_recovery",
    "movement.keybind_toggle",
    "movement.cleanup_connections",
)

_MOVEMENT_ACTIVE_REQUIRED_BEHAVIORS = (
    "movement.functional_focus_toggle",
    "movement.functional_focus_restore",
    "movement.functional_control_binding",
)


def _required_behaviors_for_request(request_text: Optional[str]) -> tuple[list[str], bool, bool]:
    if not isinstance(request_text, str) or not request_text.strip():
        return [], False, False
    tokens = _tokenize_text(request_text)
    automatic_required = _request_requires_automatic_execution(request_text)
    required: list[str] = ["ui.single_root_window", "ui.contract_registered_controls", "ui.unified_categories"]

    movement_requested = bool(tokens & _MOVEMENT_REQUEST_TERMS)
    passive_requested = bool(tokens & _PASSIVE_TELEMETRY_TERMS)
    active_requested = bool(tokens & _ACTIVE_FEATURE_REQUEST_TERMS)

    if tokens & _LOADOUT_REQUEST_TERMS:
        required.extend(_LOADOUT_REQUIRED_BEHAVIORS)

    if movement_requested:
        required.extend(_MOVEMENT_PASSIVE_REQUIRED_BEHAVIORS)
        if active_requested or not passive_requested:
            required.extend(_MOVEMENT_ACTIVE_REQUIRED_BEHAVIORS)

    if automatic_required or (active_requested and not movement_requested) or len(required) == 3:
        required.append("workflow.request_aligned_executable")

    deduped: list[str] = []
    seen: set[str] = set()
    for behavior in required:
        if behavior in seen:
            continue
        seen.add(behavior)
        deduped.append(behavior)

    active_feature_required = any(behavior.startswith("movement.functional_") for behavior in deduped)
    return deduped, automatic_required, active_feature_required


def _behavior_coverage_from_contract(module_contract: Optional[dict[str, Any]]) -> dict[str, dict[str, bool]]:
    if not isinstance(module_contract, dict):
        return {}
    payload = module_contract.get("behaviorCoverage") if isinstance(module_contract.get("behaviorCoverage"), dict) else {}
    coverage: dict[str, dict[str, bool]] = {}
    for key, value in payload.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        coverage[key] = {
            "generated": value.get("generated") is True,
            "evidenceSupported": value.get("evidenceSupported") is True,
            "offlineValidated": value.get("offlineValidated") is True,
        }
    return coverage


def _assess_request_fulfillment(
    request_text: Optional[str],
    module_contract: Optional[dict[str, Any]],
    executable_workflow: Optional[dict[str, Any]],
    reconciliation_result: Optional[dict[str, Any]],
) -> dict[str, Any]:
    request_provided = bool(isinstance(request_text, str) and request_text.strip())
    required_behaviors, automatic_required, active_feature_required = _required_behaviors_for_request(request_text)
    coverage = _behavior_coverage_from_contract(module_contract)

    workflow_payload = executable_workflow if isinstance(executable_workflow, dict) else {}
    workflow_ready = workflow_payload.get("requestAlignedExecutableWorkflowAvailable") is True
    workflow_candidates = int(workflow_payload.get("requestAlignedExecutionReadyWorkflowCandidates") or 0)
    coverage["workflow.request_aligned_executable"] = {
        "generated": workflow_payload.get("guidedWorkflowScriptGenerated") is True,
        "evidenceSupported": workflow_candidates > 0,
        "offlineValidated": workflow_ready,
    }

    gameplay_ready_capabilities: list[str] = []
    if isinstance(reconciliation_result, dict):
        summary = reconciliation_result.get("summary") if isinstance(reconciliation_result.get("summary"), dict) else {}
        ready = summary.get("gameplayImplementationReadyCapabilities") if isinstance(summary.get("gameplayImplementationReadyCapabilities"), list) else []
        for item in ready:
            if isinstance(item, dict) and isinstance(item.get("capabilityId"), str):
                gameplay_ready_capabilities.append(item["capabilityId"])

    behavior_assessments: list[dict[str, Any]] = []
    missing_behaviors: list[str] = []
    unsupported_by_evidence: list[str] = []
    offline_unvalidated: list[str] = []

    for behavior in required_behaviors:
        state = coverage.get(behavior, {"generated": False, "evidenceSupported": False, "offlineValidated": False})
        generated = state.get("generated") is True
        evidence_supported = state.get("evidenceSupported") is True
        offline_validated = state.get("offlineValidated") is True

        if not generated:
            missing_behaviors.append(behavior)
        elif not evidence_supported:
            unsupported_by_evidence.append(behavior)
        elif not offline_validated:
            offline_unvalidated.append(behavior)

        behavior_assessments.append({
            "behavior": behavior,
            "generated": generated,
            "evidenceSupported": evidence_supported,
            "offlineValidated": offline_validated,
            "runtimeVerified": False,
            "gameplayVerified": False,
        })

    active_behavior_assessments = [
        item for item in behavior_assessments
        if isinstance(item.get("behavior"), str) and item["behavior"].startswith("movement.functional_")
    ]
    active_behavior_ready = bool(active_behavior_assessments) and all(
        item.get("generated") is True
        and item.get("evidenceSupported") is True
        and item.get("offlineValidated") is True
        for item in active_behavior_assessments
    )

    contract_payload = module_contract if isinstance(module_contract, dict) else {}
    feature_contracts = contract_payload.get("featureContracts") if isinstance(contract_payload.get("featureContracts"), list) else []
    active_contracts = [
        item for item in feature_contracts
        if isinstance(item, dict)
        and item.get("featureType") in {"functional-utility", "gameplay-affecting"}
    ]
    active_contract_ids = [
        str(item.get("featureId"))
        for item in active_contracts
        if isinstance(item.get("featureId"), str)
    ]
    active_contract_available = any(item.get("availability") is True for item in active_contracts)

    offline_validation = contract_payload.get("offlineValidation") if isinstance(contract_payload.get("offlineValidation"), dict) else {}
    contract_offline_passed = bool(
        offline_validation.get("syntaxValidated") is True
        and offline_validation.get("guiInitialized") is True
        and offline_validation.get("singleRootGuiValidated", True) is True
        and offline_validation.get("contractControlRegistrationValidated", True) is True
    )
    mocked_runtime_passed = bool(
        offline_validation.get("togglePathsValidated") is True
        and offline_validation.get("cleanupPathValidated") is True
    )

    if not contract_offline_passed:
        offline_unvalidated.append("offline.contract_validation")
    if not mocked_runtime_passed:
        offline_unvalidated.append("offline.mocked_runtime_behavior")


    active_outcome_gap = bool(active_feature_required and not (active_behavior_ready and active_contract_available))

    offline_complete = bool(
        request_provided
        and required_behaviors
        and not missing_behaviors
        and not unsupported_by_evidence
        and not offline_unvalidated
        and contract_offline_passed
        and mocked_runtime_passed
        and (not active_feature_required or not active_outcome_gap)
    )

    if not request_provided:
        status = "no-request-supplied"
    elif unsupported_by_evidence:
        status = "request-unmet-evidence-gap"
    elif active_outcome_gap:
        status = "request-unmet-functional-outcome-gap"
    elif missing_behaviors or offline_unvalidated:
        status = "request-unmet-implementation-gap"
    else:
        status = "offline-implementation-complete-runtime-unverified"

    return {
        "schemaVersion": "30.6.request-fulfillment.2",
        "requestProvided": request_provided,
        "request": request_text,
        "automaticExecutionRequired": automatic_required,
        "activeFeatureRequired": active_feature_required,
        "activeFeatureContractIds": active_contract_ids,
        "activeFeatureAvailable": active_contract_available,
        "status": status,
        "requiredBehaviors": required_behaviors,
        "generatedBehaviors": [item["behavior"] for item in behavior_assessments if item["generated"]],
        "missingBehaviors": sorted(set(missing_behaviors)),
        "unsupportedByEvidence": sorted(set(unsupported_by_evidence)),
        "offlineValidationGaps": sorted(set(offline_unvalidated)),
        "behaviorAssessments": behavior_assessments,
        "offlineImplementationComplete": offline_complete,
        "verificationStages": {
            "codeGenerated": bool([item for item in behavior_assessments if item.get("generated") is True]),
            "offlineContractPassed": contract_offline_passed,
            "mockedRuntimeBehaviorPassed": mocked_runtime_passed,
            "liveRuntimeObserved": False,
            "gameplayOutcomeVerified": False,
        },
        "runtimeVerified": False,
        "gameplayVerified": False,
        "requestFulfilled": False,
        "implementationReadyCapabilities": gameplay_ready_capabilities,
        "claims": dict(FALSE_CLAIMS),
    }

def _load_local_module(filename: str, name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class ModelRouteConfig:
    analysis_model: str = "openai/gpt-5.6-luna"
    generation_model: str = "openai/gpt-5.3-codex"
    repair_model: str = "openai/gpt-5.3-codex"
    reasoning_model: str = "openai/gpt-5.6-sol"


@dataclass(frozen=True)
class ProviderInfo:
    provider: str
    enabled: bool
    reason: str


@dataclass(frozen=True)
class ProviderCostConfig:
    analysis_cost_gbp_per_1k_tokens: float = 0.0
    generation_cost_gbp_per_1k_tokens: float = 0.0
    repair_cost_gbp_per_1k_tokens: float = 0.0


@dataclass
class UsageLedger:
    analysis_tokens: int = 0
    generation_tokens: int = 0
    repair_tokens: int = 0
    analysis_cost_gbp: float = 0.0
    generation_cost_gbp: float = 0.0
    repair_cost_gbp: float = 0.0
    analysis_attempts: int = 0
    generation_attempts: int = 0
    repair_attempts: int = 0
    analysis_retries: int = 0
    generation_retries: int = 0
    repair_retries: int = 0

    def to_dict(self) -> dict[str, Any]:
        total_tokens = self.analysis_tokens + self.generation_tokens + self.repair_tokens
        total_cost = self.analysis_cost_gbp + self.generation_cost_gbp + self.repair_cost_gbp
        total_attempts = self.analysis_attempts + self.generation_attempts + self.repair_attempts
        total_retries = self.analysis_retries + self.generation_retries + self.repair_retries
        return {
            "analysis": {
                "tokens": self.analysis_tokens,
                "costGbp": round(self.analysis_cost_gbp, 8),
                "attempts": self.analysis_attempts,
                "retries": self.analysis_retries,
            },
            "generation": {
                "tokens": self.generation_tokens,
                "costGbp": round(self.generation_cost_gbp, 8),
                "attempts": self.generation_attempts,
                "retries": self.generation_retries,
            },
            "repair": {
                "tokens": self.repair_tokens,
                "costGbp": round(self.repair_cost_gbp, 8),
                "attempts": self.repair_attempts,
                "retries": self.repair_retries,
            },
            "total": {
                "tokens": total_tokens,
                "costGbp": round(total_cost, 8),
                "attempts": total_attempts,
                "retries": total_retries,
            },
        }


@dataclass(frozen=True)
class GenerationRequest:
    evidence_kind: str
    evidence_path: Path
    requested_capability: Optional[str] = None
    observation_paths: tuple[Path, ...] = ()
    require_executable: bool = False


@dataclass
class EvidenceBundle:
    mode: str
    place_id: Optional[int]
    scan_id: Optional[str]
    output_dir: Path
    manifest_readiness: Optional[dict[str, Any]] = None
    release_manifest: Optional[dict[str, Any]] = None
    generation_readiness: Optional[dict[str, Any]] = None
    generated_module_contract: Optional[dict[str, Any]] = None
    generated_script: Optional[str] = None
    warnings: list[str] = field(default_factory=list)
    normalized_observation_paths: tuple[Path, ...] = ()


@dataclass
class JobRecord:
    job_id: str
    request: GenerationRequest
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    error: Optional[str] = None
    result: Optional[dict[str, Any]] = None

    def snapshot(self) -> dict[str, Any]:
        return {
            "jobId": self.job_id,
            "status": self.status,
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "error": self.error,
            "request": {
                "evidenceKind": self.request.evidence_kind,
                "evidencePath": str(self.request.evidence_path),
                "requestedCapability": self.request.requested_capability,
                "observationPaths": [str(path) for path in self.request.observation_paths],
                "requireExecutable": self.request.require_executable,
            },
            "result": self.result,
        }


@dataclass
class SessionRecord:
    session_id: str
    created_at: float
    updated_at: float
    evidence_digest: str
    snapshot: dict[str, Any]
    analysis: dict[str, Any]
    recommendations: list[dict[str, Any]]
    generated_versions: list[dict[str, Any]] = field(default_factory=list)
    last_job_id: Optional[str] = None

    def to_dict(self, *, include_snapshot: bool = False, include_versions: bool = False, include_scripts: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "sessionId": self.session_id,
            "schemaVersion": _SESSION_SCHEMA_VERSION,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "evidenceDigest": self.evidence_digest,
            "placeId": self.snapshot.get("placeId"),
            "scanId": self.snapshot.get("scanId"),
            "gameName": self.snapshot.get("gameName"),
            "analysisStatus": self.analysis.get("status"),
            "recommendationCount": len(self.recommendations),
            "generatedVersionCount": len(self.generated_versions),
            "lastJobId": self.last_job_id,
        }
        if include_snapshot:
            payload["inspectionSnapshot"] = self.snapshot
        if include_versions:
            versions: list[dict[str, Any]] = []
            for item in self.generated_versions:
                if not isinstance(item, dict):
                    continue
                current = dict(item)
                if not include_scripts:
                    current.pop("script", None)
                versions.append(current)
            payload["generatedVersions"] = versions
        return payload


@dataclass
class SessionJobRecord:
    job_id: str
    session_id: str
    selected_feature_ids: list[str]
    custom_request: str
    revision_of_version_id: Optional[str]
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    retries_used: int = 0
    max_retries: int = 0
    error: Optional[str] = None
    result: Optional[dict[str, Any]] = None

    def snapshot(self, *, include_result: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "jobId": self.job_id,
            "sessionId": self.session_id,
            "status": self.status,
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "retriesUsed": self.retries_used,
            "maxRetries": self.max_retries,
            "error": self.error,
            "selectedFeatureIds": list(self.selected_feature_ids),
            "customRequest": self.custom_request,
            "revisionOfVersionId": self.revision_of_version_id,
        }
        if include_result:
            payload["result"] = self.result
        return payload


@dataclass
class FeedbackRecord:
    feedback_id: str
    created_at: float
    place_id: Optional[int]
    scan_id: Optional[str]
    feature_id: Optional[str]
    strategy_id: Optional[str]
    status: str
    runtime_errors: list[str] = field(default_factory=list)
    missing_objects: list[str] = field(default_factory=list)
    failed_interactions: list[str] = field(default_factory=list)
    successful_interactions: list[str] = field(default_factory=list)
    navigation_failures: list[str] = field(default_factory=list)
    executor_compatibility_issues: list[str] = field(default_factory=list)
    observed_changes: list[str] = field(default_factory=list)
    gameplay_verified: bool = False
    server_outcome_verified: bool = False
    notes: Optional[str] = None

    def key(self) -> str:
        return "|".join([
            str(self.place_id or ""),
            str(self.scan_id or ""),
            str(self.feature_id or ""),
            str(self.strategy_id or ""),
        ])

    def to_dict(self) -> dict[str, Any]:
        return {
            "feedbackId": self.feedback_id,
            "createdAt": self.created_at,
            "placeId": self.place_id,
            "scanId": self.scan_id,
            "featureId": self.feature_id,
            "strategyId": self.strategy_id,
            "status": self.status,
            "runtimeErrors": self.runtime_errors,
            "missingObjects": self.missing_objects,
            "failedInteractions": self.failed_interactions,
            "successfulInteractions": self.successful_interactions,
            "navigationFailures": self.navigation_failures,
            "executorCompatibilityIssues": self.executor_compatibility_issues,
            "observedChanges": self.observed_changes,
            "gameplayVerified": self.gameplay_verified,
            "serverOutcomeVerified": self.server_outcome_verified,
            "notes": self.notes,
        }


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def _response_output_text(payload: dict[str, Any]) -> str:
    output_text = payload.get("output_text")
    if isinstance(output_text, str):
        return output_text
    if isinstance(output_text, list):
        return "\n".join(str(item) for item in output_text)
    chunks: list[str] = []
    output = payload.get("output")
    if not isinstance(output, list):
        return ""
    for message in output:
        if not isinstance(message, dict):
            continue
        for content in message.get("content") or []:
            if not isinstance(content, dict):
                continue
            text = content.get("text")
            if isinstance(text, str):
                chunks.append(text)
    return "\n".join(chunks)


def _extract_first_json_object(text: str) -> Optional[dict[str, Any]]:
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _json_clone(value: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(value, sort_keys=True, ensure_ascii=False))


def _analysis_cache_signature(bundle: "EvidenceBundle", route_plan: RoutePlan) -> str:
    payload = {
        "mode": bundle.mode,
        "placeId": bundle.place_id,
        "scanId": bundle.scan_id,
        "complexity": route_plan.complexity,
        "generationReadiness": bundle.generation_readiness,
        "manifestReadiness": bundle.manifest_readiness,
        "releaseManifest": bundle.release_manifest,
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()



@dataclass(frozen=True)
class RoutePlan:
    complexity: str
    analysis_models: tuple[str, ...]
    generation_models: tuple[str, ...]
    repair_models: tuple[str, ...]
    expected_cost_scores: dict[str, float]


_HARD_REASONING_TERMS = {
    "combat", "shoot", "reload", "weapon", "aim", "projectile", "recoil",
    "tracking", "automation", "autofarm", "workflow", "integration", "inference",
}


def _bounded_ratio(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not 0.0 <= value <= 1.0:
        return default
    return value


def _route_complexity(bundle: EvidenceBundle) -> str:
    if bundle.mode == "manifest-only" or not isinstance(bundle.generation_readiness, dict):
        return "low"
    readiness = bundle.generation_readiness
    request = readiness.get("request") if isinstance(readiness.get("request"), dict) else {}
    request_text = request.get("request") if isinstance(request.get("request"), str) else ""

    score = 0
    tokens = set(re.findall(r"[a-z0-9]+", request_text.lower()))
    score += sum(term in tokens for term in _HARD_REASONING_TERMS)

    workflow_selection = readiness.get("workflowSelection")
    diagnostics = (workflow_selection.get("planningDiagnostics")
                   if isinstance(workflow_selection, dict) else None)
    if isinstance(diagnostics, dict):
        if int(diagnostics.get("executionReadyWorkflows") or 0) >= 2:
            score += 1
        if int(diagnostics.get("generationReadySteps") or 0) >= 6:
            score += 1
        if int(diagnostics.get("workflowCandidates") or 0) >= 4:
            score += 1

    blockers = (readiness.get("requestFeatureReadiness", {}).get("explicitBlockers")
                if isinstance(readiness.get("requestFeatureReadiness"), dict) else [])
    if isinstance(blockers, list) and len(blockers) >= 12:
        score += 1

    if score >= 4:
        return "hard"
    if score >= 2:
        return "standard"
    return "low"


def _effective_model_scores() -> dict[str, float]:
    multipliers = {
        "economy": _env_float("LYCOLES_ROUTE_COST_MULTIPLIER_ECONOMY", 1.0),
        "coding": _env_float("LYCOLES_ROUTE_COST_MULTIPLIER_CODING", 2.4),
        "reasoning": _env_float("LYCOLES_ROUTE_COST_MULTIPLIER_REASONING", 4.8),
    }
    retry_rates = {
        "economy": _bounded_ratio("LYCOLES_ROUTE_RETRY_RATE_ECONOMY", 0.03),
        "coding": _bounded_ratio("LYCOLES_ROUTE_RETRY_RATE_CODING", 0.015),
        "reasoning": _bounded_ratio("LYCOLES_ROUTE_RETRY_RATE_REASONING", 0.01),
    }
    failure_rates = {
        "economy": _bounded_ratio("LYCOLES_ROUTE_FAILURE_RATE_ECONOMY", 0.004),
        "coding": _bounded_ratio("LYCOLES_ROUTE_FAILURE_RATE_CODING", 0.002),
        "reasoning": _bounded_ratio("LYCOLES_ROUTE_FAILURE_RATE_REASONING", 0.0015),
    }
    return {
        role: multipliers[role] * (1.0 + retry_rates[role] * 1.5 + failure_rates[role] * 6.0)
        for role in ("economy", "coding", "reasoning")
    }


def _ordered_roles(base_roles: tuple[str, ...], scores: dict[str, float]) -> tuple[str, ...]:
    unique = []
    seen = set()
    for role in base_roles:
        if role not in seen:
            seen.add(role)
            unique.append(role)
    unique.sort(key=lambda role: (scores.get(role, float("inf")), base_roles.index(role)))
    return tuple(unique)


def _build_route_plan(bundle: EvidenceBundle, routes: ModelRouteConfig) -> RoutePlan:
    complexity = _route_complexity(bundle)
    scores = _effective_model_scores()
    role_to_model = {
        "economy": routes.analysis_model,
        "coding": routes.generation_model,
        "reasoning": routes.reasoning_model,
    }

    if complexity == "hard":
        analysis_roles = ("coding", "reasoning", "economy")
        generation_roles = ("reasoning", "coding", "economy")
        repair_roles = ("reasoning", "coding", "economy")
        analysis_models = tuple(role_to_model[role] for role in analysis_roles)
        generation_models = tuple(role_to_model[role] for role in generation_roles)
        repair_models = tuple(role_to_model[role] for role in repair_roles)
    else:
        analysis_roles = ("economy", "coding") if complexity == "low" else ("economy", "coding", "reasoning")
        generation_roles = ("coding", "economy", "reasoning") if complexity == "low" else (
            "coding", "reasoning", "economy")
        repair_roles = generation_roles
        analysis_models = tuple(role_to_model[role] for role in _ordered_roles(analysis_roles, scores))
        generation_models = tuple(role_to_model[role] for role in _ordered_roles(generation_roles, scores))
        repair_models = tuple(role_to_model[role] for role in _ordered_roles(repair_roles, scores))

    return RoutePlan(
        complexity=complexity,
        analysis_models=analysis_models,
        generation_models=generation_models,
        repair_models=repair_models,
        expected_cost_scores={
            role_to_model[role]: round(scores[role], 6)
            for role in ("economy", "coding", "reasoning")
        },
    )



def _apply_stage_usage(usage: UsageLedger, stage: str, metrics: dict[str, Any]) -> None:
    tokens = int(metrics.get("tokens", 0))
    cost = float(metrics.get("costGbp", 0.0))
    attempts = int(metrics.get("attempts", 0))
    retries = int(metrics.get("retriesUsed", 0))
    if stage == "analysis":
        usage.analysis_tokens += tokens
        usage.analysis_cost_gbp += cost
        usage.analysis_attempts += max(0, attempts)
        usage.analysis_retries += max(0, retries)
    elif stage == "generation":
        usage.generation_tokens += tokens
        usage.generation_cost_gbp += cost
        usage.generation_attempts += max(0, attempts)
        usage.generation_retries += max(0, retries)
    elif stage == "repair":
        usage.repair_tokens += tokens
        usage.repair_cost_gbp += cost
        usage.repair_attempts += max(0, attempts)
        usage.repair_retries += max(0, retries)



def _strip_lua_fences(text: str) -> str:
    cleaned = text.strip()
    if not cleaned.startswith("```"):
        return cleaned
    cleaned = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _bounded_text(value: Any, max_len: int = 240) -> Optional[str]:
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split())
    if not normalized:
        return None
    return normalized[:max_len]



def _bounded_string_list(values: Any, *, limit: int, max_len: int = 120) -> list[str]:
    if not isinstance(values, list):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = _bounded_text(item, max_len)
        if text is None:
            continue
        lowered = text.casefold()
        if lowered in seen:
            continue
        seen.add(lowered)
        result.append(text)
        if len(result) >= limit:
            break
    return result



def _bundle_prompt_summary(bundle: EvidenceBundle) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "mode": bundle.mode,
        "placeId": bundle.place_id,
        "scanId": bundle.scan_id,
        "verificationPolicy": {
            "runtimeVerified": False,
            "gameplayVerified": False,
            "serverAuthorityVerified": False,
            "causalityProven": False,
            "actionOutcomesVerified": False,
        },
        "observationOverlays": {
            "normalizedOverlayFileCount": len(bundle.normalized_observation_paths),
            "overlayWarnings": _bounded_string_list(bundle.warnings, limit=8, max_len=180),
        },
    }

    release_manifest = bundle.release_manifest if isinstance(bundle.release_manifest, dict) else {}
    feature_evidence = release_manifest.get("featureEvidence") if isinstance(release_manifest.get("featureEvidence"), dict) else {}
    if feature_evidence:
        snapshot = {}
        for feature_name in sorted(feature_evidence)[:24]:
            value = feature_evidence.get(feature_name)
            if not isinstance(value, dict):
                continue
            snapshot[feature_name] = {
                "status": _bounded_text(value.get("status"), 80),
                "confidence": _bounded_text(value.get("confidence"), 120),
            }
        if snapshot:
            summary["featureEvidenceSnapshot"] = snapshot

    if bundle.generation_readiness:
        readiness = bundle.generation_readiness
        request = readiness.get("request") if isinstance(readiness.get("request"), dict) else {}
        request_feature = (
            readiness.get("requestFeatureReadiness")
            if isinstance(readiness.get("requestFeatureReadiness"), dict)
            else {}
        )
        workflow_evidence = (
            request_feature.get("workflowEvidence")
            if isinstance(request_feature.get("workflowEvidence"), dict)
            else {}
        )

        generated = []
        for capability in readiness.get("generatedCapabilities") or []:
            if not isinstance(capability, dict):
                continue
            generated.append({
                "id": _bounded_text(capability.get("id"), 80),
                "kind": _bounded_text(capability.get("kind"), 80),
                "targetLabel": _bounded_text(capability.get("targetLabel"), 120),
                "targetPath": _bounded_text(capability.get("targetPath"), 220),
                "targetFeature": _bounded_text(capability.get("targetFeature"), 80),
                "selectedOutcomeKey": _bounded_text(capability.get("selectedOutcomeKey"), 160),
                "expectedChange": _bounded_text(capability.get("expectedChange"), 180),
                "commands": _bounded_string_list(capability.get("commands"), limit=8, max_len=80),
            })
            if len(generated) >= 12:
                break

        unavailable = []
        for item in readiness.get("unavailableRequestedBehavior") or []:
            if not isinstance(item, dict):
                continue
            unavailable.append({
                "id": _bounded_text(item.get("id"), 120),
                "reason": _bounded_text(item.get("reason"), 220),
                "missingDependencies": _bounded_string_list(item.get("missingDependencies"), limit=8, max_len=120),
                "suggestedEvidence": _bounded_string_list(item.get("suggestedEvidence"), limit=8, max_len=120),
            })
            if len(unavailable) >= 12:
                break

        feature_evidence_summary = []
        feature_evidence_block = (
            request_feature.get("featureEvidence")
            if isinstance(request_feature.get("featureEvidence"), dict)
            else {}
        )
        for item in feature_evidence_block.get("matchedFeatures") or []:
            if not isinstance(item, dict):
                continue
            feature_evidence_summary.append({
                "feature": _bounded_text(item.get("feature"), 80),
                "evidenceClassification": _bounded_text(item.get("evidenceClassification"), 120),
                "representativeTargetPath": _bounded_text(item.get("representativeTargetPath"), 220),
                "observedControlTypes": _bounded_string_list(item.get("observedControlTypes"), limit=6, max_len=80),
                "requestActionSemanticsAligned": item.get("requestActionSemanticsAligned") is True,
                "observableOutcomeCandidates": int(item.get("observableOutcomeCandidates") or 0),
                "featureStateCorrelations": int(item.get("featureStateCorrelations") or 0),
            })
            if len(feature_evidence_summary) >= 10:
                break

        workflow_selection = readiness.get("workflowSelection") if isinstance(readiness.get("workflowSelection"), dict) else {}
        candidate_summaries = []
        for candidate in workflow_selection.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            candidate_summaries.append({
                "candidateId": _bounded_text(candidate.get("candidateId"), 120),
                "selected": candidate.get("selected") is True,
                "executionMode": _bounded_text(candidate.get("executionMode"), 80),
                "stepCount": int(candidate.get("stepCount") or 0),
                "requestMatchScore": int(candidate.get("requestMatchScore") or 0),
                "requestMatchedTerms": _bounded_string_list(candidate.get("requestMatchedTerms"), limit=8, max_len=80),
                "selectionReason": _bounded_text(candidate.get("selectionReason"), 120),
            })
            if len(candidate_summaries) >= 6:
                break

        summary["request"] = {
            "status": _bounded_text(request.get("status"), 100),
            "requestText": _bounded_text(request.get("request"), 220),
            "supportedSubset": _bounded_string_list(request.get("supportedSubset"), limit=12, max_len=120),
            "fullRequestImplemented": request.get("fullRequestImplemented") is True,
            "runtimeVerified": request.get("runtimeVerified") is True,
            "gameplayVerified": request.get("gameplayVerified") is True,
        }
        summary["generationCapabilities"] = {
            "generated": generated,
            "unavailableRequestedBehavior": unavailable,
            "discoveryOnlyCount": len(readiness.get("discoveryOnlyCapabilities") or []),
        }
        summary["requestFeatureEvidence"] = {
            "status": _bounded_text(request_feature.get("status"), 120),
            "requestedTerms": _bounded_string_list(request_feature.get("requestedTerms"), limit=24, max_len=80),
            "explicitBlockers": _bounded_string_list(request_feature.get("explicitBlockers"), limit=20, max_len=120),
            "matchedFeatures": feature_evidence_summary,
            "nameMatchingSufficientForImplementation": request_feature.get("nameMatchingSufficientForImplementation") is True,
            "temporalCorrelationSufficientForImplementation": request_feature.get("temporalCorrelationSufficientForImplementation") is True,
        }
        summary["workflowPlanning"] = {
            "available": workflow_selection.get("available") is True,
            "selectedCandidateId": _bounded_text(workflow_selection.get("selectedCandidateId"), 120),
            "totalCandidates": int(workflow_selection.get("totalCandidates") or 0),
            "shownCandidates": int(workflow_selection.get("shownCandidates") or 0),
            "omittedCandidates": int(workflow_selection.get("omittedCandidates") or 0),
            "candidates": candidate_summaries,
            "executionContractValid": workflow_evidence.get("executionContractValid") is True,
            "readyForControlledTesting": workflow_evidence.get("readyForControlledTesting") is True,
        }

        expected_outcomes = []
        acceptance_criteria = []
        for capability in generated:
            outcome_key = _bounded_text(capability.get("selectedOutcomeKey"), 160)
            expected_change = _bounded_text(capability.get("expectedChange"), 180)
            if outcome_key:
                expected_outcomes.append(outcome_key)
            if not capability.get("id"):
                continue
            acceptance_criteria.append({
                "id": capability.get("id"),
                "kind": capability.get("kind"),
                "targetPath": capability.get("targetPath"),
                "expectedOutcomeKey": outcome_key,
                "expectedChange": expected_change,
                "verificationMode": "controlled-runtime-harness",
                "runtimeVerified": False,
                "gameplayVerified": False,
            })
            if len(acceptance_criteria) >= 12:
                break

        missing_dependencies = []
        blocked_criteria = []
        for item in unavailable:
            blocked_criteria.append({
                "id": item.get("id"),
                "reason": item.get("reason"),
                "missingDependencies": item.get("missingDependencies", []),
                "suggestedEvidence": item.get("suggestedEvidence", []),
            })
            for dependency in item.get("missingDependencies", []):
                if dependency not in missing_dependencies:
                    missing_dependencies.append(dependency)

        revision_checklist = [
            "Use only observed paths and documented control mechanisms.",
            "Implement every criterion in functionalAcceptance.criteria before adding extras.",
            "Do not claim runtime/gameplay/server verification without explicit evidence.",
            "Return unsupported behavior as blocked criteria with dependency evidence requests.",
        ]
        summary["functionalAcceptance"] = {
            "criteria": acceptance_criteria,
            "blockedCriteria": blocked_criteria,
            "expectedOutcomeKeys": expected_outcomes,
        }
        summary["dependencyContracts"] = {
            "missingDependencies": missing_dependencies,
            "unavailableBehaviorIds": [item.get("id") for item in unavailable if item.get("id")],
            "explicitBlockers": _bounded_string_list(request_feature.get("explicitBlockers"), limit=20, max_len=120),
        }
        summary["stateTransitionContracts"] = {
            "expectedOutcomeKeys": expected_outcomes,
            "requestStatus": _bounded_text(request.get("status"), 100),
            "workflowExecutionContractValid": workflow_evidence.get("executionContractValid") is True,
            "workflowReadyForControlledTesting": workflow_evidence.get("readyForControlledTesting") is True,
        }
        summary["revisionPackage"] = {
            "revisionChecklist": revision_checklist,
            "acceptanceCriteriaCount": len(acceptance_criteria),
            "blockedCriteriaCount": len(blocked_criteria),
        }
    elif bundle.manifest_readiness:
        readiness = bundle.manifest_readiness
        generation_readiness = (
            readiness.get("generationReadiness")
            if isinstance(readiness.get("generationReadiness"), dict)
            else {}
        )
        summary["manifestReadiness"] = {
            "status": _bounded_text(generation_readiness.get("status"), 120),
            "blockers": _bounded_string_list(generation_readiness.get("blockers"), limit=24, max_len=120),
            "outcomeCandidates": _bounded_string_list(readiness.get("outcomeCandidates"), limit=20, max_len=120),
        }
    return summary


class BaseLLMProvider:
    def info(self) -> ProviderInfo:
        raise NotImplementedError

    def analyze(self, _: EvidenceBundle, __: str) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
        return None, {"tokens": 0, "costGbp": 0.0}

    def generate(self, _: EvidenceBundle, __: dict[str, Any], ___: str) -> tuple[Optional[str], dict[str, Any]]:
        return None, {"tokens": 0, "costGbp": 0.0}

    def repair(self, code: str, _: dict[str, Any], __: str) -> tuple[str, dict[str, Any]]:
        return code, {"tokens": 0, "costGbp": 0.0}


class DeterministicLLMProvider(BaseLLMProvider):
    def __init__(self, reason: str = "deterministic mode selected") -> None:
        self._info = ProviderInfo(provider="deterministic", enabled=False, reason=reason)

    def info(self) -> ProviderInfo:
        return self._info


class OpenAICompatibleProvider(BaseLLMProvider):
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        timeout_seconds: float,
        retries: int,
        cost_config: ProviderCostConfig,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._retries = max(0, retries)
        self._cost_config = cost_config
        self._info = ProviderInfo(provider="openai-compatible", enabled=True, reason="provider configured")

    def info(self) -> ProviderInfo:
        return self._info

    def _usage(self, payload: dict[str, Any], stage: str, meta: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        tokens = int(usage.get("total_tokens") or 0)
        if stage == "analysis":
            rate = self._cost_config.analysis_cost_gbp_per_1k_tokens
        elif stage == "generation":
            rate = self._cost_config.generation_cost_gbp_per_1k_tokens
        else:
            rate = self._cost_config.repair_cost_gbp_per_1k_tokens
        metadata = meta if isinstance(meta, dict) else {}
        return {
            "tokens": tokens,
            "costGbp": (tokens / 1000.0) * rate,
            "attempts": int(metadata.get("attempts") or 1),
            "retriesUsed": int(metadata.get("retriesUsed") or 0),
            "transientFailures": int(metadata.get("transientFailures") or 0),
        }

    def _call_responses_api(self, model: str, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], dict[str, Any]]:
        endpoint = f"{self._base_url}/responses"
        payload = {
            "model": model,
            "input": [
                {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
                {"role": "user", "content": [{"type": "input_text", "text": user_prompt}]},
            ],
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        transient = {408, 425, 429, 500, 502, 503, 504}
        last_error: Optional[str] = None
        transient_failures = 0
        for attempt in range(self._retries + 1):
            request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self._timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                    return payload, {
                        "attempts": attempt + 1,
                        "retriesUsed": attempt,
                        "transientFailures": transient_failures,
                    }
            except urllib.error.HTTPError as exc:
                status = exc.code
                text = exc.read().decode("utf-8", errors="replace")
                exc.close()
                last_error = f"HTTP {status}: {text[:400]}"
                if status in transient:
                    transient_failures += 1
                if status not in transient or attempt == self._retries:
                    raise ValueError(f"Provider request failed: {last_error}") from None
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = str(exc)
                transient_failures += 1
                if attempt == self._retries:
                    raise ValueError(f"Provider request failed: {last_error}") from None
            time.sleep(0.4 * (2 ** attempt))
        raise ValueError(f"Provider request failed: {last_error or 'unknown error'}")

    def analyze(self, bundle: EvidenceBundle, model: str) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
        system_prompt = (
            "You are Lycoles feature-analysis AI. Return only one JSON object. "
            "Never claim runtime/gameplay/server authority verification. "
            "Use only supplied evidence and separate confirmed observations from hypotheses."
        )
        user_prompt = (
            "Analyze this Roblox inspection evidence package and return JSON with keys: "
            "candidateFeatures (array of short strings), risks (array), notes (array), "
            "dependencies (array), unsupportedFeatures (array), and evidenceTraceability "
            "(array of objects with feature and evidencePath).\n"
            "Treat explicit blockers and unavailableRequestedBehavior as hard constraints.\n"
            f"Evidence:\n{json.dumps(_bundle_prompt_summary(bundle), ensure_ascii=False)}"
        )
        payload, meta = self._call_responses_api(model, system_prompt, user_prompt)
        text = _response_output_text(payload)
        parsed = _extract_first_json_object(text)
        return (parsed if isinstance(parsed, dict) else None), self._usage(payload, "analysis", meta)

    def generate(self, bundle: EvidenceBundle, analysis: dict[str, Any], model: str) -> tuple[Optional[str], dict[str, Any]]:
        system_prompt = (
            "You are Lycoles script-generation AI. Output only Lua/Luau source code. "
            "Do not fabricate server-authoritative capabilities. "
            "Preserve explicit unsupported-feature notices whenever evidence is insufficient."
        )
        user_prompt = (
            "Generate a Roblox Lua/Luau script with a functional GUI from this evidence package. "
            "Include duplicate-execution protection, nil-safe lookups, and fail-closed guards. "
            "Use only observed interfaces and workflow contracts in evidence. "
            "Do not invent remotes, hidden APIs, or missing dependencies. "
            "Add short traceability comments that map major behaviors to observed evidence paths.\n"
            f"Evidence:\n{json.dumps(_bundle_prompt_summary(bundle), ensure_ascii=False)}\n"
            f"Analysis:\n{json.dumps(analysis, ensure_ascii=False)}"
        )
        payload, meta = self._call_responses_api(model, system_prompt, user_prompt)
        text = _strip_lua_fences(_response_output_text(payload))
        return (text or None), self._usage(payload, "generation", meta)

    def repair(self, code: str, analysis: dict[str, Any], model: str) -> tuple[str, dict[str, Any]]:
        system_prompt = (
            "You are Lycoles repair AI. Output only fixed Lua/Luau source code. "
            "Preserve place guard and safe client-only behavior."
        )
        user_prompt = (
            "Repair this Lua/Luau script so it remains client-safe and preserves behavior.\n"
            f"Analysis context: {json.dumps(analysis, ensure_ascii=False)}\n"
            f"Code:\n{code}"
        )
        payload, meta = self._call_responses_api(model, system_prompt, user_prompt)
        text = _strip_lua_fences(_response_output_text(payload))
        return (text or code), self._usage(payload, "repair", meta)


class AnthropicClaudeProvider(BaseLLMProvider):
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        retries: int,
        cost_config: ProviderCostConfig,
        base_url: str,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._retries = max(0, retries)
        self._cost_config = cost_config
        self._base_url = base_url.rstrip("/")
        self._info = ProviderInfo(provider="anthropic-claude", enabled=True, reason="provider configured")

    def info(self) -> ProviderInfo:
        return self._info

    def _usage(self, payload: dict[str, Any], stage: str, meta: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        tokens = input_tokens + output_tokens
        if stage == "analysis":
            rate = self._cost_config.analysis_cost_gbp_per_1k_tokens
        elif stage == "generation":
            rate = self._cost_config.generation_cost_gbp_per_1k_tokens
        else:
            rate = self._cost_config.repair_cost_gbp_per_1k_tokens
        metadata = meta if isinstance(meta, dict) else {}
        return {
            "tokens": tokens,
            "costGbp": (tokens / 1000.0) * rate,
            "attempts": int(metadata.get("attempts") or 1),
            "retriesUsed": int(metadata.get("retriesUsed") or 0),
            "transientFailures": int(metadata.get("transientFailures") or 0),
        }

    def _extract_text(self, payload: dict[str, Any]) -> str:
        content = payload.get("content") if isinstance(payload.get("content"), list) else []
        chunks: list[str] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "text":
                continue
            text = item.get("text")
            if isinstance(text, str):
                chunks.append(text)
        return "\n".join(chunks)

    def _call_messages_api(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], dict[str, Any]]:
        endpoint = f"{self._base_url}/messages"
        payload = {
            "model": self._model,
            "max_tokens": 2000,
            "system": system_prompt,
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": user_prompt}]},
            ],
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        transient = {408, 425, 429, 500, 502, 503, 504}
        last_error: Optional[str] = None
        transient_failures = 0

        for attempt in range(self._retries + 1):
            request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self._timeout_seconds) as response:
                    data = json.loads(response.read().decode("utf-8"))
                    return data, {
                        "attempts": attempt + 1,
                        "retriesUsed": attempt,
                        "transientFailures": transient_failures,
                    }
            except urllib.error.HTTPError as exc:
                status = exc.code
                text = exc.read().decode("utf-8", errors="replace")
                exc.close()
                last_error = f"HTTP {status}: {text[:400]}"
                if status in transient:
                    transient_failures += 1
                if status not in transient or attempt == self._retries:
                    raise ValueError(f"Provider request failed: {last_error}") from None
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = str(exc)
                transient_failures += 1
                if attempt == self._retries:
                    raise ValueError(f"Provider request failed: {last_error}") from None
            time.sleep(0.4 * (2 ** attempt))

        raise ValueError(f"Provider request failed: {last_error or 'unknown error'}")

    def analyze(self, bundle: EvidenceBundle, model: str) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
        del model
        system_prompt = (
            "You are Lycoles feature-analysis AI. Return only one JSON object. "
            "Never claim runtime/gameplay/server authority verification. "
            "Use only supplied evidence and separate confirmed observations from hypotheses."
        )
        user_prompt = (
            "Analyze this Roblox inspection evidence package and return JSON with keys: "
            "candidateFeatures (array of short strings), risks (array), notes (array), "
            "dependencies (array), unsupportedFeatures (array), and evidenceTraceability "
            "(array of objects with feature and evidencePath).\n"
            "Treat explicit blockers and unavailableRequestedBehavior as hard constraints.\n"
            f"Evidence:\n{json.dumps(_bundle_prompt_summary(bundle), ensure_ascii=False)}"
        )
        payload, meta = self._call_messages_api(system_prompt, user_prompt)
        parsed = _extract_first_json_object(self._extract_text(payload))
        return (parsed if isinstance(parsed, dict) else None), self._usage(payload, "analysis", meta)

    def generate(self, bundle: EvidenceBundle, analysis: dict[str, Any], model: str) -> tuple[Optional[str], dict[str, Any]]:
        del model
        system_prompt = (
            "You are Lycoles script-generation AI. Output only Lua/Luau source code. "
            "Do not fabricate server-authoritative capabilities. "
            "Preserve explicit unsupported-feature notices whenever evidence is insufficient."
        )
        user_prompt = (
            "Generate a Roblox Lua/Luau script with a functional GUI from this evidence package. "
            "Include duplicate-execution protection, nil-safe lookups, and fail-closed guards. "
            "Use only observed interfaces and workflow contracts in evidence. "
            "Do not invent remotes, hidden APIs, or missing dependencies. "
            "Add short traceability comments that map major behaviors to observed evidence paths.\n"
            f"Evidence:\n{json.dumps(_bundle_prompt_summary(bundle), ensure_ascii=False)}\n"
            f"Analysis:\n{json.dumps(analysis, ensure_ascii=False)}"
        )
        payload, meta = self._call_messages_api(system_prompt, user_prompt)
        text = _strip_lua_fences(self._extract_text(payload))
        return (text or None), self._usage(payload, "generation", meta)

    def repair(self, code: str, analysis: dict[str, Any], model: str) -> tuple[str, dict[str, Any]]:
        del model
        system_prompt = (
            "You are Lycoles repair AI. Output only fixed Lua/Luau source code. "
            "Preserve place guard and safe client-only behavior."
        )
        user_prompt = (
            "Repair this Lua/Luau script so it remains client-safe and preserves behavior.\n"
            f"Analysis context: {json.dumps(analysis, ensure_ascii=False)}\n"
            f"Code:\n{code}"
        )
        payload, meta = self._call_messages_api(system_prompt, user_prompt)
        text = _strip_lua_fences(self._extract_text(payload))
        return (text or code), self._usage(payload, "repair", meta)


def _provider_from_environment() -> tuple[BaseLLMProvider, ProviderInfo]:
    provider = (os.environ.get("LYCOLES_LLM_PROVIDER") or "deterministic").strip().lower()
    if provider in {"", "deterministic", "none"}:
        value = DeterministicLLMProvider("deterministic provider selected")
        return value, value.info()

    if provider in {"openai", "openai-compatible"}:
        api_key = os.environ.get("LYCOLES_OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            value = DeterministicLLMProvider("missing OPENAI_API_KEY/LYCOLES_OPENAI_API_KEY")
            return value, ProviderInfo(provider="openai-compatible", enabled=False, reason=value.info().reason)
        base_url = os.environ.get("LYCOLES_OPENAI_BASE_URL", "https://api.openai.com/v1")
        timeout_seconds = _env_float("LYCOLES_OPENAI_TIMEOUT_SECONDS", 45.0)
        retries = int(_env_float("LYCOLES_OPENAI_RETRIES", 2.0))
        cost_config = ProviderCostConfig(
            analysis_cost_gbp_per_1k_tokens=_env_float("LYCOLES_ANALYSIS_COST_GBP_PER_1K", 0.0),
            generation_cost_gbp_per_1k_tokens=_env_float("LYCOLES_GENERATION_COST_GBP_PER_1K", 0.0),
            repair_cost_gbp_per_1k_tokens=_env_float("LYCOLES_REPAIR_COST_GBP_PER_1K", 0.0),
        )
        value = OpenAICompatibleProvider(
            api_key=api_key,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            retries=retries,
            cost_config=cost_config,
        )
        return value, value.info()

    if provider in {"anthropic", "claude", "anthropic-claude"}:
        if not _paid_llm_enabled_from_env():
            value = DeterministicLLMProvider(
                "LYCOLES_ENABLE_PAID_LLM is false; Anthropic API calls disabled until explicit approval"
            )
            return value, ProviderInfo(provider="anthropic-claude", enabled=False, reason=value.info().reason)
        api_key = os.environ.get("LYCOLES_ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            value = DeterministicLLMProvider("missing ANTHROPIC_API_KEY/LYCOLES_ANTHROPIC_API_KEY")
            return value, ProviderInfo(provider="anthropic-claude", enabled=False, reason=value.info().reason)
        model = (os.environ.get("LYCOLES_ANTHROPIC_MODEL") or "claude-sonnet-4-20250514").strip()
        timeout_seconds = _env_float("LYCOLES_ANTHROPIC_TIMEOUT_SECONDS", 45.0)
        retries = int(_env_float("LYCOLES_ANTHROPIC_RETRIES", 2.0))
        base_url = os.environ.get("LYCOLES_ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1")
        cost_config = ProviderCostConfig(
            analysis_cost_gbp_per_1k_tokens=_env_float("LYCOLES_ANALYSIS_COST_GBP_PER_1K", 0.0),
            generation_cost_gbp_per_1k_tokens=_env_float("LYCOLES_GENERATION_COST_GBP_PER_1K", 0.0),
            repair_cost_gbp_per_1k_tokens=_env_float("LYCOLES_REPAIR_COST_GBP_PER_1K", 0.0),
        )
        value = AnthropicClaudeProvider(
            api_key=api_key,
            model=model,
            timeout_seconds=timeout_seconds,
            retries=retries,
            cost_config=cost_config,
            base_url=base_url,
        )
        return value, value.info()

    value = DeterministicLLMProvider(f"unsupported provider '{provider}'")
    return value, ProviderInfo(provider=provider, enabled=False, reason=value.info().reason)


class EvidenceProcessor:
    def __init__(self) -> None:
        self._build_release = _load_local_module("build_release.py", "lycoles_build_release")
        self._replay_import = _load_local_module("evidence_replay_import.py", "lycoles_evidence_replay")

    @staticmethod
    def _scan_id_from_manifest(manifest: dict[str, Any]) -> Optional[str]:
        scan_id = manifest.get("scanId")
        if isinstance(scan_id, str) and scan_id:
            return scan_id
        integrity = manifest.get("integrity")
        if isinstance(integrity, dict):
            value = integrity.get("scanId")
            if isinstance(value, str) and value:
                return value
        return None

    @staticmethod
    def _scan_metadata_from_parts_dir(parts_dir: Path) -> tuple[Optional[int], Optional[str]]:
        for candidate in sorted(parts_dir.glob("*part-*.json"))[:5]:
            try:
                payload = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict):
                continue
            place_id = payload.get("placeId") if isinstance(payload.get("placeId"), int) else None
            scan_id = payload.get("scanId") if isinstance(payload.get("scanId"), str) else None
            return place_id, scan_id
        return None, None

    @staticmethod
    def _resolve_manifest_input_path(path: Path) -> Path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("manifest evidence must be a JSON object")
        schema = payload.get("schemaVersion")
        if schema == "30.6.manifest-assisted-workflow.5":
            source = payload.get("sourceManifest")
            if not isinstance(source, str) or not source.strip():
                raise ValueError("manifest-assisted workflow evidence is missing sourceManifest")
            candidates = [
                (path.parent / source).resolve(),
                Path(source).expanduser().resolve(),
                (Path.cwd() / source).resolve(),
            ]
            candidate = next((item for item in candidates if item.is_file()), None)
            if candidate is None:
                raise ValueError(
                    "manifest-assisted workflow sourceManifest is unavailable: "
                    f"{source}"
                )
            return candidate
        return path

    @staticmethod
    def _collect_observation_inputs(paths: tuple[Path, ...]) -> tuple[list[Path], list[Path]]:
        observation_dirs: list[Path] = []
        observation_files: list[Path] = []
        for path in paths:
            if path.is_dir():
                observation_dirs.append(path)
            elif path.is_file():
                observation_files.append(path)
            else:
                raise ValueError(f"Observation path not found: {path}")
        return observation_dirs, observation_files

    @staticmethod
    def _combine_split_observation_files(
        observation_files: list[Path],
        *,
        output_dir: Path,
        warnings: list[str],
    ) -> list[Path]:
        part_pattern = re.compile(
            r"^(?P<base>.+)_Part_(?P<index>\d+)_of_(?P<total>\d+)(?P<ext>\.[^.]+)$",
            re.IGNORECASE,
        )
        grouped: dict[tuple[str, str, str], list[tuple[int, int, Path]]] = {}
        passthrough: list[Path] = []
        for path in observation_files:
            match = part_pattern.match(path.name)
            if not match:
                passthrough.append(path)
                continue
            total = int(match.group("total"))
            index = int(match.group("index"))
            if total <= 1:
                passthrough.append(path)
                continue
            key = (str(path.parent.resolve()), match.group("base"), match.group("ext"))
            grouped.setdefault(key, []).append((index, total, path))

        if not grouped:
            return observation_files

        normalized_dir = output_dir / "normalized-observations"
        normalized_dir.mkdir(parents=True, exist_ok=True)
        combined_paths: list[Path] = []

        for key, entries in sorted(grouped.items()):
            _parent, base_name, ext = key
            totals = {total for _, total, _ in entries}
            expected_total = max(totals) if totals else 0
            indexes = {index for index, _, _ in entries}
            if len(totals) != 1 or expected_total < 2 or indexes != set(range(1, expected_total + 1)):
                warnings.append(
                    f"Observation split sequence incomplete; using raw parts for {base_name} ({len(entries)} found, expected {expected_total})."
                )
                passthrough.extend(path for _, _, path in sorted(entries, key=lambda item: item[0]))
                continue
            ordered_entries = sorted(entries, key=lambda item: item[0])
            try:
                merged_text = "".join(path.read_text(encoding="utf-8") for _, _, path in ordered_entries)
            except OSError as exc:
                warnings.append(f"Failed reading split observation parts for {base_name}: {exc}")
                passthrough.extend(path for _, _, path in ordered_entries)
                continue

            merged_name = f"{base_name}_combined{ext}"
            merged_path = normalized_dir / merged_name
            merged_path.write_text(merged_text, encoding="utf-8")
            combined_paths.append(merged_path)
            warnings.append(
                f"Combined split observation parts into {merged_path.name} ({expected_total} parts)."
            )

        return sorted(passthrough + combined_paths, key=lambda item: str(item))

    @staticmethod
    def _normalize_dynamic_observation_payload(
        payload: dict[str, Any],
        *,
        source_name: str,
        warnings: list[str],
    ) -> tuple[dict[str, Any], bool]:
        export_kind = payload.get("exportKind")
        diagnostics = payload.get("sourceDiagnostics") if isinstance(payload.get("sourceDiagnostics"), dict) else {}
        scan_mode = diagnostics.get("scanMode")
        is_dynamic = export_kind == "dynamic-observations" or scan_mode == "dynamic-observations"
        if not is_dynamic:
            return payload, False

        normalized = _json_clone(payload)
        changed = False

        targeted = normalized.get("targetedCaptureSession")
        if not isinstance(targeted, dict):
            targeted = ((normalized.get("interactionDiagnostics") or {}).get("targetedCaptureSessionSummary")
                        if isinstance(normalized.get("interactionDiagnostics"), dict)
                        else None)
        samples = targeted.get("samples") if isinstance(targeted, dict) and isinstance(targeted.get("samples"), dict) else {}

        interaction_diagnostics = normalized.get("interactionDiagnostics")
        if not isinstance(interaction_diagnostics, dict):
            interaction_diagnostics = {}
            normalized["interactionDiagnostics"] = interaction_diagnostics

        observed_history = normalized.get("observedInteractionHistory")
        if not isinstance(observed_history, list):
            observed_history = []
            normalized["observedInteractionHistory"] = observed_history

        recent = interaction_diagnostics.get("recentInteractions")
        if not isinstance(recent, list):
            recent = []

        if not recent and not observed_history:
            synthetic_events: list[dict[str, Any]] = []
            for sample in samples.get("loadoutSnapshots") or []:
                if not isinstance(sample, dict):
                    continue
                hud_paths = [item for item in (sample.get("hudWeaponIndicatorPaths") or []) if isinstance(item, str)]
                state_changes = [
                    {"key": "equippedToolsCount", "after": len(sample.get("equippedTools") or [])},
                    {"key": "backpackToolsCount", "after": len(sample.get("backpackTools") or [])},
                    {"key": "hasCombatTool", "after": bool(sample.get("hasCombatTool") is True)},
                    {"key": "hudWeaponIndicators", "after": len(sample.get("hudWeaponIndicators") or [])},
                ]
                synthetic_events.append({
                    "featureCandidate": "inventory",
                    "controlType": "DynamicObservation.LoadoutSnapshot",
                    "actionKind": "observe",
                    "path": hud_paths[0] if hud_paths else "LocalPlayer.Backpack",
                    "stateChanges": state_changes,
                })
            for sample in samples.get("weaponSnapshots") or []:
                if not isinstance(sample, dict):
                    continue
                synthetic_events.append({
                    "featureCandidate": "combat",
                    "controlType": "DynamicObservation.WeaponSnapshot",
                    "actionKind": "observe",
                    "path": "LocalPlayer.Character",
                    "stateChanges": [
                        {"key": "weaponEquippedToolsCount", "after": len(sample.get("equippedTools") or [])},
                        {"key": "weaponHasCombatTool", "after": bool(sample.get("hasCombatTool") is True)},
                    ],
                })

            if synthetic_events:
                interaction_diagnostics["recentInteractions"] = synthetic_events
                normalized["observedInteractionHistory"] = list(synthetic_events)
                changed = True
                warnings.append(
                    f"Synthesized {len(synthetic_events)} interaction events from targeted samples for {source_name}."
                )

        features = normalized.get("features")
        if not isinstance(features, list) or not features:
            loadout_count = len([item for item in (samples.get("loadoutSnapshots") or []) if isinstance(item, dict)])
            weapon_count = len([item for item in (samples.get("weaponSnapshots") or []) if isinstance(item, dict)])
            objective_count = len([item for item in (samples.get("matchStateSamples") or []) if isinstance(item, dict)])
            entity_count = len([item for item in (samples.get("characterEntities") or []) if isinstance(item, dict)])
            camera_count = len([item for item in (samples.get("cameraCorrelations") or []) if isinstance(item, dict)])

            synthesized_features: list[dict[str, Any]] = []
            if loadout_count > 0:
                synthesized_features.append({
                    "feature": "inventory",
                    "interactionEvents": loadout_count,
                    "observedEvents": loadout_count,
                    "verifiedClientOutcomes": 0,
                    "clientCorroboratedEvents": 0,
                    "temporalTransitionEvents": 0,
                })
            if weapon_count > 0 or camera_count > 0:
                observed = max(weapon_count, camera_count)
                synthesized_features.append({
                    "feature": "combat",
                    "interactionEvents": observed,
                    "observedEvents": observed,
                    "verifiedClientOutcomes": 0,
                    "clientCorroboratedEvents": 0,
                    "temporalTransitionEvents": 0,
                })
            if objective_count > 0:
                synthesized_features.append({
                    "feature": "quests",
                    "interactionEvents": objective_count,
                    "observedEvents": objective_count,
                    "verifiedClientOutcomes": 0,
                    "clientCorroboratedEvents": 0,
                    "temporalTransitionEvents": 0,
                })
            if entity_count > 0:
                synthesized_features.append({
                    "feature": "progression",
                    "interactionEvents": entity_count,
                    "observedEvents": entity_count,
                    "verifiedClientOutcomes": 0,
                    "clientCorroboratedEvents": 0,
                    "temporalTransitionEvents": 0,
                })
            if synthesized_features:
                normalized["features"] = synthesized_features
                changed = True
                warnings.append(
                    f"Synthesized {len(synthesized_features)} feature overlays from targeted samples for {source_name}."
                )

        return normalized, changed

    def _materialize_observation_files(
        self,
        observation_files: list[Path],
        *,
        output_dir: Path,
        warnings: list[str],
    ) -> list[Path]:
        expanded_files = self._combine_split_observation_files(
            observation_files,
            output_dir=output_dir,
            warnings=warnings,
        )
        if not expanded_files:
            return []

        normalized_dir = output_dir / "normalized-observations"
        normalized_dir.mkdir(parents=True, exist_ok=True)

        result: list[Path] = []
        for path in expanded_files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError):
                result.append(path)
                continue
            if not isinstance(payload, dict):
                result.append(path)
                continue
            normalized_payload, changed = self._normalize_dynamic_observation_payload(
                payload,
                source_name=path.name,
                warnings=warnings,
            )
            if not changed:
                result.append(path)
                continue
            target = normalized_dir / f"{path.stem}.normalized.json"
            target.write_text(json.dumps(normalized_payload, ensure_ascii=False), encoding="utf-8")
            result.append(target)

        deduped: list[Path] = []
        seen: set[str] = set()
        for item in sorted(result, key=lambda value: str(value)):
            key = str(item.resolve())
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    @staticmethod
    def _partition_observation_overlay_files(
        observation_files: list[Path],
    ) -> tuple[list[Path], list[Path], list[str]]:
        dynamic_files: list[Path] = []
        targeted_files: list[Path] = []
        warnings: list[str] = []
        for path in observation_files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError):
                dynamic_files.append(path)
                continue
            if not isinstance(payload, dict):
                dynamic_files.append(path)
                continue

            export_kind = payload.get("exportKind")
            schema_version = payload.get("schemaVersion")
            diagnostics = payload.get("sourceDiagnostics") if isinstance(payload.get("sourceDiagnostics"), dict) else {}
            scan_mode = diagnostics.get("scanMode")

            is_targeted = (
                export_kind == "targeted-evidence-session"
                or (isinstance(schema_version, str) and schema_version.startswith("31.0.targeted-evidence-session"))
            )
            if is_targeted:
                targeted_files.append(path)
                warnings.append(
                    f"Targeted evidence session file excluded from build_release overlay parse and reserved for reconciliation: {path.name}"
                )
                continue

            if scan_mode == "dynamic-observations" or export_kind == "dynamic-observations":
                dynamic_files.append(path)
            else:
                dynamic_files.append(path)

        return dynamic_files, targeted_files, warnings

    def _build_multipart_bundle(
        self,
        *,
        parts_path: Path,
        output_dir: Path,
        requested_capability: Optional[str],
        observation_paths: tuple[Path, ...],
        warnings: list[str],
    ) -> EvidenceBundle:
        observation_dirs, observation_files = self._collect_observation_inputs(observation_paths)
        normalized_observation_files = self._materialize_observation_files(
            observation_files,
            output_dir=output_dir,
            warnings=warnings,
        )
        dynamic_observation_files, targeted_observation_files, partition_warnings = self._partition_observation_overlay_files(
            normalized_observation_files
        )
        reconciliation_observation_files = tuple(dynamic_observation_files + targeted_observation_files)
        if partition_warnings:
            warnings.extend(partition_warnings)
        try:
            manifest = self._build_release.build(
                parts_path,
                output_dir,
                requested_capability=requested_capability,
                observation_dirs=observation_dirs,
                observation_files=dynamic_observation_files,
            )
        except ValueError as exc:
            message = str(exc)
            if "Malformed interaction baseline timing" not in message:
                raise

            if observation_dirs or observation_files:
                warnings.append(
                    "Observation overlay ignored due to malformed baseline timing; falling back to baseline-only generation."
                )
                try:
                    manifest = self._build_release.build(
                        parts_path,
                        output_dir,
                        requested_capability=requested_capability,
                        observation_dirs=[],
                        observation_files=[],
                    )
                except ValueError as baseline_exc:
                    baseline_message = str(baseline_exc)
                    if "Malformed interaction baseline timing" not in baseline_message:
                        raise
                else:
                    readiness_path = output_dir / "generation-readiness.json"
                    script_path = output_dir / "LycolesGeneratedUtility.lua"
                    generation_readiness = json.loads(readiness_path.read_text(encoding="utf-8")) if readiness_path.exists() else None
                    module_contract_path = output_dir / "generated-module-contract.json"
                    generated_module_contract = json.loads(module_contract_path.read_text(encoding="utf-8")) if module_contract_path.exists() else None
                    generated_script = script_path.read_text(encoding="utf-8") if script_path.exists() else None
                    return EvidenceBundle(
                        mode="multipart",
                        place_id=manifest.get("placeId"),
                        scan_id=self._scan_id_from_manifest(manifest),
                        output_dir=output_dir,
                        release_manifest=manifest,
                        generation_readiness=generation_readiness,
                        generated_module_contract=generated_module_contract,
                        generated_script=generated_script,
                        warnings=warnings,
                        normalized_observation_paths=reconciliation_observation_files,
                    )

            warnings.append(
                "Baseline interactions include malformed timing; using manifest-readiness fallback with blocker reporting."
            )
            manifest_candidates = sorted(parts_path.glob("*manifest*.json"))
            if not manifest_candidates:
                place_id, scan_id = self._scan_metadata_from_parts_dir(parts_path)
                readiness = {
                    "schemaVersion": "30.6.synthetic-manifest-readiness.1",
                    "placeId": place_id,
                    "scanId": scan_id,
                    "generationReadiness": {
                        "status": "unsupported-by-current-evidence",
                        "blockers": [
                            "malformed_interaction_baseline_timing",
                            "full_multipart_report_unavailable",
                            "manifest_snapshot_missing",
                        ],
                    },
                    "claims": dict(FALSE_CLAIMS),
                }
                return EvidenceBundle(
                    mode="manifest-only",
                    place_id=place_id,
                    scan_id=scan_id,
                    output_dir=output_dir,
                    manifest_readiness=readiness,
                    warnings=warnings,
                )

            try:
                readiness = self._build_release.build_manifest_readiness(manifest_candidates[0], output_dir)
                place_id = readiness.get("placeId") if isinstance(readiness.get("placeId"), int) else None
                scan_id = readiness.get("scanId") if isinstance(readiness.get("scanId"), str) else None
            except Exception as manifest_exc:  # pylint: disable=broad-except
                place_id, scan_id = self._scan_metadata_from_parts_dir(parts_path)
                warnings.append(
                    f"Manifest-readiness parser rejected snapshot; synthesized fallback readiness ({manifest_exc})."
                )
                readiness = {
                    "schemaVersion": "30.6.synthetic-manifest-readiness.1",
                    "placeId": place_id,
                    "scanId": scan_id,
                    "generationReadiness": {
                        "status": "unsupported-by-current-evidence",
                        "blockers": [
                            "malformed_interaction_baseline_timing",
                            "full_multipart_report_unavailable",
                            "manifest_readiness_parser_rejected_snapshot",
                        ],
                    },
                    "claims": dict(FALSE_CLAIMS),
                }
            return EvidenceBundle(
                mode="manifest-only",
                place_id=place_id,
                scan_id=scan_id,
                output_dir=output_dir,
                manifest_readiness=readiness,
                warnings=warnings,
            )

        readiness_path = output_dir / "generation-readiness.json"
        script_path = output_dir / "LycolesGeneratedUtility.lua"
        generation_readiness = json.loads(readiness_path.read_text(encoding="utf-8")) if readiness_path.exists() else None
        module_contract_path = output_dir / "generated-module-contract.json"
        generated_module_contract = json.loads(module_contract_path.read_text(encoding="utf-8")) if module_contract_path.exists() else None
        generated_script = script_path.read_text(encoding="utf-8") if script_path.exists() else None
        return EvidenceBundle(
            mode="multipart",
            place_id=manifest.get("placeId"),
            scan_id=self._scan_id_from_manifest(manifest),
            output_dir=output_dir,
            release_manifest=manifest,
            generation_readiness=generation_readiness,
            generated_module_contract=generated_module_contract,
            generated_script=generated_script,
            warnings=warnings,
            normalized_observation_paths=reconciliation_observation_files,
        )


    def process(self, request: GenerationRequest, output_dir: Path) -> EvidenceBundle:
        output_dir.mkdir(parents=True, exist_ok=True)
        if request.evidence_kind == "manifest":
            manifest_path = self._resolve_manifest_input_path(request.evidence_path)
            readiness = self._build_release.build_manifest_readiness(manifest_path, output_dir)
            return EvidenceBundle(
                mode="manifest-only",
                place_id=readiness.get("placeId"),
                scan_id=readiness.get("scanId"),
                output_dir=output_dir,
                manifest_readiness=readiness,
            )

        if request.evidence_kind == "parts_dir":
            return self._build_multipart_bundle(
                parts_path=request.evidence_path,
                output_dir=output_dir,
                requested_capability=request.requested_capability,
                observation_paths=request.observation_paths,
                warnings=[],
            )

        if request.evidence_kind == "replay_package":
            replay = self._replay_import.load_replay_package(request.evidence_path)
            replay_baseline = replay.get("baseline") if isinstance(replay.get("baseline"), dict) else {}
            replay_warnings = [str(item) for item in (replay.get("warnings") or []) if isinstance(item, str)]
            replay_observation_paths = tuple(
                Path(item["resolvedPath"]).expanduser().resolve()
                for item in (replay.get("observations") or [])
                if isinstance(item, dict) and isinstance(item.get("resolvedPath"), str)
            )
            merged_observations = replay_observation_paths + tuple(request.observation_paths)

            if replay_baseline.get("mode") == "manifest-only":
                manifest_path_value = replay_baseline.get("manifestPath")
                if not isinstance(manifest_path_value, str) or not manifest_path_value:
                    raise ValueError("Replay package manifest-only baseline is missing manifestPath")
                manifest_path = Path(manifest_path_value).expanduser().resolve()
                readiness = self._build_release.build_manifest_readiness(manifest_path, output_dir)
                return EvidenceBundle(
                    mode="manifest-only",
                    place_id=readiness.get("placeId"),
                    scan_id=readiness.get("scanId"),
                    output_dir=output_dir,
                    manifest_readiness=readiness,
                    warnings=replay_warnings,
                )

            parts_dir_value = replay_baseline.get("partsDir")
            if not isinstance(parts_dir_value, str) or not parts_dir_value:
                raise ValueError("Replay package multipart baseline is missing partsDir")
            parts_path = Path(parts_dir_value).expanduser().resolve()
            bundle = self._build_multipart_bundle(
                parts_path=parts_path,
                output_dir=output_dir,
                requested_capability=request.requested_capability,
                observation_paths=merged_observations,
                warnings=list(replay_warnings),
            )
            return bundle

        raise ValueError("Unsupported evidence kind")


class FeatureAnalysisEngine:
    def __init__(self, llm_provider: BaseLLMProvider, model_routes: ModelRouteConfig) -> None:
        self._llm_provider = llm_provider
        self._routes = model_routes

    def analyze(self, bundle: EvidenceBundle, usage: UsageLedger, route_plan: RoutePlan) -> dict[str, Any]:
        if bundle.generation_readiness is not None:
            readiness = bundle.generation_readiness
            request = readiness.get("request", {})
            feature_readiness = readiness.get("requestFeatureReadiness", {})
            blockers = feature_readiness.get("explicitBlockers") or []
            generated = readiness.get("generatedCapabilities") or []
            summary = {
                "mode": "multipart",
                "requestStatus": request.get("status"),
                "generatedCapabilityCount": len(generated),
                "generatedCapabilityKinds": [item.get("kind") for item in generated if isinstance(item, dict)],
                "explicitBlockers": blockers,
                "claims": dict(FALSE_CLAIMS),
            }
        elif bundle.manifest_readiness is not None:
            readiness = bundle.manifest_readiness
            generation = readiness.get("generationReadiness", {})
            summary = {
                "mode": "manifest-only",
                "requestStatus": "unsupported-by-current-evidence",
                "generatedCapabilityCount": 0,
                "generatedCapabilityKinds": [],
                "explicitBlockers": generation.get("blockers") or [],
                "claims": dict(FALSE_CLAIMS),
            }
        else:
            raise ValueError("No analysis source available")

        errors = []
        selected_model = None
        for model in route_plan.analysis_models:
            try:
                ai_analysis, llm_usage = self._llm_provider.analyze(bundle, model)
                _apply_stage_usage(usage, "analysis", llm_usage)
                selected_model = model
                if isinstance(ai_analysis, dict):
                    summary["aiAnalysis"] = ai_analysis
                break
            except ValueError as exc:
                errors.append(f"{model}: {exc}")
        if selected_model is None and errors:
            summary["aiAnalysisError"] = errors[-1]
        summary["analysisModelUsed"] = selected_model
        summary["analysisFallbackErrors"] = errors[:3]
        return summary



class AutonomousPlanningEngine:
    @staticmethod
    def _category_for(feature: dict[str, Any], requested_capability: Optional[str]) -> str:
        joined = " ".join(
            str(feature.get(key) or "")
            for key in ("targetFeature", "kind", "targetPath", "label")
        )
        tokens = _tokenize_text(joined) | _tokenize_text(requested_capability)
        for category, keywords in _FEATURE_CATEGORY_KEYWORDS.items():
            if any(keyword in tokens for keyword in keywords):
                return category
        return _CATEGORY_FALLBACK

    @staticmethod
    def _feature_label(feature: dict[str, Any], category: str) -> str:
        for key in ("targetFeature", "kind", "targetPath"):
            value = feature.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return category

    @staticmethod
    def _extract_features(bundle: EvidenceBundle, analysis: dict[str, Any]) -> list[dict[str, Any]]:
        features: list[dict[str, Any]] = []
        readiness = bundle.generation_readiness if isinstance(bundle.generation_readiness, dict) else {}
        for item in readiness.get("generatedCapabilities") or []:
            if not isinstance(item, dict):
                continue
            features.append({
                "id": item.get("id") if isinstance(item.get("id"), str) else _safe_feature_id("cap", str(item.get("kind") or "unknown"), str(item.get("targetPath") or "")),
                "kind": item.get("kind") if isinstance(item.get("kind"), str) else None,
                "targetFeature": item.get("targetFeature") if isinstance(item.get("targetFeature"), str) else None,
                "targetPath": item.get("targetPath") if isinstance(item.get("targetPath"), str) else None,
                "label": item.get("targetLabel") if isinstance(item.get("targetLabel"), str) else None,
                "classification": item.get("classification") if isinstance(item.get("classification"), str) else None,
                "automaticMovement": bool(item.get("automaticMovement") is True),
                "boundedRepeat": bool(item.get("boundedRepeat") is True),
                "operatorStartRequired": bool(item.get("operatorStartRequired") is True),
                "commands": [str(cmd) for cmd in (item.get("commands") or []) if isinstance(cmd, str)][:20],
                "source": "generated-capability",
            })

        request_feature = readiness.get("requestFeatureReadiness") if isinstance(readiness.get("requestFeatureReadiness"), dict) else {}
        matched = (request_feature.get("featureEvidence") or {}).get("matchedFeatures")
        if isinstance(matched, list):
            for item in matched:
                if not isinstance(item, dict):
                    continue
                feature_name = item.get("feature") if isinstance(item.get("feature"), str) else None
                observed_controls = [
                    str(value)
                    for value in (item.get("observedControlTypes") or [])
                    if isinstance(value, str)
                ][:20]
                target_path = None
                for key in ("representativeTargetPath", "representativeGuiTargetPath", "representativeWorldTargetPath"):
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        target_path = value.strip()
                        break
                semantics_aligned = item.get("requestActionSemanticsAligned") is not False
                if not semantics_aligned:
                    target_path = None
                    observed_controls = []
                features.append({
                    "id": _safe_feature_id("matched", str(feature_name or "unknown"), str(item.get("status") or "")),
                    "kind": item.get("status") if isinstance(item.get("status"), str) else None,
                    "targetFeature": feature_name,
                    "targetPath": target_path,
                    "label": feature_name,
                    "classification": item.get("evidenceClassification") if isinstance(item.get("evidenceClassification"), str) else None,
                    "automaticMovement": False,
                    "boundedRepeat": False,
                    "operatorStartRequired": True,
                    "commands": observed_controls,
                    "source": "matched-feature",
                })

        ai_analysis = analysis.get("aiAnalysis") if isinstance(analysis.get("aiAnalysis"), dict) else {}
        ai_candidates = ai_analysis.get("candidateFeatures") if isinstance(ai_analysis.get("candidateFeatures"), list) else []
        for candidate in ai_candidates:
            if not isinstance(candidate, str) or not candidate.strip():
                continue
            features.append({
                "id": _safe_feature_id("ai", candidate),
                "kind": "ai-candidate",
                "targetFeature": candidate.strip(),
                "targetPath": None,
                "label": candidate.strip(),
                "classification": "ai-hypothesis",
                "featureType": "unknown",
                "duplicatesNativeFunctionalityLikely": False,
                "automaticMovement": False,
                "boundedRepeat": False,
                "operatorStartRequired": True,
                "commands": [],
                "source": "ai-analysis",
            })

        module_contract = bundle.generated_module_contract if isinstance(bundle.generated_module_contract, dict) else {}
        contract_features = module_contract.get("featureContracts") if isinstance(module_contract.get("featureContracts"), list) else []
        for item in contract_features:
            if not isinstance(item, dict):
                continue
            feature_id = item.get("featureId") if isinstance(item.get("featureId"), str) else None
            feature_type = item.get("featureType") if isinstance(item.get("featureType"), str) else "unknown"
            control = item.get("guiControl") if isinstance(item.get("guiControl"), dict) else {}
            control_category = control.get("category") if isinstance(control.get("category"), str) else None
            control_type = control.get("control") if isinstance(control.get("control"), str) else None
            target_label = feature_id or control_category or feature_type
            features.append({
                "id": _safe_feature_id("contract", str(target_label or "feature")),
                "kind": "contract-feature",
                "targetFeature": target_label,
                "targetPath": None,
                "label": target_label,
                "classification": f"contract:{feature_type}",
                "featureType": feature_type,
                "duplicatesNativeFunctionalityLikely": item.get("duplicatesNativeFunctionalityLikely") is True,
                "automaticMovement": False,
                "boundedRepeat": False,
                "operatorStartRequired": True,
                "commands": ([control_type] if isinstance(control_type, str) else []),
                "availability": item.get("availability") is True,
                "source": "module-contract",
            })

        dedup: dict[str, dict[str, Any]] = {}
        for item in features:
            key = str(item.get("id") or _safe_feature_id("feature", str(item.get("targetFeature") or ""), str(item.get("targetPath") or "")))
            if key not in dedup:
                dedup[key] = item
        return list(dedup.values())

    @staticmethod
    def _strategy_candidates(
        feature: dict[str, Any],
        category: str,
        *,
        request_requires_automatic: bool,
        feedback_penalties: dict[str, int],
    ) -> list[dict[str, Any]]:
        target_path = str(feature.get("targetPath") or "")
        kind = str(feature.get("kind") or "")
        commands = feature.get("commands") if isinstance(feature.get("commands"), list) else []
        has_world_path = target_path.startswith("Workspace.")
        has_gui_path = "PlayerGui" in target_path
        has_prompt = "proximity" in kind.lower() or "prompt" in target_path.lower()
        has_direct_control = has_prompt or has_gui_path or bool(commands)

        strategies: list[dict[str, Any]] = []
        for strategy_id in _CATEGORY_STRATEGY_ORDER.get(category, _CATEGORY_STRATEGY_ORDER[_CATEGORY_FALLBACK]):
            score = 0.25
            evidence: list[str] = []
            assumptions: list[str] = []
            missing_dependencies: list[str] = []
            rejection_reasons: list[str] = []

            if strategy_id == "strategy-a-bring-pickups-to-player":
                if has_world_path:
                    score += 0.38
                    evidence.append("workspace-target-path-observed")
                else:
                    assumptions.append("No direct workspace target path observed for relocation")
                    missing_dependencies.append("workspace target path for collectible relocation")
                if request_requires_automatic:
                    score += 0.05
            elif strategy_id == "strategy-b-navigate-player-to-target":
                if has_world_path:
                    score += 0.32
                    evidence.append("world-target-location-observed")
                if feature.get("automaticMovement") is True:
                    score += 0.18
                    evidence.append("automatic-movement-capability-observed")
                if not has_world_path and feature.get("automaticMovement") is not True:
                    assumptions.append("Navigation may require additional spatial anchors")
                    missing_dependencies.append("world anchor or automatic movement signal")
            else:  # strategy-c-direct-interaction
                if has_direct_control:
                    score += 0.38
                    evidence.append("direct-control-signal-observed")
                if has_prompt:
                    score += 0.16
                    evidence.append("proximity-prompt-signal-observed")
                if not has_direct_control:
                    assumptions.append("Direct interaction signals are weak or absent")
                    missing_dependencies.append("observed GUI/prompt/tool control pathway")

            if feature.get("boundedRepeat") is True:
                score += 0.07
                evidence.append("bounded-repeat-observed")
            if feature.get("operatorStartRequired") is True:
                score -= 0.05
                assumptions.append("Manual operator initiation may be required")

            penalty_key = f"{feature.get('id')}|{strategy_id}"
            prior_failures = int(feedback_penalties.get(penalty_key, 0))
            if prior_failures > 0:
                score -= min(0.3, 0.1 * prior_failures)
                assumptions.append(f"Strategy previously failed {prior_failures} time(s)")
            if prior_failures >= 2:
                score = min(score, 0.19)
                assumptions.append("Strategy temporarily blocked due to repeated failures")
                rejection_reasons.append("feedback-penalty-block")

            threshold = 0.38
            if score < threshold:
                rejection_reasons.append(f"score-below-threshold:{round(score, 4)}<{threshold}")
            if missing_dependencies:
                rejection_reasons.append("insufficient-evidence")

            feasible = score >= threshold and not missing_dependencies and prior_failures < 2
            feasibility_class = (
                "supported"
                if feasible
                else "insufficient-evidence"
                if missing_dependencies
                else "feedback-blocked"
                if prior_failures >= 2
                else "policy-threshold"
            )
            strategies.append({
                "id": strategy_id,
                "label": _STRATEGY_LABELS[strategy_id],
                "summary": _STRATEGY_SUMMARY[strategy_id],
                "feasible": feasible,
                "score": round(max(0.0, min(1.0, score)), 4),
                "evidenceSignals": sorted(set(evidence)),
                "assumptions": assumptions[:6],
                "missingDependencies": sorted(set(missing_dependencies)),
                "rejectionReasons": sorted(set(rejection_reasons)),
                "feasibilityClass": feasibility_class,
                "priorFailureCount": prior_failures,
            })

        strategies.sort(key=lambda item: (item.get("feasible") is True, item.get("score", 0.0)), reverse=True)
        return strategies

    def build_plan(
        self,
        bundle: EvidenceBundle,
        request: GenerationRequest,
        analysis: dict[str, Any],
        feedback_penalties: dict[str, int],
    ) -> dict[str, Any]:
        discovered = self._extract_features(bundle, analysis)
        request_text = request.requested_capability
        requires_automatic = _request_requires_automatic_execution(request_text)
        request_tokens = _tokenize_text(request_text)

        ranked_features: list[dict[str, Any]] = []
        for item in discovered:
            category = self._category_for(item, request_text)
            strategies = self._strategy_candidates(
                item,
                category,
                request_requires_automatic=requires_automatic,
                feedback_penalties=feedback_penalties,
            )
            top = strategies[0] if strategies else None
            feature_type = str(item.get("featureType") or "unknown")
            duplicate_native = item.get("duplicatesNativeFunctionalityLikely") is True
            contract_available = item.get("availability") is True
            label_tokens = _tokenize_text(" ".join([
                str(item.get("label") or ""),
                str(item.get("targetFeature") or ""),
                str(item.get("kind") or ""),
            ]))
            request_alignment = bool(request_tokens and (request_tokens & label_tokens))

            usefulness = 0.45
            if feature_type in {"functional-utility", "gameplay-affecting"}:
                usefulness += 0.30
            elif feature_type == "passive-telemetry":
                usefulness -= 0.15
            elif feature_type == "diagnostic":
                usefulness -= 0.18
            if duplicate_native:
                usefulness -= 0.20
            if request_alignment:
                usefulness += 0.12
            if item.get("source") == "module-contract" and contract_available:
                usefulness += 0.06
            usefulness = max(0.0, min(1.0, usefulness))

            feasible_strategies = [entry for entry in strategies if entry.get("feasible") is True]
            rejected_strategies = [entry for entry in strategies if entry.get("feasible") is not True]
            missing_dependencies = sorted({
                dependency
                for strategy in rejected_strategies
                for dependency in (strategy.get("missingDependencies") or [])
                if isinstance(dependency, str)
            })
            rejection_reasons = sorted({
                reason
                for strategy in rejected_strategies
                for reason in (strategy.get("rejectionReasons") or [])
                if isinstance(reason, str)
            })
            available_evidence = sorted({
                signal
                for strategy in strategies
                for signal in (strategy.get("evidenceSignals") or [])
                if isinstance(signal, str)
            })
            if isinstance(item.get("targetPath"), str) and item.get("targetPath"):
                available_evidence.append("target-path:" + item["targetPath"])
            if isinstance(item.get("kind"), str) and item.get("kind"):
                available_evidence.append("kind:" + item["kind"])
            if item.get("commands"):
                available_evidence.append("commands:" + str(len(item.get("commands"))))
            available_evidence = sorted(set(available_evidence))

            feasible_count = len(feasible_strategies)
            feasibility_score = min(1.0, feasible_count / 2.0)
            if top and top.get("feasible") is True:
                feasibility_score = max(feasibility_score, float(top.get("score") or 0.0))

            if len(missing_dependencies) >= 3:
                implementation_complexity = "high"
                complexity_score = 0.35
            elif len(missing_dependencies) == 2:
                implementation_complexity = "medium"
                complexity_score = 0.62
            else:
                implementation_complexity = "low"
                complexity_score = 0.85

            evidence_confidence = (
                "high" if feasible_count >= 2 else
                "medium" if feasible_count == 1 else
                "low"
            )
            runtime_validation_requirements = ["offline-contract", "mocked-runtime"]
            if feature_type in {"functional-utility", "gameplay-affecting"}:
                runtime_validation_requirements.append("live-runtime-observation")
            if requires_automatic:
                runtime_validation_requirements.append("workflow-execution")

            rank = (
                0.12
                + usefulness * 0.45
                + feasibility_score * 0.28
                + complexity_score * 0.1
                + (0.1 if request_alignment else 0.0)
            )
            if item.get("source") == "generated-capability":
                rank += 0.08
            if item.get("automaticMovement") is True:
                rank += 0.06
            if item.get("boundedRepeat") is True:
                rank += 0.04
            if top and top.get("feasible"):
                rank += float(top.get("score") or 0.0) * 0.06
            if item.get("classification") == "ai-hypothesis":
                rank -= 0.08
            if duplicate_native:
                rank -= 0.10

            ranked_features.append({
                "featureId": item.get("id"),
                "label": self._feature_label(item, category),
                "category": category,
                "source": item.get("source"),
                "kind": item.get("kind"),
                "targetFeature": item.get("targetFeature"),
                "targetPath": item.get("targetPath"),
                "classification": item.get("classification"),
                "featureType": feature_type,
                "duplicatesNativeFunctionalityLikely": duplicate_native,
                "commands": item.get("commands") or [],
                "rankScore": round(max(0.0, min(1.0, rank)), 4),
                "availableEvidence": available_evidence,
                "strategies": strategies,
                "generationReady": bool(top and top.get("feasible") is True),
                "discoveryScoring": {
                    "usefulness": round(usefulness, 4),
                    "feasibility": round(feasibility_score, 4),
                    "evidenceConfidence": evidence_confidence,
                    "implementationComplexity": implementation_complexity,
                    "runtimeValidationRequirements": runtime_validation_requirements,
                    "duplicatesNativeFunctionalityLikely": duplicate_native,
                },
                "feasibility": {
                    "feasibleStrategyCount": feasible_count,
                    "rejectedStrategyCount": len(rejected_strategies),
                    "missingDependencies": missing_dependencies,
                    "rejectionReasons": rejection_reasons,
                    "confidence": evidence_confidence,
                    "verificationStatus": "partially-verified" if feasible_strategies else "unverified",
                },
            })

        ranked_features.sort(key=lambda feature: feature.get("rankScore", 0.0), reverse=True)
        highest_ranked_feature = ranked_features[0] if ranked_features else None
        feasible_features = [
            feature for feature in ranked_features
            if isinstance(feature.get("feasibility"), dict)
            and int(feature["feasibility"].get("feasibleStrategyCount") or 0) > 0
        ]
        selected_feature = feasible_features[0] if feasible_features else highest_ranked_feature
        fallback_used = bool(
            selected_feature and highest_ranked_feature
            and selected_feature.get("featureId") != highest_ranked_feature.get("featureId")
        )
        selected_strategy = None
        if selected_feature is not None:
            strategies = selected_feature.get("strategies") or []
            selected_strategy = next((entry for entry in strategies if entry.get("feasible") is True), None)
            if selected_strategy is None:
                selected_strategy = strategies[0] if strategies else None

        blockers: list[str] = []
        if selected_feature is None:
            blockers.append("no feature candidates discovered from current evidence bundle")
        elif selected_strategy is None:
            blockers.append("no strategy candidates available for selected feature")
        elif selected_strategy.get("feasible") is not True:
            blockers.append("selected feature has no feasible strategy under current evidence")
            for reason in (selected_strategy.get("rejectionReasons") or [])[:4]:
                blockers.append(f"selected-strategy:{reason}")
            for dependency in (selected_strategy.get("missingDependencies") or [])[:4]:
                blockers.append(f"missing-dependency:{dependency}")

        if selected_feature is not None and not feasible_features:
            blockers.append("no feasible strategies across discovered features")

        status_map = {
            "discovered": bool(selected_feature),
            "generation-ready": bool(selected_feature and selected_strategy and selected_strategy.get("feasible") is True),
            "generated": False,
            "syntax-validated": False,
            "runtime-tested": False,
            "gameplay-verified": False,
            "server-outcome-verified": False,
        }

        generation_request = {
            "requestedCapability": request_text,
            "automaticExecutionRequested": requires_automatic,
            "selectedFeatureId": selected_feature.get("featureId") if selected_feature else None,
            "selectedStrategyId": selected_strategy.get("id") if selected_strategy else None,
            "selectedStrategyLabel": selected_strategy.get("label") if selected_strategy else None,
            "selectedFeatureCategory": selected_feature.get("category") if selected_feature else None,
            "selectedFeaturePath": selected_feature.get("targetPath") if selected_feature else None,
            "selectionUsedFeatureFallback": fallback_used,
            "feasibleFeatureCount": len(feasible_features),
            "evidenceReferences": [
                item for item in [
                    selected_feature.get("targetPath") if selected_feature else None,
                    selected_feature.get("kind") if selected_feature else None,
                    selected_feature.get("classification") if selected_feature else None,
                ]
                if isinstance(item, str) and item
            ][:12],
            "unverifiedAssumptions": (selected_strategy.get("assumptions") if selected_strategy else [])[:8],
        }

        return {
            "schemaVersion": "30.6.autonomous-generation-plan.1",
            "pipeline": {
                "stages": [
                    "baseline-plus-observation-ingestion",
                    "evidence-normalization",
                    "feature-discovery",
                    "strategy-selection",
                    "script-generation",
                    "deterministic-validation",
                    "feedback-loop",
                ],
                "claims": dict(FALSE_CLAIMS),
            },
            "featureDiscovery": {
                "count": len(ranked_features),
                "ranked": ranked_features[:24],
            },
            "selectionDiagnostics": {
                "highestRankedFeatureId": highest_ranked_feature.get("featureId") if highest_ranked_feature else None,
                "selectedFeatureId": selected_feature.get("featureId") if selected_feature else None,
                "feasibleFeatureCount": len(feasible_features),
                "fallbackUsed": fallback_used,
            },
            "selectedFeature": selected_feature,
            "selectedStrategy": selected_strategy,
            "generationRequest": generation_request,
            "verificationStates": status_map,
            "blockers": sorted(set(blockers)),
            "claims": dict(FALSE_CLAIMS),
        }


class ScriptGenerationEngine:
    def __init__(
        self,
        llm_provider: BaseLLMProvider,
        model_routes: ModelRouteConfig,
        *,
        prefer_ai_generation: bool,
    ) -> None:
        self._llm_provider = llm_provider
        self._routes = model_routes
        self._prefer_ai_generation = prefer_ai_generation

    def generate(
        self,
        bundle: EvidenceBundle,
        analysis: dict[str, Any],
        usage: UsageLedger,
        route_plan: RoutePlan,
    ) -> tuple[Optional[str], str, Optional[str], list[str]]:
        if bundle.generated_script and not self._prefer_ai_generation:
            return bundle.generated_script, "deterministic-release-script", None, []

        errors = []
        for model in route_plan.generation_models:
            try:
                llm_script, llm_usage = self._llm_provider.generate(bundle, analysis, model)
                _apply_stage_usage(usage, "generation", llm_usage)
                if llm_script:
                    return llm_script, "ai-generated-script", model, errors[:3]
            except ValueError as exc:
                errors.append(f"{model}: {exc}")

        if bundle.generated_script:
            return bundle.generated_script, "deterministic-release-script", None, errors[:3]
        return None, "no-script-generated", None, errors[:3]


class ValidationRepairEngine:
    _LUAU_COMPILE_DEFAULTS = (
        Path(os.environ.get("LUAU_COMPILE_BIN", "")) if os.environ.get("LUAU_COMPILE_BIN") else None,
        Path(__file__).resolve().parents[1] / "build" / "luau-0.744" / "luau-compile",
        Path("/tmp/luau-0.744/luau-compile"),
    )

    def __init__(self, llm_provider: BaseLLMProvider, model_routes: ModelRouteConfig) -> None:
        self._llm_provider = llm_provider
        self._routes = model_routes
        self._luau_compile = self._find_luau_compile()

    def _find_luau_compile(self) -> Optional[Path]:
        for candidate in self._LUAU_COMPILE_DEFAULTS:
            if isinstance(candidate, Path) and candidate.is_file():
                return candidate
        return None

    def _compile_validation(self, code: str) -> dict[str, Any]:
        if self._luau_compile is None:
            return {
                "available": False,
                "passed": None,
                "exitCode": None,
                "stderr": None,
            }
        with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False, encoding="utf-8") as handle:
            handle.write(code)
            tmp_path = Path(handle.name)
        try:
            completed = subprocess.run(
                [str(self._luau_compile), "--null", str(tmp_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            return {
                "available": True,
                "passed": completed.returncode == 0,
                "exitCode": completed.returncode,
                "stderr": (completed.stderr or "")[:2000] or None,
            }
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _dependency_scan(code: str) -> dict[str, Any]:
        helper_patterns = {
            "fireproximityprompt": r"\bfireproximityprompt\b",
            "firetouchinterest": r"\bfiretouchinterest\b",
            "mousemoverel": r"\bmousemoverel\b",
            "mouse1click": r"\bmouse1click\b",
            "virtualinputmanager": r"\bVirtualInputManager\b",
        }
        required = [name for name, pattern in helper_patterns.items() if re.search(pattern, code)]
        return {
            "requiredExecutorHelpers": required,
            "usesWaitForChild": bool(re.search(r"\bWaitForChild\b", code)),
            "usesFindFirstChild": bool(re.search(r"\bFindFirstChild\b", code)),
            "hasCleanupPath": bool(re.search(r"\bDisconnect\b|\bDestroy\b", code)),
            "hasDuplicateGuard": bool(re.search(r"_G\.[A-Za-z0-9_]+", code)),
        }

    def _basic_validation(self, code: str, place_id: int) -> dict[str, Any]:
        if not isinstance(code, str):
            return {"valid": False, "reason": "code missing", "placeGuard": False}
        if not 1 <= len(code.encode("utf-8")) <= 1_000_000:
            return {"valid": False, "reason": "code size out of bounds", "placeGuard": False}
        place_guard = f"assert(game.PlaceId == {place_id}" in code
        if not place_guard:
            return {"valid": False, "reason": "missing place guard", "placeGuard": False}

        compile_check = self._compile_validation(code)
        if compile_check["available"] and compile_check["passed"] is not True:
            return {
                "valid": False,
                "reason": "luau compile failed",
                "placeGuard": True,
                "luauCompile": compile_check,
                "dependencyScan": self._dependency_scan(code),
            }

        dependency_scan = self._dependency_scan(code)
        return {
            "valid": True,
            "reason": None,
            "placeGuard": True,
            "unsafeOperationsFound": False,
            "luauCompile": compile_check,
            "dependencyScan": dependency_scan,
            "runtimeTested": False,
            "gameplayVerified": False,
            "serverOutcomeVerified": False,
        }

    @staticmethod
    def _verification_states(code: Optional[str], validation: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
        states = dict((plan.get("verificationStates") or {})) if isinstance(plan, dict) else {}
        for name in _VERIFICATION_STATE_ORDER:
            states.setdefault(name, False)
        states["generated"] = bool(isinstance(code, str) and code.strip())
        luau = validation.get("luauCompile") if isinstance(validation.get("luauCompile"), dict) else {}
        states["syntax-validated"] = bool(validation.get("valid") is True and (
            luau.get("available") is False or luau.get("passed") is True
        ))
        states["runtime-tested"] = False
        states["gameplay-verified"] = False
        states["server-outcome-verified"] = False

        current = "discovered"
        for name in _VERIFICATION_STATE_ORDER:
            if states.get(name):
                current = name
        return {
            "states": states,
            "currentState": current,
            "claims": dict(FALSE_CLAIMS),
        }

    def validate_and_repair(
        self,
        code: Optional[str],
        place_id: Optional[int],
        analysis: dict[str, Any],
        usage: UsageLedger,
        route_plan: RoutePlan,
        plan: Optional[dict[str, Any]] = None,
    ) -> tuple[Optional[str], dict[str, Any], Optional[str], list[str]]:
        if code is None:
            invalid = {"valid": False, "reason": "no script available", "placeGuard": False}
            invalid["verificationLifecycle"] = self._verification_states(None, invalid, plan or {})
            return None, invalid, None, []
        if not isinstance(place_id, int) or place_id <= 0:
            invalid = {"valid": False, "reason": "invalid place id", "placeGuard": False}
            invalid["verificationLifecycle"] = self._verification_states(None, invalid, plan or {})
            return None, invalid, None, []
        validation = self._basic_validation(code, place_id)
        validation["verificationLifecycle"] = self._verification_states(code, validation, plan or {})
        if validation["valid"]:
            return code, validation, None, []

        errors = []
        for model in route_plan.repair_models:
            try:
                repaired, llm_usage = self._llm_provider.repair(code, analysis, model)
                _apply_stage_usage(usage, "repair", llm_usage)
                repaired_validation = self._basic_validation(repaired, place_id)
                repaired_validation["verificationLifecycle"] = self._verification_states(repaired, repaired_validation, plan or {})
                if repaired_validation["valid"]:
                    return repaired, repaired_validation, model, errors[:3]
                errors.append(f"{model}: repaired output failed validation ({repaired_validation.get('reason')})")
            except ValueError as exc:
                errors.append(f"{model}: {exc}")

        validation["repairAttemptsExhausted"] = True
        return None, validation, None, errors[:3]


class DeliveryEngine:
    def __init__(self) -> None:
        self._generated_result = _load_local_module("generated_result.py", "lycoles_generated_result")

    @staticmethod
    def _capabilities_from_bundle(bundle: EvidenceBundle) -> list[str]:
        if bundle.release_manifest and isinstance(bundle.release_manifest.get("implementedClientControls"), list):
            return [str(item) for item in bundle.release_manifest["implementedClientControls"]][:64]
        readiness = bundle.generation_readiness or {}
        generated = readiness.get("generatedCapabilities") or []
        return [str(item.get("kind")) for item in generated if isinstance(item, dict) and item.get("kind")][:64]

    @staticmethod
    def _script_artifacts(bundle: EvidenceBundle, code: Optional[str]) -> dict[str, Any]:
        utility_path = bundle.output_dir / "LycolesGeneratedUtility.lua"
        guided_path = bundle.output_dir / "LycolesGuidedWorkflow.lua"
        prompt_path = bundle.output_dir / "LycolesPromptInteractions.lua"

        if utility_path.is_file():
            primary_path = utility_path
            primary_kind = "combined-utility"
        elif guided_path.is_file():
            primary_path = guided_path
            primary_kind = "guided-workflow"
        elif prompt_path.is_file():
            primary_path = prompt_path
            primary_kind = "prompt-interaction-trial"
        elif isinstance(code, str) and code.strip():
            primary_path = bundle.output_dir / "LycolesGeneratedScript.lua"
            primary_path.write_text(code, encoding="utf-8")
            primary_kind = "generated-script"
        else:
            primary_path = None
            primary_kind = None

        return {
            "generatedScriptPath": str(primary_path) if primary_path is not None else None,
            "generatedScriptKind": primary_kind,
            "scriptArtifacts": {
                "utility": str(utility_path) if utility_path.is_file() else None,
                "guidedWorkflow": str(guided_path) if guided_path.is_file() else None,
                "promptInteractions": str(prompt_path) if prompt_path.is_file() else None,
            },
        }

    @staticmethod
    def _executable_workflow_status(bundle: EvidenceBundle, readiness: dict[str, Any]) -> dict[str, Any]:
        request_section = readiness.get("request") if isinstance(readiness.get("request"), dict) else {}
        request_feature = (
            readiness.get("requestFeatureReadiness")
            if isinstance(readiness.get("requestFeatureReadiness"), dict)
            else {}
        )
        workflow_evidence = (
            request_feature.get("workflowEvidence")
            if isinstance(request_feature.get("workflowEvidence"), dict)
            else {}
        )
        workflow_selection = (
            readiness.get("workflowSelection")
            if isinstance(readiness.get("workflowSelection"), dict)
            else {}
        )
        planning = (
            workflow_selection.get("planningDiagnostics")
            if isinstance(workflow_selection.get("planningDiagnostics"), dict)
            else {}
        )
        release_manifest = bundle.release_manifest if isinstance(bundle.release_manifest, dict) else {}
        guided_trial = (
            release_manifest.get("guidedWorkflowTrial")
            if isinstance(release_manifest.get("guidedWorkflowTrial"), dict)
            else {}
        )

        request_text = request_section.get("request") if isinstance(request_section.get("request"), str) else None
        request_provided = bool(request_text and request_text.strip())
        automatic_required = bool(
            workflow_evidence.get("automaticExecutionRequired")
            if isinstance(workflow_evidence.get("automaticExecutionRequired"), bool)
            else _request_requires_automatic_execution(request_text)
        )

        execution_ready_candidates = int(
            workflow_evidence.get("executionReadyCandidates")
            if isinstance(workflow_evidence.get("executionReadyCandidates"), int)
            else planning.get("executionReadyWorkflows")
            if isinstance(planning.get("executionReadyWorkflows"), int)
            else 0
        )
        automatic_execution_ready_candidates = int(
            workflow_evidence.get("automaticExecutionReadyCandidates")
            if isinstance(workflow_evidence.get("automaticExecutionReadyCandidates"), int)
            else planning.get("automaticExecutionReadyWorkflows")
            if isinstance(planning.get("automaticExecutionReadyWorkflows"), int)
            else 0
        )
        request_aligned_candidates = int(
            workflow_evidence.get("requestAlignedExecutionReadyCandidates")
            if isinstance(workflow_evidence.get("requestAlignedExecutionReadyCandidates"), int)
            else planning.get("requestAlignedExecutionReadyWorkflows")
            if isinstance(planning.get("requestAlignedExecutionReadyWorkflows"), int)
            else 0
        )
        request_aligned_automatic_candidates = int(
            workflow_evidence.get("requestAlignedAutomaticExecutionReadyCandidates")
            if isinstance(workflow_evidence.get("requestAlignedAutomaticExecutionReadyCandidates"), int)
            else planning.get("requestAlignedAutomaticExecutionReadyWorkflows")
            if isinstance(planning.get("requestAlignedAutomaticExecutionReadyWorkflows"), int)
            else 0
        )
        controlled_contract_valid = bool(workflow_evidence.get("executionContractValid") is True)
        ready_for_controlled_testing = bool(workflow_evidence.get("readyForControlledTesting") is True)

        guided_generated = guided_trial.get("generated") is True
        selected_candidate_id = workflow_selection.get("selectedCandidateId")
        manual_required = guided_trial.get("manualActivationRequired") is True
        automatic_supported = guided_trial.get("automaticActivation") is True

        executable_available = execution_ready_candidates > 0 and guided_generated
        if automatic_required:
            request_aligned_executable = (
                request_aligned_automatic_candidates > 0
                and guided_generated
                and automatic_supported
                and not manual_required
            )
        else:
            request_aligned_executable = request_aligned_candidates > 0 and guided_generated

        blockers: list[str] = []
        if request_provided and request_aligned_candidates == 0:
            blockers.append("no request-aligned execution-ready workflow candidates")
        if automatic_required and request_provided and request_aligned_automatic_candidates == 0:
            blockers.append("no request-aligned automatic execution-ready workflow candidates")
        if automatic_required and request_provided and manual_required:
            blockers.append("selected request-aligned workflow requires manual GUI activation")
        if automatic_required and request_provided and not automatic_supported:
            blockers.append("automatic activation is unavailable for selected workflow")
        if execution_ready_candidates > 0 and not guided_generated:
            blockers.append("execution-ready workflow candidates exist but guided workflow script was not generated")

        return {
            "requestedCapabilityProvided": request_provided,
            "requestStatus": request_section.get("status"),
            "requestImplementationReady": request_section.get("implementationReady") is True,
            "automaticExecutionRequired": automatic_required,
            "executionReadyWorkflowCandidates": execution_ready_candidates,
            "automaticExecutionReadyWorkflowCandidates": automatic_execution_ready_candidates,
            "requestAlignedExecutionReadyWorkflowCandidates": request_aligned_candidates,
            "requestAlignedAutomaticExecutionReadyWorkflowCandidates": request_aligned_automatic_candidates,
            "executionContractValid": controlled_contract_valid,
            "readyForControlledPotassiumTesting": ready_for_controlled_testing,
            "guidedWorkflowScriptGenerated": guided_generated,
            "selectedWorkflowCandidateId": selected_candidate_id,
            "executableWorkflowAvailable": executable_available,
            "requestAlignedExecutableWorkflowAvailable": request_aligned_executable,
            "manualGuiActivationRequired": manual_required,
            "automaticActivationSupported": automatic_supported,
            "blockers": blockers,
            "runtimeVerified": False,
            "gameplayVerified": False,
            "causalityProven": False,
        }

    def deliver(
        self,
        bundle: EvidenceBundle,
        request: GenerationRequest,
        code: Optional[str],
        validation: dict[str, Any],
        autonomous_plan: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        result_path = bundle.output_dir / "generated-result.json"
        autonomous_path = bundle.output_dir / "autonomous-generation.json"
        blocker_path = bundle.output_dir / "generation-blockers.json"

        plan_payload = autonomous_plan if isinstance(autonomous_plan, dict) else {
            "schemaVersion": "30.6.autonomous-generation-plan.1",
            "featureDiscovery": {"count": 0, "ranked": []},
            "selectedFeature": None,
            "selectedStrategy": None,
            "generationRequest": {
                "requestedCapability": request.requested_capability,
                "automaticExecutionRequested": _request_requires_automatic_execution(request.requested_capability),
            },
            "verificationStates": {
                name: False for name in _VERIFICATION_STATE_ORDER
            },
            "blockers": ["autonomous planning unavailable"],
            "claims": dict(FALSE_CLAIMS),
        }
        plan_payload["validation"] = validation

        if code is None or not validation.get("valid"):
            blockers = ["generated script unavailable or failed validation"]
            if isinstance(plan_payload.get("blockers"), list):
                blockers.extend(str(item) for item in plan_payload.get("blockers") if isinstance(item, str))
            blocker_payload = {
                "schemaVersion": "30.6.generation-blockers.1",
                "requestedCapability": request.requested_capability,
                "placeId": bundle.place_id,
                "scanId": bundle.scan_id,
                "blockers": sorted(set(blockers)),
                "validationReason": validation.get("reason"),
                "minimumAdditionalEvidence": [
                    "At least one execution-ready feature candidate with attributable interaction evidence",
                    "Observed control pathway (GUI/proximity/tool) mapped to target feature",
                    "State/outcome signal beyond temporal-only correlation",
                ],
                "claims": dict(FALSE_CLAIMS),
            }
            blocker_path.write_text(json.dumps(blocker_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
            plan_payload["blockerReportPath"] = str(blocker_path)
            autonomous_path.write_text(json.dumps(plan_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

            payload = {
                "generatedResultPath": None,
                "generatedResultSchema": None,
                "generatedScriptPath": None,
                "generatedScriptKind": None,
                "scriptArtifacts": {"utility": None, "guidedWorkflow": None, "promptInteractions": None},
                "autonomousGenerationPath": str(autonomous_path),
                "blockerReportPath": str(blocker_path),
                "executableWorkflow": {
                    "requestedCapabilityProvided": bool(request.requested_capability),
                    "requestStatus": None,
                    "requestImplementationReady": False,
                    "automaticExecutionRequired": _request_requires_automatic_execution(request.requested_capability),
                    "executionReadyWorkflowCandidates": 0,
                    "automaticExecutionReadyWorkflowCandidates": 0,
                    "requestAlignedExecutionReadyWorkflowCandidates": 0,
                    "requestAlignedAutomaticExecutionReadyWorkflowCandidates": 0,
                    "executionContractValid": False,
                    "readyForControlledPotassiumTesting": False,
                    "guidedWorkflowScriptGenerated": False,
                    "selectedWorkflowCandidateId": None,
                    "executableWorkflowAvailable": False,
                    "requestAlignedExecutableWorkflowAvailable": False,
                    "manualGuiActivationRequired": False,
                    "automaticActivationSupported": False,
                    "blockers": sorted(set(blockers)),
                    "runtimeVerified": False,
                    "gameplayVerified": False,
                    "causalityProven": False,
                },
                "claims": dict(FALSE_CLAIMS),
            }
            result_path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
            return payload

        readiness = bundle.generation_readiness
        if not isinstance(readiness, dict):
            raise ValueError("generation-readiness artifact missing for delivery")
        if not isinstance(bundle.place_id, int) or bundle.place_id <= 0:
            raise ValueError("invalid place id for delivery")

        readiness_request = None
        request_section = readiness.get("request") if isinstance(readiness.get("request"), dict) else {}
        if isinstance(request_section.get("request"), str):
            readiness_request = request_section.get("request")

        generated_result = self._generated_result.build(
            place_id=bundle.place_id,
            scan_id=bundle.scan_id or "scan-unavailable",
            code=code,
            requested_capability=readiness_request,
            validation={"placeGuard": bool(validation.get("placeGuard")), "unsafeOperationsFound": bool(validation.get("unsafeOperationsFound", False))},
            capabilities=self._capabilities_from_bundle(bundle),
            generation_readiness=readiness,
        )
        result_path.write_text(json.dumps(generated_result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        script_artifacts = self._script_artifacts(bundle, code)
        executable_workflow = self._executable_workflow_status(bundle, readiness)

        plan_payload["generatedScriptPath"] = script_artifacts["generatedScriptPath"]
        plan_payload["generatedScriptKind"] = script_artifacts["generatedScriptKind"]
        autonomous_path.write_text(json.dumps(plan_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

        return {
            "generatedResultPath": str(result_path),
            "generatedResultSchema": generated_result.get("schemaVersion"),
            "generatedScriptPath": script_artifacts["generatedScriptPath"],
            "generatedScriptKind": script_artifacts["generatedScriptKind"],
            "scriptArtifacts": script_artifacts["scriptArtifacts"],
            "autonomousGenerationPath": str(autonomous_path),
            "blockerReportPath": None,
            "executableWorkflow": executable_workflow,
            "claims": {
                "packageAuthenticityVerified": generated_result.get("packageAuthenticityVerified"),
                "runtimeVerified": generated_result.get("runtimeVerified"),
                "gameplayVerified": generated_result.get("gameplayVerified"),
                "executionAuthorized": generated_result.get("executionAuthorized"),
            },
        }


class LycolesGenerationService:
    def __init__(
        self,
        output_root: Path,
        model_routes: Optional[ModelRouteConfig] = None,
        llm_provider: Optional[BaseLLMProvider] = None,
        provider_info: Optional[ProviderInfo] = None,
    ) -> None:
        self.output_root = Path(output_root)
        self.output_root.mkdir(parents=True, exist_ok=True)
        self._service_started_at = time.time()
        self._service_shared_token = (os.environ.get("LYCOLES_BACKEND_SHARED_TOKEN") or "").strip()
        self._restored_session_jobs = 0
        self._restored_interrupted_session_jobs = 0
        self.model_routes = model_routes or ModelRouteConfig()

        if llm_provider is None:
            selected_provider, selected_info = _provider_from_environment()
            self.llm_provider = selected_provider
            self.provider_info = selected_info
        else:
            self.llm_provider = llm_provider
            self.provider_info = provider_info or llm_provider.info()

        prefer_ai_flag = (os.environ.get("LYCOLES_PREFER_AI_GENERATION") or "").strip().lower()
        prefer_ai_generation = self.provider_info.enabled and prefer_ai_flag in {"1", "true", "yes", "on"}

        self.evidence_processor = EvidenceProcessor()
        self.evidence_reconciliation = _load_local_module(
            "evidence_reconciliation_milestone.py",
            "lycoles_evidence_reconciliation",
        )
        self.feature_analysis = FeatureAnalysisEngine(self.llm_provider, self.model_routes)
        self.autonomous_planning = AutonomousPlanningEngine()
        self.script_generation = ScriptGenerationEngine(
            self.llm_provider,
            self.model_routes,
            prefer_ai_generation=prefer_ai_generation,
        )
        self.validation_repair = ValidationRepairEngine(self.llm_provider, self.model_routes)
        self.delivery = DeliveryEngine()
        self._jobs: dict[str, JobRecord] = {}
        self._jobs_lock = threading.Lock()
        self._analysis_cache: dict[str, dict[str, Any]] = {}
        self._analysis_cache_lock = threading.Lock()
        self._analysis_cache_path = self.output_root / "analysis-cache.json"
        self._analysis_cache_max_entries = max(32, int(_env_float("LYCOLES_ANALYSIS_CACHE_MAX_ENTRIES", 256.0)))
        self._load_analysis_cache()
        self._feedback_log_path = self.output_root / "feedback-log.jsonl"
        self._feedback_lock = threading.Lock()
        self._feedback_records: list[FeedbackRecord] = []
        self._feedback_penalties: dict[str, int] = {}
        self._load_feedback_log()

        self._sessions_dir = self.output_root / "sessions"
        self._sessions_dir.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, SessionRecord] = {}
        self._sessions_lock = threading.Lock()

        self._session_jobs: dict[str, SessionJobRecord] = {}
        self._session_jobs_lock = threading.Lock()
        self._session_job_retries = max(0, int(_env_float("LYCOLES_SESSION_JOB_RETRIES", 1.0)))
        self._load_sessions()
        self._load_session_jobs()

    def _output_dir_for(self, job_id: str) -> Path:
        return self.output_root / job_id


    def _session_dir_for(self, session_id: str) -> Path:
        return self._sessions_dir / session_id

    def _session_file_for(self, session_id: str) -> Path:
        return self._session_dir_for(session_id) / "session.json"

    def _session_job_file_for(self, session_id: str, job_id: str) -> Path:
        return self._session_dir_for(session_id) / f"{job_id}.json"

    def _provider_contract_payload(self) -> dict[str, Any]:
        return {
            "schemaVersion": "30.6.generation-provider-contract.1",
            "provider": {
                "name": self.provider_info.provider,
                "enabled": self.provider_info.enabled,
                "reason": self.provider_info.reason,
                "paidInferenceEnabled": _paid_llm_enabled_from_env(),
            },
            "guiOperations": {
                "submitInspection": {"method": "POST", "path": "/v1/generation/sessions"},
                "retrieveGameplayAnalysis": {"method": "GET", "path": "/v1/generation/sessions/{sessionId}/analysis"},
                "retrieveRecommendations": {"method": "GET", "path": "/v1/generation/sessions/{sessionId}/recommendations"},
                "submitGenerationRequest": {"method": "POST", "path": "/v1/generation/sessions/{sessionId}/jobs"},
                "pollGenerationStatus": {"method": "GET", "path": "/v1/generation/session-jobs/{jobId}"},
                "retrieveGeneratedScript": {"method": "GET", "path": "/v1/generation/session-jobs/{jobId}/result"},
                "requestRevision": {
                    "method": "POST",
                    "path": "/v1/generation/sessions/{sessionId}/jobs",
                    "note": "Pass revisionOfVersionId",
                },
            },
            "claims": dict(FALSE_CLAIMS),
        }

    def _health_payload(self) -> dict[str, Any]:
        with self._sessions_lock:
            session_count = len(self._sessions)
        with self._session_jobs_lock:
            job_count = len(self._session_jobs)
            pending_jobs = sum(1 for record in self._session_jobs.values() if record.status in {"queued", "running"})
        return {
            "status": "ok",
            "service": "lycoles-generation-service",
            "startedAt": self._service_started_at,
            "uptimeSeconds": max(0.0, round(time.time() - self._service_started_at, 3)),
            "outputRoot": str(self.output_root),
            "security": {
                "sharedTokenRequired": bool(self._service_shared_token),
            },
            "provider": {
                "name": self.provider_info.provider,
                "enabled": self.provider_info.enabled,
                "reason": self.provider_info.reason,
                "paidInferenceEnabled": _paid_llm_enabled_from_env(),
            },
            "sessionSummary": {
                "totalSessions": session_count,
                "totalJobs": job_count,
                "pendingJobs": pending_jobs,
                "restoredSessionJobs": self._restored_session_jobs,
                "restoredInterruptedSessionJobs": self._restored_interrupted_session_jobs,
            },
            "claims": dict(FALSE_CLAIMS),
        }


    def _persist_session_locked(self, record: SessionRecord) -> None:
        session_dir = self._session_dir_for(record.session_id)
        session_dir.mkdir(parents=True, exist_ok=True)
        payload = record.to_dict(include_snapshot=True, include_versions=True, include_scripts=True)
        payload["analysis"] = record.analysis
        payload["recommendations"] = record.recommendations
        self._session_file_for(record.session_id).write_text(
            json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def _persist_session_job_locked(self, job: SessionJobRecord) -> None:
        session_dir = self._session_dir_for(job.session_id)
        session_dir.mkdir(parents=True, exist_ok=True)
        self._session_job_file_for(job.session_id, job.job_id).write_text(
            json.dumps(job.snapshot(include_result=True), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def _load_sessions(self) -> None:
        loaded: dict[str, SessionRecord] = {}
        for session_path in sorted(self._sessions_dir.glob("*/session.json")):
            try:
                payload = json.loads(session_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict):
                continue
            session_id = payload.get("sessionId")
            snapshot = payload.get("inspectionSnapshot")
            analysis = payload.get("analysis")
            recommendations = payload.get("recommendations")
            if not isinstance(session_id, str) or not isinstance(snapshot, dict):
                continue
            if not isinstance(analysis, dict):
                analysis = _derive_session_analysis(snapshot)
            if not isinstance(recommendations, list):
                recommendations = _derive_session_recommendations(snapshot, analysis)
            loaded[session_id] = SessionRecord(
                session_id=session_id,
                created_at=float(payload.get("createdAt") or time.time()),
                updated_at=float(payload.get("updatedAt") or time.time()),
                evidence_digest=str(payload.get("evidenceDigest") or _snapshot_digest(snapshot)),
                snapshot=snapshot,
                analysis=analysis,
                recommendations=[item for item in recommendations if isinstance(item, dict)],
                generated_versions=[item for item in (payload.get("generatedVersions") or []) if isinstance(item, dict)],
                last_job_id=payload.get("lastJobId") if isinstance(payload.get("lastJobId"), str) else None,
            )
        with self._sessions_lock:
            self._sessions = loaded


    def _load_session_jobs(self) -> None:
        loaded: dict[str, SessionJobRecord] = {}
        recovered: list[SessionJobRecord] = []
        interrupted_count = 0
        now = time.time()

        def as_float(value: Any, default: float) -> float:
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        def as_int(value: Any, default: int) -> int:
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        for job_path in sorted(self._sessions_dir.glob("*/*.json")):
            if job_path.name == "session.json":
                continue
            try:
                payload = json.loads(job_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict):
                continue

            job_id = payload.get("jobId")
            session_id = payload.get("sessionId")
            if not isinstance(job_id, str) or not job_id or not isinstance(session_id, str) or not session_id:
                continue
            if session_id not in self._sessions:
                continue

            selected_feature_ids = _coerce_text_list(
                payload.get("selectedFeatureIds"),
                max_items=_MAX_SESSION_RECOMMENDATIONS,
            )
            custom_request = _sanitize_free_text(payload.get("customRequest"), max_len=_MAX_SESSION_CUSTOM_REQUEST) or ""
            revision_of = payload.get("revisionOfVersionId")
            revision_of_version_id = (
                _sanitize_identifier(revision_of, max_len=120)
                if isinstance(revision_of, str) and revision_of
                else None
            )

            status_raw = str(payload.get("status") or "failed").strip().lower()
            status = status_raw if status_raw in {"queued", "running", "completed", "failed"} else "failed"
            created_at = as_float(payload.get("createdAt"), now)
            started_at = as_float(payload.get("startedAt"), created_at) if payload.get("startedAt") is not None else None
            finished_at = as_float(payload.get("finishedAt"), now) if payload.get("finishedAt") is not None else None
            retries_used = max(0, as_int(payload.get("retriesUsed"), 0))
            max_retries = max(0, as_int(payload.get("maxRetries"), self._session_job_retries))
            error = payload.get("error") if isinstance(payload.get("error"), str) else None
            result = payload.get("result") if isinstance(payload.get("result"), dict) else None

            persist_required = False
            if status in {"queued", "running"}:
                status = "failed"
                interrupted_count += 1
                marker = "service-restarted-before-completion"
                if error:
                    if marker not in error:
                        error = error + "; " + marker
                else:
                    error = marker
                finished_at = finished_at or now
                persist_required = True

            if status == "completed" and result is None:
                status = "failed"
                error = error or "completed-job-missing-result"
                finished_at = finished_at or now
                persist_required = True

            if status in {"completed", "failed"} and finished_at is None:
                finished_at = now
                persist_required = True

            record = SessionJobRecord(
                job_id=job_id,
                session_id=session_id,
                selected_feature_ids=selected_feature_ids,
                custom_request=custom_request,
                revision_of_version_id=revision_of_version_id,
                status=status,
                created_at=created_at,
                started_at=started_at,
                finished_at=finished_at,
                retries_used=retries_used,
                max_retries=max_retries,
                error=error,
                result=result,
            )

            existing = loaded.get(job_id)
            if existing is None or existing.created_at <= record.created_at:
                loaded[job_id] = record
                if persist_required:
                    recovered.append(record)

        with self._session_jobs_lock:
            self._session_jobs = loaded
            for record in recovered:
                self._persist_session_job_locked(record)

        self._restored_session_jobs = len(loaded)
        self._restored_interrupted_session_jobs = interrupted_count

    def create_session(self, inspection_snapshot: dict[str, Any]) -> dict[str, Any]:
        sanitized = _sanitize_inspection_snapshot(inspection_snapshot)
        analysis = _derive_session_analysis(sanitized)
        recommendations = _derive_session_recommendations(sanitized, analysis)
        now = time.time()
        session_id = "inspection-session-" + uuid.uuid4().hex[:16]
        record = SessionRecord(
            session_id=session_id,
            created_at=now,
            updated_at=now,
            evidence_digest=_snapshot_digest(sanitized),
            snapshot=sanitized,
            analysis=analysis,
            recommendations=recommendations,
        )
        with self._sessions_lock:
            self._sessions[session_id] = record
            self._persist_session_locked(record)
        return {
            "session": record.to_dict(include_snapshot=False, include_versions=False),
            "analysis": analysis,
            "recommendations": {
                "schemaVersion": _SESSION_RECOMMENDATIONS_SCHEMA_VERSION,
                "sessionId": session_id,
                "items": recommendations,
                "claims": dict(FALSE_CLAIMS),
            },
            "providerContract": self._provider_contract_payload(),
        }

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._sessions_lock:
            items = [record.to_dict(include_snapshot=False, include_versions=False) for record in self._sessions.values()]
        return sorted(items, key=lambda item: float(item.get("createdAt") or 0.0), reverse=True)

    def get_session(
        self,
        session_id: str,
        *,
        include_snapshot: bool = False,
        include_versions: bool = False,
        include_scripts: bool = False,
    ) -> Optional[dict[str, Any]]:
        with self._sessions_lock:
            record = self._sessions.get(session_id)
            if record is None:
                return None
            payload = record.to_dict(
                include_snapshot=include_snapshot,
                include_versions=include_versions,
                include_scripts=include_scripts,
            )
            payload["analysis"] = record.analysis
            payload["recommendations"] = record.recommendations
            return payload

    def get_session_analysis(self, session_id: str) -> Optional[dict[str, Any]]:
        with self._sessions_lock:
            record = self._sessions.get(session_id)
            if record is None:
                return None
            return {
                "sessionId": session_id,
                **record.analysis,
            }

    def get_session_recommendations(self, session_id: str) -> Optional[dict[str, Any]]:
        with self._sessions_lock:
            record = self._sessions.get(session_id)
            if record is None:
                return None
            return {
                "schemaVersion": _SESSION_RECOMMENDATIONS_SCHEMA_VERSION,
                "sessionId": session_id,
                "analysisStatus": record.analysis.get("status"),
                "analysisSummary": record.analysis.get("summary"),
                "recommendations": record.recommendations,
                "claims": dict(FALSE_CLAIMS),
            }

    def _deterministic_session_script(
        self,
        *,
        session: SessionRecord,
        selected_labels: list[str],
        selected_ids: list[str],
        custom_request: str,
        revision_of: Optional[dict[str, Any]],
    ) -> tuple[str, str]:
        lines = [
            "-- Lycoles generated script (session backend deterministic output)",
            "-- Evidence-scoped candidate utility. Runtime/gameplay outcomes are unverified.",
            "local Players = game:GetService(\"Players\")",
            "local player = Players.LocalPlayer",
            "if not player then return end",
            "",
            f"-- session-id: {session.session_id}",
            f"-- scan-id: {session.snapshot.get('scanId')}",
        ]
        for label in selected_labels:
            lines.append(f"-- selected: {label}")
        if not selected_labels:
            lines.append("-- selected: custom-request-only")
        lines.append(f"-- selected-recommendation-ids: {', '.join(selected_ids) if selected_ids else 'none'}")
        lines.append(f"-- custom-request: {custom_request or 'none'}")
        if isinstance(revision_of, dict):
            lines.append(f"-- revision-of-version: {revision_of.get('versionId')}")
            previous_request = revision_of.get("customRequest") if isinstance(revision_of.get("customRequest"), str) else "none"
            lines.append(f"-- prior-custom-request: {previous_request}")
        lines.extend([
            "",
            "local function describe()",
            "    return \"Generated candidate utility from inspection session evidence\"",
            "end",
            "print(describe())",
        ])
        return "\n".join(lines), "deterministic"

    def _generate_session_result(self, job: SessionJobRecord) -> dict[str, Any]:
        with self._sessions_lock:
            session = self._sessions.get(job.session_id)
            if session is None:
                raise ValueError("unknown-inspection-session")
            recommendations = list(session.recommendations)
            revision_of = None
            if job.revision_of_version_id:
                revision_of = next(
                    (item for item in session.generated_versions if item.get("versionId") == job.revision_of_version_id),
                    None,
                )
                if revision_of is None:
                    raise ValueError("unknown-revision-version")

            recommendation_by_id = {
                item.get("id"): item
                for item in recommendations
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            }
            selected_ids = [item for item in job.selected_feature_ids if item in recommendation_by_id]
            selected_labels = [recommendation_by_id[item].get("label") for item in selected_ids]
            selected_labels = [item for item in selected_labels if isinstance(item, str)]

            script, provider_name = self._deterministic_session_script(
                session=session,
                selected_labels=selected_labels,
                selected_ids=selected_ids,
                custom_request=job.custom_request,
                revision_of=revision_of,
            )

            generated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            version_number = len(session.generated_versions) + 1
            version_id = f"version-{version_number:03d}"
            version_digest_payload = {
                "evidenceDigest": session.evidence_digest,
                "selectedFeatureIds": selected_ids,
                "customRequest": job.custom_request,
                "revisionOfVersionId": job.revision_of_version_id,
                "provider": provider_name,
            }
            request_digest = hashlib.sha256(
                json.dumps(version_digest_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            ).hexdigest()

            validation = {
                "syntaxValid": isinstance(script, str) and bool(script.strip()),
                "runtimeVerified": False,
                "gameplayVerified": False,
                "note": "Session backend generation is static validation only; live gameplay verification required.",
            }

            version_payload = {
                "versionId": version_id,
                "versionNumber": version_number,
                "createdAt": generated_at,
                "provider": provider_name,
                "selectedFeatureIds": selected_ids,
                "selectedFeatureLabels": selected_labels,
                "customRequest": job.custom_request,
                "revisionOfVersionId": job.revision_of_version_id,
                "evidenceDigest": session.evidence_digest,
                "requestDigest": request_digest,
                "validation": validation,
                "claims": dict(FALSE_CLAIMS),
                "script": script,
            }
            session.generated_versions.append(version_payload)
            session.updated_at = time.time()
            session.last_job_id = job.job_id
            self._persist_session_locked(session)

        return {
            "schemaVersion": _SESSION_GENERATED_RESULT_SCHEMA_VERSION,
            "sessionId": job.session_id,
            "jobId": job.job_id,
            "status": "completed",
            "versionId": version_payload["versionId"],
            "versionNumber": version_payload["versionNumber"],
            "script": script,
            "validation": validation,
            "provider": provider_name,
            "generatedAt": generated_at,
            "generationMetadata": {
                "evidenceDigest": version_payload["evidenceDigest"],
                "requestDigest": version_payload["requestDigest"],
                "selectedFeatureIds": selected_ids,
                "selectedFeatureLabels": selected_labels,
                "customRequest": job.custom_request,
                "revisionOfVersionId": job.revision_of_version_id,
                "claims": dict(FALSE_CLAIMS),
            },
            "claims": dict(FALSE_CLAIMS),
        }

    def submit_session_job(
        self,
        session_id: str,
        *,
        selected_feature_ids: list[str],
        custom_request: Optional[str],
        revision_of_version_id: Optional[str],
    ) -> dict[str, Any]:
        selected_ids: list[str] = []
        for item in selected_feature_ids:
            rec_id = item.strip() if isinstance(item, str) else ""
            if not rec_id:
                continue
            if rec_id not in selected_ids:
                selected_ids.append(rec_id)
            if len(selected_ids) >= _MAX_SESSION_RECOMMENDATIONS:
                break

        request_text = _sanitize_free_text(custom_request, max_len=_MAX_SESSION_CUSTOM_REQUEST) or ""
        revision_id = _sanitize_identifier(revision_of_version_id, max_len=120) if revision_of_version_id else None
        if not selected_ids and not request_text:
            raise ValueError("Select at least one recommendation or provide customRequest")

        with self._sessions_lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise ValueError("unknown-inspection-session")
            recommendation_ids = {
                item.get("id")
                for item in session.recommendations
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            }
            invalid = [item for item in selected_ids if item not in recommendation_ids]
            if invalid:
                raise ValueError("unknown recommendation ids: " + ", ".join(sorted(invalid)[:8]))

        job_id = "session-job-" + uuid.uuid4().hex[:16]
        job = SessionJobRecord(
            job_id=job_id,
            session_id=session_id,
            selected_feature_ids=selected_ids,
            custom_request=request_text,
            revision_of_version_id=revision_id,
            max_retries=self._session_job_retries,
        )
        with self._session_jobs_lock:
            self._session_jobs[job_id] = job
            self._persist_session_job_locked(job)

        thread = threading.Thread(target=self._run_session_job_async, args=(job_id,), daemon=True)
        thread.start()
        return {
            "jobId": job_id,
            "sessionId": session_id,
            "status": "queued",
            "statusUrl": f"/v1/generation/session-jobs/{job_id}",
            "resultUrl": f"/v1/generation/session-jobs/{job_id}/result",
        }

    def _run_session_job_async(self, job_id: str) -> None:
        with self._session_jobs_lock:
            record = self._session_jobs.get(job_id)
            if record is None:
                return
            record.status = "running"
            record.started_at = time.time()
            self._persist_session_job_locked(record)

        for attempt in range(record.max_retries + 1):
            try:
                result = self._generate_session_result(record)
                with self._session_jobs_lock:
                    current = self._session_jobs.get(job_id)
                    if current is None:
                        return
                    current.retries_used = attempt
                    current.status = "completed"
                    current.result = result
                    current.finished_at = time.time()
                    self._persist_session_job_locked(current)
                return
            except Exception as exc:  # pylint: disable=broad-except
                with self._session_jobs_lock:
                    current = self._session_jobs.get(job_id)
                    if current is None:
                        return
                    current.retries_used = attempt
                    current.error = str(exc)
                    should_retry = attempt < current.max_retries
                    if should_retry:
                        current.status = "running"
                    else:
                        current.status = "failed"
                        current.finished_at = time.time()
                    self._persist_session_job_locked(current)
                if should_retry:
                    time.sleep(0.2 * (attempt + 1))
                    continue
                return

    def get_session_job(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._session_jobs_lock:
            job = self._session_jobs.get(job_id)
            if job is None:
                return None
            return job.snapshot(include_result=False)

    def get_session_job_result(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._session_jobs_lock:
            job = self._session_jobs.get(job_id)
            if job is None:
                return None
            if job.status != "completed" or not isinstance(job.result, dict):
                return None
            return dict(job.result)

    def list_session_jobs(self) -> list[dict[str, Any]]:
        with self._session_jobs_lock:
            jobs = [job.snapshot(include_result=False) for job in self._session_jobs.values()]
        return sorted(jobs, key=lambda item: float(item.get("createdAt") or 0.0), reverse=True)


    def _load_analysis_cache(self) -> None:
        if not self._analysis_cache_path.is_file():
            return
        try:
            payload = json.loads(self._analysis_cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            return
        loaded: dict[str, dict[str, Any]] = {}
        for item in entries:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            analysis = item.get("analysis")
            if not isinstance(key, str) or not key or not isinstance(analysis, dict):
                continue
            loaded[key] = analysis
        if not loaded:
            return
        if len(loaded) > self._analysis_cache_max_entries:
            trimmed = dict(list(loaded.items())[-self._analysis_cache_max_entries:])
        else:
            trimmed = loaded
        with self._analysis_cache_lock:
            self._analysis_cache = trimmed

    def _persist_analysis_cache_locked(self) -> None:
        entries = [
            {"key": key, "analysis": value}
            for key, value in self._analysis_cache.items()
        ]
        payload = {
            "schemaVersion": "30.6.analysis-cache.1",
            "maxEntries": self._analysis_cache_max_entries,
            "entries": entries,
        }
        self._analysis_cache_path.write_text(
            json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )

    def _store_analysis_cache(self, key: str, analysis: dict[str, Any]) -> None:
        with self._analysis_cache_lock:
            self._analysis_cache[key] = _json_clone(analysis)
            overflow = len(self._analysis_cache) - self._analysis_cache_max_entries
            if overflow > 0:
                for stale_key in list(self._analysis_cache.keys())[:overflow]:
                    self._analysis_cache.pop(stale_key, None)
            try:
                self._persist_analysis_cache_locked()
            except OSError:
                pass


    def _feedback_signature(self, place_id: Optional[int], scan_id: Optional[str], feature_id: Optional[str], strategy_id: Optional[str]) -> str:
        return "|".join([
            str(place_id or ""),
            str(scan_id or ""),
            str(feature_id or ""),
            str(strategy_id or ""),
        ])

    def _rebuild_feedback_penalties(self) -> None:
        penalties: dict[str, int] = {}
        for record in self._feedback_records:
            if record.status in {"failed", "runtime-error", "navigation-failed", "unsupported"}:
                key = self._feedback_signature(record.place_id, record.scan_id, record.feature_id, record.strategy_id)
                penalties[key] = penalties.get(key, 0) + 1
        self._feedback_penalties = penalties

    def _load_feedback_log(self) -> None:
        if not self._feedback_log_path.is_file():
            return
        loaded: list[FeedbackRecord] = []
        for line in self._feedback_log_path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            loaded.append(FeedbackRecord(
                feedback_id=str(payload.get("feedbackId") or _safe_feature_id("feedback", text[:32])),
                created_at=float(payload.get("createdAt") or time.time()),
                place_id=payload.get("placeId") if isinstance(payload.get("placeId"), int) else None,
                scan_id=payload.get("scanId") if isinstance(payload.get("scanId"), str) else None,
                feature_id=payload.get("featureId") if isinstance(payload.get("featureId"), str) else None,
                strategy_id=payload.get("strategyId") if isinstance(payload.get("strategyId"), str) else None,
                status=str(payload.get("status") or "unknown"),
                runtime_errors=_coerce_text_list(payload.get("runtimeErrors"), max_items=20),
                missing_objects=_coerce_text_list(payload.get("missingObjects"), max_items=20),
                failed_interactions=_coerce_text_list(payload.get("failedInteractions"), max_items=20),
                successful_interactions=_coerce_text_list(payload.get("successfulInteractions"), max_items=20),
                navigation_failures=_coerce_text_list(payload.get("navigationFailures"), max_items=20),
                executor_compatibility_issues=_coerce_text_list(payload.get("executorCompatibilityIssues"), max_items=20),
                observed_changes=_coerce_text_list(payload.get("observedChanges"), max_items=20),
                gameplay_verified=payload.get("gameplayVerified") is True,
                server_outcome_verified=payload.get("serverOutcomeVerified") is True,
                notes=(payload.get("notes") if isinstance(payload.get("notes"), str) else None),
            ))
        self._feedback_records = loaded[-1000:]
        self._rebuild_feedback_penalties()

    def list_feedback(self) -> list[dict[str, Any]]:
        with self._feedback_lock:
            return [record.to_dict() for record in self._feedback_records]

    def _feedback_penalties_for(self, *, place_id: Optional[int], scan_id: Optional[str]) -> dict[str, int]:
        prefix = f"{place_id or ''}|{scan_id or ''}|"
        with self._feedback_lock:
            return {
                key.split("|", 2)[2]: value
                for key, value in self._feedback_penalties.items()
                if key.startswith(prefix)
            }

    def record_feedback(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("feedback payload must be an object")
        status = str(payload.get("status") or "unknown").strip().lower()
        if status not in {"failed", "succeeded", "partial", "runtime-error", "navigation-failed", "unsupported"}:
            raise ValueError("feedback status must be one of failed/succeeded/partial/runtime-error/navigation-failed/unsupported")

        record = FeedbackRecord(
            feedback_id=str(payload.get("feedbackId") or ("feedback-" + uuid.uuid4().hex[:12])),
            created_at=float(payload.get("createdAt") or time.time()),
            place_id=payload.get("placeId") if isinstance(payload.get("placeId"), int) else None,
            scan_id=payload.get("scanId") if isinstance(payload.get("scanId"), str) else None,
            feature_id=payload.get("featureId") if isinstance(payload.get("featureId"), str) else None,
            strategy_id=payload.get("strategyId") if isinstance(payload.get("strategyId"), str) else None,
            status=status,
            runtime_errors=_coerce_text_list(payload.get("runtimeErrors"), max_items=20),
            missing_objects=_coerce_text_list(payload.get("missingObjects"), max_items=20),
            failed_interactions=_coerce_text_list(payload.get("failedInteractions"), max_items=20),
            successful_interactions=_coerce_text_list(payload.get("successfulInteractions"), max_items=20),
            navigation_failures=_coerce_text_list(payload.get("navigationFailures"), max_items=20),
            executor_compatibility_issues=_coerce_text_list(payload.get("executorCompatibilityIssues"), max_items=20),
            observed_changes=_coerce_text_list(payload.get("observedChanges"), max_items=20),
            gameplay_verified=payload.get("gameplayVerified") is True,
            server_outcome_verified=payload.get("serverOutcomeVerified") is True,
            notes=(payload.get("notes")[:512] if isinstance(payload.get("notes"), str) else None),
        )

        with self._feedback_lock:
            self._feedback_records.append(record)
            if len(self._feedback_records) > 1000:
                self._feedback_records = self._feedback_records[-1000:]
            self._rebuild_feedback_penalties()
            with self._feedback_log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record.to_dict(), sort_keys=True, ensure_ascii=False) + "\n")

        return {
            "status": "recorded",
            "feedback": record.to_dict(),
            "penaltyFailures": self._feedback_penalties.get(record.key(), 0),
        }


    def _run_pipeline(self, job_id: str, request: GenerationRequest) -> dict[str, Any]:
        usage = UsageLedger()
        output_dir = self._output_dir_for(job_id)
        bundle = self.evidence_processor.process(request, output_dir)
        route_plan = _build_route_plan(bundle, self.model_routes)

        reconciliation_result: Optional[dict[str, Any]] = None
        reconciliation_error: Optional[str] = None
        capability_plan_path = bundle.output_dir / "capability-plan.json"
        if bundle.mode == "multipart" and capability_plan_path.is_file():
            try:
                reconciliation_result = self.evidence_reconciliation.run_from_artifacts(
                    capability_plan_path=capability_plan_path,
                    output_dir=bundle.output_dir / "evidence-reconciliation-v121",
                    observation_files=(bundle.normalized_observation_paths or request.observation_paths),
                    integration_context={
                        "source": "lycoles_generation_service",
                        "jobId": job_id,
                        "evidenceKind": request.evidence_kind,
                        "requestedCapability": request.requested_capability,
                    },
                )
            except Exception as exc:  # pylint: disable=broad-except
                reconciliation_error = str(exc)

        analysis_cache_key = _analysis_cache_signature(bundle, route_plan)
        analysis_cache_hit = False
        with self._analysis_cache_lock:
            cached_analysis = self._analysis_cache.get(analysis_cache_key)

        if isinstance(cached_analysis, dict):
            analysis = _json_clone(cached_analysis)
            analysis_cache_hit = True
        else:
            analysis = self.feature_analysis.analyze(bundle, usage, route_plan)
            self._store_analysis_cache(analysis_cache_key, analysis)

        analysis["analysisCache"] = {
            "enabled": True,
            "hit": analysis_cache_hit,
            "key": analysis_cache_key,
        }
        warnings = list(bundle.warnings)
        if reconciliation_error:
            warnings.append(f"evidence reconciliation generation failed: {reconciliation_error}")
        analysis["evidenceWarnings"] = warnings
        if reconciliation_result:
            analysis["evidenceReconciliation"] = {
                "outputDir": reconciliation_result.get("outputDir"),
                "summary": reconciliation_result.get("summary"),
                "files": reconciliation_result.get("files"),
            }

        feedback_penalties = self._feedback_penalties_for(place_id=bundle.place_id, scan_id=bundle.scan_id)
        autonomous_plan = self.autonomous_planning.build_plan(bundle, request, analysis, feedback_penalties)
        analysis["autonomousGeneration"] = autonomous_plan

        code, generation_source, generation_model_used, generation_errors = self.script_generation.generate(
            bundle, analysis, usage, route_plan)
        code, validation, repair_model_used, repair_errors = self.validation_repair.validate_and_repair(
            code, bundle.place_id, analysis, usage, route_plan, plan=autonomous_plan)
        autonomous_plan["verificationStates"] = (
            (validation.get("verificationLifecycle") or {}).get("states")
            if isinstance(validation.get("verificationLifecycle"), dict)
            else autonomous_plan.get("verificationStates")
        )
        delivery = self.delivery.deliver(bundle, request, code, validation, autonomous_plan=autonomous_plan)

        blockers = list(analysis.get("explicitBlockers") or [])
        if isinstance(autonomous_plan.get("blockers"), list):
            blockers.extend(str(item) for item in autonomous_plan.get("blockers") if isinstance(item, str))
        blockers = sorted(set(blockers))
        executable_workflow = delivery.get("executableWorkflow") if isinstance(delivery.get("executableWorkflow"), dict) else {}
        request_fulfillment = _assess_request_fulfillment(
            request.requested_capability,
            bundle.generated_module_contract,
            executable_workflow,
            reconciliation_result,
        )
        executable_workflow["requestAlignedFunctionalCoverageAvailable"] = (
            request_fulfillment.get("offlineImplementationComplete") is True
        )
        executable_workflow["requestFulfillmentStatus"] = request_fulfillment.get("status")
        delivery["requestFulfillment"] = request_fulfillment

        request_provided = request_fulfillment.get("requestProvided") is True
        request_functional_available = request_fulfillment.get("offlineImplementationComplete") is True
        request_executable_available = executable_workflow.get("requestAlignedExecutableWorkflowAvailable") is True

        if code is None:
            generation_status = "blocked"
        elif request_provided and not request_functional_available:
            generation_status = "observational-only-request-unmet"
        elif blockers:
            generation_status = "generated-with-blockers"
        else:
            generation_status = "generated"


        if generation_status == "observational-only-request-unmet" and not delivery.get("blockerReportPath"):
            workflow_blockers = [
                str(item)
                for item in (executable_workflow.get("blockers") or [])
                if isinstance(item, str)
            ]
            workflow_blockers.extend(
                f"missing-behavior:{item}"
                for item in (request_fulfillment.get("missingBehaviors") or [])
                if isinstance(item, str)
            )
            workflow_blockers.extend(
                f"unsupported-by-evidence:{item}"
                for item in (request_fulfillment.get("unsupportedByEvidence") or [])
                if isinstance(item, str)
            )
            workflow_blockers.extend(
                f"offline-validation-gap:{item}"
                for item in (request_fulfillment.get("offlineValidationGaps") or [])
                if isinstance(item, str)
            )
            selected_feature = autonomous_plan.get("selectedFeature") if isinstance(autonomous_plan.get("selectedFeature"), dict) else {}
            selected_strategy = autonomous_plan.get("selectedStrategy") if isinstance(autonomous_plan.get("selectedStrategy"), dict) else {}
            strategy_missing = [
                str(item)
                for item in (selected_strategy.get("missingDependencies") or [])
                if isinstance(item, str)
            ]

            minimum_additional_evidence = [
                "Observed interaction events directly attributed to the requested feature candidate",
                "At least one execution-ready request-aligned workflow candidate in generation readiness",
                "Evidence-backed control pathway (GUI/proximity/tool) with path identity and outcome correlation",
            ]
            if request_fulfillment.get("unsupportedByEvidence"):
                minimum_additional_evidence.append(
                    "Targeted evidence samples that satisfy unsupported behavior categories in requestFulfillment.unsupportedByEvidence"
                )
            if request_fulfillment.get("offlineValidationGaps"):
                minimum_additional_evidence.append(
                    "Offline contract checks for remaining behaviors listed in requestFulfillment.offlineValidationGaps"
                )
            if any("workspace target path" in item for item in strategy_missing):
                minimum_additional_evidence.append(
                    "Workspace target path(s) correlated with feature interactions for relocation/navigation strategies"
                )
            if any("GUI/prompt/tool" in item for item in strategy_missing):
                minimum_additional_evidence.append(
                    "Observed GUI/Prompt/Tool activation events for the selected feature"
                )
            if any("world anchor" in item for item in strategy_missing):
                minimum_additional_evidence.append(
                    "Observed world anchor or automatic movement evidence tied to target feature"
                )

            blocker_payload = {
                "schemaVersion": "30.6.generation-blockers.2",
                "requestedCapability": request.requested_capability,
                "placeId": bundle.place_id,
                "scanId": bundle.scan_id,
                "generationStatus": generation_status,
                "selectedFeature": {
                    "featureId": selected_feature.get("featureId"),
                    "label": selected_feature.get("label"),
                    "category": selected_feature.get("category"),
                    "classification": selected_feature.get("classification"),
                },
                "selectedStrategy": {
                    "strategyId": selected_strategy.get("id"),
                    "label": selected_strategy.get("label"),
                    "feasible": selected_strategy.get("feasible"),
                    "score": selected_strategy.get("score"),
                    "missingDependencies": strategy_missing,
                    "rejectionReasons": [
                        str(item)
                        for item in (selected_strategy.get("rejectionReasons") or [])
                        if isinstance(item, str)
                    ],
                },
                "blockers": sorted(set(blockers + workflow_blockers)),
                "minimumAdditionalEvidence": sorted(set(minimum_additional_evidence)),
                "requestFulfillment": {
                    "status": request_fulfillment.get("status"),
                    "requiredBehaviors": request_fulfillment.get("requiredBehaviors"),
                    "missingBehaviors": request_fulfillment.get("missingBehaviors"),
                    "unsupportedByEvidence": request_fulfillment.get("unsupportedByEvidence"),
                    "offlineValidationGaps": request_fulfillment.get("offlineValidationGaps"),
                },
                "claims": dict(FALSE_CLAIMS),
            }
            blocker_path = bundle.output_dir / "generation-blockers.json"
            blocker_path.write_text(
                json.dumps(blocker_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            delivery["blockerReportPath"] = str(blocker_path)

        if request.require_executable and request_provided and not request_executable_available:
            blocker_text = ", ".join(str(item) for item in executable_workflow.get("blockers", [])[:4])
            if not blocker_text:
                blocker_text = "no request-aligned executable workflow was generated"
            raise ValueError(f"Executable workflow required but unavailable: {blocker_text}")

        ai_inference_performed = (
            generation_source == "ai-generated-script"
            or usage.analysis_attempts > 0
            or usage.generation_attempts > 0
            or usage.repair_attempts > 0
        )
        usage_summary = usage.to_dict()
        total_cost = float((usage_summary.get("total") or {}).get("costGbp") or 0.0)
        syntax_validated = bool(((validation.get("verificationLifecycle") or {}).get("states") or {}).get("syntax-validated"))
        economics = {
            "totalCostGbp": round(total_cost, 8),
            "totalTokens": int((usage_summary.get("total") or {}).get("tokens") or 0),
            "costPerSyntaxValidatedScriptGbp": round(total_cost, 8) if syntax_validated else None,
            "inferencePerformed": ai_inference_performed,
            "analysisCacheHit": analysis_cache_hit,
        }

        result = {
            "jobId": job_id,
            "status": "succeeded",
            "generationStatus": generation_status,
            "generationSource": generation_source,
            "provider": {
                "name": self.provider_info.provider,
                "enabled": self.provider_info.enabled,
                "reason": self.provider_info.reason,
                "analysisModel": self.model_routes.analysis_model,
                "generationModel": self.model_routes.generation_model,
                "repairModel": self.model_routes.repair_model,
                "reasoningModel": self.model_routes.reasoning_model,
                "complexityClass": route_plan.complexity,
                "analysisModelOrder": list(route_plan.analysis_models),
                "generationModelOrder": list(route_plan.generation_models),
                "repairModelOrder": list(route_plan.repair_models),
                "analysisModelUsed": analysis.get("analysisModelUsed"),
                "generationModelUsed": generation_model_used,
                "repairModelUsed": repair_model_used,
                "expectedCostScores": route_plan.expected_cost_scores,
                "analysisFallbackErrors": analysis.get("analysisFallbackErrors") or [],
                "generationFallbackErrors": generation_errors,
                "repairFallbackErrors": repair_errors,
                "analysisCacheEnabled": True,
                "analysisCacheHit": analysis_cache_hit,
                "analysisCacheKey": analysis_cache_key,
                "aiInferencePerformed": ai_inference_performed,
            },
            "evidence": {
                "evidenceKind": request.evidence_kind,
                "evidencePath": str(request.evidence_path),
                "mode": bundle.mode,
                "placeId": bundle.place_id,
                "scanId": bundle.scan_id,
                "warnings": warnings,
                "manifestReadinessPath": str(bundle.output_dir / "manifest-readiness-v109.json") if (bundle.output_dir / "manifest-readiness-v109.json").exists() else None,
                "releaseManifestPath": str(bundle.output_dir / "release-manifest.json") if (bundle.output_dir / "release-manifest.json").exists() else None,
                "generationReadinessPath": str(bundle.output_dir / "generation-readiness.json") if (bundle.output_dir / "generation-readiness.json").exists() else None,
                "generatedModuleContractPath": str(bundle.output_dir / "generated-module-contract.json") if (bundle.output_dir / "generated-module-contract.json").exists() else None,
                "evidenceReconciliationOutputDir": reconciliation_result.get("outputDir") if isinstance(reconciliation_result, dict) else None,
            },
            "analysis": analysis,
            "requestFulfillment": request_fulfillment,
            "autonomousGeneration": autonomous_plan,
            "validation": validation,
            "delivery": delivery,
            "usage": usage_summary,
            "economics": economics,
            "evidenceReconciliation": {
                "generated": isinstance(reconciliation_result, dict),
                "error": reconciliation_error,
                "summary": reconciliation_result.get("summary") if isinstance(reconciliation_result, dict) else None,
                "files": reconciliation_result.get("files") if isinstance(reconciliation_result, dict) else None,
            },
            "claims": dict(FALSE_CLAIMS),
            "outputDir": str(bundle.output_dir),
        }
        (bundle.output_dir / "job-result.json").write_text(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        return result

    def run_sync(self, request: GenerationRequest) -> dict[str, Any]:
        return self._run_pipeline("job-" + uuid.uuid4().hex[:16], request)

    def submit(self, request: GenerationRequest) -> str:
        job_id = "job-" + uuid.uuid4().hex[:16]
        record = JobRecord(job_id=job_id, request=request)
        with self._jobs_lock:
            self._jobs[job_id] = record
        thread = threading.Thread(target=self._run_async, args=(job_id,), daemon=True)
        thread.start()
        return job_id

    def _run_async(self, job_id: str) -> None:
        with self._jobs_lock:
            record = self._jobs[job_id]
            record.status = "running"
            record.started_at = time.time()
            request = record.request
        try:
            result = self._run_pipeline(job_id, request)
            with self._jobs_lock:
                record = self._jobs[job_id]
                record.status = "succeeded"
                record.result = result
                record.finished_at = time.time()
        except Exception as exc:  # pylint: disable=broad-except
            with self._jobs_lock:
                record = self._jobs[job_id]
                record.status = "failed"
                record.error = f"{exc}\n{traceback.format_exc()}"
                record.finished_at = time.time()

    def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._jobs_lock:
            record = self._jobs.get(job_id)
            return None if record is None else record.snapshot()

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._jobs_lock:
            return [record.snapshot() for _, record in sorted(self._jobs.items())]

    def make_http_handler(self):
        service = self

        class Handler(BaseHTTPRequestHandler):
            def _json(self, payload: dict[str, Any], status: int = 200) -> None:
                body = json.dumps(payload, sort_keys=True).encode("utf-8")
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("cache-control", "no-store")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("content-length", "0"))
                raw = self.rfile.read(length)
                return json.loads(raw.decode("utf-8")) if raw else {}

            def _authorized(self) -> bool:
                required = service._service_shared_token
                if not required:
                    return True
                presented = self.headers.get("X-Lycoles-Backend-Token") or ""
                return hmac.compare_digest(presented, required)

            def log_message(self, _format: str, *_args) -> None:
                return

            def do_GET(self):  # noqa: N802
                parsed = urlsplit(self.path)
                query = parse_qs(parsed.query)
                parts = [part for part in parsed.path.split("/") if part]

                if not self._authorized():
                    return self._json({"error": "Unauthorized", "requiredHeader": "X-Lycoles-Backend-Token"}, 401)

                if parts == ["v1", "generation", "provider-contract"]:
                    return self._json(service._provider_contract_payload())

                if parts == ["v1", "generation", "health"]:
                    return self._json(service._health_payload())

                if parts == ["v1", "generation", "sessions"]:
                    return self._json({"sessions": service.list_sessions()})

                if len(parts) == 4 and parts[:3] == ["v1", "generation", "sessions"]:
                    include_snapshot = (query.get("includeSnapshot", ["false"])[0].lower() == "true")
                    include_versions = (query.get("includeVersions", ["false"])[0].lower() == "true")
                    include_scripts = (query.get("includeScripts", ["false"])[0].lower() == "true")
                    session = service.get_session(
                        parts[3],
                        include_snapshot=include_snapshot,
                        include_versions=include_versions,
                        include_scripts=include_scripts,
                    )
                    if session is None:
                        return self._json({"error": "Session not found"}, 404)
                    return self._json(session)

                if len(parts) == 5 and parts[:3] == ["v1", "generation", "sessions"] and parts[4] == "analysis":
                    analysis = service.get_session_analysis(parts[3])
                    if analysis is None:
                        return self._json({"error": "Session not found"}, 404)
                    return self._json(analysis)

                if len(parts) == 5 and parts[:3] == ["v1", "generation", "sessions"] and parts[4] == "recommendations":
                    recommendations = service.get_session_recommendations(parts[3])
                    if recommendations is None:
                        return self._json({"error": "Session not found"}, 404)
                    return self._json(recommendations)

                if parts == ["v1", "generation", "session-jobs"]:
                    return self._json({"jobs": service.list_session_jobs()})

                if len(parts) == 4 and parts[:3] == ["v1", "generation", "session-jobs"]:
                    job = service.get_session_job(parts[3])
                    if job is None:
                        return self._json({"error": "Session job not found"}, 404)
                    return self._json(job)

                if len(parts) == 5 and parts[:3] == ["v1", "generation", "session-jobs"] and parts[4] == "result":
                    result = service.get_session_job_result(parts[3])
                    if result is None:
                        return self._json({"error": "Session job result not ready"}, 404)
                    return self._json(result)

                if parts == ["v1", "generation", "jobs"]:
                    return self._json({"jobs": service.list_jobs()})
                if len(parts) == 4 and parts[:3] == ["v1", "generation", "jobs"]:
                    job = service.get_job(parts[3])
                    if job is None:
                        return self._json({"error": "Job not found"}, 404)
                    return self._json(job)
                if parts == ["v1", "generation", "feedback"]:
                    return self._json({"feedback": service.list_feedback()})
                return self._json({"error": "Not found"}, 404)

            def do_POST(self):  # noqa: N802
                parts = [part for part in self.path.split("?")[0].split("/") if part]

                if not self._authorized():
                    return self._json({"error": "Unauthorized", "requiredHeader": "X-Lycoles-Backend-Token"}, 401)

                if parts == ["v1", "generation", "sessions"]:
                    try:
                        payload = self._read_json()
                        snapshot = payload.get("inspectionSnapshot") if isinstance(payload.get("inspectionSnapshot"), dict) else payload
                        created = service.create_session(snapshot)
                        return self._json(created, 201)
                    except Exception as exc:  # pylint: disable=broad-except
                        return self._json({"error": str(exc)}, 400)

                if len(parts) == 5 and parts[:3] == ["v1", "generation", "sessions"] and parts[4] == "jobs":
                    try:
                        payload = self._read_json()
                        selected_features = payload.get("selectedFeatureIds")
                        if selected_features is None:
                            selected_features = payload.get("selectedFeatures")
                        if not isinstance(selected_features, list):
                            raise ValueError("selectedFeatureIds must be a list")
                        custom_request = payload.get("customRequest")
                        revision_of = payload.get("revisionOfVersionId")
                        queued = service.submit_session_job(
                            parts[3],
                            selected_feature_ids=selected_features,
                            custom_request=custom_request,
                            revision_of_version_id=revision_of,
                        )
                        return self._json(queued, 202)
                    except Exception as exc:  # pylint: disable=broad-except
                        return self._json({"error": str(exc)}, 400)

                if parts == ["v1", "generation", "jobs"]:
                    try:
                        payload = self._read_json()
                        raw_observations = payload.get("observationPaths") or []
                        if not isinstance(raw_observations, list) or any(not isinstance(item, str) for item in raw_observations):
                            raise ValueError("observationPaths must be a list of strings")
                        require_executable = payload.get("requireExecutable", False)
                        if not isinstance(require_executable, bool):
                            raise ValueError("requireExecutable must be a boolean")
                        request = GenerationRequest(
                            evidence_kind=str(payload.get("evidenceKind")),
                            evidence_path=Path(str(payload.get("evidencePath"))).expanduser().resolve(),
                            requested_capability=payload.get("requestedCapability"),
                            observation_paths=tuple(Path(item).expanduser().resolve() for item in raw_observations),
                            require_executable=require_executable,
                        )
                        job_id = service.submit(request)
                        return self._json({"jobId": job_id, "status": "queued", "statusUrl": f"/v1/generation/jobs/{job_id}"}, 202)
                    except Exception as exc:  # pylint: disable=broad-except
                        return self._json({"error": str(exc)}, 400)

                if parts == ["v1", "generation", "feedback"]:
                    try:
                        payload = self._read_json()
                        recorded = service.record_feedback(payload)
                        return self._json(recorded, 201)
                    except Exception as exc:  # pylint: disable=broad-except
                        return self._json({"error": str(exc)}, 400)
                return self._json({"error": "Not found"}, 404)

        return Handler


def _request_from_args(args: argparse.Namespace) -> GenerationRequest:
    raw_paths = getattr(args, "observation_path", None) or []
    return GenerationRequest(
        evidence_kind=args.evidence_kind,
        evidence_path=Path(args.evidence_path).expanduser().resolve(),
        requested_capability=args.requested_capability,
        observation_paths=tuple(Path(item).expanduser().resolve() for item in raw_paths),
        require_executable=bool(getattr(args, "require_executable", False)),
    )


def _model_routes_from_environment() -> ModelRouteConfig:
    analysis_model = (os.environ.get("LYCOLES_ANALYSIS_MODEL") or ModelRouteConfig.analysis_model).strip()
    generation_model = (os.environ.get("LYCOLES_GENERATION_MODEL") or ModelRouteConfig.generation_model).strip()
    repair_model = (os.environ.get("LYCOLES_REPAIR_MODEL") or ModelRouteConfig.repair_model).strip()
    reasoning_model = (os.environ.get("LYCOLES_REASONING_MODEL")
                       or os.environ.get("LYCOLES_SOL_MODEL")
                       or ModelRouteConfig.reasoning_model).strip()
    return ModelRouteConfig(
        analysis_model=analysis_model,
        generation_model=generation_model,
        repair_model=repair_model,
        reasoning_model=reasoning_model,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run-job", help="Run one generation job synchronously")
    run_parser.add_argument("--evidence-kind", choices=("manifest", "parts_dir", "replay_package"), required=True)
    run_parser.add_argument("--evidence-path", required=True)
    run_parser.add_argument("--requested-capability", default=None)
    run_parser.add_argument("--observation-path", action="append", default=[],
                            help="Additional observation overlay path (dynamic JSON file or compiled observation directory); repeatable")
    run_parser.add_argument("--require-executable", action="store_true",
                            help="Fail when requested capability does not produce request-aligned executable workflow output")
    run_parser.add_argument("--output-root", default="build/generation-jobs")

    serve_parser = subparsers.add_parser("serve", help="Run HTTP job service")
    serve_parser.add_argument("--output-root", default="build/generation-jobs")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8787)

    feedback_parser = subparsers.add_parser("record-feedback", help="Record runtime feedback for future generation retries")
    feedback_parser.add_argument("--output-root", default="build/generation-jobs")
    feedback_parser.add_argument("--feedback-json", required=True,
                                 help="Path to JSON payload following the feedback contract")

    replay_parser = subparsers.add_parser("replay-import", help="Import baseline/observation artifacts into a validated replay package")
    replay_parser.add_argument("--baseline-input", action="append", required=True,
                               help="Baseline source path (parts directory, multipart ZIP, manifest JSON, or replay package); repeatable")
    replay_parser.add_argument("--observation-input", action="append", default=[],
                               help="Observation JSON or directory containing dynamic observation exports; repeatable")
    replay_parser.add_argument("--output-dir", required=True,
                               help="Destination directory for the replay package")
    replay_parser.add_argument("--expected-place-id", type=int, default=None,
                               help="Optional expected place ID for strict identity validation")
    replay_parser.add_argument("--expected-baseline-scan-id", default=None,
                               help="Optional expected baseline scan ID for strict identity validation")
    replay_parser.add_argument("--expected-observation-scan-id", action="append", default=[],
                               help="Optional expected observation scan ID(s); repeatable")

    args = parser.parse_args()

    if args.command == "replay-import":
        replay_import = _load_local_module("evidence_replay_import.py", "lycoles_evidence_replay_cli")
        result = replay_import.import_replay_package(
            baseline_inputs=[Path(item).expanduser().resolve() for item in args.baseline_input],
            observation_inputs=[Path(item).expanduser().resolve() for item in args.observation_input],
            output_dir=Path(args.output_dir).expanduser().resolve(),
            expected_place_id=args.expected_place_id,
            expected_baseline_scan_id=args.expected_baseline_scan_id,
            expected_observation_scan_ids=list(args.expected_observation_scan_id or []),
        )
        baseline = result.get("baseline") if isinstance(result.get("baseline"), dict) else {}
        part_digests = baseline.get("partDigests") if isinstance(baseline.get("partDigests"), list) else []
        compact = {
            "schemaVersion": result.get("schemaVersion"),
            "replayPackagePath": result.get("replayPackagePath"),
            "outputDir": result.get("outputDir"),
            "baseline": {
                "mode": baseline.get("mode"),
                "scanId": baseline.get("scanId"),
                "placeId": baseline.get("placeId"),
                "partCount": baseline.get("partCount"),
                "partDigestCount": len(part_digests),
                "manifestPath": baseline.get("manifestPath"),
                "partsDir": baseline.get("partsDir"),
                "partsComplete": baseline.get("partsComplete"),
            },
            "observationCount": len(result.get("observations") or []),
            "observationScanIds": [
                item.get("scanId")
                for item in (result.get("observations") or [])
                if isinstance(item, dict) and isinstance(item.get("scanId"), str)
            ],
            "validation": result.get("validation") if isinstance(result.get("validation"), dict) else {},
            "warnings": result.get("warnings") if isinstance(result.get("warnings"), list) else [],
        }
        print(json.dumps(compact, sort_keys=True))
        return 0

    service = LycolesGenerationService(
        output_root=Path(args.output_root),
        model_routes=_model_routes_from_environment(),
    )

    if args.command == "run-job":
        result = service.run_sync(_request_from_args(args))
        print(json.dumps(result, sort_keys=True))
        return 0

    if args.command == "record-feedback":
        payload = json.loads(Path(args.feedback_json).expanduser().read_text(encoding="utf-8"))
        result = service.record_feedback(payload)
        print(json.dumps(result, sort_keys=True))
        return 0

    handler = service.make_http_handler()
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Lycoles generation service listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
