# Generation Instructions for External AI

You must generate Luau implementing supported requirements only.

Request focus:
- Requested capability: Coordinate tool, prompt, and UI interactions with deterministic owned-state transitions.
- Supported requirement count: 6

Process:
1. Read EvidenceNavigation.json and listed files.
2. Read ExecutionEnvironmentRequirements.json and obey harness restrictions/compatibility scope.
3. Implement every supported requirement in SupportedRequirements.json.
4. Use only documented interfaces and owned-state paths.
5. Distinguish observed transitions from authorized mutation contracts.
6. Mark unavailable mechanics explicitly and fail closed.

Requirement checklist:
- [req-iface-000] Interact with LocalPlayer.Backpack.DevOwnedTrainingTool | acceptance: accept-iface-000
- [req-iface-001] Interact with Workspace.DevOwnedFixture.Portals.City.TravelPrompt | acceptance: accept-iface-001
- [req-iface-002] Interact with PlayerGui.DevOwnedFixtureHUD.Shop.ConfirmButton | acceptance: accept-iface-002
- [req-state-000-000] Observe owned-state transition for FixtureState.TrainingLedger.SessionsCompleted | acceptance: accept-state-000-000
- [req-state-001-000] Observe owned-state transition for FixtureState.NavigationLedger.CityTravels | acceptance: accept-state-001-000
- [req-state-002-000] Observe owned-state transition for FixtureState.ShopLedger.PurchasesConfirmed | acceptance: accept-state-002-000

Output expectations:
- Return one executable Luau script.
- Include concise runtime warnings for unavailable dependencies.
- Do not claim live gameplay/server verification.
