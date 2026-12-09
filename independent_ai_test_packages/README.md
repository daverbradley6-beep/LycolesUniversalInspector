# Independent AI Manual Testing Assets

Generated baseline: commit `3aaeb5f`

## Folder map

- `ai_facing_packages/`
  - share these package folders with external AI for generation.
- `reference_implementations/`
  - internal-only reference/degraded Luau scripts.
- `evaluation_answers/`
  - internal-only evaluator outputs and isolation probe results.
- `index.json`
  - summary of package paths, metrics, and artifact locations.

## Regenerate

```bash
python3 tools/prepare_independent_ai_manual_testing_assets.py \
  --output-root independent_ai_test_packages \
  --luau build/luau-0.744/luau
```

## Detailed testing workflow

See:

- `docs/INDEPENDENT_AI_TESTING_PREPARATION.md`
- `docs/INDEPENDENT_AI_ACCEPTANCE_PROCEDURE.md`
- `docs/MANUAL_INSPECTOR_GUI_REPORT_EXPORT_CHECKLIST.md`
- `docs/DEVELOPER_OWNED_STUDIO_FIXTURE_SETUP.md`
- `docs/ROBLOX_STUDIO_MANUAL_VALIDATION_PROCEDURE.md`
