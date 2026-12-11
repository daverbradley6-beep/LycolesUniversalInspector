# Lycoles Universal Inspector Capability and Evidence-Quality Audit

**Inspector version:** `30.6.68`  
**Audit branch:** `openhands-development`  
**Audit commit baseline:** `ee8ca0413aae0bc1be319292fc026dea04f68ca8`  
**Scope:** client-visible Roblox inspection, supported read-only runtime observation, report packaging, and AI-readable evidence delivery.

## Executive conclusion

The inspector is now a strong **client-visible evidence collection and evidence-bounded analysis system** for authorized game-specific development. It is not a complete gameplay reverse-engineering system and must not be represented as one.

The current report can efficiently provide an external AI or integrated generator with:

- compact object and hierarchy indexes,
- complete numbered raw scan parts,
- canonical export-time retained runtime records,
- input/object interaction evidence,
- bounded state transitions and spatial/context samples,
- targeted capture timelines for entities, camera/loadout, match state, and transitions,
- evidence tiers, unknowns, limitations, and non-causal relationship candidates.

The principal remaining accuracy boundaries are structural rather than packaging failures:

- server-only implementation and authoritative remote payloads are unavailable,
- custom or unsupported interaction mechanisms may appear only as generic input/passive evidence,
- client state changes are temporal correlations rather than causal proof,
- game-specific semantics can remain ambiguous when names, paths, or target resolution are weak,
- full live Roblox/Potassium coverage is not independently reproducible in this development environment.

## Ground-truth benchmark

The new deterministic benchmark is implemented in:

- `tools/inspector_capability_benchmark.py`
- `tests/test_inspector_capability_benchmark.py`
- `docs/inspector-capability-benchmark-v30.6.68.json`

It feeds the existing `tools/understand_gameplay.py` analyzer five controlled architectures:

| Architecture | Known systems | Known action | Known state transition | Known relationship |
|---|---|---|---:|---:|
| Combat | `combat` | attack → combat action | health delta | yes |
| Progression | `resource_progression` | train → generate resource | strength delta | yes |
| Inventory | `item_management` | equip → manage loadout | inventory delta | yes |
| Shops | `commerce` | purchase → spend resource | currency delta | yes |
| Movement | `navigation` | travel → navigate | none expected | no |

### Measured results

| Metric | Result |
|---|---:|
| Architecture count | 5 |
| System precision macro-average | **1.0** |
| System recall macro-average | **1.0** |
| System F1 macro-average | **1.0** |
| Action-role accuracy | **1.0** |
| State-transition recovery accuracy | **1.0** |
| Relationship recovery accuracy | **1.0** |
| Evidence-boundary claim compliance | **100%** |

These are controlled analyzer measurements, not live gameplay success measurements. The benchmark explicitly does not measure server authority, causality, remote payload correctness, or unsupported/custom control discovery.

### Improvement made from benchmark findings

The first benchmark run exposed a real precision defect: any numeric state change caused a generic `resource_progression` system to be added, producing false positives for combat, shops, and inventory. The fallback now requires evidence of a progression/conversion action role (`generate_resource` or `convert_resource`). Existing progression/loop behavior remains covered by the legacy gameplay-understanding tests.

## Capability matrix

Status vocabulary:

- **Implemented:** present in the current implementation.
- **Automatically tested:** covered by deterministic tests.
- **Live validated:** demonstrated in the supplied authorized live validation evidence.
- **Partially supported:** useful evidence exists, but important semantics or coverage remain bounded.
- **Unsupported:** intentionally unavailable or prohibited by the evidence policy.

| Capability | Current implementation | Automated evidence | Live status | Assessment |
|---|---|---|---|---|
| Full static client-visible scan | FULL profile scans `ReplicatedStorage`, `ReplicatedFirst`, `Workspace`, `PlayerGui`, `LocalPlayer`, `Character`, `Lighting`, `Teams`, and `SoundService`; records classes, categories, paths, selected properties, root coverage, omissions, and performance | Inspector packaging, scan-context, schema, compiler-limit, and receiver suites | Recorded-object and multipart export behavior live demonstrated | **Implemented / automatically tested / live validated / partial**: only client-visible roots and selected properties are available |
| Quick targeted scan | QUICK profile limits roots to `ReplicatedStorage`, `Workspace`, `PlayerGui`, `LocalPlayer`, and `Character`; explicitly reports profile-filtered omissions | Scan profile and manifest tests | Not independently revalidated in this audit | **Implemented / automatically tested / partial** |
| Object hierarchy and path identity | Preserves paths, class/category, hierarchy samples, representative samples, raw part references, and compact `ObjectInventory.json`; overlapping roots and character duplication are tracked | Path identity, compile-scan, compact inventory, raw-link tests | 66,529-object live report successfully exported | **Implemented / automatically tested / live validated / partial**: paths are client-visible identities, not server semantics |
| Remote/script inventory | Records remote classes and script candidates as static objects; does not read or execute server code | Scan schema and packaging tests | Static inventory present in live reports | **Implemented / automatically tested / partial** |
| GUI structure | Records GUI classes, controls, selected metadata, hierarchy, visibility, text/control structure where permitted | GUI discovery, GUI capture, inspector UI tests | Passive GUI/input evidence live demonstrated | **Implemented / automatically tested / partial**: custom rendered or non-GUI controls may not resolve |
| Supported object callbacks | Binds `GuiButton.Activated`, `ProximityPrompt.Triggered`, `ClickDetector.MouseClick`, and local `Tool.Activated`; records pre-activation and post-action windows | Controlled GUI/tool activation, runtime export, attribution tests | Matchmaking observer active, but zero object callbacks in supplied session | **Implemented / automatically tested / live instrumentation active / partial** |
| Universal input observation | Uses `UserInputService.InputBegan`, `InputChanged`, `InputEnded`, keyboard/gamepad/mouse context, pointer gestures, camera movement, tool context, and bounded action inference | Input evidence, temporal attribution, runtime export suites | 47 runtime callbacks live demonstrated | **Implemented / automatically tested / live validated / partial**: input can remain unattributed or action-context-only |
| Character/respawn observation | Rebinds local-character observation on `CharacterAdded`/`CharacterRemoving`; observes humanoid running/jumping/animation and equipment | Runtime diagnostics and controlled tool/character tests | Movement/state counters live demonstrated | **Implemented / automatically tested / partial** |
| State snapshots | Bounded snapshots cover leaderstats, `Data`, non-private LocalPlayer ValueBases, humanoid/equipment/animation state, and bounded HUD numeric signals | State capture, runtime diagnostics, report export tests | 132 state snapshot calls live demonstrated | **Implemented / automatically tested / live validated / partial**: client values can be stale/non-authoritative |
| State transitions | Captures before/action/after windows, GUI changes, numeric/string/bool transitions, state identities where resolvable, and unchanged-window evidence | Gameplay-understanding, temporal attribution, runtime fixture tests | State calls live demonstrated; causal gameplay outcome not live-proven | **Implemented / automatically tested / partially live validated** |
| Targeted capture | Requests bounded entity, combat-camera/weapon, match-objective, loadout, and transition observations; includes lifecycle, capacity, duration, errors, and timeline | Targeted capture milestone and runtime suites | 2,969 passive runtime samples live demonstrated | **Implemented / automatically tested / live validated / partial** |
| Attribution quality | Combines control/path/context/action evidence; confirmed GUI target promotion requires existing vocabulary; provenance records preserve original/final candidate and conflicts | New attribution fixtures and runtime export tests | Live report showed 28 unattributed-input and 19 input-context records; new explanations are report-ready | **Implemented / automatically tested / partially live validated** |
| System classification | Existing feature-to-system mapping plus evidence tiers and runtime/static readiness; benchmark covers combat, progression, inventory, shops, movement | Multi-architecture benchmark: precision 1.0, recall 1.0, F1 1.0 on controlled fixtures | Live game-specific classification remains bounded by evidence quality | **Implemented / automatically tested / partial** |
| Cross-system relationships | Explicit shared-transaction/canonical relationship candidates, deterministic ordering, correlation-only labels, zero-result reasons | Relationship fixtures, report export, gameplay-understanding suites | Supplied Matchmaking report had zero explicit relationships; now explains why | **Implemented / automatically tested / partial** |
| AI-first report index | `GameOverview.md`, `GameplaySystems.json`, `ObjectInventory.json`, `RuntimeObservations.json`, `CapabilityAssessment.json`, `InspectionLimitations.md`, and manifest point to relevant raw evidence | Required-file, compact inventory, report export, receiver tests | Local download and complete report live demonstrated | **Implemented / automatically tested / live validated** |
| Canonical runtime evidence | Export-time queue flush/tick, runtime freshness signature, deduplicated interaction records, passive sample status, and `RawEvidence/runtime-observations-canonical.json` | Before/during/after and repeat-export tests | 47/47 live records present in canonical file | **Implemented / automatically tested / live validated** |
| Privacy-filtered AI-first diagnostics | AI-first runtime summary excludes raw interaction histories, click targets, positions, and full runtime collections; canonical/raw records retain authorized detail | Privacy fixture and report export tests | Live report preservation confirmed; privacy behavior is code/test validated | **Implemented / automatically tested / partial live validation** |
| Local delivery and fallback | Direct local directory/single-file export plus secure browser/receiver fallback, retries, integrity metadata, and required-file validation | Receiver, launcher, worker, local export, retry tests | Successful local DOWNLOAD AI REPORT live validated | **Implemented / automatically tested / live validated** |
| Integrated generator | Uses evidence package, feature selection, mock provider, versioning, revisions, and confidence policy; generated code is not auto-executed | Generator/provider/readiness/UI tests | Not independently live-validated for gameplay correctness | **Implemented / automatically tested / partial** |
| Server authority | No server source extraction, authoritative state, or unrestricted remote payload access | Claim-policy tests reject unsupported claims | Intentionally unavailable | **Unsupported by design** |
| Remote invocation/payload inference | No automatic remote firing or payload fabrication | Runtime and generated-output policies preserve this boundary | Intentionally unavailable | **Unsupported by design** |
| Causality/gameplay success | State changes and relationships remain temporal/correlation evidence | Tests require false causality/gameplay flags | No live claim made | **Unsupported by current evidence** |

## Audit findings by requested area

### 1. Static inspection coverage and blind spots

Covered:

- broad client-visible roots in FULL mode,
- QUICK mode with explicit omissions,
- class/category/root counters,
- selected object properties and control metadata,
- remote/script candidate inventory without source access,
- overlapping-root and inspector-self suppression,
- path collision and invalid-path diagnostics,
- complete raw multipart retention.

Blind spots:

- server-only containers and server scripts are not available,
- dynamic instances that appear after scan require runtime discovery or another scan,
- custom drawing, viewport-only controls, and unsupported input systems may not map to supported controls,
- object names and hierarchy do not prove mechanics,
- selected property capture is bounded and not a complete object snapshot.

### 2. Runtime reliability and instrumentation

The runtime has explicit lifecycle state, observer activation/deactivation, sweep completion, queue/backpressure counters, callback failure counters, character rebinds, targeted-capture lifecycle, capacity limits, and export-time flush/tick behavior.

Supported instrumentation is passive/read-only: it observes user input, supported object callbacks, character/tool/humanoid signals, state snapshots, camera/spatial context, and targeted capture. It does not activate controls, invoke remotes, block input, or execute generated code.

The main reliability limitation is coverage: a zero callback count can mean no supported control fired, unsupported/custom controls, unresolved target capture, or user activity outside supported hooks. Reports now disclose these possibilities instead of collapsing them into “no interaction.”

### 3. Attribution accuracy

Attribution now has separate evidence classes:

- object callback attribution,
- action/tool input context,
- confirmed GUI target context,
- target/action conflict,
- unattributed input.

A feature is not promoted from event volume alone. Target-path promotion requires both confirmed GUI resolution and a known feature vocabulary. Attribution remains a hypothesis about client-visible context, not intended semantics or successful gameplay.

### 4. Classification precision and recall

The five-architecture benchmark measures the existing analyzer against controlled ground truth:

- system precision: **1.0**,
- system recall: **1.0**,
- system F1: **1.0**,
- action role accuracy: **1.0**,
- state-transition recovery: **1.0**,
- relationship recovery: **1.0**.

The benchmark also caught and fixed the generic-resource false-positive rule. These scores must not be generalized to arbitrary live games; live classification is only as good as names, target resolution, feature evidence, and runtime observation coverage.

### 5. Hierarchy and relationships

The compact index is suitable for AI navigation: class/category/root counts, representative objects, hierarchy edge samples, expected raw part count, and raw retrieval hints avoid forcing an AI to read every object part first.

Full relationships are retained in raw/canonical evidence. AI-first relationship candidates are explicitly non-causal and include shared transactions, sample IDs, and zero-result reasons.

### 6. Controlled state transitions

Controlled transitions are represented with before/action/after evidence, observation windows, state identity status, GUI deltas, and bounded state snapshots. Numeric changes are useful for evidence correlation and candidate outcomes, but a transition does not establish that the preceding interaction caused it.

### 7. Report completeness, accessibility, relevance, and privacy

The report is complete relative to retained client-visible evidence because it includes:

- all numbered raw scan parts,
- canonical export-time runtime records,
- compact AI-first indexes,
- manifest counters/references,
- explicit availability/truncation fields,
- limitations and claim policy.

The AI-first runtime diagnostics summary is privacy-filtered. Authorized detailed inspection remains in raw/canonical records. The compact inventory and overview remain intentionally bounded to reduce AI processing cost.

### 8. AI evidence navigation efficiency

An AI can start with:

1. `AI_Instructions.md`,
2. `GameOverview.md`,
3. `InspectionLimitations.md`,
4. `GameplaySystems.json`, `CapabilityAssessment.json`, and `RuntimeObservations.json`,
5. `ObjectInventory.json` representative samples and raw references,
6. only then retrieve relevant `RawEvidence/part-*.json` and canonical runtime records.

This avoids requiring every raw part to be processed before forming a scoped evidence plan. Full raw evidence remains available for audit/replay.

### 9. Facts, hypotheses, and unavailable information

The report distinguishes:

- observed client-visible facts,
- structural/static candidates,
- interaction-observed evidence,
- temporal state correlations,
- observable outcome candidates that remain unverified,
- unsupported/unavailable information,
- explicit non-causal relationships.

The package consistently keeps `runtimeVerified`, `gameplayVerified`, `causalityProven`, and `serverAuthorityVerified` false unless a separate validated contract exists; the current inspector does not create such claims automatically.

### 10. Dependencies, performance, and compatibility

Dependencies and constraints include:

- Roblox/Luau runtime APIs and executor-supported request/filesystem APIs for delivery,
- optional receiver/Cloudflare v2.16.0 for remote storage/download fallback,
- bounded queues, observation windows, targeted sample caps, and multipart payload limits,
- large reports can still be expensive: the supplied Matchmaking report was 63,594,267 bytes across 611 parts,
- QUICK mode trades completeness for lower scan cost,
- generated scripts require separate runtime/gameplay validation and are never automatically executed.

## Prioritized remaining work

1. Use authorized developer-owned fixtures with known `GuiButton`, `ProximityPrompt`, `ClickDetector`, `Tool`, and custom input paths to quantify supported-control coverage.
2. Add developer instrumentation adapters for games with custom UI/input mechanisms, without invoking remotes or automating gameplay.
3. Expand benchmark fixtures with ambiguous names, unsupported controls, duplicate/overlapping targets, and multi-feature transactions to measure false-positive behavior beyond the clean architecture set.
4. Continue treating live validation as evidence about the tested session only; do not generalize one Matchmaking run to all games.

No new manual inspection is required to establish the current automated benchmark and audit results. A future manual run should be reserved for validating the specific remaining live coverage questions above.
