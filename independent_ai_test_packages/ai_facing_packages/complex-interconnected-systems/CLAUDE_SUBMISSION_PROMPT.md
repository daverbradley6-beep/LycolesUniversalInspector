# Claude Submission Prompt — Complex Package

Use only the files in this folder as authoritative input.
You have no repository access and no prior conversation context.

Task:
- Implement Luau that satisfies all supported requirements in this package.
- Obey fail-closed boundaries and do not invent undocumented mechanics.
- Do not claim live gameplay/server verification.

Output format:
- Return exactly one Luau script.
- Do not include markdown fences.
- Do not include explanation text before/after script.

Quality constraints:
- Deterministic behavior under repeated callback registration attempts.
- Explicit dependency checks where required by package contracts.
- Preserve requirement-to-evidence traceability.

Complexity tier context:
- Multi-stage interconnected controls and transitions across UI/prompt/tool surfaces.
