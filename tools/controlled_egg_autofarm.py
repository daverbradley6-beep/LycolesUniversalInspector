#!/usr/bin/env python3
"""Optional wrapper for domain-specific egg autofarm controlled fixture.

The universal pipeline can run without this pack. When present, the pack provides
bounded deterministic fixture logic for authorized local testing.
"""
from __future__ import annotations

import json
from typing import Any

from controlled_luau_v108 import ControlledExecutionError

SCHEMA = "111.controlled-egg-autofarm.1"


try:
    from harness_packs import load_pack

    _PACK = load_pack("egg_autofarm")
except Exception as exc:  # pragma: no cover - exercised through explicit pack checks
    _PACK = None
    _PACK_ERROR = exc
else:
    _PACK_ERROR = None


def _require_pack() -> Any:
    if _PACK is None:
        detail = f" optional harness pack unavailable: {_PACK_ERROR}" if _PACK_ERROR else ""
        raise ControlledExecutionError("egg autofarm controlled fixture is unavailable; install optional harness pack." + detail)
    return _PACK


def discovery(place_id):
    return _require_pack().discovery(place_id)


def execute(place_id, luau_binary, timeout_seconds=2.0):
    return _require_pack().execute(place_id, luau_binary, timeout_seconds=timeout_seconds)


def canonical(result):
    if _PACK is not None:
        return _PACK.canonical(result)
    return json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
