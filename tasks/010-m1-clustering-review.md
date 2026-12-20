# Task: issue #10 — M1 clustering + review CLI instrumentation
Goal: Build deterministic mention clustering into canonical claims, qualifier-union semantics, tiered review actions, position timelines, canaries, and §5.4 review-time instrumentation.
Acceptance criteria:
- [x] Mention clustering produces schema-shaped canonical claims with qualifier union and post-collection scope/variance flags, speaker role/confidence, and derived recency.
- [x] Tiered review CLI persists adopt/edit/reject with selectable author/editor roles, edit payloads, dwell and expansion telemetry.
- [x] Position timelines gate supersession to ordered distinct month/day author assertions and expose confirmation fingerprints.
- [x] Review queue uses generated perturbed copies at 3–5%; canaries never mutate claims or enter packs.
- [x] Review-time instrumentation records dwell by tier, expansion rate, queue burn-down, compression, and budget signals.
- [x] `reviews/events.jsonl` is append-only, generation/timestamped, and edit events retain prior versions.
- [x] Shared deterministic corpus covers three authorized transcripts, one position change, and synthetic repetition stress.
- [x] Relevant tests pass (`python -m pytest -q`: 133 passed); `python reviews/claude/check.py` passes; branch is pushed; PR #11 remains open against main; no merge.
Status: Round five fixes implemented; ready for Claude/Sonnet cross-review
Assigned: Codex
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
Done: Round five closes schema validation, generic A→B→A author hold (`returns-to`), author-only CLI confirmation, clean malformed-input rc2 handling, and isolated schema/timeline/CLI regressions. Full pytest is 133 passed and the Claude checker is OK.
Next: Claude/Sonnet cross-review at the pushed checkpoint; author does not merge.
Unsure: The three transcripts are synthetic repo-authored fixtures, not third-party recordings; this remains documented in `corpus/m1/README.md`.

## Round-two findings and resolutions

- Supersession carries modality, retrospective scope, speaker role/confidence and date metadata through schema-safe claim notes. Auto-supersession requires asserted/hedged author assertions, confidence >= .8, non-retrospective scope, ordered distinct dates at month/day precision, and conservative adjacent lexical continuity. Unrelated, hypothetical, retrospective, low-confidence and equal-date cases remain non-superseding.
- Timeline fingerprints include claim content and edges. Confirmation appends records, reads them on re-detection, and invalidates when content changes. The CLI exposes `confirm-timeline`.
- Review events persist tier. Reports include tier dwell, session length/break signal, burn-down by tier, and a budget signal. Claims-per-catalog-hour is explicitly not implemented because this slice has no catalog-hour/source-type input.

## Tests and limitations

Focused regressions cover the clustering, review, timeline, corpus, and instrumentation gates and execute the estimation gold through `cluster_mentions` then `position_timelines`. Continuity is intentionally conservative adjacent lexical matching; semantic equivalence beyond shared substantive terms remains future work. No unimplemented instrumentation is claimed here.
