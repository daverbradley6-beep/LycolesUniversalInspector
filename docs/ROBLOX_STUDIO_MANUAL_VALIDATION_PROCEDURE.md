# Roblox Studio Manual Validation Procedure (Developer-Controlled Fixtures)

This procedure validates behaviors that cannot be fully established by controlled Luau harness simulation.

## Purpose boundary

The evaluator (`tools/external_script_evaluation_workflow.py`) is authoritative for controlled fixture-contract compliance and isolation behavior. It is **not** authoritative for:

- live Roblox client runtime nuances,
- replication timing,
- authoritative server effects,
- real service availability beyond harness-supported APIs,
- Studio/editor-specific object lifecycle details.

Use this manual procedure only in authorized developer-owned fixtures.

## Preconditions

1. Roblox Studio access to the developer-owned fixture place.
2. Package under test (simple/intermediate/complex) and candidate script.
3. Evaluator output JSON for the same candidate.
4. Fixture state reset capability between runs.

## Inputs to collect before running Studio checks

From evaluator output (`<candidate>_evaluation.json`):

- `acceptance.completeness`
- `requirementValidation.supportedCompleteness`
- `defects`
- `compatibilityScope`
- `executionEnvironment`

If `acceptance.completeness < 1.0`, resolve evaluator defects first unless the manual goal is root-cause diagnosis.

## Manual validation matrix

For each package:

1. **Interface activation behavior**
   - Trigger each documented interface exactly once.
   - Confirm callback behavior occurs in Studio as expected.
2. **State transition behavior**
   - Verify each documented state path transitions from expected before->after.
3. **Dependency-failure behavior**
   - Temporarily remove or disable one required dependency.
   - Confirm script fails closed with warnings, not fabricated success.
4. **Lifecycle behavior**
   - Re-run initialization/reload sequence multiple times.
   - Confirm no duplicated handlers, runaway UI growth, or repeated side effects.
5. **Recovery behavior**
   - Restore dependency and trigger workflow again.
   - Confirm behavior recovers without restarting Studio session when feasible.

## Evidence capture requirements

Capture for each check:

- timestamp,
- package tier,
- script SHA-256,
- observed before/after state values,
- warning/error text,
- pass/fail decision,
- short rationale.

## First manual test (exact steps)

Use **simple** tier first.

1. Open Roblox Studio fixture corresponding to `simple-resource-management`.
2. Ensure documented interface exists at package path in `InterfaceContracts.json`.
3. Reset state path in `StateTransitionContracts.json` to documented `before` value.
4. Insert candidate script into the intended runtime context for that fixture.
5. Start Play mode.
6. Trigger the documented interface once.
7. Observe state path value and confirm it changes to documented `after` value.
8. Stop Play mode and record pass/fail with captured evidence.
9. Repeat twice to confirm deterministic behavior.
10. If any mismatch occurs, map it back to evaluator defects and compatibility notes.

## Exit criteria

Manual validation for a tier passes when:

- all documented interfaces and transitions behave as contracted,
- dependency-failure and recovery checks behave fail-closed and recover as expected,
- repeated lifecycle checks show no duplicate handler/resource-growth regressions,
- findings are fully documented with reproducible evidence.
