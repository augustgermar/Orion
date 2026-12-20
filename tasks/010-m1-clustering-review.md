# Task: issue #10 — M1 clustering + review CLI instrumentation
Goal: Build deterministic mention clustering into canonical claims, qualifier-union semantics, tiered review actions, position timelines, canaries, and §5.4 review-time instrumentation.
Acceptance criteria:
- [x] Mention clustering produces schema-shaped canonical claims with qualifier union and post-collection scope/variance flags, speaker role/confidence, and derived recency.
- [x] Tiered review CLI persists adopt/edit/reject with selectable author/editor roles, edit payloads, dwell and expansion telemetry.
- [x] Position timelines gate supersession to ordered distinct month/day author assertions, use metadata change markers, and expose confirmation fingerprints.
- [x] Timeline edges join claims only in *consecutive* date groups (no skipping, no marker bridges). Same-date claims are concurrent: those sharing a source are co-held with no edge; continuous ones from disjoint sources get an author-held `refines` tie edge (`tie: true`, direction canonical by claim id, not temporal).
- [x] `returns-to` is **verbatim-only**: the same normalised stance on both sides of a later-dated claim that is not a lexical refinement of it, author-held, never auto-superseding. **Reworded returns are NOT detected** (they appear as unrelated claims or `refines`); pinned by `test_reworded_return_is_not_detected_verbatim_only_scope_pin`.
- [x] Gold test maps gold ids -> clustered claims -> edges: `p21-est -> i23-ranges` is the only `evolution`/auto-supersede edge, `t19-est -> p21-est` is non-superseding `refines`, design-docs/on-call have no evolution/returns-to/author_hold; mutation tests prove it fails on wrong output.
- [x] Review queue uses generated perturbed copies at 3–5%; canaries never mutate claims or enter packs.
- [x] Review-time instrumentation records dwell by tier, expansion rate, queue burn-down, compression, and budget signals.
- [x] `reviews/events.jsonl` is append-only, generation/timestamped, and edit events retain prior versions.
- [x] Shared deterministic corpus covers three authorized transcripts, one position change, and synthetic repetition stress.
- [x] Relevant tests pass (`python -m pytest -q`: 182 passed); `python reviews/claude/check.py` passes; branch is pushed; PR #11 remains open against main; no merge.
Status: Round eight fixes implemented; ready for Dot/Codex cross-review
Assigned: Codex (round eight implemented by Claude/Sonnet)
Branch: m1/clustering-review
## Checklist
- [x] Read SPEC-v0.1 §5.3–§5.4, WORKFLOW.md, issue #10, and M0 schemas/validator/tests.
- [x] Create task state file before implementation.
- [x] Implement clustering, review queue/CLI, timelines, canaries, instrumentation.
- [x] Import shared `corpus/m1/` from `origin/m1/ingest-extraction` and add issue #10 corpus-shape, position-change, and stress-clustering tests.
- [x] Run relevant tests and checkpoint commits.
- [x] Push branch and open PR against main.
## Decisions made
- Use a small dependency-free Python API with JSONL-friendly records and deterministic IDs/order.
- Keep review events append-only and separate from claim snapshots.
- Canaries are isolated perturbed copies; tiny queues omit them rather than inflating the 3–5% rate.
- Supersession is conservative: only distinct ordered month/day author assertions without retrospective references auto-supersede; ambiguous, hypothetical, and equal/missing-date cases remain for author review.
- Timeline confirmation is keyed by deterministic fingerprint.
## Dead ends tried
- None.
## Files touched
- tasks/010-m1-clustering-review.md
Corpus provenance: imported verbatim from `origin/m1/ingest-extraction` (PR #12), commit `a7ccb0f`, under the dedicated `corpus/m1/` namespace. It contains three repo-authored fictional-author transcripts with `author-owned` rights metadata, gold annotations including the estimation position change, and a ten-source synthetic repetition stress corpus. No branch merge was performed and no unrelated files were overwritten.

Handoff note (update before ending any session)
Done: Round eight (Claude/Sonnet). Timeline edges now join consecutive date groups only; the round-seven hash-ordered adjacency that lost `p21-est -> i23-ranges` is gone. Verbatim-only `returns-to` (refinements are not departures, which removes the spurious design-docs holds). Gold test rewritten to map gold ids to claims/edges, with mutation tests. Isolated tests for every supersession gate, fingerprint edits, CLI confirm success/mismatch/editor/malformed, review CLI, reworded-return scope pin, and >=20-claim canary generation/catch/non-mutation. Canaries now use the SPEC §5.4 perturbation kinds (reversed qualifier, misattributed, superseded-as-current) and `canary_catch_rate` is `null` until a canary is decided (was a fake 1.0). Canary decisions are written to `events.jsonl` with `canary: true`. `change_marker` strings like "false" are false.
Next: Dot/Codex cross-review; author does not merge.
Unsure: (1) Lexical continuity (`_continuous`) is still coarse (any shared token >=6 chars); changing it would alter gold edges. (2) Two defensive clauses in `_adjacent_edge` (strict date order, mode set) are redundant with date grouping / `_mode`, so no isolated test can fail on them. (3) Edges are consecutive-date-group, so a claim continuous only with a claim two dates back gets no edge (held as unrelated, never auto-superseded). (4) Branch was rebased onto main with an identical tree, so the push needed a merge with origin rather than a force-push.

## Round-two findings and resolutions

- Supersession carries modality, retrospective scope, speaker role/confidence and date metadata through schema-safe claim notes. Auto-supersession requires asserted/hedged author assertions, confidence >= .8, non-retrospective scope, ordered distinct dates at month/day precision, and conservative adjacent lexical continuity. Unrelated, hypothetical, retrospective, low-confidence and equal-date cases remain non-superseding.
- Timeline fingerprints include claim content and edges. Confirmation appends records, reads them on re-detection, and invalidates when content changes. The CLI exposes `confirm-timeline`.
- Review events persist tier. Reports include tier dwell, session length/break signal, burn-down by tier, and a budget signal. Claims-per-catalog-hour is explicitly not implemented because this slice has no catalog-hour/source-type input.

## Tests and limitations

Focused regressions cover the clustering, review, timeline, corpus, and instrumentation gates and execute the estimation gold through `cluster_mentions` then `position_timelines`. Change detection is metadata-driven; continuity remains deterministic lexical/qualifier matching, so semantic paraphrases without shared normalized terms remain future work and are held rather than silently superseded. Reworded A→B→A returns are explicitly out of scope (verbatim only).
