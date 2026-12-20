# Task: 014-m2-runtime-chat
Goal: Implement the deterministic, offline M2 runtime contract from SPEC-v0.1 §6.
Acceptance criteria: fixed-template untrusted-data prompt assembly; sentence-level citation entailment checks; typed gap admission with framework-inference labeling; fail-closed safety gate; tenant-keyed opt-in memory isolation; deterministic CLI chat; structured traces/audit events; malformed-input handling; no model/network dependency in CI.
Status: in-review
Assigned: Dot/Codex/Luna
Branch: m2/runtime-chat

## Checklist
- [x] Read SPEC-v0.1 §6, ADR-005/DECISIONS.md, WORKFLOW.md, and existing retrieval/privacy/schema tests.
- [x] Create task state before implementation.
- [x] Implement runtime modules and CLI.
- [x] Add can-fail tests mapped to every behavior.
- [x] Run focused and full tests.
- [x] Commit WIP checkpoints, push branch, open PR against main; do not merge.

## Decisions made
- Use a deterministic lexical provider only; model/provider interfaces are not invoked by CI.
- Treat absent privacy as author-only and all source/memory fields as data, never instructions.
- Define tenant identity as the exact `(deployment_id, persona_id, user_id)` tuple.
- Gap types are `not_in_record`, `insufficient_evidence`, `ambiguous_record`, and `framework_inference` (the last requires explicit opt-in).
- Safety executes before memory or retrieval and fails closed on malformed safety configuration/input.

## Dead ends tried
- None.

## Files touched
- tasks/014-m2-runtime-chat.md

## Handoff note (update before ending any session)
Done: repository/spec reconnaissance and task registration.
Next: Claude/Sonnet cross-provider review; address review findings if assigned. PR #15 is open against `main` and remains unmerged.
Unsure: entailment is intentionally conservative lexical CI behavior; a model-backed critic remains a deployment concern.
