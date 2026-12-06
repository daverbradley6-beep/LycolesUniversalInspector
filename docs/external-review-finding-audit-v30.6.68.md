# External Review Finding Audit
## Follow-up GUI lifecycle redesign

The GUI was subsequently simplified without removing internal delivery/generator code:

- startup is idle; no scan, observer, targeted capture, or automatic report transmission begins before `START SCAN`,
- `START SCAN`/`STOP SCAN` is a green/red switch,
- initial static scan completion leaves observation active,
- `DOWNLOAD AI REPORT` remains available during active observation and does not reset it,
- STOP disconnects observation listeners and preserves retained evidence,
- legacy COPY/SAVE/CLOSE/receiver/generation controls are no longer parented into the Inspector tab,
- Generator tab naming and existing feature-selection/result windows remain available,
- Capture and Automation controls are hidden as user controls and their existing labels provide read-only state monitoring,
- output uses a bounded scrolling viewport with wrapping and automatic bottom-following only when already at the bottom,
- minimization remains separate from stopping and preserves session state.

Regression validation includes idle startup markers, lifecycle state/colour strings, read-only pane parenting, Generator naming, output viewport behavior, and continued report-delivery contracts. The full suite after this redesign remains passing.



**Repository:** Lycoles Universal Inspector  
**Inspector version:** `30.6.68`  
**Audit branch:** `openhands-development`  
**Review status:** independently verified against current source and tests

The external review observations were treated as unverified. Findings below distinguish confirmed defects, applicable risks with existing mitigations, and observations that were not applicable.

## Priority 1 — correctness and resource management

### 1. Unbounded `changeQueue` / `watchQueue`

- **Status:** **Confirmed and fixed**
- **Source locations:** queue declarations near the top of `LycolesUniversalInspector.lua`; producers in `observeObject`, interaction callbacks, `flushWatch`, and `startWatching`.
- **Severity:** High for long-running sessions when `autoSend=false` or delivery is unavailable.
- **Existing mitigation:** upload batching existed only when auto-send and a usable request function were available. There was no retention cap for pending dynamic changes or watch entries.
- **Changes:**
  - added `LIMITS.maxPendingChangeQueue = 3000`,
  - added `LIMITS.maxPendingWatchQueue = 3000`,
  - added `enforceEvidenceQueueBounds`, invoked every heartbeat and during queue refresh,
  - oldest change records are evicted first,
  - evicted watch paths are removed from `watchSeen` so future rediscovery remains possible,
  - persistent `queueDiagnostics` records dropped counts, reason, timestamp, and `evidenceLossPossible`,
  - UI queue label displays dropped totals,
  - scan interaction/automation diagnostics export queue limits, pending counts, dropped counts, and overflow provenance,
  - report limitations append explicit evidence-loss text when eviction occurs.
- **Validation:** source-level review regression, compiler safety test, full Python suite, and Luau syntax suite.
- **Remaining limitation:** once records are evicted, their detailed evidence cannot be reconstructed; reports explicitly disclose this instead of pretending completeness.

### 2. Undefined `nextInstanceId`

- **Status:** **Confirmed and fixed**
- **Source location:** `watchEntry` previously used `scanOrdinal = nextInstanceId` around the dynamic watch-entry builder; `nextInstanceId` was local to `inspect` and out of scope.
- **Severity:** Medium: it silently produced a nil ordinal in dynamic records rather than crashing.
- **Existing mitigation:** static scan records had a correctly scoped local counter.
- **Changes:** dynamic watch records now use a defined `uploadState.dynamicInstanceOrdinal` counter; static scan ordinals remain scan-local.
- **Validation:** review regression verifies no `scanOrdinal = nextInstanceId`; compiler and full suite pass.
- **Remaining limitation:** dynamic ordinals are session-local evidence ordering, not globally stable object identity.

### 3. Literal newline rendering in output pane

- **Status:** **Confirmed and fixed**
- **Source location:** scan summary `output.Text` construction around the scan completion UI.
- **Severity:** Medium: doubled `\\n` source escapes rendered literal backslash-n text instead of line breaks.
- **Existing mitigation:** other output paths already used `table.concat(..., "\\n")` correctly.
- **Changes:** scan summary now uses single Luau newline escapes.
- **Validation:** updated UI regression, full Python suite, and Luau parser suite.
- **Remaining limitation:** executor-specific text rendering behavior is not live-verified here.

### 4. Deprecated API usage

- **Status:** **Not confirmed as a defect**
- **Relevant source:** `captureClickTargetObservation` calls `PlayerGui:GetGuiObjectsAtPosition`; it does not call the invalid `UserInputService:GetGuiObjectsAtPosition` form. Existing historical comments document that repair.
- **Severity:** Low after current repair.
- **Existing mitigation:** coordinate variants, staged `pcall` capture, failure diagnostics, and unresolved fallback records.
- **Changes:** no replacement was necessary.
- **Validation:** `tests/test_inspector_ui.py`, source review, full suite, and Luau syntax tests.
- **Remaining limitation:** API availability varies by executor; the report records unavailable hit testing as ambiguity rather than treating it as confirmed targeting.

### 5. Repeated PlayerGui traversal during input processing

- **Status:** **Confirmed as a performance risk in targeted signal capture; partially fixed**
- **Source locations:** `captureGuiSignals`, `safeInteractionState`, `safeInventorySummary`, and targeted capture request sampling.
- **Severity:** Medium: repeated `PlayerGui:GetDescendants()` calls can be expensive in large interfaces.
- **Existing mitigation:** bounded scan counts, candidate limits, targeted sample caps, and observation windows.
- **Changes:** `captureGuiSignals` now maintains a bounded candidate-object cache, reads current text values on each sample, and invalidates on `PlayerGui.DescendantAdded`/`DescendantRemoving`. Cache build/hit/invalidation counters are exported.
- **Validation:** review regression, compiler safety test, full suite, Luau syntax suite.
- **Remaining limitation:** `safeInventorySummary` and HUD state snapshots retain separate bounded traversals because they require different candidate policies and privacy filters; further merging would risk stale or over-broad evidence.

## Priority 2 — architecture and maintainability

### Monolithic Luau implementation

- **Status:** **Confirmed architectural risk; modularization assessed, not rewritten**
- **Source:** `LycolesUniversalInspector.lua` remains a single bundled distribution artifact with clearly bounded sections for configuration, scan, runtime, targeted capture, report construction, export, UI, and generator handoff.
- **Severity:** Medium maintainability risk; uncontrolled extraction would threaten Potassium register pressure and bundled-loader compatibility.
- **Existing mitigation:** section markers, debug APIs, pure Python consumers, deterministic tests, compiler-limit tests, and schema boundaries.
- **Decision:** no uncontrolled rewrite. Incremental extraction is feasible at these seams:
  1. configuration/constants,
  2. evidence/privacy pure helpers,
  3. report/package construction,
  4. runtime observer adapters,
  5. export/delivery,
  6. UI wiring.
- **Validation:** existing full suite and root-local safety-budget test remain passing after current changes.
- **Remaining limitation:** modules must ultimately be bundled into one Luau artifact; source modularization is a future maintenance task, not required for current correctness.

## Priority 3 — inspection lifecycle and privacy

### Targeted observation initiation/visibility

- **Status:** **Applicable, existing behavior is intentional and visibly disclosed**
- **Source:** `targetedCaptureUiRefresh`, `advanceTargetedCaptureLifecycle`, `startTargetedCaptureSession`, startup lifecycle call, and capture-pane controls.
- **Severity:** Low UX ambiguity risk.
- **Existing mitigation:** startup lifecycle is automatic to preserve the simple workflow, while the UI visibly shows lifecycle phase, session ID, preset, progress, pause/resume, restart, missing evidence, and capture errors. This is not silent activation.
- **Changes:** no behavioral change required; audit documentation records the automatic-but-visible model.
- **Remaining limitation:** users who require strictly manual targeted initiation can pause immediately; a future explicit opt-in mode could be added without changing evidence semantics.

### Auto-send default

- **Status:** **Not confirmed as a defect**
- **Source:** `local autoSend = false`.
- **Severity:** None.
- **Validation:** review regression and existing UI tests.

### Player identifier privacy

- **Status:** **Confirmed nested-runtime privacy issue and fixed**
- **Source:** `snapshotCharacterEntities` previously exported `other.Name` and `other.UserId` in targeted entity samples/events.
- **Severity:** High privacy concern for exported reports.
- **Existing mitigation:** AI-first diagnostics excluded several raw collections, but canonical targeted samples still retained these fields.
- **Changes:** targeted entity evidence now maps each Player object to a session-local pseudonym (`local-player`, `entity-1`, etc.). Names and UserIds are not exported; the private in-memory object map is used only for same-session correlation. Collection limitations disclose the pseudonymization policy.
- **Validation:** review privacy regression, targeted capture tests, full suite.
- **Remaining limitation:** team names, health, positions, and entity timing remain behavioral evidence because they are relevant to authorized gameplay-system analysis; they remain client-visible and non-authoritative.

## Priority 4 — universal classification and report contracts

### Game-specific hardcoded paths and terminology

- **Status:** **Confirmed but bounded**
- **Source:** `MENU_FEATURE_HINTS`, feature term tables, action-name mappings, and targeted request presets.
- **Severity:** Medium false-positive/false-negative risk.
- **Existing mitigation:** heuristic/source labels, evidence tiers, controlled benchmark metrics, no hardcoded game name, and explicit candidate status.
- **Changes:** no speculative expansion. The audit benchmark caught and fixed a generic resource false-positive in the Python analyzer; the runtime report continues to disclose heuristic classification.
- **Remaining limitation:** universal name/path classification cannot understand arbitrary game-specific semantics without runtime evidence or a reviewed configuration.

### Versioned data definitions

- **Status:** **Partially applicable; assessed, not fully extracted**
- **Current state:** universal vocabulary and menu hints are embedded in Luau for Potassium portability.
- **Recommended incremental direction:** move vocabulary/action/menu definitions into a versioned data table shared by the Luau bundle and Python consumers, while retaining a bundled default. Do not separate behavior modules until schema/compile baselines are stable.

### Central report format specification

- **Status:** **Implemented in this remediation**
- **Added:** `docs/report-format-spec-v30.6.68.json`.
- **Coverage:** required files, schema versions, evidence-claim defaults, canonical runtime evidence, raw-part pattern, privacy-filtered AI-first semantics, and manifest/runtime core fields.
- **Validation:** report export, receiver/download, Python consumption, and Luau syntax suites.
- **Remaining limitation:** this is a central contract document with permissive `additionalProperties`; stricter per-file schemas can be introduced incrementally after compatibility fixtures are expanded.

## Priority 5 — testing and documentation

Existing regression coverage was reviewed before adding tests. New targeted tests cover:

- queue caps, overflow fields, and evidence-loss wording,
- auto-send default,
- dynamic ordinal scope,
- newline rendering,
- PlayerGui cache invalidation/counters,
- supported PlayerGui hit-testing API,
- targeted pseudonymization.

Existing suites cover missing/duplicate/mismatched parts, oversized records/fragments, canonical runtime merging, schema compatibility, privacy-filtered summaries, classification precision/recall, generated runtime harness behavior, and modular/bundle Luau parsing.

## Final validation after remediation

- Focused review/compiler/UI/targeted suite: **74 passed, 9 subtests passed**
- Full Python suite: **1828 passed, 17 skipped, 79 subtests passed**
- `npm test`: **pass**
- Paid APIs: disabled
- Production: untouched
- `main`: untouched

## Overall conclusion

The review identified two correctness/privacy defects and two performance/maintainability risks that were worth fixing now:

1. unbounded dynamic queues,
2. undefined dynamic ordinal,
3. doubled output newlines,
4. raw targeted Player names/UserIds,
5. repeated targeted GUI traversal.

The API/deprecation and lifecycle observations were either already mitigated or intentionally designed and are documented above. The monolithic architecture remains a real maintainability risk, but incremental module extraction should wait for a separately scoped bundling/refactor milestone with dedicated compile baselines.
