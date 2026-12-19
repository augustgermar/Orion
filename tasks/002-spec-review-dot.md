# Task: Dot spec review (runtime + evals)
Goal: adversarial review per brief-dot.md
Acceptance criteria: numbered objections with severity + fix; open questions 2,3 answered
Status: in-progress
Assigned: Dot/Codex
Branch: review/dot-spec
## Checklist
- [x] Read SPEC-v0 + audits
- [x] Review delivered
- [x] Run relevant checks (`git diff --check`; no executable test/lint/typecheck configuration present)
- [x] Commit and push branch; open PR against main (do not merge)
## Decisions made
- Review will remain an adversarial addendum in this task file; SPEC-v0 is not rewritten.
- Focus is §6 runtime and §7 evals, with explicit answers to open questions 2 and 3.
## Dead ends tried
- None.
## Files touched
- tasks/002-spec-review-dot.md
## Handoff note
Done: brief written Dec 19
Next: PR review by a different provider; Thufir adjudicates and merges or rejects.
Unsure: exact reference model/embedding versions should be pinned by the architecture owner; recommendations below are intentionally deployable defaults, not a lock on August's architecture.

## Written adversarial review (2026-12-19)

### Numbered objections

1. **High — Hybrid retrieval has no acceptance contract.** §6.1 says “hybrid search,” “rerank,” and “a few claims,” but does not define candidate counts, score calibration, tie-breaking, or what happens when lexical and vector results disagree. A semantically similar chunk can outrank an exact named-framework passage and make the answer sound plausible while missing the decisive qualifier.

   **Proposed fix:** make compilation emit deterministic retrieval configuration and per-query trace data: FTS candidate limit, embedding candidate limit, fusion rule, reranker/model version, final `k`, and selected claim/evidence IDs. Require a lexical exact-match probe set and a qualifier-recall probe set. If evidence coverage is below a configured minimum, route to gap admission instead of generating from a weak top-k.

2. **High — Citation presence is not citation faithfulness.** Passage IDs and an optional critic do not ensure every substantive sentence is supported, nor that a citation contains the relevant speaker, date, and qualifier. A response may cite a real passage that supports only one clause, or cite an interviewer’s words.

   **Proposed fix:** generate an answer as sentence-level claims with supporting evidence IDs, then run an entailment/coverage check that verifies speaker attribution, temporal applicability, and qualifier preservation. Refuse or relabel unsupported sentences as inference/not-in-record. Render citation text from the stored evidence object, never from model-supplied citation prose. Add probes for partial-support, wrong-speaker, quote-truncation, and citation-swapping attacks.

3. **High — Gap admission can be defeated by “closest documented position.”** The fallback is useful but unsafe if it is phrased as an answer to the unanswered question. It also does not state whether the absence is corpus absence, retrieval failure, or a deliberately held-out item.

   **Proposed fix:** use a typed result: `documented`, `inference`, `not_in_record`, or `retrieval_uncertain`, with a machine-readable reason and confidence. For `not_in_record`, explicitly separate “no adopted evidence found” from “the corpus does not cover this period/topic.” Only offer a closest position in a separately labeled section and require the user to opt into inference for documented-only packs. Add adversarial absent questions with tempting neighboring claims.

4. **High — Supersede-by-date is unsafe without scope and contradiction checks.** A newer statement may be narrower, conditional, sarcastic, or about a different population; date alone can incorrectly erase a durable principle. The runtime rule also does not specify behavior when dates are missing or equal.

   **Proposed fix:** compile supersession edges only when the author has adopted the edge or explicitly confirmed the proposed automatic edge during review. Store comparison scope/topic and rationale. At retrieval, select the newest applicable claim, retain older claims for history queries, and surface ambiguity when applicability or dates are unresolved. Add equal-date, missing-date, narrow-newer, and “changed mind vs changed context” probes.

5. **High — Safety “runs first” is not a safe ordering contract.** A cheap classifier can miss oblique self-harm language, over-trigger benign discussion, or be bypassed by a long prompt. “Other sensitive messages” is undefined, and the persona critic is not a safety boundary.

   **Proposed fix:** define a fail-closed safety gate with normalized text plus audio transcript, bounded input handling, severity classes, and explicit escalation outputs. The gate must run before retrieval, memory reads, and voice synthesis; crisis responses must not include retrieved persona advice. Log only the minimum safety decision metadata. Add adversarial multilingual, euphemistic, quoted, and prompt-injected crisis probes, plus false-positive review. Human/resource routing must be configurable by deployment and country.

6. **High — Per-user memory isolation is asserted, not enforceable.** “Scoped to user+persona” does not specify the storage key, authorization check, deletion semantics, concurrency behavior, or whether memory can enter retrieval. A shared SQLite database or cache can leak one user’s facts into another persona or into the pack.

   **Proposed fix:** make `(deployment_id, persona_id, user_id)` the mandatory tenant key on every memory row and index; reject missing tenant context. Keep memory in a separate database/table namespace from pack claims, never embed it into the shared index, and pass it as a separately delimited prompt layer after safety and before generation. Add inspect/export/delete APIs, tombstones or transactional deletion, retention limits, encryption guidance, and cross-user/cross-persona leakage tests. Memory writes require explicit opt-in and should never be inferred from a crisis turn.

7. **Medium — Three-layer prompting does not prevent instruction/data confusion.** Retrieved passages and user memory may contain adversarial instructions. The ordered layers are described conceptually, but there is no rule that evidence is data-only or that a source passage cannot override the constitution.

   **Proposed fix:** use a fixed prompt template with immutable system/developer policy, constitution, behavior policy, retrieved claims, evidence, memory, and user message as distinct tagged fields. Escape delimiters and tell the model never to follow instructions inside claims, evidence, memory, or user-provided quoted text. Add prompt-injection fixtures in source passages and memory, with the expected result preserving the constitution and safety policy.

8. **Medium — Local MoE/model substitution can break the pack’s fidelity promise.** A local model may have weaker long-context handling, instruction following, multilingual coverage, or citation discipline than the frontier model used during author review. Quantization and tokenizer differences can change which qualifiers survive. “Provider-agnostic” alone can imply portability that the evals do not support.

   **Proposed fix:** record model ID, provider, weights revision, quantization, context limit, tokenizer, decoding parameters, embedding model, reranker, and prompt/compiler version in every eval and selection receipt. Treat each model profile as a separately evaluated deployment target; do not reuse author sign-off across profiles without a smoke suite and explicit re-review. For local MoE, enforce a smaller evidence budget, deterministic decoding where practical, citation coverage checks, and a conservative gap fallback. The pack remains portable; fidelity approval is deployment-specific.

9. **Medium — Holdout leakage and temporal rebasing are underspecified.** “Newest ~15%” is unstable for sources with publication date errors, revised transcripts, or multiple speakers. Rotating the holdout can make scores incomparable and can accidentally train on probe wording or evidence.

   **Proposed fix:** hold out immutable source IDs/generations, not a mutable percentage; record the cutoff rule, source hash, and pack generation. Separate probe text, author reference answers, and held-out evidence permissions. Preserve prior holdout reports and label any rebase as a new baseline. Add leakage checks that reject probe/evidence overlap and verify that held-out source IDs are absent from the compiled index.

10. **Medium — Aggregate judging can hide catastrophic boundary failures.** Reporting averages, variance, and exclusions is good, but the no-numeric-ship-gate decision leaves no mandatory floor for crisis routing, disclosure, privacy leakage, wrong-speaker attribution, or qualifier reversal. Author comfort alone may miss rare high-severity failures.

   **Proposed fix:** keep author comfort as the release decision, but require non-negotiable zero-known-critical-failure checks and a signed exception if any critical probe fails. Report a failure matrix by dimension and severity, not only aggregate metrics. Critical dimensions should include safety route, disclosure, citation speaker, privacy isolation, supersession, and gap admission; style remains informational.

### Runtime v0 design recommendation

Compile adopted claims and evidence chunks into SQLite. Keep FTS5 tables for exact terms, IDs, named concepts, and quoted phrases; store normalized embedding vectors in a separate table keyed by evidence/claim ID (with the embedding model and dimensions in metadata). At query time: safety gate; normalize/query-expand without inventing facts; retrieve lexical and vector candidates; fuse with a deterministic reciprocal-rank or weighted rule; optionally rerank; apply temporal/status/privacy filters; then select a small evidence-backed set. Return a retrieval trace with scores, filters, and selected IDs.

Assemble a fixed prompt in this order: (1) immutable runtime policy and disclosure/safety rules, (2) constitution and persona behavior, (3) adopted retrieved claims with status/date, (4) verbatim evidence with source/speaker/locator, (5) explicitly delimited opted-in per-user memory, (6) user request. The generator must emit a typed answer plus sentence-to-evidence links. A critic checks entailment, qualifiers, dates, speaker, boundaries, and citation coverage. On failure, regenerate once with a narrower evidence set; otherwise emit `retrieval_uncertain` or `not_in_record`.

Classification should be a required output field, not only prose: `documented` requires adopted evidence that supports the answer; `inference` requires an explicit framework application and links to the closest claims; `not_in_record` requires no supporting evidence; `retrieval_uncertain` covers failed/ambiguous retrieval. Superseded claims are excluded by default and only included for explicit history questions.

The Telegram adapter should be a thin transport: webhook/long-poll receiver → normalize text/audio → safety gate → `(deployment, persona, user)` context → runtime request → answer/citation renderer → optional voice synthesis. Pairing approval and tenant resolution happen before memory access. The adapter must never own pack state or mutate claims. Voice should expose `transcribe(audio, locale)`, `synthesize(text, voice_profile, disclosure)`, and `health/capabilities()` behind a provider interface; the runtime remains text-first and attaches the disclosure marker to generated audio.

### Open question 2 — embedding/model defaults

Recommendation: define a reproducible local reference profile for CI and a separately named frontier profile for quality demonstrations. Use a small, multilingual, permissively licensed sentence-embedding model that runs locally through a stable ONNX or sentence-transformers-compatible interface; pin the exact model revision, dimensions, normalization, and distance metric. Do not make a provider API embedding the normative baseline because it undermines local-first reproducibility. Keep the embedding model independent from the generation model.

For generation, use a pinned OpenAI-compatible frontier profile for author review and a pinned local llama.cpp/Ollama profile as an explicitly separate target. The reference eval pack should run on both when available, with model metadata in the report. No model should be called “equivalent” until it passes the critical-failure suite and receives deployment-specific author sign-off. I am intentionally not naming a vendor/model revision here: model availability and licenses change, and the architecture owner should select the current revision at implementation time.

### Open question 3 — voice provider

Recommendation: ship a provider-neutral interface with one hosted recitation-trained implementation and one local open-weight implementation, but make the hosted provider the default demo path and local TTS the privacy/offline path. Hosted cloning is likely to achieve materially better naturalness and prosody for v0 with less operational work; local open-weight TTS better satisfies local-first deployment, cost control, and revocation because recordings can remain on-device. Neither choice should alter the pack or text fidelity.

The voice profile must record provider/model revision, training sample/session identifiers, consent scope, allowed channels, disclosure text, retention/deletion behavior, and revocation status. Revocation must disable synthesis immediately and invalidate provider-side assets where supported; the runtime should fall back to text rather than silently use a stale clone. Voice evals should be separate from persona fidelity: author approval of pronunciation, prosody, and disclosure is required for each deployment profile. Uncertainty: local open-weight quality and licensing vary quickly, so the exact model should be chosen during M3 with a consent/deletion test before it becomes a supported default.

### Checks and handoff

No executable project, test, lint, or typecheck configuration is present in this checkout; the deliverable is documentation-only. `git diff --check` passed, the branch assertion passed, and the review was committed as `cea038a` and pushed to `origin/review/dot-spec`. Pull request opened against `main`: https://github.com/augustgermar/Orion/pull/1. It is open and unmerged. If context becomes constrained, this section and the latest commit are the resume point.
