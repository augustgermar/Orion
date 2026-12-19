# Task: #9 — M1 slice 1: ingest + mention extraction
Goal: SPEC-v0.1 §5.1–§5.3 (first slice). Ingest transcript files against `sources.yaml` (manifest + rights gate), deterministic context-preserving segmentation, mention extraction with deterministic anchor resolution against pinned transcripts, extraction audit log, coverage report (skipped chunks + anchor-resolution metrics). Create the shared M1 test corpus (also consumed by issue #10).
Status: in-progress
Assigned: Claude (Sonnet 5.5)
Branch: m1/ingest-extraction (PR against main; do NOT merge — Thufir merges after cross-provider review)

## Acceptance criteria
- [ ] No manifest entry / bad rights basis / media_hash mismatch => no ingestion (hard error, tested).
- [ ] Transcript pinned immutably: `transcript_hash`; re-ingest of changed content => new generation, never overwrite.
- [ ] Segmentation deterministic (same input => same chunk ids), preserves the exchange around an utterance, chunk ids via `orion.pack.spans.chunk_id`.
- [ ] Extraction: provider-neutral model interface, source text delimited as untrusted data, no tools; output schema-validated; anchors resolved deterministically (model gives <=8-word snippets, pipeline computes offsets/span_hash/quote_short).
- [ ] Mentions validate against `schemas/mention.schema.json` and re-resolve against chunks with M0 span helpers.
- [ ] Audit log per model call (`.orion/audit/`) with fields from SPEC §5.3 + pack-side summary (hash-tree root, counts).
- [ ] Coverage report: chunks_in / with_mentions / skipped[{id,reason}], share of author speech with no mention, sampled skipped chunks, anchor-resolution metrics.
- [ ] Shared corpus `corpus/m1/`: 3 authorized transcript fixtures (one with a position change) + synthetic-repetition stress (10 sources), manifest, gold annotations, README for #10.
- [ ] Tests green (`pytest`, `reviews/claude/check.py`), branch pushed, PR opened.

## Checklist
- [x] Read SPEC §5.1–5.3, WORKFLOW, issue #9, M0 schemas/validator/tests, reviews/claude distiller prompt
- [x] Create this task file
- [ ] Corpus (`corpus/m1/`) + stress generator script
- [ ] `orion.ingest`: manifest/rights, transcript pinning, segmentation
- [ ] `orion.ingest`: extraction (prompt, anchors, mention build), audit, coverage, CLI
- [ ] Tests
- [ ] Push + PR

## Decisions made
- Corpus lives in top-level `corpus/m1/` (new path, nothing else in the repo touches it) so issue #10's branch (`m1/clustering-review`) can merge `main` after this lands, or `git checkout origin/m1/ingest-extraction -- corpus/m1`, without conflicts/overwrites.
- No genuinely third-party authorized transcripts exist in the repo/environment. The "authorized" fixtures are repo-authored fictional-author transcripts (rights_basis author-owned, MIT, same pattern as `packs/example-*`). Replacing them with real authorized transcripts is an August decision; flagged in PR.
- Anchoring contract: model emits `chunk_id` + `start_snippet` + `end_snippet` (<=8 words each, verbatim). Pipeline finds them by whitespace-tolerant exact match; ambiguous (multiple distinct valid spans) or missing => unresolved, mention dropped, counted. Offsets are into chunk text (M0 convention).
- Text transcript format: `LABEL: text` turns, optional `[hh:mm:ss conf=0.9 overlap=0.1]` turn prefix; absent conf/overlap default 1.0/0.0 (text sources have no acoustic uncertainty).
- Live model adapter is optional/lazy; all tests use replay/stub extractors (no network).

## Dead ends tried
(none yet)

## Files touched
- tasks/009-m1-ingest-extraction.md

## Handoff note (update before ending any session)
Done: task file created.
Next: corpus, then library, tests, PR.
Unsure: whether August wants real authored transcripts in place of synthetic fixtures.
