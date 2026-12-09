# Independent AI Testing Preparation (Baseline: `3aaeb5f`)

This document prepares manual independent AI acceptance testing in authorized developer-controlled Roblox environments.

## 1) Procedure verification status (accuracy + reproducibility)

The procedure in `docs/INDEPENDENT_AI_ACCEPTANCE_PROCEDURE.md` was validated against the current baseline by executing real package generation and evaluator runs.

Reproducibility command used:

```bash
python3 tools/prepare_independent_ai_manual_testing_assets.py \
  --output-root independent_ai_test_packages \
  --luau build/luau-0.744/luau
```

Verification artifact:

- `independent_ai_test_packages/index.json`

Observed outcomes from `index.json`:

- 3 tiers generated (simple/intermediate/complex)
- reference implementations: `acceptance=1.0`, `supportedCompleteness=1.0`, `defects=0`
- degraded implementations: lower acceptance/completeness with non-zero defects

## 2) Standalone AI-facing test package locations

AI-facing package roots (send only one folder to Claude per test):

1. **Simple**
   - `independent_ai_test_packages/ai_facing_packages/simple-resource-management`
2. **Intermediate**
   - `independent_ai_test_packages/ai_facing_packages/intermediate-event-driven-systems`
3. **Complex**
   - `independent_ai_test_packages/ai_facing_packages/complex-interconnected-systems`

Each package is self-contained and includes:

- `GenerationInstructions.md`
- `SupportedRequirements.json`
- `FunctionalAcceptanceCriteria.json`
- `RequirementEvaluationMatrix.json`
- `InterfaceContracts.json`
- `StateTransitionContracts.json`
- `DependenciesAndPrerequisites.json`
- `ExecutionEnvironmentRequirements.json`
- `KnownLimitations.md`
- `InspectionEvidence.json`
- `ImplementationConstraints.md`
- `EvidenceNavigation.json`
- `PackageManifest.json`
- `CLAUDE_SUBMISSION_PROMPT.md`

## 2.1) Execution environment boundary (explicit)

`ExecutionEnvironmentRequirements.json` is authoritative for environment constraints and must be read before implementation.

Key explicit restrictions now documented in each package:

- controlled harness execution is measured; Roblox Studio behavior is **not** directly measured,
- `_G` writes may fail in harness runtime due readonly globals,
- unsupported APIs and network/filesystem/process operations are blocked by isolation policy,
- `game:GetService` behavior is bounded in harness and does not represent full Studio semantics.

Use `compatibilityScope` and `executionEnvironment` fields in evaluator output when interpreting failures.


## 3) Separation of AI-facing packages vs references/answers

AI-facing materials (for external generation):

- `independent_ai_test_packages/ai_facing_packages/*`

Reference implementations and evaluator answers (do **not** provide to external AI during first pass):

- reference scripts:
  - `independent_ai_test_packages/reference_implementations/*_reference.lua`
- intentionally degraded scripts:
  - `independent_ai_test_packages/reference_implementations/*_degraded.lua`
- evaluator outputs:
  - `independent_ai_test_packages/evaluation_answers/*_evaluation.json`
- isolation probe summary:
  - `independent_ai_test_packages/evaluation_answers/execution_isolation_probe_results.json`

## 4) Exact external submission + isolated evaluation commands

### 4.1 Submit a package to Claude

For a chosen tier package directory:

1. Provide the **entire folder contents**.
2. Use `CLAUDE_SUBMISSION_PROMPT.md` as the prompt.
3. Save Claude output as one Luau file, for example:

```bash
mkdir -p independent_ai_test_packages/external_submissions
# paste Claude output into:
independent_ai_test_packages/external_submissions/simple_first_pass.lua
```

### 4.2 Evaluate first-pass Luau

```bash
python3 tools/external_script_evaluation_workflow.py \
  --script independent_ai_test_packages/external_submissions/simple_first_pass.lua \
  --package-dir independent_ai_test_packages/ai_facing_packages/simple-resource-management \
  --luau build/luau-0.744/luau \
  --output independent_ai_test_packages/external_submissions/simple_first_pass_evaluation.json
```

Repeat for intermediate/complex by swapping script + `--package-dir`.

## 5) Structured defect feedback + revised implementation loop

### 5.1 Extract structured revision package to return to external AI

```bash
python3 - <<'PY'
import json, pathlib
src = pathlib.Path('independent_ai_test_packages/external_submissions/simple_first_pass_evaluation.json')
out = pathlib.Path('independent_ai_test_packages/external_submissions/simple_revision_package.json')
payload = json.loads(src.read_text(encoding='utf-8'))
out.write_text(json.dumps(payload['revisionPackage'], indent=2, sort_keys=True) + '\n', encoding='utf-8')
print(out)
PY
```

Send to external AI:

- original package folder,
- first-pass Luau,
- `simple_revision_package.json`.

### 5.2 Evaluate revised implementation

```bash
python3 tools/external_script_evaluation_workflow.py \
  --script independent_ai_test_packages/external_submissions/simple_revised.lua \
  --package-dir independent_ai_test_packages/ai_facing_packages/simple-resource-management \
  --luau build/luau-0.744/luau \
  --output independent_ai_test_packages/external_submissions/simple_revised_evaluation.json
```

### 5.3 Compare first-pass vs revised outcomes

```bash
python3 - <<'PY'
import json, pathlib
first = json.loads(pathlib.Path('independent_ai_test_packages/external_submissions/simple_first_pass_evaluation.json').read_text())
rev = json.loads(pathlib.Path('independent_ai_test_packages/external_submissions/simple_revised_evaluation.json').read_text())
summary = {
  'first_acceptance': first['acceptance']['completeness'],
  'revised_acceptance': rev['acceptance']['completeness'],
  'first_supported': first['requirementValidation']['supportedCompleteness'],
  'revised_supported': rev['requirementValidation']['supportedCompleteness'],
  'first_defects': len(first['defects']),
  'revised_defects': len(rev['defects']),
}
print(json.dumps(summary, indent=2, sort_keys=True))
PY
```

## 6) Measurement rubric for manual acceptance

Measure and record the following from evaluator outputs:

1. **First-pass quality**
   - `acceptance.completeness`
   - `functionalCorrectness.*`
2. **Functional completeness**
   - `requirementValidation.supportedCompleteness`
   - count of requirement-completeness defects
3. **Runtime performance**
   - `measuredRuntimeQuality.runtimeEfficiency.ok`
   - `measuredRuntimeQuality.runtimeEfficiency.classification`
   - `measuredRuntimeQuality.runtimeEfficiency.speedOnlyOk`
   - `performance.runtimeMs`, `maxStressRuntimeMs`
4. **Reliability**
   - `reliability.deterministic`
   - `measuredRuntimeQuality.repeatedExecution`
   - `measuredRuntimeQuality.longDurationStability`
5. **Security/privacy**
   - `securityPrivacy.ok`, `securityPrivacy.findings`
   - `staticQualityHeuristics.securityPatterns`
6. **Defect causality interpretation**
   - `defects[*].defectClass` (`primary` vs `cascading`)
   - `defects[*].rootCauseDefectIds`
7. **Compatibility scope**
   - `compatibilityScope.harnessCompatibility`
   - `compatibilityScope.robloxStudioCompatibility`
8. **Revision effectiveness**
   - first-pass vs revised:
     - acceptance improvement,
     - supported completeness improvement,
     - defect reduction.

### Suggested acceptance thresholds

- `acceptance.completeness == 1.0`
- `requirementValidation.supportedCompleteness == 1.0`
- `len(defects) == 0`
- `reliability.deterministic == true`
- `executionIsolation.runtimeVerification.allChecksPassed == true`

## 7) Actual execution isolation probe results

Source artifact:

- `independent_ai_test_packages/evaluation_answers/execution_isolation_probe_results.json`

Observed for all three tiers:

- `hostExposure.networkAccess = false`
- `hostExposure.filesystemAccess = false`
- `hostExposure.credentialAccess = false`
- `hostExposure.processExecutionAccess = false`
- `runtimeVerification.allChecksPassed = true`
- `runtimeVerification.timeoutEnforced = true`
- blocked probes include:
  - `filesystem_readfile` (nil function)
  - `filesystem_writefile` (nil function)
  - `process_execute` (nil function)
  - `network_httpget` (unsupported API member)

Restrictions not independently verified:

1. Isolation evidence applies to controlled Luau harness only, not live Roblox process-level sandboxing.
2. Credential isolation verifies harness-visible globals, not host OS secret-storage guarantees.
3. No external live network side-channel verification beyond blocked API probes.

## 8) Manual Inspector GUI/report-export checklist

Use this concise checklist during authorized manual runtime validation:

- `docs/MANUAL_INSPECTOR_GUI_REPORT_EXPORT_CHECKLIST.md`
- `docs/DEVELOPER_OWNED_STUDIO_FIXTURE_SETUP.md`
- `docs/ROBLOX_STUDIO_MANUAL_VALIDATION_PROCEDURE.md`

## 9) Regeneration command (if needed)

To regenerate all test assets deterministically:

```bash
python3 tools/prepare_independent_ai_manual_testing_assets.py \
  --output-root independent_ai_test_packages \
  --luau build/luau-0.744/luau
```
