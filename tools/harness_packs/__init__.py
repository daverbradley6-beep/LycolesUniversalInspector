"""Optional domain-specific controlled harness packs.

These packs are not required for universal runtime operation; they isolate
specialized fixture logic used by bounded local tests.
"""
from __future__ import annotations

import importlib
from typing import Any

PACK_REGISTRY = {
    "egg_autofarm": {
        "module": "harness_packs.egg_autofarm",
        "domain": "egg-hatching-fixtures",
        "optional": True,
    },
}


def list_packs() -> dict[str, dict[str, Any]]:
    return {name: dict(payload) for name, payload in PACK_REGISTRY.items()}


def load_pack(name: str):
    record = PACK_REGISTRY.get(name)
    if not isinstance(record, dict):
        raise KeyError(f"unknown harness pack: {name}")
    module_name = record.get("module")
    if not isinstance(module_name, str) or not module_name:
        raise RuntimeError(f"invalid module mapping for harness pack: {name}")
    return importlib.import_module(module_name)
