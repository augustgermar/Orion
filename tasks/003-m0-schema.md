# Task: 003 — M0 pack schema + validator (issue #4)
Goal: Per SPEC-v0.1 §12 M0: persona.yaml schema, claims/mentions schemas, validator CLI, example pack(s). Cross-provider review; Thufir merges.
Acceptance criteria:
- JSON Schemas for persona, mention, claim (+ sources, chunk, needed to resolve anchors) match SPEC-v0.1 §4.1/§4.2/§4.7 field-for-field.
- Validator enforces: anchor resolution, basis/lifecycle, privacy default, constitution staleness, modality gate, assent rule, merge = qualifier union, no model confidence, derived-field consistency.
- Example pack passes; mutated packs fail with specific codes (tests).
Status: in-review (re-adjudication requested after PR #7 changes-requested fixes)
Assigned: Claude (Sonnet 5.5)
Branch: m0/pack-schema
## Checklist
- [x] Create task file
- [x] Read SPEC-v0.1 §2–4, §9, §12
- [x] schemas/{persona,mention,claim,sources,chunk}.schema.json
- [x] Validator (src/orion/pack) + CLI `orion-pack validate [--strict]`
- [x] packs/example-author (synthetic, documented-only, includes supersession + assent + author-asserted) and packs/example-fiction (skeleton)
- [x] 41 pytest tests (mutation tests per rule + schema validity): pass
- [x] Push + open PR (do not merge)
- [x] Cross-provider review (Codex): 4 P2 findings
- [x] Thufir adjudication: REQUEST CHANGES (small) — see below
- [x] Fix P2-1 non-object JSONL: controlled SCHEMA error with file:line, remaining records still checked
- [x] Fix P2-2 unmapped constitution text: every non-heading/non-comment line of constitution.md must be covered by mapped statements (CONSTITUTION error); empty map + nonempty text fails
- [x] Fix P2-3 staleness hash now includes qualifier `scope` (always/most/some-sources)
- [x] Fix P2-4 merge union now requires matching kind and governs, not just text + mention id
- [x] Regression tests for each (13 new test cases; verified they fail without the fixes); 54 passed
- [x] Regenerated packs/example-author (scripts/build_example_pack.py) for new hashes
- [ ] Thufir re-adjudicates and merges (do NOT merge before then)
## Adjudication (Thufir, PR #7)
REQUEST CHANGES (small): fix 4 Codex P2s (non-object JSONL crash, unmapped constitution text passes, staleness hash omits qualifier scope, merge-union ignores qualifier kind/governs). Voice schema waiver to M3 noted. Then merge.

## Decisions made (spec was silent; please confirm or overrule)
1. char_start/char_end are offsets into the chunk text; span_hash = sha256 of whitespace-normalized span; chunk_id = "chk_"+16 hex of sha256(source_id|transcript_hash|span_start:span_end).
2. Added `schema_version: "0.1"` to persona.yaml and sources.yaml; `private_research: bool` to persona (§10 requires the label; real-person packs need authorization unless private_research).
3. Chunk store format: chunks/<chunk_id>.json with full text; unresolvable anchors are errors, so a pack with git-ignored chunk text cannot be validated without the L0 workspace (open issue).
4. Rule `redistributable=true` on a `licensed` source is an error; permission-granted is allowed (spec says "derived", not how).
5. Constitution staleness: map statements carry `confirmed_against: {clm_id: state_hash}`; hash covers id, stance, reasoning, qualifiers, basis, lifecycle, review. Any change => STALE error. Statements must derive from *adopted* claims. Size >8k tokens is an error, <3k a warning (token estimate = words*1.33).
6. Superseded claim needs valid_to plus an incoming reversal/retraction/evolution/refines relation from another claim.
7. Seed schema in reviews/claude/ left untouched; spec §4.2 mention shape wins (different field names, ids).
8. Voice schema (voice.yaml) not done: issue #4 names persona/claims/mentions; spec assigns voice enforcement to M3.
9. (adjudication fixes) Constitution coverage rule: headings (`#`) and HTML comments are exempt; list markers stripped; each remaining line must be fully consumed by mapped statement texts (whitespace-normalized). Example constitution intro prose moved into an HTML comment to satisfy this.
10. (adjudication fixes) Non-object JSONL records use code `SCHEMA` (no new code).
11. (adjudication fixes) Changing the state hash invalidated existing `confirmed_against` values; example pack regenerated. Any real pack must be re-confirmed (hash version change; no migration needed pre-release).

## Dead ends tried
- System python lacked jsonschema/pyyaml; used a venv in the session scratchpad. Schemas are located relative to the source tree (`schemas/`), so `pip install` non-editable would not find them (packaging TODO).
## Files touched
- tasks/003-m0-schema.md, pyproject.toml, .gitignore
- schemas/*.schema.json (5)
- src/orion/__init__.py, src/orion/pack/{__init__,spans,validate,cli,__main__}.py
- scripts/build_example_pack.py (regenerates packs/example-author)
- packs/example-author/**, packs/example-fiction/**
- tests/test_validate.py (+13 regression cases), packs/example-author/constitution.{md,map.yaml}, scripts/build_example_pack.py (adjudication fixes)
## Handoff note (update before ending any session)
Done: all four P2 fixes + regression tests; `pytest` 54 passed (run with the venv having jsonschema/pyyaml/pytest and `PYTHONPATH=src`, or `pip install -e .[dev]`); example packs validate. Branch pushed; PR #7 ready for re-adjudication. Not merged.
Next: Thufir re-adjudicates; merge if satisfied.
Unsure: constitution coverage is line-based (a statement split across lines would be flagged); scope-hash change means previously confirmed hashes are invalid (intentional). Earlier unsure items (offset base, claim-level scope semantics, CI, relation direction) unchanged.
