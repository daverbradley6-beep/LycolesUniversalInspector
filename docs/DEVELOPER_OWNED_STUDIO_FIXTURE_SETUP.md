# Developer-Owned Roblox Studio Fixture Setup

This setup guide provisions reproducible developer-owned fixture scaffolding for independent manual acceptance testing.

## Availability status

Automated repository inspection does **not** confirm committed `.rbxl` or `.rbxlx` place fixtures. The generated fixture assets therefore provide reproducible setup scripts rather than a pre-existing Studio place export.

- Availability report: `build/final-readiness/studio_fixture_availability_report.json`
- Generated fixture assets: `independent_ai_test_packages/studio_fixture_assets/`

## What these assets do

For each tier package (`simple-resource-management`, `intermediate-event-driven-systems`, `complex-interconnected-systems`), generated assets include:

- `ServerFixtureSetup.server.lua`
- `ClientFixtureSetup.client.lua`
- `FixtureManifest.json`

The scripts scaffold contract paths and baseline state values from package contracts.

## What these assets do **not** prove

These scripts do **not** establish live gameplay, networking, or server-authority correctness. They only prepare developer-owned fixture structure for manual validation.

## Studio setup steps (per tier)

1. Open your developer-owned Studio place intended for manual testing.
2. Copy `ServerFixtureSetup.server.lua` into `ServerScriptService`.
3. Copy `ClientFixtureSetup.client.lua` into `StarterPlayer > StarterPlayerScripts`.
4. Start Play mode once.
5. Confirm paths listed in `FixtureManifest.json` exist and baseline state values match the `before` values from `StateTransitionContracts.json`.
6. Keep the scripts in the fixture place for repeated deterministic setup, or rerun setup after fixture reset.

## First acceptance test handoff

After setup is complete, run the first manual acceptance test with:

- `docs/ROBLOX_STUDIO_MANUAL_VALIDATION_PROCEDURE.md`
- `independent_ai_test_packages/ai_facing_packages/simple-resource-management/`

## Regeneration

```bash
python3 tools/build_dev_owned_studio_fixture_assets.py \
  --packages-root independent_ai_test_packages/ai_facing_packages \
  --output-root independent_ai_test_packages/studio_fixture_assets
```
