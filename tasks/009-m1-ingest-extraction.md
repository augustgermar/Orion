# Task: #9 — M1 slice 1: ingest + mention extraction
Goal: SPEC-v0.1 §5.1–§5.3 (first slice). Ingest transcript files against `sources.yaml` (manifest + rights gate), deterministic context-preserving segmentation, mention extraction with deterministic anchor resolution against pinned transcripts, extraction audit log, coverage report (skipped chunks + anchor-resolution metrics). Create the shared M1 test corpus (also consumed by issue #10).
Status: in-review (fix pushed; awaiting re-adjudication)
Assigned: Claude (Sonnet 5.5)
Branch: m1/ingest-extraction (PR against main; do NOT merge — Thufir merges after cross-provider review)

## Acceptance criteria
- [x] No manifest entry / bad rights basis / media_hash mismatch => no ingestion (hard error, tested).
- [x] Transcript pinned immutably: `transcript_hash`; re-ingest of changed content => new generation, never overwrite.
- [x] Segmentation deterministic (same input => same chunk ids), preserves the exchange around an utterance, chunk ids via `orion.pack.spans.chunk_id`.
- [x] Extraction: provider-neutral model interface, source text delimited as untrusted data, no tools; output schema-validated; anchors resolved deterministically (model gives <=8-word snippets, pipeline computes offsets/span_hash/quote_short).
- [x] Mentions validate against `schemas/mention.schema.json` and re-resolve against chunks with M0 span helpers.
- [x] Audit log per model call (`.orion/audit/`) with fields from SPEC §5.3 + pack-side summary (hash-tree root, counts).
- [x] Coverage report: chunks_in / with_mentions / skipped[{id,reason}], share of author speech with no mention, sampled skipped chunks, anchor-resolution metrics.
- [x] Shared corpus `corpus/m1/`: 3 authorized transcript fixtures (one with a position change) + synthetic-repetition stress (10 sources), manifest, gold annotations, README for #10.
- [x] Tests green (`pytest`, `reviews/claude/check.py`), branch pushed, PR opened.

## Checklist
- [x] Read SPEC §5.1–5.3, WORKFLOW, issue #9, M0 schemas/validator/tests, reviews/claude distiller prompt
- [x] Create this task file
- [x] Corpus (`corpus/m1/`) + stress generator script
- [x] `orion.ingest`: manifest/rights, transcript pinning, segmentation
- [x] `orion.ingest`: extraction (prompt, anchors, mention build), audit, coverage, CLI
- [x] Tests
- [x] Push + PR (see PR on GitHub; do not merge, Thufir merges after cross-provider review)

## Decisions made
- Corpus lives in top-level `corpus/m1/` (new path, nothing else in the repo touches it) so issue #10's branch (`m1/clustering-review`) can merge `main` after this lands, or `git checkout origin/m1/ingest-extraction -- corpus/m1`, without conflicts/overwrites.
- No genuinely third-party authorized transcripts exist in the repo/environment. The "authorized" fixtures are repo-authored fictional-author transcripts (rights_basis author-owned, MIT, same pattern as `packs/example-*`). Replacing them with real authorized transcripts is an August decision; flagged in PR.
- Anchoring contract: model emits `chunk_id` + `start_snippet` + `end_snippet` (<=8 words each, verbatim). Pipeline finds them by whitespace-tolerant exact match; ambiguous (multiple distinct valid spans) or missing => unresolved, mention dropped, counted. Offsets are into chunk text (M0 convention).
- Text transcript format: `LABEL: text` turns, optional `[hh:mm:ss conf=0.9 overlap=0.1]` turn prefix; absent conf/overlap default 1.0/0.0 (text sources have no acoustic uncertainty).
- Live model adapter is optional/lazy; all tests use replay/stub extractors (no network).

- Mention `generation` = the source's manifest generation (the schema has no separate distillation generation yet).
- A mention whose qualifier anchor does not resolve is rejected whole (not emitted without the qualifier): dropping a qualifier silently strengthens the stance. Cost: lower recall; visible in `anchors.unresolved_by_reason` / `rejected_by_reason`.
- Ambiguous anchors (a start/end snippet pair matching >1 distinct span in the chunk) are unresolved, never "first match wins".
- Speaker gate is deterministic: `asserts`/`assents` evidence must lie entirely in author-labelled turns with conf>=0.8 and overlap<=0.2 (options); `assents` needs a preceding non-author turn; `assents-to-other` <=> role `assents`.
- Chunks with no author speech, or only low-confidence author speech, are skipped by the pipeline (reason recorded), regardless of what the model says. Chunks the model neither used nor listed are `unaccounted` (coverage violation, visible in the report).
- Dedupe across overlapping windows/chunks is by absolute transcript span + topic_key, so the same utterance in two overlapping chunks yields one mention.
- Chunk segmentation: whole turns, <=1500 chars default, one-unit overlap, question carried with its answer, long turns split on sentence boundaries. Offsets are into the canonical transcript text; mention/qualifier offsets are into chunk text (M0 convention).
- Coverage "author speech with no mention" is measured on absolute spans per author turn (chars), so chunk overlap cannot hide or double count.
- `GoldReplayExtractor` = perfect-model double reading the window out of the prompt; proves the pipeline, says nothing about model quality.

## Dead ends tried
- First segmenter dropped a trailing question from the chunk even when that left a chunk fully contained in the previous one (redundant chunk). Fixed: only shorten when the chunk still adds a unit beyond the previous chunk; a question may then end a chunk but always reappears opening the next chunk with its answer.
- `uncovered` coverage reasons initially lost `unaccounted` chunks (fell through to `no-mention`); fixed and tested.
- Considered emitting qualifier-less mention + note when a qualifier anchor failed: rejected (see decisions).

## Files touched
- tasks/009-m1-ingest-extraction.md
- src/orion/ingest/{__init__,errors,manifest,transcript,ingest,segment,anchors,prompt,model,extract,audit,coverage,pipeline,replay,cli,__main__}.py
- pyproject.toml (`orion-ingest` script)
- scripts/build_m1_corpus.py
- corpus/m1/** (README, sources.yaml, transcripts, gold, stress)
- tests/{m1_support,test_m1_corpus,test_ingest,test_extraction}.py

## Handoff note (update before ending any session)
Done: everything in the acceptance criteria; `pytest` 118 passed, `reviews/claude/check.py` OK; branch pushed; PR opened (not merged).
Next (follow-ups, not in this slice): real-model run of `AnthropicExtractor` on the corpus and a gold-vs-model recall/qualifier-recall script; diarization/enrollment + audio sources (this slice is transcript files only); RSS/YouTube adapters; pack-side summary wiring (hash-tree root is written to `.orion/audit/summary.*.json`, not yet merged into a pack's `sources.yaml`/CHANGELOG); holdout sources are ingested with a warning but not yet fenced from mention output; optional deterministic stance-vs-span lexical sanity check (stance_fragment is model-authored and currently unchecked beyond schema).
Unsure: (1) August to confirm synthetic repo-authored fixtures are acceptable for "three authorized transcripts" or supply real ones; (2) thresholds (conf 0.8 / overlap 0.2, window 12k chars, chunk 1.5k chars) are unmeasured defaults; (3) `speaker` for non-author context mentions uses the manifest `person` name, author turns use the literal "author" as in the example pack.

## Adjudication round 2 (PR #12, reviewed SHA a7ccb0f)
- Codex blocking finding + Thufir REQUEST CHANGES: `anchors.resolve('Start middle End later End','Start','End')` returned ok=True (0,16) because the per-start `break` accepted the first end match. Repeated end snippets must be ambiguous.
- [x] Remove per-start `break` in anchors.resolve; enumerate all valid (start,end) pairs, reject if >1 distinct span
- [x] Regression test in tests/test_ingest.py
- [x] Full pytest + reviews/claude/check.py, push, leave PR for re-adjudication (do NOT merge)
- Decision: keep pair validity rule (`e0>=s0 and e1>=s1`) and ambiguity-before-span-cap ordering unchanged.
- Test: `test_repeated_end_snippet_is_ambiguous_not_first_match` (the reported repro => ambiguous-anchor; a repeated end valid only once still resolves). pytest 119 passed; check.py OK.
- Handoff: fix done and pushed; PR #12 awaits Thufir re-adjudication. Do not merge. No open items beyond the prior Next/Unsure list.
