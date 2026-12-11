"""Shared request-token rules for evidence-bounded workflow analysis."""
from __future__ import annotations

import json
import pathlib
import re
from typing import Any

RULES_SCHEMA_VERSION = "30.6.workflow-request-rules.1"
RULES_PATH = pathlib.Path(__file__).with_name("workflow_request_rules.json")
_SAFE_TOKEN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

_DEFAULT_RULES = {
    "schemaVersion": RULES_SCHEMA_VERSION,
    "version": "builtin-default",
    "stopWords": {
        "a", "an", "and", "auto", "automate", "automated", "automatic", "automatically",
        "complete", "do", "for", "from", "in", "of", "observed", "please", "the", "to",
        "with", "workflow", "flow",
    },
    "tokenAliases": {
        "attacking": "attack", "attacked": "attack", "buying": "buy", "claiming": "claim",
        "claimed": "claim", "collecting": "collect", "collected": "collect", "fighting": "fight",
        "hatching": "hatch", "hatched": "hatch", "purchasing": "purchase", "purchased": "purchase",
        "rebirthing": "rebirth", "selling": "sell", "sold": "sell", "shoot": "fire",
        "shooting": "fire", "shot": "fire", "firing": "fire", "fired": "fire",
        "switching": "switch", "switched": "switch", "reloading": "reload", "reloaded": "reload",
        "training": "train", "trained": "train", "traveling": "travel", "travelled": "travel",
        "travelling": "travel", "upgrading": "upgrade", "upgraded": "upgrade",
    },
    "combatRequestTokens": {
        "combat", "attack", "fight", "fire", "reload", "weapon", "gun", "rifle", "pistol",
        "shotgun", "sniper", "ammo", "arsenal", "switch", "enemy",
    },
    "combatInputActionTokens": {"fire", "reload", "switch", "equip", "unequip", "aim-adjust", "combat-animation"},
    "automaticRequestTokens": {"auto", "automate", "automatic", "automatically", "autofarm", "farm", "loop", "repeat", "grind", "afk"},
    "pickupTerms": {"pickup", "collect", "coin", "coins", "currency", "gem", "gems", "orb", "token", "loot", "drop", "farm", "bubble", "egg"},
    "claimTerms": {"claim", "collect", "reward", "rewards", "daily", "gift", "redeem", "prize"},
    "gameplayTerms": {
        "hatch", "egg", "sell", "shop", "reward", "claim", "rebirth", "upgrade", "travel",
        "teleport", "quest", "battle", "combat", "pet", "farm", "bubble", "craft", "enchant", "currency",
    },
}


def _safe_text(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 128


def _safe_token(value: Any) -> bool:
    return isinstance(value, str) and bool(_SAFE_TOKEN.fullmatch(value))


def _token_set(values: Any) -> set[str]:
    if not isinstance(values, list):
        return set()
    result: set[str] = set()
    for item in values:
        if _safe_token(item):
            result.add(item)
    return result


def _token_map(values: Any) -> dict[str, str]:
    if not isinstance(values, dict):
        return {}
    result: dict[str, str] = {}
    for key, value in values.items():
        if _safe_token(key) and _safe_token(value):
            result[key] = value
    return result


def load_request_rules(path: pathlib.Path | None = None) -> dict[str, Any]:
    result = {
        "schemaVersion": RULES_SCHEMA_VERSION,
        "version": _DEFAULT_RULES["version"],
        "stopWords": set(_DEFAULT_RULES["stopWords"]),
        "tokenAliases": dict(_DEFAULT_RULES["tokenAliases"]),
        "combatRequestTokens": set(_DEFAULT_RULES["combatRequestTokens"]),
        "combatInputActionTokens": set(_DEFAULT_RULES["combatInputActionTokens"]),
        "automaticRequestTokens": set(_DEFAULT_RULES["automaticRequestTokens"]),
        "pickupTerms": set(_DEFAULT_RULES["pickupTerms"]),
        "claimTerms": set(_DEFAULT_RULES["claimTerms"]),
        "gameplayTerms": set(_DEFAULT_RULES["gameplayTerms"]),
    }

    target = pathlib.Path(path) if path is not None else RULES_PATH
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return result

    if not isinstance(payload, dict) or payload.get("schemaVersion") != RULES_SCHEMA_VERSION:
        return result

    stop_words = _token_set(payload.get("stopWords"))
    token_aliases = _token_map(payload.get("tokenAliases"))
    if stop_words:
        result["stopWords"] = stop_words
    if token_aliases:
        result["tokenAliases"] = token_aliases

    for field in (
        "combatRequestTokens",
        "combatInputActionTokens",
        "automaticRequestTokens",
        "pickupTerms",
        "claimTerms",
        "gameplayTerms",
    ):
        values = _token_set(payload.get(field))
        if values:
            result[field] = values

    version = payload.get("version")
    if _safe_text(version):
        result["version"] = version
    else:
        result["version"] = RULES_SCHEMA_VERSION
    return result
