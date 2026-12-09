# Independent AI Acceptance Procedure (Developer-Controlled)

This procedure is for final **manual** independent-AI acceptance testing using standalone generation packages.

## Scope boundary

- **Automated controlled results** (from this repository) validate harnessed behavior, package completeness, stress behavior, and regression detection under bounded simulation.
- **Genuine independent AI results** require an external model run against package artifacts and manual review of the generated Luau.

Do not treat controlled-harness metrics as proof of live-game/server-authority behavior.


Environment interpretation requirements:

- evaluate harness failures using `executionEnvironment` and `compatibilityScope` fields,
- treat `_G` readonly behavior and bounded `game:GetService` support as harness/runtime constraints,
- require separate Roblox Studio manual validation for behaviors that exceed controlled simulation scope.

---

## Inputs

1. Standalone package directory produced by:
   - `tools/independent_ai_generation_package.py` or
   - `tools/script_quality_assurance_workflow.py` output package
2. Official Luau 0.744 runtime/compile binaries.
3. `tools/external_script_evaluation_workflow.py`.
4. `tools/advanced_implementation_quality_suite.py` summary (optional baseline comparison).

---

## Reproducibility verification (baseline `3aaeb5f`)

Validated with the current repository baseline using:

```bash
python3 tools/prepare_independent_ai_manual_testing_assets.py \
  --output-root independent_ai_test_packages \
  --luau build/luau-0.744/luau
```

Validation artifacts:

- `independent_ai_test_packages/index.json`
- `independent_ai_test_packages/evaluation_answers/execution_isolation_probe_results.json`

Expected baseline outcomes:

- 3 standalone tiers generated (simple/intermediate/complex),
- reference scripts evaluate with completeness `1.0` and zero defects,
- degraded scripts evaluate with lower completeness and non-zero defects.

---


## Step-by-step manual acceptance flow

### 1) Package integrity and footprint

For each package:

- Verify required files exist:
  - `SupportedRequirements.json`
  - `FunctionalAcceptanceCriteria.json`
  - `RequirementEvaluationMatrix.json`
  - `InterfaceContracts.json`
  - `StateTransitionContracts.json`
  - `DependenciesAndPrerequisites.json`
  - `ExecutionEnvironmentRequirements.json`
  - `GenerationInstructions.md`
- Record package size and token estimate:
  - bytes = sum of package file sizes
  - estimated tokens ≈ `bytes / 4`

Acceptance:
- package complete and internally consistent
- requirement-to-acceptance/dependency mapping present

### 2) First-pass functional quality

Generate Luau externally from package instructions with no internal template leakage.

Evaluate with:

```bash
python3 tools/external_script_evaluation_workflow.py \
  --script <external_candidate.lua> \
  --package-dir <package_dir> \
  --luau build/luau-0.744/luau \
  --output <evaluation.json>
```

Record:
- `acceptance.completeness`
- `functionalCorrectness.*`
- `requirementValidation.supportedCompleteness`
- defect count/categories plus `defectClass` and `rootCauseDefectIds`
- `compatibilityScope.*` and `executionEnvironment.*` for failure interpretation

Acceptance:
- no fabricated-success defect
- supported requirements pass completely

### 3) Runtime reliability and implementation quality

From `evaluation.json`, separately review:

- **Measured runtime quality**:
  - `measuredRuntimeQuality.runtimeEfficiency`
  - `measuredRuntimeQuality.memoryResourceManagement`
  - `measuredRuntimeQuality.eventConnectionLifecycle`
  - `measuredRuntimeQuality.initializationShutdown`
  - `measuredRuntimeQuality.repeatedExecution`
  - `measuredRuntimeQuality.longDurationStability`
  - `measuredRuntimeQuality.errorHandlingRecovery`
- **Static heuristics**:
  - `staticQualityHeuristics.maintainability`
  - `staticQualityHeuristics.errorHandlingSignals`
  - `staticQualityHeuristics.securityPatterns`

Acceptance:
- measured sections report stable bounded behavior
- static heuristics show no critical maintainability/security warnings

### 4) Requirement completeness and traceability

- Confirm each supported requirement is represented in:
  - implementation behavior
  - mapped acceptance criteria
  - evaluator requirement table

Acceptance:
- `requirementValidation.supportedCompleteness == 1.0`
- no `requirement-completeness` defects

### 5) Revision effectiveness

If first pass fails:

1. produce revised candidate from revision package requirements,
2. re-run evaluator,
3. compare first-pass vs revised outputs.

Record:
- acceptance improvement
- requirement completeness improvement
- defect reduction

Acceptance:
- revised candidate improves or resolves failed areas
- no regressions in previously passing requirements

### 6) Regression detection

Use at least one intentionally degraded candidate to confirm evaluator rejection path remains active.

Acceptance:
- degraded candidate has lower acceptance/completeness and produces actionable defects

### 7) Execution isolation checks

Review:
- `executionIsolation.runtimeVerification`
  - filesystem blocked
  - network blocked
  - process execution blocked
  - credential isolation
  - timeout enforcement

Acceptance:
- all isolation runtime checks pass

---

## Suggested evidence bundle for sign-off

For each candidate version include:

- candidate Luau source hash
- evaluator output JSON
- requirement completeness summary
- defect list (if any)
- measured runtime quality summary
- static heuristic summary
- package byte size + estimated token consumption
- revision comparison summary (if revised)

---

## Final sign-off decision template

- First-pass functional quality: pass/fail
- Requirement completeness: pass/fail
- Runtime reliability: pass/fail
- Implementation quality: pass/fail
- Revision effectiveness: pass/fail (if applicable)
- Regression detection behavior: pass/fail
- Isolation verification: pass/fail
- Package size/token budget acceptable: yes/no

If any item fails, do not promote; revise and retest.
