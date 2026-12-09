# Developer-Owned Roblox Studio Fixture Assets

These assets are generated from AI-facing contract packages and are intended to scaffold reproducible developer-owned Studio fixtures.

## Scope

- **Do:** create contract paths and controls in Workspace, PlayerGui and Backpack.
- **Do not:** treat this scaffolding as proof of live gameplay or server-authority correctness.

## How to apply per package

For each package folder in this directory:

1. In Studio, insert `ServerFixtureSetup.server.lua` into `ServerScriptService`.
2. Insert `ClientFixtureSetup.client.lua` into `StarterPlayer > StarterPlayerScripts`.
3. Start Play mode once to materialize fixture controls/state.
4. Verify paths listed in `FixtureManifest.json` exist before manual acceptance testing.

## Regeneration

```bash
python3 tools/build_dev_owned_studio_fixture_assets.py   --packages-root independent_ai_test_packages/ai_facing_packages   --output-root independent_ai_test_packages/studio_fixture_assets
```
