# Prior-art audit — SenseClip & MirrorMind (2026-12-19)

Auditor: Thufir (subagent). Method: cloned both repos (shallow), read README/LICENSE/key source as text, GitHub API metadata. No code was executed or installed.

## Verdicts

- **SenseClip: STUDY-ONLY (high value).** Real, active, and closest to Orion's distiller — but it's a hosted product for cloning public creators, not a portable pack framework. Borrow the viewpoint-extraction schema and citation design; do not fork.
- **MirrorMind: STUDY-ONLY (low-medium value).** Real and broad, but stale since April 2026, heavy stack, and its "eval lab" is style-similarity scoring, not provenance/fidelity testing. Borrow bundle-field ideas; do not fork.
- **Neither fills Orion's gap:** a versioned, author-reviewable persona pack where every claim carries dated source provenance, supersede status, and shipped behavioral evals. SenseClip's own roadmap lists "persona pack import/export" and "tests & CI" as not yet done — confirming the gap is open.

## SenseClip — github.com/JoreyYan/senseclip

| Check | Finding |
|---|---|
| Exists | Yes. Created 2025-10-10, last push 2026-11-01 (active) |
| Stars/forks | 0 / 0 — no community yet |
| License | Apache-2.0 (LICENSE file present; compatible with MIT project if attributed, NOTICE included) |
| Size | ~1.5 MB repo; 81 Python files, 95 TS/TSX files |
| Tests | 6 Python test files + 1 frontend; README roadmap admits "tests & CI" still TODO; no .github workflows |

**Claims vs reality: claims hold up.** README (Chinese-first, English section) describes: YouTube/X ingestion (yt-dlp → Groq Whisper → LLM "semantic atoms" → entities → bge-m3 embeddings → Supabase Postgres/pgvector), viewpoint library + quote library + distilled thinking framework, first-person persona agent with clickable `[N]` citations to source clips/tweets, multi-persona roundtable, YAML persona configs (`personas/*.yaml`, 4 examples), optional Stripe billing. Source backs this: `persona_builder.py` (272 lines) extracts `{topic, stance, reasoning, confidence, quote, refs}` viewpoints and style quotes from atoms with resumable state; `citation_extractor.py` (304 lines) exists; `persona_distill.py` + `tools/distill/distill_framework.py` implement framework distillation.

**Caveats:**
- Distillation is real but product-internal: viewpoints live in Supabase tables (`persona_viewpoints`), framework is a markdown blob keyed in DB. No portable pack format, no export.
- No author-review/approval step, no supersede/versioning of claims, no documented-vs-inferred status. Provenance = atom refs for citations, not a claim lifecycle.
- `tools/distill/distill_framework.py` is a one-off script (hardcoded Windows path `D:\code\youtube\...`, single persona) — the server-side `persona_distill.py` is the generalized path.
- Built for cloning *public creators without their involvement* (built-in personas are Chinese commentators/crypto figures; README has an AI-simulation labeling notice). Opposite consent posture from Orion's authorized-only guardrail.
- Stack is hosted-service-shaped: Supabase + Railway/Vercel + DeepSeek/Claude chain. Local/SQLite mode is roadmap, not shipped.

**Reusable for Orion:** viewpoint extraction prompt/schema (topic/stance/reasoning/confidence/quote/refs is nearly our claims.jsonl), atomization approach, citation numbering design, YAML persona config shape. Apache-2.0 permits reuse with attribution.

## MirrorMind — github.com/SimoxRide/MirrorMind

| Check | Finding |
|---|---|
| Exists | Yes. Created 2026-04-12, last push 2026-04-21 — **stale ~8 months** |
| Stars/forks | 14 / 0 |
| License | MIT (LICENSE file, © 2026 SimoxRide) |
| Size | ~2.9 MB repo; 88 Python files, 26 TS/TSX files |
| Tests | 7 test files (~1,200 lines), CI workflow present, pre-commit config |

**Claims vs reality: mostly hold, with inflation.** FastAPI + Postgres/pgvector + Neo4j GraphRAG + React confirmed. Portable JSON persona bundles: `api/io.py` (700 lines) implements import/export. Document import (PDF/DOCX/TXT/MD/JSON), behavioral policies, editable memories with approval, Telegram/Discord/WhatsApp workers — all present in code. Persona model is rich JSONB fields (values/tone/humor/modes/never_say/style_profile).

**Caveats:**
- "Evaluation lab" is `evaluation/scoring.py` (857 lines) of **stylometric similarity** — Jaccard, n-gram overlap, sentence-length/punctuation/emoji/capitalization similarity vs a gold answer. It measures *sounding like* the person, not *being faithful to sources*. No provenance, no claim grounding, no gap-admission tests. This is exactly the failure mode Orion's evals must avoid.
- No distillation from a body of work: persona data is entered/imported as memories/samples/policies, not extracted as reviewable claims with source passages. Document import extracts persona updates but without dated passage-level provenance or supersede semantics (grep: no provenance/supersede concepts).
- Heavy, opinionated stack (Neo4j + Postgres + OpenAI Agents SDK) for what Orion wants as a local CLI + SQLite. Version 0.1.7, single-author, dormant.
- Clone engine has placeholder fallback when no OpenAI key (testability stub, disclosed in code).

**Reusable for Orion:** persona field taxonomy (modes, never_say, ask_before_acting), bundle import/export field list, memory-approval workflow shape. MIT permits reuse.

## Recommendation for Orion

Build our own pack format and distiller; study both, fork neither.

1. Adopt SenseClip's viewpoint schema as the seed for `claims.jsonl`, adding what it lacks: source date, passage text, status (documented/inferred/superseded), author approval state.
2. Adopt MirrorMind's persona-field taxonomy for `persona.yaml`, minus the DB/Neo4j weight.
3. Evals are Orion's differentiator precisely because MirrorMind's are style-only and SenseClip has none: fidelity-to-source, qualifier preservation, gap admission, supersede behavior.
4. Watch SenseClip: active development, roadmap includes pack import/export — if they ship it, re-audit for interop rather than competition.
