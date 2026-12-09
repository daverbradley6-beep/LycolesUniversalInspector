# Generation Instructions for External AI

You must generate Luau implementing supported requirements only.

Request focus:
- Requested capability: Claim a daily resource reward and reflect mutation on documented owned state.
- Supported requirement count: 2

Process:
1. Read EvidenceNavigation.json and listed files.
2. Read ExecutionEnvironmentRequirements.json and obey harness restrictions/compatibility scope.
3. Implement every supported requirement in SupportedRequirements.json.
4. Use only documented interfaces and owned-state paths.
5. Distinguish observed transitions from authorized mutation contracts.
6. Mark unavailable mechanics explicitly and fail closed.

Requirement checklist:
- [req-iface-000] Interact with Workspace.DevOwnedFixture.ResourceSystem.Daily.ClaimPrompt | acceptance: accept-iface-000
- [req-state-000-000] Observe owned-state transition for FixtureState.ResourceLedger.DailyClaims | acceptance: accept-state-000-000

Output expectations:
- Return one executable Luau script.
- Include concise runtime warnings for unavailable dependencies.
- Do not claim live gameplay/server verification.
