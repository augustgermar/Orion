# Task: 014-m2-runtime-chat
Goal: Implement the deterministic, offline M2 runtime contract from SPEC-v0.1 §6.
Acceptance criteria: fixed-template untrusted-data prompt assembly; sentence-level citation entailment checks; typed gap admission with framework-inference labeling; fail-closed safety gate; tenant-keyed opt-in memory isolation; deterministic CLI chat; structured traces/audit events; malformed-input handling; no model/network dependency in CI.
Status: in-review (round 2: Claude/Sonnet blockers addressed; awaiting Dot/Codex cross-review)
Assigned: Dot/Codex/Luna (round 1); Claude/Sonnet (round 2 fixes)
Branch: m2/runtime-chat (rebased onto main after #16, so it consumes the real `orion.index`)

## Checklist
- [x] Read SPEC-v0.1 §6, ADR-005/DECISIONS.md, WORKFLOW.md, and existing retrieval/privacy/schema tests.
- [x] Create task state before implementation.
- [x] Implement runtime modules and CLI.
- [x] Round 2: all nine Claude review blockers implemented (below), each with can-fail tests.
- [x] Mutation spot-checks (below); full `pytest` and `reviews/claude/check.py` green.
- [ ] Push branch (remote has the pre-rebase history, so this needs a force-push by the owner); PR #15 stays open against `main`, not merged.

## Round-2 changes (maps to Claude review blockers 1-9)
1. **Critic wired in** (`runtime/critic.py`, `engine.py`): every drafted sentence carries evidence IDs and is checked against only the items it cites (whole-token coverage, polarity, never/always/sometimes quantifier reversal, dropped `only/unless/if` conditions, superseded-as-current, unknown/unreviewed citations, qualifier carry-through). Failure -> one retry on the top claim only -> `retrieval_uncertain/critic_failed`. Substring matching and credit-every-ID are gone.
2. **Typed answers** (`gaps.py`): `classification` in `documented | inference | not_in_record | retrieval_uncertain` plus `reason.code` from a fixed table (e.g. `coverage_below_floor`, `ambiguous_record`, `unreviewed_quotes_only`). Ambiguity (`contested`, `contrasts_with`) is surfaced with both sides cited and none chosen.
3. **Unreviewed quotes** render in their own labeled verbatim section, never in `sentences`/`citations`, never accepted by the critic as support. Superseded claims are excluded unless a history question (or `--history`); history sentences are labeled `[superseded position]`. A runtime-side lifecycle gate backs up the index filter.
4. **Real retrieval**: `Runtime` builds/reads an `orion.index` SQLite index (`from_pack`/`from_records`) and calls `orion.index.retrieve`; the M0 `retrieval_contract` stub is no longer used by the runtime.
5. **Prompt** (`prompt.py`): fixed layers (immutable policy constant -> constitution -> adopted claims -> evidence -> unreviewed quotes -> memory -> request). Data is JSON-encoded with `< > & [ ] /` escaped inside strings; tests prove each delimiter/marker appears once under hostile data in every layer.
6. **Pack loading**: real `claims.jsonl` with `evidence[]` loads through `documents_from_pack`; malformed records surface as `RuntimeLoadError` (CLI exit 2), not `KeyError`.
7. **Safety** (`safety.py`): NFKC, zero-width/format/combining removal, punctuation/Unicode-dash folding, leetspeak, repeated-letter collapse, spaced-letter joining; three severity classes; a few non-English phrases; quoted/injected text still blocks; deployment config can extend terms/responses/resources but not disable built-ins; malformed config or input fails closed.
8. **Memory** (`memory/store.py`): stored per-tenant consent (a per-call flag can only withhold), row/age/length retention, inspect/edit/delete-row/delete/export, tenant-scoped; cross-user, cross-persona and cross-deployment runtime tests; memory is delimited data in the prompt; crisis turns are never written. (A retention bug, stale row list after expiry, was found by the new tests and fixed.)
9. **CLI/audit**: `orion-chat PACK --user U [--text T | stdin chat] [--json --history --allow-inference --audience --remember --audit-file]`; exit 0 handled / 2 error; `python -m orion.runtime.cli` works. Audit events carry class/reason/counts and a hashed `tenant_ref`; no raw user id or request text.

## Mutation sensitivity (manual, run once; not automated in CI)
Each of these single-line mutations made the suite fail: critic bypass; polarity check off; condition-drop check off; unreviewed-citation check off; lifecycle gate off; prompt escaping off; unreviewed-section render off; memory write/read off; stored-consent check off; persona dropped from tenant key; unreviewed quotes accepted as support; safety gate bypass; Unicode-mark stripping off; empty-after-normalise check off; CLI `--remember` and `--audit-file` wiring removed; superseded label removed.

## Decisions made
- Deterministic extractive generator is the default; a model-backed generator plugs in via `generator=` and goes through the same critic. No model/network in CI.
- Tenant identity is the exact `(deployment_id, persona_id, user_id)` tuple; memory is in-process only.
- Embedding-only hits never count toward coverage (index rule) and are not offered as "closest documented".
- Dropped the keyword (`why/how/framework`) inference heuristic: inference is opt-in only and, offline, emits only a label plus the closest lexically-supported claims.

## Known limits (do not overclaim)
- Critic is lexical: conservative (will refuse some valid paraphrases), no semantic entailment, no speaker/temporal checks beyond lifecycle and what retrieval exposes. The index API does not return `basis`, evidence `role`, or speaker, so the prompt labels `review/lifecycle/dates` but not `basis`, and wrong-speaker is not mechanically checked. Follow-up on the index API.
- Safety is pattern-based with a handful of non-English phrases; it over-blocks by design (e.g. any "suicide" mention) and is not a multilingual classifier. Hotline numbers are deployment config, not shipped.
- Memory has no persistence/encryption; retention is row/age/length only.
- `inference` offline carries no generated content. Rate/cost controls (§6.4) are not implemented.
- Index is rebuilt per process from the pack (temporary SQLite); a prebuilt-index CLI flag is not provided.
- Branch history was rebased onto main; the remote branch needs a force-push.

## Files touched
- src/orion/runtime/{engine,critic,gaps,prompt,safety,cli,errors,__init__}.py, src/orion/memory/store.py
- tests/runtime_support.py, tests/test_runtime_{critic,prompt,safety,memory,engine,cli}.py (replaces tests/test_runtime_chat.py)
- tasks/014-m2-runtime-chat.md

## Handoff note (update before ending any session)
Done: round-2 fixes for all nine blockers; full pytest (425) and `reviews/claude/check.py` pass.
Next: owner force-pushes the rebased branch; Dot/Codex cross-review; decide whether the index API should expose `basis`/speaker/role for prompt labels and a wrong-speaker check.
Unsure: whether the over-blocking safety posture and the 0.85 coverage threshold are acceptable defaults.
