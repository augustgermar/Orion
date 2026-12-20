# Task: issue #13 — M2 slice 1: index builder + deterministic retrieval
Goal: SQLite FTS5 + embeddings index behind a provider-neutral embedding interface (BGE-M3 candidate profile per ADR-005, metadata/pinning only), plus a deterministic retrieval contract with structured traces, fail-closed privacy filtering and tenant isolation (SPEC-v0.1 §6.1, §6.4 key requirement, §10 privacy).
Status: in-progress
Assigned: Claude/Sonnet (cross-review: Dot/Codex; author does not merge)
Branch: m2/index-retrieval

## Scope (and explicit non-scope)
In: `src/orion/index/` (errors, providers, documents + pack loader, store/build, retrieve), tests, this file.
Out (later M2 slices, NOT done here): prompt assembly, critic/entailment, gap-admission *generation* (we only emit a `route` signal), safety gate, per-user memory store, CLI chat, reranker (config records `reranker: null`), real BGE-M3 inference/download, retrieval-quality or throughput measurement, `orion-index` CLI.

## Acceptance criteria
- [ ] Provider-neutral `EmbeddingProvider` protocol + `EmbeddingProfile`; provider output validated (count, dims, finite, non-zero); profile mismatch between index and query provider is an error.
- [ ] `BGE_M3_CANDIDATE` profile = ADR-005 pin (`BAAI/bge-m3` @ `5617a9f6…`, 1024-d, 8192 tok, MIT, status candidate). Pure metadata: importing the package imports no torch/transformers/huggingface_hub and does no network; `BgeM3Provider` only runs a caller-supplied encode callable and otherwise raises `ProviderNotConfigured`.
- [ ] Deterministic CI reference provider (`HashedNgramEmbedder`), documented as lexical-ish, NOT a semantic baseline.
- [ ] Index build: one SQLite file per (deployment_id, persona_id); idempotent (same input -> `unchanged`, no row writes); rebuild replaces removed/changed docs atomically, reuses vectors of unchanged docs; tampered/partial index detected and rebuilt; a failed embedding leaves the old index intact; tenant mismatch on an existing file is refused.
- [ ] Privacy fail-closed: missing privacy = `author-only`; unknown value = build error; `never-surface` docs are never written to any table; author-only docs absent from the public FTS table and excluded from public retrieval *before* candidate limits are applied; public-channel scores do not depend on hidden docs (separate FTS tables per audience).
- [ ] Retrieval contract: lanes `claims` / `evidence` / `unreviewed_quotes` (never mixed; unreviewed are verbatim + label, never counted toward coverage); superseded excluded unless `include_history`; contested/contrasts_with surfaced as ambiguity; RRF fusion; tie-break by doc id; deterministic across input order.
- [ ] Structured trace (fields below) that never names or counts hidden documents.
- [ ] Error handling: typed errors, empty/oversize/operator-laden queries, missing tenant context, bad audience, embedding failure (raise, or explicit `degrade_to_fts` recorded in trace).
- [ ] Every behavior has a can-fail test; tests use fixtures with vocabulary unrelated to the existing M0 "feedback" fixture; mutation-style checks where a gate could silently pass.
- [ ] Focused + full tests and `python reviews/claude/check.py` pass; branch pushed; PR open against main; not merged.

## Contract (normative for this slice)
- Eligibility: claim lane = review `adopted` only; lifecycle `current`/`contested` by default, + `superseded` with `include_history`. Evidence lane = chunks cited by an adopted claim (lifecycle follows the citing claims). Unreviewed lane = mentions not in any adopted/rejected claim, and chunks no adopted claim cites (not those only tied to rejected claims).
- Privacy order public < author-only < never-surface. Audience `public` sees `public`; `author` sees `public`+`author-only`; nobody sees `never-surface`. Derived chunks take the most restrictive citing adopted claim's privacy; uncited chunks and all mentions are `author-only` (schemas carry no public flag for them).
- Query -> terms: `"quoted phrases"` kept as FTS phrases, other `\w+` tokens individually; every term quoted (no FTS operators reach SQLite); OR-joined; bm25 ranks.
- Candidates: per lane, FTS top `fts_limit` and embedding top `embedding_limit` (cosine, scores rounded to 9 dp). Fusion: reciprocal rank `sum 1/(rrf_k+rank)`; order by (-fused rounded 12 dp, doc_id asc). Final `final_k` per lane; evidence lane additionally capped by `evidence_budget_chars` (prefix rule, overflow dropped and traced).
- Coverage: number of selected claim+evidence items >= `min_coverage` else `route: gap_admission` (signal only).
- Trace fields: `trace_version, tenant{deployment_id,persona_id,user_id}, audience, include_history, index{fingerprint,schema_version,profile_id}, config{...}, query{raw,terms}, filters{privacy_allowed,lifecycle_allowed_by_lane,lanes}, embedding{status}, candidates{lane:{fts[],embedding[]}}, selected[{id,lane,fused_score,fts_rank,fts_score,embedding_rank,embedding_score}], dropped[{id,reason}], ambiguities, coverage`.

## Checklist
- [x] Read SPEC §6/§10, ADR-005, WORKFLOW, M0/M1 schemas+tests, issue #13.
- [x] Task file created before implementation.
- [ ] errors/providers/documents/store/retrieve implemented
- [ ] tests (focused) green
- [ ] full suite + check.py green
- [ ] push + PR

## Decisions made
- One SQLite file per tenant (deployment_id, persona_id): shared FTS statistics across tenants would make scores depend on other tenants' data.
- `never-surface` is dropped at build, not filtered at query: a doc that is not stored cannot leak.
- Two FTS tables (public / author) so author-only text cannot influence public-channel bm25.
- Existing `orion.retrieval_contract.retrieve` (M0 policy layer) is left untouched; a parity test pins that both agree on privacy visibility.

## Dead ends tried
- (none yet)

## Files touched
- tasks/013-m2-index-retrieval.md

## Handoff note (update before ending any session)
Done: task file.
Next: implement `src/orion/index/*`, tests, PR.
Unsure: see "Open questions" once written.
