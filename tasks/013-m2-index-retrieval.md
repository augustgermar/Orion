# Task: issue #13 — M2 slice 1: index builder + deterministic retrieval
Goal: SQLite FTS5 + embeddings index behind a provider-neutral embedding interface (BGE-M3 candidate profile per ADR-005, metadata/pinning only), plus a deterministic retrieval contract with structured traces, fail-closed privacy filtering and tenant isolation (SPEC-v0.1 §6.1, §6.4 key requirement, §10 privacy).
Status: in-review
Assigned: Claude/Sonnet (cross-review: Dot/Codex; author does not merge)
Branch: m2/index-retrieval

## Scope (and explicit non-scope)
In: `src/orion/index/` (errors, providers, documents + pack loader, store/build, retrieve), tests, this file.
Out (later M2 slices, NOT done here): prompt assembly, critic/entailment, gap-admission *generation* (we only emit a `route` signal), safety gate, per-user memory store, CLI chat, reranker (config records `reranker: null`), real BGE-M3 inference/download, retrieval-quality or throughput measurement, `orion-index` CLI.

## Acceptance criteria
- [x] Provider-neutral `EmbeddingProvider` protocol + `EmbeddingProfile`; provider output validated (count, dims, finite, non-zero); profile mismatch between index and query provider is an error.
- [x] `BGE_M3_CANDIDATE` profile = ADR-005 pin (`BAAI/bge-m3` @ `5617a9f6…`, 1024-d, 8192 tok, MIT, status candidate). Pure metadata: importing the package imports no torch/transformers/huggingface_hub and does no network; `BgeM3Provider` only runs a caller-supplied encode callable and otherwise raises `ProviderNotConfigured`.
- [x] Deterministic CI reference provider (`HashedNgramEmbedder`), documented as lexical-ish, NOT a semantic baseline.
- [x] Index build: one SQLite file per (deployment_id, persona_id); idempotent (same input -> `unchanged`, no row writes); rebuild replaces removed/changed docs atomically, reuses vectors of unchanged docs; tampered/partial index detected and rebuilt; a failed embedding leaves the old index intact; tenant mismatch on an existing file is refused.
- [x] Privacy fail-closed: missing privacy = `author-only`; unknown value = build error; `never-surface` docs are never written to any table; author-only docs absent from the public FTS table and excluded from public retrieval *before* candidate limits are applied; public-channel scores do not depend on hidden docs (separate FTS tables per audience).
- [x] Retrieval contract: lanes `claims` / `evidence` / `unreviewed_quotes` (never mixed; unreviewed are verbatim + label, never counted toward coverage); superseded excluded unless `include_history`; contested/contrasts_with surfaced as ambiguity; RRF fusion; tie-break by doc id; deterministic across input order.
- [x] Structured trace (fields below) that never names or counts hidden documents.
- [x] Error handling: typed errors, empty/oversize/operator-laden queries, missing tenant context, bad audience, embedding failure (raise, or explicit `degrade_to_fts` recorded in trace).
- [x] Every behavior has a can-fail test; tests use fixtures with vocabulary unrelated to the existing M0 "feedback" fixture; mutation-style checks where a gate could silently pass.
- [x] Focused + full tests and `python reviews/claude/check.py` pass; branch pushed; PR open against main; not merged. (Full suite: 310 passed, 128 new; check.py OK.)

## Contract (normative for this slice)
- Eligibility: claim lane = review `adopted` only; lifecycle `current`/`contested` by default, + `superseded` with `include_history`. Evidence lane = chunks cited by an adopted claim (lifecycle follows the citing claims). Unreviewed lane = mentions not in any adopted/rejected claim, and chunks no adopted claim cites (not those only tied to rejected claims).
- Privacy order public < author-only < never-surface. Audience `public` sees `public`; `author` sees `public`+`author-only`; nobody sees `never-surface`. Derived chunks take the most restrictive citing adopted claim's privacy; uncited chunks and all mentions are `author-only` (schemas carry no public flag for them).
- Query -> terms: `"quoted phrases"` kept as FTS phrases, other `\w+` tokens individually; every term quoted (no FTS operators reach SQLite); OR-joined; bm25 ranks.
- Candidates: per lane, FTS top `fts_limit` and embedding top `embedding_limit` (cosine, scores rounded to 9 dp). Fusion: reciprocal rank `sum 1/(rrf_k+rank)`; order by (-fused rounded 12 dp, doc_id asc). Final `final_k` per lane; evidence lane additionally capped by `evidence_budget_chars` (prefix rule, overflow dropped and traced).
- Coverage: number of selected claim+evidence items >= `min_coverage` else `route: gap_admission` (signal only).
- Coverage counts only *supported* documented items: an FTS hit, or a cosine >= an explicitly configured `embedding_min_score`. Dense retrieval always returns its top-N, so without a calibrated floor embedding-only items are selected but never count (conservative toward gap admission). Coverage dict: `{selected, supported, minimum, met}`.
- Trace fields: `trace_version, tenant{deployment_id,persona_id,user_id}, audience, include_history, index{fingerprint,schema_version,profile_id}, config{...}, query{raw,terms}, filters{privacy_allowed,lifecycle_allowed_by_lane,lanes}, embedding{status}, candidates{lane:{fts[],embedding[]}}, selected[{id,lane,fused_score,fts_rank,fts_score,embedding_rank,embedding_score}], dropped[{id,reason}], ambiguities, coverage`.

## Checklist
- [x] Read SPEC §6/§10, ADR-005, WORKFLOW, M0/M1 schemas+tests, issue #13.
- [x] Task file created before implementation.
- [x] errors/providers/documents/store/retrieve implemented
- [x] tests (focused) green
- [x] full suite + check.py green
- [x] push + PR

## Decisions made
- One SQLite file per tenant (deployment_id, persona_id): shared FTS statistics across tenants would make scores depend on other tenants' data.
- `never-surface` is dropped at build, not filtered at query: a doc that is not stored cannot leak.
- Two FTS tables (public / author) so author-only text cannot influence public-channel bm25.
- Existing `orion.retrieval_contract.retrieve` (M0 policy layer) is left untouched; a parity test pins that both agree on privacy visibility.

- `pythonpath = ["src"]` added to pytest config: the shared venv's editable install points at another worktree, so tests silently imported the wrong `orion`.
- Orderings use 12-significant-digit bm25 / 9-dp cosine, sorted in Python (not SQL) so float noise cannot reorder ties.

## Dead ends tried
- First draft counted every selected claim/evidence item as coverage; the dense list always fills, so the floor could never trigger (test failed). Replaced by the supported-item rule above.
- First draft rounded bm25 to 9 dp; tiny-corpus bm25 values are ~1e-6 so distinct scores collapsed. Switched to significant digits.
- `""` parsed as an empty term (caught by test).
- Tie-break tests initially passed even with the tie-break removed (insertion order == id order). Added tests that store rows in reversed rowid order and a cross-list fused tie.

## Verification
Mutation check (script run locally, not in CI): 23 single-line source mutants (public sees author-only, single shared FTS table, never-surface indexed, missing privacy -> public, unknown privacy accepted, no SQL privacy guard on embeddings, no tenant checks, silent degrade, no tie-breaks, unreviewed counted as coverage, mention paraphrase used as quote, ...) — all 23 killed by the index tests.

## Known limits (do not read the PR as claiming these)
- No semantic-quality or throughput measurement; BGE-M3 is never loaded. Quality of dense retrieval is exercised only via explicit-vector test providers; `HashedNgramEmbedder` is lexical.
- No stemming/lemmatisation: `retrospective` does not match `retrospectives` (FTS `unicode61`, diacritic/case folding only). Paraphrase must come from embeddings.
- `embedding_min_score` is uncalibrated (None by default); coverage floor therefore leans on FTS hits.
- Brute-force cosine in Python over eligible docs: fine for pack scale, not for large corpora. FTS candidates are fetched unlimited then cut in Python for deterministic ordering.
- Ambiguity covers `contested` lifecycle and selected `contrasts_with` pairs only; equal/missing-date ambiguity (§6.1) is NOT implemented.
- Reranker, prompt assembly, critic, safety gate, per-user memory store, CLI: not done. `user_id` is required and traced, but the pack index holds no per-user rows, so cross-user leakage tests belong to the memory-store slice.
- `redistributable=false` chunks are not treated specially on the public audience (policy question for August).
- No concurrent-writer protection beyond SQLite's `BEGIN IMMEDIATE`.
- Trace includes the raw query and user_id (needed for audit); retention/minimisation policy is a deployment decision.

## Files touched
- tasks/013-m2-index-retrieval.md
- pyproject.toml (pytest `pythonpath`)
- src/orion/index/{__init__,errors,providers,documents,store,retrieve}.py
- tests/index_support.py, tests/test_index_{providers,store,retrieval,pack_loader}.py

## Handoff note (update before ending any session)
Done: Full slice implemented and tested (310 passed total; 128 new). PR open against main; not merged.
Next: Dot/Codex cross-review. Follow-ups (separate issues): prompt assembly, critic, safety gate, memory store + cross-user leakage tests, equal/missing-date ambiguity, calibrate `embedding_min_score` once a real profile is adopted, `orion-index` CLI.
Unsure: (1) Is `author-only`-by-default for all mentions/uncited chunks right? It makes the public unreviewed lane empty for real packs until promoted. (2) Coverage rule (supported = FTS hit or explicit floor) — August may prefer another definition. (3) One DB per (deployment, persona) vs shared DB with tenant columns. (4) `redistributable` handling. (5) Public-channel scores are independent of hidden docs by construction (two FTS tables) but lifecycle/lane still share stats within an audience table; scores are not comparable across lanes.
