# Generation Instructions for External AI

You must generate Luau source implementing supported requirements only.

Request focus:
- Requested capability: Execute the observed training, portal, and shop workflow
- Supported requirement count: 6

Process:
1. Read EvidenceNavigation.json and all listed contract files.
2. Implement every supported requirement in SupportedRequirements.json using only documented paths/keys.
3. Satisfy all FunctionalAcceptanceCriteria.json items and keep each requirement independently verifiable.
4. Use RequirementEvaluationMatrix.json to map each requirement to acceptance criteria, dependencies, and expected outcomes.
5. Respect ImplementationConstraints.md and KnownLimitations.md.
6. Explicitly mark unavailable information rather than guessing.

Implementation quality guardrails:
- Keep functions cohesive and deterministic; avoid global side effects.
- Include fail-closed checks for missing interfaces/dependencies.
- Provide clear initialization and cleanup boundaries for any allocated UI/resources.
- Do not use unsupported remotes/dynamic execution/network exfiltration patterns.

Requirement checklist:
- [req-iface-000] Interact with LocalPlayer.Backpack.Training Sword | acceptance: accept-iface-000 | outcome: interface-activation
- [req-iface-001] Interact with Workspace.WorldPortals.City.Prompt | acceptance: accept-iface-001 | outcome: interface-activation
- [req-iface-002] Interact with PlayerGui.HUD.Shop.Confirm | acceptance: accept-iface-002 | outcome: interface-activation
- [req-state-000-000] Observe transition for Data.Strength | acceptance: accept-state-000-000 | outcome: state-transition
- [req-state-001-000] Observe transition for Data.WorldIndex | acceptance: accept-state-001-000 | outcome: state-transition
- [req-state-002-000] Observe transition for Data.ShopStage | acceptance: accept-state-002-000 | outcome: state-transition

Output expectations:
- Return one executable Luau script.
- Include concise runtime warnings for unsupported dependencies.
- Do not claim live gameplay/server verification.
