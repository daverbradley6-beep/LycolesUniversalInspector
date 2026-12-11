# Inspector maintained module workspace

`inspector_modules/current/` stores deterministic module slices exported from
`LycolesUniversalInspector.lua` using `tools/inspector_modularization.py`.

This workspace enables incremental, independently maintained source modules while
keeping the monolithic Lua artifact as the production runtime compatibility target.

## Update workflow

1. Edit either the monolith or module slices as needed.
2. Re-export/sync modules from monolith when monolith changes:
   - `python3 tools/inspector_modularization.py export inspector_modules/current`
3. Rebundle and verify exact parity:
   - `python3 tools/inspector_modularization.py bundle inspector_modules/current /tmp/LycolesUniversalInspector.rebuilt.lua --source-compare LycolesUniversalInspector.lua`
4. Run `tests/test_inspector_modularization.py`.

## Guarantees enforced in tests

- layout boundaries are contiguous and full-file covering
- temporary export+bundle round-trip is byte exact
- committed module workspace rebundles exactly to runtime artifact
