# Benchmark Methodology Audit — v30.6.41

Date: 2026-12-06

This audit documents the exact metric calculations used by:

- `tools/generation_quality_benchmark.py` (audited model)
- `tools/generation_quality_benchmark_legacy.py` (historical baseline model)

and clarifies what each metric proves and does **not** prove.

## 1) Audited metric formulas (`generation_quality_benchmark.py`)

Per architecture fixture:

- **functionality** = mean(
  - statusMatch,
  - generatedKindRecall,
  - interfaceCoverage,
  - workflowRequirementSatisfied
  )

- **completeness** = mean(
  - interfaceCoverage,
  - transitionCoverageAudited,
  - dependencyCoverage
  )

- **accuracy** = mean(
  - systemRecall,
  - generatedKindRecall,
  - requestAlignmentScore
  )

- **reliability** = mean(
  - deterministicOutputs,
  - claimPolicyCompliant
  )

- **compatibility** =
  - `1.0` if `luau-compile` available and compile succeeds,
  - `0.0` if compile available but fails,
  - `0.0` if compile tool unavailable.

- **codeQuality** = mean(boolean quality-review checks)

### Key audited improvements vs legacy

- Transition coverage uses generated capability outcome evidence (`selectedOutcomeKey` / transition extraction) rather than broad `expectedChange` substring heuristics.
- Functionality workflow component checks execution readiness (`workflowRequirementSatisfied`) rather than only `workflowSelection.available` parity.
- Accuracy includes explicit request alignment (`requestAlignmentScore`) in addition to system/kind recall.
- Completeness includes dependency disclosure coverage for unavailable requested behavior.

## 2) Legacy metric formulas (`generation_quality_benchmark_legacy.py`)

Per architecture fixture:

- **functionality** = mean(statusMatch, generatedKindRecall, workflowMatch, interfaceCoverage)
- **completeness** = mean(interfaceCoverage, transitionCoverageLegacy)
- **accuracy** = mean(systemRecall, generatedKindRecall)
- **reliability** = mean(deterministicOutputs, claimPolicyCompliant)
- **compatibility** = compile-success score (same availability gating behavior)
- **codeQuality** = mean(boolean quality-review checks)

## 3) Metric interpretation limits

These benchmark metrics are architecture-controlled **offline quality proxies**, not live gameplay proof.

For **all** metrics above:

- They evaluate generated artifacts against benchmark fixtures and contract checks.
- They do **not** prove server authority, causality in live sessions, anti-cheat compatibility, or gameplay outcomes in production games.
- They do **not** substitute for controlled runtime execution evidence.

Metric-specific limits:

- **functionality/completeness/accuracy**: depend on fixture expectation quality and schema/model assumptions.
- **reliability**: deterministic rerender + claim-policy compliance; not runtime stability under real game updates.
- **compatibility**: only Luau syntax/compiler acceptance, not behavioral correctness.
- **codeQuality**: review-check proxy; still susceptible to heuristic blind spots.

## 4) Cross-model comparability guidance

When comparing audited vs legacy results, use four-way matrix output and separate attribution:

- implementation delta under constant metric model
- measurement-model delta under constant implementation

Use `tools/benchmark_comparability_matrix.py` to compute these reproducibly.
