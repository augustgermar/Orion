# Task 005 — M0 model candidates

## Goal

Name pinned embedding, local-generation, and TTS candidate profiles before M2 while preserving Orion's provider-neutral interfaces and architecture.

## Acceptance criteria

- [x] Read `SPEC-v0.1.md`, `WORKFLOW.md`, and GitHub issue #3.
- [ ] Recommend pinned embedding, local-generation, and TTS profiles with exact revisions where practical.
- [ ] Record license, approximate size, speed/quality notes, platform fit, and explicit uncertainty for each profile.
- [ ] Keep recommendations behind existing provider-neutral interfaces; do not rewrite governing architecture.
- [ ] Run relevant checks, commit work, push `m0/model-candidates`, and open a PR against `main` (do not merge).

## Checklist

- [x] Inspect requirements and existing interfaces.
- [ ] Research and compare candidates.
- [ ] Update implementation/documentation as needed.
- [ ] Validate and review diff.
- [ ] Checkpoint commits, push, and open PR.

## Decisions

- Work only on `m0/model-candidates` in this worktree.
- Keep this task log current throughout the work.
- Issue #3 asks for candidate profiles before M2; Thufir adjudicates and August makes the architecture decision.
- The spec requires a local-first reproducible embedding reference, a separate local generation target, and hosted/local TTS behind one interface; exact supported TTS defaults remain an M3 gate.

## Dead ends

- None yet.

## Files touched

- `tasks/005-m0-models.md`

## Handoff note

Read complete: `SPEC-v0.1.md` §§2.2, 4.6, 6.5, 7.4, 12–13; `WORKFLOW.md`; and issue #3. The repo currently contains design/review artifacts but no runtime provider implementation to modify. Next: research pinned candidate revisions and record deployment-profile recommendations without changing the architecture.
