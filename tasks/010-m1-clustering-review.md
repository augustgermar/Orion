# Task: issue #10 — M1 clustering + review CLI instrumentation
Goal: Build deterministic mention clustering into canonical claims, qualifier-union semantics, tiered review actions, position timelines, canaries, and §5.4 review-time instrumentation.
Acceptance criteria:
- [ ] Mention clustering produces canonical claims with qualifier union and variance flags.
- [ ] Tiered review CLI supports adopt/edit/reject with author/editor role limits.
- [ ] Position-timeline supersession view and confirmation are available.
- [ ] Review queue includes deterministic canaries and reports catch rate to the author.
- [ ] Review-time instrumentation records dwell, expansion, sessions, queue burn-down, and budget signals.
- [ ] Shared deterministic corpus covers three authorized transcripts, one position change, and synthetic repetition stress.
- [ ] Relevant tests pass; branch is pushed; PR opened against main; no merge.
Status: in-review
Assigned: Codex
Branch: m1/clustering-review
## Checklist
- [x] Read SPEC-v0.1 §5.3–§5.4, WORKFLOW.md, issue #10, and M0 schemas/validator/tests.
- [x] Create task state file before implementation.
- [x] Implement clustering, review queue/CLI, timelines, canaries, instrumentation.
- [x] Add shared M1 corpus fixture and tests.
- [x] Run relevant tests and checkpoint commits.
- [x] Push branch and open PR against main.
## Decisions made
- Use a small dependency-free Python API with JSONL-friendly records and deterministic IDs/order.
- Keep review events append-only and separate from claim snapshots.
## Dead ends tried
- None.
## Files touched
- tasks/010-m1-clustering-review.md
## Handoff note (update before ending any session)
Done: Implemented deterministic clustering, timeline gating, review queue/CLI, canaries, instrumentation, and tests; `python -m pytest -q` passes (65 tests).
Next: Cross-provider review of PR #11; do not merge by author.
Unsure: The issue #9 corpus was not present, so the fixture is a deterministic namespaced contract README rather than real transcript text. Timeline relation detection is intentionally deterministic/policy-only pending provider-backed extraction.
