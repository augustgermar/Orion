# Task: issue #10 — M1 clustering + review CLI instrumentation
Goal: Build deterministic mention clustering into canonical claims, qualifier-union semantics, tiered review actions, position timelines, canaries, and §5.4 review-time instrumentation.
Acceptance criteria:
- [ ] Mention clustering produces canonical claims with qualifier union and variance flags.
- [ ] Tiered review CLI supports adopt/edit/reject with author/editor role limits.
- [ ] Position-timeline supersession view and confirmation are available.
- [ ] Review queue includes deterministic canaries and reports catch rate to the author.
- [ ] Review-time instrumentation records dwell, expansion, sessions, queue burn-down, and budget signals.
- [x] Shared deterministic corpus covers three authorized transcripts, one position change, and synthetic repetition stress.
- [ ] Relevant tests pass; branch is pushed; PR opened against main; no merge.
Status: in-review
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
## Dead ends tried
- None.
## Files touched
- tasks/010-m1-clustering-review.md
Corpus provenance: imported verbatim from `origin/m1/ingest-extraction` (PR #12), commit `a7ccb0f`, under the dedicated `corpus/m1/` namespace. It contains three repo-authored fictional-author transcripts with `author-owned` rights metadata, gold annotations including the estimation position change, and a ten-source synthetic repetition stress corpus. No branch merge was performed and no unrelated files were overwritten.

Handoff note (update before ending any session)
Done: Implemented deterministic clustering, timeline gating, review queue/CLI, canaries, instrumentation, imported the shared PR #12 corpus, and added issue #10 coverage for the three transcripts, position change, and 20-mention stress case.
Next: Run the complete relevant suite, checkpoint commit, push `m1/clustering-review`, and update PR #11; do not merge.
Unsure: The three transcripts are synthetic repo-authored fixtures, not third-party recordings; this is documented in `corpus/m1/README.md` and PR #12's task state.
