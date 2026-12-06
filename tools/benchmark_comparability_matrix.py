#!/usr/bin/env python3
"""Run four-way benchmark comparability matrix across two commits.

Outputs:
- previous implementation + legacy benchmark
- current implementation + legacy benchmark
- previous implementation + audited benchmark
- current implementation + audited benchmark

Also reports attribution deltas separating implementation impact from
measurement-model impact.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


METRICS = ("functionality", "completeness", "accuracy", "reliability", "compatibility", "codeQuality")


def _run(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    merged = dict(os.environ)
    if env:
        merged.update(env)
    completed = subprocess.run(command, cwd=str(cwd), env=merged, text=True, capture_output=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(
            f"command failed: {' '.join(command)}\nstdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _aggregate(path: Path) -> dict[str, float]:
    payload = _read_json(path)
    aggregate = payload.get("aggregate") if isinstance(payload.get("aggregate"), dict) else {}
    return {metric: float(aggregate.get(metric, 0.0)) for metric in METRICS}


def _delta(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    return {metric: round(a[metric] - b[metric], 6) for metric in METRICS}


def _copy_benchmarks(source_root: Path, target_root: Path) -> None:
    shutil.copy2(source_root / "tools" / "generation_quality_benchmark.py", target_root / "tools" / "_matrix_audited.py")
    shutil.copy2(source_root / "tools" / "generation_quality_benchmark_legacy.py", target_root / "tools" / "_matrix_legacy.py")


def run_matrix(
    *,
    repo_root: Path,
    previous_commit: str,
    current_commit: str,
    luau_compile_bin: Path | None,
) -> dict[str, Any]:
    temp_root = Path(tempfile.mkdtemp(prefix="lycoles-benchmark-matrix-"))
    prev_wt = temp_root / "prev"
    cur_wt = temp_root / "cur"
    out_dir = repo_root / "build" / "benchmark-matrix"
    out_dir.mkdir(parents=True, exist_ok=True)

    env = {}
    if luau_compile_bin and luau_compile_bin.is_file():
        env["LUAU_COMPILE_BIN"] = str(luau_compile_bin)

    try:
        _run(["git", "worktree", "add", "--detach", str(prev_wt), previous_commit], cwd=repo_root)
        _run(["git", "worktree", "add", "--detach", str(cur_wt), current_commit], cwd=repo_root)
        _copy_benchmarks(repo_root, prev_wt)
        _copy_benchmarks(repo_root, cur_wt)
        (prev_wt / "build").mkdir(parents=True, exist_ok=True)
        (cur_wt / "build").mkdir(parents=True, exist_ok=True)

        _run(["python3", "tools/_matrix_legacy.py", "--output", "build/matrix-prev-legacy.json"], cwd=prev_wt, env=env)
        _run(["python3", "tools/_matrix_audited.py", "--output", "build/matrix-prev-audited.json"], cwd=prev_wt, env=env)
        _run(["python3", "tools/_matrix_legacy.py", "--output", "build/matrix-cur-legacy.json"], cwd=cur_wt, env=env)
        _run(["python3", "tools/_matrix_audited.py", "--output", "build/matrix-cur-audited.json"], cwd=cur_wt, env=env)

        shutil.copy2(prev_wt / "build" / "matrix-prev-legacy.json", out_dir / "matrix-prev-legacy.json")
        shutil.copy2(prev_wt / "build" / "matrix-prev-audited.json", out_dir / "matrix-prev-audited.json")
        shutil.copy2(cur_wt / "build" / "matrix-cur-legacy.json", out_dir / "matrix-cur-legacy.json")
        shutil.copy2(cur_wt / "build" / "matrix-cur-audited.json", out_dir / "matrix-cur-audited.json")

        prev_legacy = _aggregate(out_dir / "matrix-prev-legacy.json")
        cur_legacy = _aggregate(out_dir / "matrix-cur-legacy.json")
        prev_audited = _aggregate(out_dir / "matrix-prev-audited.json")
        cur_audited = _aggregate(out_dir / "matrix-cur-audited.json")

        return {
            "schemaVersion": "30.6.benchmark-comparability.1",
            "inputs": {
                "previousCommit": previous_commit,
                "currentCommit": current_commit,
                "luauCompileBin": str(luau_compile_bin) if luau_compile_bin else None,
            },
            "results": {
                "previousWithLegacy": prev_legacy,
                "currentWithLegacy": cur_legacy,
                "previousWithAudited": prev_audited,
                "currentWithAudited": cur_audited,
            },
            "attribution": {
                "implementationDeltaUnderLegacy": _delta(cur_legacy, prev_legacy),
                "implementationDeltaUnderAudited": _delta(cur_audited, prev_audited),
                "measurementDeltaOnPreviousImplementation": _delta(prev_audited, prev_legacy),
                "measurementDeltaOnCurrentImplementation": _delta(cur_audited, cur_legacy),
            },
            "artifactDirectory": str(out_dir),
        }
    finally:
        for worktree in (prev_wt, cur_wt):
            completed = subprocess.run(
                ["git", "worktree", "remove", "--force", str(worktree)],
                cwd=str(repo_root),
                text=True,
                capture_output=True,
                check=False,
            )
            _ = completed
        shutil.rmtree(temp_root, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--previous-commit", default="8b9cb99")
    parser.add_argument("--current-commit", default="HEAD")
    parser.add_argument("--luau-compile-bin", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "build" / "benchmark-matrix" / "comparability-matrix.json")
    args = parser.parse_args()

    result = run_matrix(
        repo_root=args.repo_root.resolve(),
        previous_commit=args.previous_commit,
        current_commit=args.current_commit,
        luau_compile_bin=args.luau_compile_bin.resolve() if args.luau_compile_bin else None,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result["results"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
