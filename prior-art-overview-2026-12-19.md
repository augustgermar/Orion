# Prior-art overview — Claude's projects vs. Orion (2026-12-19)

Auditor: Thufir (3 subagents, primary sources: GitHub repos/docs/papers, shallow clones read as text; nothing executed or installed). Orion = MIT persona-pack framework: versioned, author-reviewable pack, dated provenance, supersede status, fidelity evals; distiller + runtime adapters.

## Bottom line

None of the nine is Orion. The field splits into (a) runtimes that treat persona as config/vibe (elizaOS, Letta, OpenClaw, AnythingLLM), (b) clones that optimize sounding-like (WeClone fine-tune route, Open-Self, Second Me weights), and (c) research methods (ChatHaruhi, InCharacter). Orion's gap — author-reviewable pack with provenance, supersede, fidelity evals — remains open. But two projects independently converged on pieces of Orion's design (WeClone's portrait review, Open-Self's record/compiler), which validates the design and gives us schemas to clean-room borrow.

## Per-project verdicts

### elizaOS + characterfile — export target, not runtime
MIT, ~20k stars, very active (commit 2026-12-19) — but default branch is now "Eliza v4 on Vibestack" device-OS spec; installable CLI 1.7.2 / libs 2.x / v4 spec = three incompatible generations. characterfile companion appears private/deleted/renamed (clone failed, freshest crawl 2026-02-01); schema survives in docs: `name, bio, lore, messageExamples, postExamples, adjectives, topics, style{all,chat,post}, knowledge, plugins, clients, settings{secrets}`.
Traps: crypto origin (ai16z, token peaked >$2B, declared dead Aug 2026 after class-action settlement), persona/runtime conflation (plugins/clients/secrets inside character file), anti-fidelity by design (bio/lore randomly sampled; no provenance/dates/review/eval).
Borrow: JSON character schema as export adapter (strip runtime fields), `style.all/chat/post` split, message/post exemplars, Character-vs-Agent distinction, Actions/Providers/Evaluators vocabulary.

### Second Me (Mindverse) — layering idea; stale
Apache-2.0, 15.7k stars, last push 2025-09-30 (~15 months silent), release v1.0.1 May 2025. Real architecture: L0 raw docs → SQLite/Chroma; L1 biography + "shades" (identity facets) as numbered regenerable generations; L2 GraphRAG + synthetic self-QA/preference → LoRA+DPO on Qwen2.5 → GGUF. "Decentralized network/continuous training" are hosted-product claims, not repo code. Memory-in-weights is anti-Orion: opaque, no provenance/supersede/delete, update = retrain.
Borrow: L0→L1→L2 = source→pack→compiled adapter; numbered regenerable derived generations over retained raw source; shades/facets; synthetic self-QA + preference pairs as eval fuel; eval task shapes (memory Q&A, context completion, context critique) with author judging. Apache code can't be relicensed MIT; ideas free.

### WeClone — closest design; AGPL hard wall
AGPL-3.0, 18.5k stars, active (2026-12-11). Two routes: (a) "life portrait" — LLM extraction into dimension×domain facts, each with source trace to original chat, privacy level, time scope (long-term/current/outdated/event), confidence+importance; review UI pending/adopted/rejected with edit history; domain summaries approved and invalidated on portrait change; scoped MCP export grants + audit log. (b) LoRA fine-tuned clone (style, not fidelity; eval is just a LLaMA-Factory wrapper). Chinese-first, English untested; extraction sends both parties' chats to cloud model.
Traps: AGPL contamination — copying code/prompts/schema text would copyleft Orion. Clean-room ideas only, documented boundary.
Borrow (ideas): per-fact provenance+privacy+time-scope, adopt/reject review, summary invalidation, scoped export + audit, extraction audit log, 179-feature style taxonomy (counted vs judged, recency windows) as distiller features subordinate to fidelity.

### Open-Self — record/compiler design; bus factor 1
MIT, 20 stars, created 2026-02, one human contributor. Pivoted from clone to "Personal Context OS" (SQLite/FTS5 vault + MCP + Context Compiler); clone survives as legacy. Personality extraction = style statistics (length, emoji, n-grams, catchphrases); Clone Score (length/word-overlap/emoji/formality, replaying training conversations) is exactly the style-vs-fidelity trap. But vault half is Orion-aligned: memories carry source/time/scope/confidence/sensitivity/trust, validFrom/validTo, reversible supersede with history, propose→owner-approve inbox, compile-time policy + signed selection receipt, import trust-clamping, versioned JSONL exchange format with schema, deterministic evals (Recall@K, temporal correctness, sensitivity leakage, provenance completeness) with CI thresholds.
Traps: single-owner, scope creep, mimicry features (typos/fake delays = deception, anti-Orion).
Borrow: record+compiler+receipt model; deterministic style fingerprint as one distiller feature; replay harness shape with replaced metric.

### Letta (MemGPT) — block design; wrong authorship model
Apache-2.0 (+ brand exclusion). letta-ai/letta main is now a landing page, V1 server retired to archive branch; current letta-code (TS, 4k stars, very active, cloud-default). Memory blocks: named, always-in-context, `label` + agent-visible `description` + `value` + char `limit` + `read_only`; canonical persona+human pair; shareable across agents; MemFS = git-tracked markdown. No fidelity eval.
Traps: self-editing memory/dreaming = opposite of author review (drift as feature); AgentFile export deprecated/removed (vendor can retire your format); platform gravity.
Borrow: block triple (label+description+limit, read_only for author-approved core vs writable episodic), git-tracked markdown pack form. Reject authorship model and runtime; don't vendor Apache code.

### OpenClaw SOUL.md — adapter target, not a format
MIT, ~396k stars, hyperactive. SOUL.md = freeform markdown injected every session; no schema/versioning/provenance; current template ~10 lines (widely-copied "Core Truths/Boundaries/Vibe/Continuity" is older community structure — format drift). Bootstrap set AGENTS/SOUL/IDENTITY/USER/BOOTSTRAP/MEMORY with 20k-char/file, 60k total injection caps; USER.md explicitly no-dates (anti-provenance); agent invited to edit its own soul (drift + persistent prompt injection).
Borrow: compile pack → SOUL/IDENTITY/USER adapter respecting 20k budget; voice-vs-rules separation; short behavioral rules with named anti-patterns. Never source of truth.

### AnythingLLM — adapter/ingestion patterns only
MIT, ~69k stars, active. Local-first document-chat/RAG: workspaces, collector service, many providers, citations, memories. Mode split is backwards for Orion: multi-user is Docker-only, Telegram bot is single-user-only (auto-disconnected when multi-user enabled), one bot per instance. Telemetry on by default. No pack/provenance/supersede/eval.
Borrow: collector/runtime separation, workspace container, citations/`/proof`, Telegram pairing-code approval, scoped API keys. Do not adopt as substrate.

### ChatHaruhi — evidence-chunk design; stale research code
Apache-2.0 code, CC BY-NC data, repo last updated 2024-08, ~2.1k stars. 32 characters / 54,726 dialogues verified — but 22,752 extracted + 31,974 model-simulated (~58% synthetic). Method: persona = knowledge/personality/linguistic habits; retrieved "classic story" chunks preserving narration/action around exchanges; token budgets; extraction via script-splitting, wiki, Whisper+diarization, LLM actor-action-dialogue extraction + deterministic segmentation. Eval weak: quantitative results "in progress" in paper; embedding cosine similarity rewards quoting/style, leakage-prone.
Borrow: context-preserving evidence chunks (+ date/review/supersede), actor-action-utterance extraction schema, layer separation, retrieval budgets, held-out situation probes scored by author rubric. Never synthetic dialogues as evidence; no dataset/license borrowing.

### InCharacter — strongest eval borrow; headline metric misread
MIT code, ACL 2024, ~106 stars, finished research artifact (successor CoSER 2025). Method: scale items rewritten as open-ended interview questions, isolated contexts, blinded batched expert rating by judge LLM, name anonymization, 3 repeats. 80.7% = AccDim on 16Personalities only (correct side of midpoint, ambiguous excluded); AccFull only 44.8%, MAE 20.5%. Ground truth = human-perceived fictional labels (κ=0.609). Finding: description-only ≈ description+memory > memory-only; fine-tuning limited gains.
Borrow: isolated behavioral probes, blinded batched judging on author-defined dimensions, report AccDim+AccFull+MAE+variance+exclusions together, judge validation vs author ratings, D-only/M-only/D+M and old-vs-superseding ablations. Reject MBTI/scale-label dependence and headline marketing; scale items themselves not cleared for bundling.

## Ranked borrow list for Orion

1. **WeClone portrait fact model (clean-room)** — source trace, privacy level, time scope/outdated, confidence/importance, pending/adopted/rejected review, summary invalidation. Richest schema; AGPL means ideas only.
2. **Open-Self record + compiler model (MIT)** — per-claim source/time/scope/confidence/sensitivity/trust, validFrom/validTo, reversible supersede, propose→approve inbox, compile policy + signed receipt, import trust-clamping, versioned exchange format. ~80% of Orion's provenance design already thought through.
3. **InCharacter fidelity-eval protocol** — isolated probes, blinded batched expert rating, author-defined dimensions, AccDim+AccFull+MAE+variance, ablations. Ground truth = author, not Personality Database.
4. **Letta block design** — label+description+limit+read_only; author core read-only, episodic writable; git-tracked markdown pack.
5. **Second Me layering** — source→pack→compiled; numbered regenerable generations over retained raw; shades/facets; synthetic self-QA/preference pairs (eval fuel, never evidence).
6. **ChatHaruhi evidence chunks + extraction** — context/speaker/action-preserving chunks, actor-action-utterance schema, deterministic segmentation, author correction queue, retrieval budgets.
7. **Adapter targets** — compile pack → OpenClaw SOUL/IDENTITY/USER (≤20k), elizaOS character JSON (runtime fields stripped), Character Card V2 import. Largest installed bases first.
8. **AnythingLLM plumbing patterns** — collector/runtime split, citations/`/proof`, pairing-code approval, scoped keys.
9. **Style features, demoted** — WeClone 179-feature taxonomy + Open-Self deterministic fingerprint as distiller features, labeled style, never fidelity; replay harness scored separately for style/values/boundaries with author rating.
10. **Scoped export + audit** — WeClone per-domain/privacy MCP grants with call audit; extraction-call audit log.

## Explicitly avoid

- Any WeClone code/prompts/schema text (AGPL); Apache-2.0 code vendoring into MIT (Second Me, Letta, ChatHaruhi) — ideas only, or retain notices deliberately.
- Memory-in-weights as the pack; self-editing persona (Letta/OpenClaw); impersonation mimicry (Open-Self typos/delays).
- SOUL.md / AgentFile / eliza character file as canonical format; secrets or runtime config inside the pack; random-sampled bio/lore.
- Style metrics as fidelity (Clone Score, MirrorMind stylometry, embedding-similarity evals); synthetic dialogues as provenance.
- elizaOS runtime/crypto ecosystem; AnythingLLM mode split; cloud-default runtimes; telemetry-on defaults.
