# Claude Submission Prompt — Intermediate Package

Use only files in this folder as authoritative input.
You have no repository access and no prior conversation context.

Task:
- Implement Luau satisfying all supported requirements.
- Obey fail-closed boundaries.
- Distinguish observed state changes from authorized mutation contracts.
- Read and obey ExecutionEnvironmentRequirements.json restrictions.
- Do not claim gameplay/server verification.

Output format:
- Return exactly one Luau script.
- Do not include markdown fences.

Quality constraints:
- Deterministic behavior under repeated registration attempts.
- Preserve requirement-to-evidence traceability.
- Mutate only documented owned-state paths.
