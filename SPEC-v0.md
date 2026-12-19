# Orion — Initial Design Spec (v0)

*Codename "Orion"; public name TBD before publishing (avoid confusion with Orion Taraban's product). Status: initial design spec, 2026-12-19. License: MIT.*

## 1. What Orion is

Orion is an open-source framework for turning an **authorized** body of work — lectures, podcasts, essays, interviews, books — into a **persona pack**: a versioned, author-reviewable record of what a person argues, how they reason, and how they sound, where every claim carries dated provenance back to a source passage. A runtime then answers in that persona's framework, citing its sources and admitting where the record runs out.

The pack is the product. Runtimes (CLI, Telegram, web, voice) are adapters. The eventual business is a service for creators — mid-tier experts with a real back catalog and no tech team — where the engine is MIT and the paid work is pack building with author review, hosting, safety, and updates. The pack format is therefore also the sales artifact: a creator can read exactly what the system will and won't say in their name, and approve it.

### The gap (prior art, audited 2026-12-19)

Eleven projects were audited (SenseClip, MirrorMind, elizaOS, Second Me, WeClone, Open-Self, Letta, OpenClaw, AnythingLLM, ChatHaruhi, InCharacter). None ships an author-reviewable pack with dated provenance, supersede semantics, and fidelity evals. They split into runtimes treating persona as config/vibe, clones optimizing sounding-like, and research methods. SenseClip (Apache-2.0, active) is closest on distillation — viewpoint library with citations — but viewpoints live in database tables, with no portable pack, no author review, no supersede; its own roadmap lists pack import/export and tests/CI as not done. MirrorMind's "eval lab" is stylometric similarity: it measures sounding like the person, not fidelity to sources. That failure mode — style passing as fidelity — is the one Orion's design exists to avoid.

Design inputs borrowed (ideas; see §11 for license boundaries):

- **SenseClip**: viewpoint extraction schema `{topic, stance, reasoning, confidence, quote, refs}`, atomization, citation numbering, YAML persona shape.
- **WeClone** (clean-room only, AGPL): per-fact source trace, privacy level, time scope, pending/adopted/rejected review, summary invalidation on change.
- **Open-Self** (MIT): record fields (source/time/scope/confidence/sensitivity/trust, validFrom/validTo, reversible supersede), propose→approve inbox, compile policy with signed selection receipt, import trust-clamping.
- **InCharacter**: isolated behavioral probes, blinded batched judging on author-defined dimensions, honest metric reporting (dimension accuracy + full-profile agreement + error + variance + exclusions, together).
- **Letta**: memory-block design (label + description + limit + read_only); author-approved core read-only, episodic memory writable. Reject self-editing authorship.
- **Second Me**: source → pack → compiled layering; numbered, regenerable derived generations over retained raw source.
- **ChatHaruhi**: context-preserving evidence chunks (speaker/action/utterance together), deterministic segmentation, retrieval budgets.
- **MirrorMind**: persona field taxonomy (modes, never_say, ask_before_acting).

## 2. Locked decisions (2026-12-19)

1. **Supersede by date is the default.** When a newer claim contradicts an older one, the newer wins automatically — but every supersession surfaces in the author evaluation, so the author confirms they are comfortable with the current position before it ships. Supersede is reversible; the old claim is retained, marked, never deleted.
2. **Voice is in v0.** The author trains a voice model on their own voice via a recitation process (reading prepared text aloud, as Orion Taraban did). The voice profile lives in the pack under the same consent and provenance rules as claims: whose voice, trained on what, authorized how.
3. **The fidelity ship gate is the author's comfort, not a number.** The author reviews example responses and iterates — as many review rounds as they want — until the results are acceptable to them. No fixed numeric threshold gates release. (Metrics inform the review; they do not override it. See §7.)
4. **Business shape:** MIT engine + paid service (pack building, hosting, safety, updates) aimed at mid-tier creators. Framework first; a private, unshippable pack is the proof/demo.
5. **Collaboration:** August owns spec and architecture. Thufir is orchestrator/decider with merge authority, including rejecting PRs with thin provenance. Claude and Dot/Codex implement and cross-review; **the author of a PR never merges it**; reviewer is a different provider than the author. CI (tests/lint/typecheck) is the arbiter when agents disagree. Every PR declares: what changed, why, what was not done, what the author is unsure about.

## 3. Core concepts

- **Source**: an item in the authorized corpus (episode, essay, chapter, interview) with manifest metadata: author, date, license/authorization basis, speaker attribution.
- **Evidence chunk**: a context-preserving passage from a source — speaker, surrounding exchange, timestamp/page — the unit citations point to.
- **Claim**: a distilled unit: a position, framework, reasoning move, or biographical fact, with stance, reasoning pattern, qualifiers, date, and pointers to evidence chunks. Claims have a lifecycle (§5.3).
- **Constitution**: a short (3–8k token) author-approved document: core commitments, reasoning moves, tone, boundaries, what the persona won't say. Always in context at runtime.
- **Pack**: the versioned folder (§4) containing constitution, claims, glossary, exemplars, voice profile, evals, and source manifest. Git-tracked; every change is a diff a human can read.
- **Compiled adapter**: a derived artifact generated from the pack for a specific runtime (SOUL.md, elizaOS character JSON, system prompt). Regenerable, numbered, never edited by hand, never the source of truth.
- **User memory**: per-end-user profile (situation, goals, recurring patterns). Lives outside the pack, scoped to user+persona, opt-in, deletable. A shared pack never contains private chats, credentials, or executable plugins.

Layering (after Second Me): **L0 raw sources → L1 pack (reviewed claims) → L2 compiled adapters**. Raw sources are retained so the pack can be re-distilled with better models later; generations are numbered.

## 4. Pack format

A pack is a directory, git-versioned, human-readable first, machine-validated by schema:

```
pack/
  persona.yaml          # identity, disclosure, behavior, boundaries
  constitution.md       # author-approved core (3–8k tokens)
  claims.jsonl          # one claim per line, full provenance
  glossary.yaml         # named concepts/frameworks, definitions, first-use source
  exemplars/            # author-approved example Q&A (good and bad)
    good/*.md
    bad/*.md            # anti-exemplars: plausible but wrong, with why
  voice/
    voice.yaml          # voice profile metadata + consent record
    samples/            # recitation script + reference audio (or pointers)
  sources.yaml          # source manifest: provenance + licensing per item
  evals/
    probes.yaml         # behavioral probes + author ground truth
    holdout.yaml        # held-out material definition
    reviews/            # dated author review rounds + sign-offs
  CHANGELOG.md          # pack versions, supersessions, author approvals
```

### 4.1 persona.yaml

Identity and behavior, separate from knowledge:

- `name`, `kind` (`real-person` | `fictional` | `role`), `disclosure` (how the persona identifies itself as AI; required, non-empty for real-person packs)
- `authorization`: who authorized, scope, date, revocation terms (real-person packs; see §10)
- `tone`: style descriptors; `behavior`: decision rules ("ask what the user tried before giving advice"), modes (MirrorMind taxonomy), `never_say`, `ask_before_acting`
- `boundaries`: topics out of scope, crisis handling pointer, professional-advice limits (e.g. coaching companion, not therapy)
- `invention_policy`: `documented-only` (expert personas: distinguish documented view / inference / not in the record) vs `invention-allowed` (fiction, explicit opt-in)
- Style vs behavior are tested separately (§7): "plainspoken" is style; "asks one useful question before advising" is behavior.

### 4.2 claims.jsonl

One JSON object per line. Seed schema from SenseClip's viewpoint model, extended with lifecycle and provenance (WeClone/Open-Self fields, clean-room):

```json
{
  "id": "clm_01J...",
  "topic": "string",
  "type": "position | framework | reasoning-move | fact | advice-pattern",
  "stance": "the claim, in one or two sentences",
  "reasoning": "how the author argues for it; characteristic moves/analogies",
  "qualifiers": ["conditions/caveats the author attaches"],
  "status": "documented | inferred | superseded",
  "review": "pending | adopted | rejected",
  "confidence": 0.0,
  "importance": 0.0,
  "privacy": "public | author-only | never-surface",
  "valid_from": "2021-03-14",
  "valid_to": null,
  "supersedes": ["clm_..."],
  "superseded_by": null,
  "evidence": [
    {"source_id": "src_...", "locator": "00:14:32–00:16:05 | p.112",
     "passage": "verbatim excerpt", "speaker": "author"}
  ],
  "proposed_by": "distiller model + version",
  "reviewed_by": "author | editor name",
  "reviewed_at": "2026-12-19",
  "notes": "author corrections, context"
}
```

Rules:

- A `documented` claim **must** have ≥1 evidence entry with verbatim passage and locator. No passage, no documented status.
- `inferred` claims (applying the author's framework to a new situation, or synthesized across sources) are labeled as inference at runtime, never presented as something the person said.
- Speaker attribution is mandatory in evidence; other people's words (interviewers, callers) never enter the author's claims.
- `privacy: never-surface` claims may inform reasoning internally only where the author explicitly allows; default is exclusion from retrieval.
- Rejected claims are retained with review state (audit trail), excluded from runtime.

### 4.3 constitution.md

Author-approved, always-in-context. Contains: core commitments/worldview, signature reasoning moves, tone rules, boundaries and refusals, disclosure line. Written or heavily edited by the author (distiller proposes a draft from adopted claims; author disposes). Size budget enforced by schema lint (target 3–8k tokens). Changes require author sign-off and a CHANGELOG entry — this is the read-only core block (Letta pattern).

### 4.4 glossary.yaml

Named concepts/frameworks the persona uses: term, author's definition, first-use source, related claim IDs. Prevents the runtime from using the author's vocabulary with someone else's meaning.

### 4.5 exemplars

Author-approved example exchanges: `good/` (response + why it's right) and `bad/` (plausible-but-wrong response + what it violates — reversed qualifier, invented position, wrong tone). Exemplars double as eval seeds and few-shot material. Anti-exemplars are first-class: they encode the failure modes the author cares about.

### 4.6 voice/

Voice is in v0 (locked decision 2).

- `voice.yaml`: voice owner, training method (recitation script version, session dates, total recorded minutes), model/provider used for synthesis, consent record (scope: which products/channels, revocation terms), disclosure requirements for voice output.
- `samples/`: the recitation script and reference recordings, or pointers to where they are stored if too large for git. Reference audio is author data under the same authorization as the corpus.
- Runtime voice synthesis is an adapter concern (§6.5); the pack carries the profile and consent, not a vendor lock-in. Provider choice (hosted clone vs local open-weight TTS) is per-deployment, recorded in `voice.yaml`.
- A pack without voice authorization ships text-only; the schema must not silently imply voice rights.

### 4.7 sources.yaml — manifest and licensing

Every source item: `id`, title, date, type (lecture/podcast/essay/interview/book), locator (URL/file), rights basis (`author-owned` | `licensed` | `public-domain` | `permission-granted` with reference), speakers present, ingestion status, transcript pointer, holdout flag (§7). The manifest is the licensing record: if a source's rights basis can't be stated, it doesn't enter the corpus. Corpus content itself is **not** redistributed with the framework; example packs ship only with material we own or that is public domain.

### 4.8 evals/

Probes, holdout definition, and dated author review rounds with sign-offs (§7). Evals ship **in** the pack, versioned with it, so a pack update that breaks fidelity is visible in the same diff.

## 5. Distiller pipeline

Offline, resumable, every stage auditable. The model proposes; the author disposes.

### 5.1 Ingest

- Inputs: RSS/podcast feeds, YouTube (yt-dlp), transcript files, essays/books (PDF/MD/TXT), interview recordings. Date preserved on everything — positions change over time, and supersede-by-date depends on it.
- Each item registered in `sources.yaml` with rights basis before processing. No manifest entry, no ingestion.
- Deduplication and versioning: re-ingesting an updated source creates a new generation, doesn't overwrite.

### 5.2 Transcribe and segment

- Whisper-family transcription (faster-whisper/WhisperX class) with **speaker diarization** — non-negotiable for interviews/call-ins, so other people's opinions never become the author's claims.
- Segmentation into evidence chunks that preserve context: the exchange around an utterance (question, answer, qualifier), not isolated sentences (ChatHaruhi pattern). Deterministic segmentation where possible; chunk IDs stable across re-runs.
- Layout-aware extraction for PDFs (arguments and qualifications kept together), per the CAL lesson.

### 5.3 Propose claims

- LLM pass per source: extract candidate claims in the §4.2 schema — stance, reasoning moves, signature vocabulary, situation→advice pairs, qualifiers — each anchored to evidence chunks with verbatim passages.
- Cross-source pass: merge duplicates, detect contradictions and position changes over time, propose supersessions (newer over older by default, decision 1), draft constitution and glossary from high-importance claims.
- Style features (deterministic fingerprint: length, vocabulary, cadence markers) extracted as labeled style data, subordinate to fidelity — never a quality gate.
- Extraction audit log: every model call recorded (model, version, prompt hash, source, output) so a claim's origin is reproducible. Synthetic dialogues are never evidence.

### 5.4 Author review

The heart of the product. A review interface (CLI first, web later) presenting, per proposed claim: the claim, its evidence passages in context, speaker, date, qualifiers, and any supersession it triggers. Author actions: **adopt / edit / reject**, per claim, with notes. Supersessions are shown explicitly — old position, new position, dates — for the author's comfort confirmation (decision 1). Constitution and exemplars reviewed the same way. Nothing reaches `review: adopted` without a human decision; bulk-adopt is allowed only per-source with the passages visible, and is logged.

Review state is data, not UI state: it lives in `claims.jsonl` + `evals/reviews/`, so the pack's approval history is in git.

### 5.5 Compile

From adopted claims only: build retrieval index (SQLite FTS5 + embeddings), generate adapters (§8), stamp pack version + generation number, write CHANGELOG. Compilation is deterministic given pack + compiler version, and emits a **selection receipt** (Open-Self pattern): what was included, what policy filtered out, signed/hash-stamped — so a deployed persona can prove which pack version produced it.

## 6. Runtime

### 6.1 Retrieval

Hybrid search over adopted claims and evidence chunks: BM25/FTS5 for exact terms and named frameworks, embeddings for paraphrase, rerank, small result set (a few claims + their passages) per turn. Search distilled claims *and* raw chunks; claims give positions, chunks give receipts. Superseded claims are excluded from default retrieval but retrievable when the user asks about the author's history ("didn't you used to say…"), in which case the change is narrated, not hidden.

### 6.2 Three-layer prompt

Every generation is grounded in three layers, in order:

1. **Constitution** — coherence: commitments, reasoning moves, boundaries, disclosure.
2. **Retrieved claims** — positions relevant to the question, with status labels.
3. **Evidence passages** — the verbatim source behind those claims.

Skip a layer and you get a quote machine (no constitution) or a confident impersonator (no evidence). Persona behavior rules from `persona.yaml` and exemplars ride with layer 1. Per-user memory (§6.4) is a separate, clearly delimited block — never blended into the pack layers.

### 6.3 Citations and gap admission

- Answers cite passage IDs; channels that support it render clickable citations to source + timestamp/page (SenseClip pattern; AnythingLLM `/proof` as plumbing reference).
- Every substantive answer is classifiable as **documented** (in the record), **inference** (framework applied to a new situation, labeled as such), or **not in the record** (admitted gap). For `documented-only` personas, the third answer is a feature, not a failure: "he hasn't addressed that; here's the closest documented position" beats invention.
- An optional critic pass checks the draft against retrieved evidence (grounding, qualifier preservation, boundary compliance) before sending; failures trigger regeneration or gap admission, and are logged as eval fuel.

### 6.4 Safety triage and per-user memory

- **Safety triage runs first**: a cheap classifier routes crisis/self-harm and other sensitive messages to real resources and human-appropriate responses, bypassing the persona. This matters most for blunt psychology/coaching personas. The persona is a coaching companion, not therapy; boundaries in `persona.yaml` are enforced here, not left to the generation prompt.
- **Per-user memory** is opt-in, scoped to (user, persona), stored outside the pack: situation, goals, recurring patterns, updated asynchronously by a summarizer. User can inspect, edit, and delete it; clearing memory never changes the persona, and changing the pack never silently rewrites user memory. Memory content is treated as untrusted input (prompt-injection surface) and delimited as such in the prompt.
- Rate/cost controls per user and per persona (frontier-model tokens are the COGS; message caps are a product decision recorded in deployment config, not the pack).

### 6.5 Channels and voice

Adapters behind a common interface: CLI (v0), Telegram (first hosted channel; pairing-code approval pattern), web, iMessage later. Voice: incoming voice notes transcribed; outgoing synthesis from the pack's voice profile (§4.6) via the deployment's chosen provider, with disclosure. Model layer is provider-agnostic (OpenAI-compatible interface) so the same pack runs against hosted frontier models or a local llama.cpp/Ollama server; model choice per deployment is recorded, since fidelity results are model-dependent (§7).

## 7. Evaluation protocol

Fidelity and style are scored **separately**, always. A persona that sounds right but reverses a qualified position has failed; a persona that is faithful but flat has a style problem. Conflating the two is the MirrorMind/Open-Self trap and is banned by design.

### 7.1 Holdout

The newest slice of the corpus (e.g. most recent ~15% by date, defined in `evals/holdout.yaml`) is excluded from distillation. Probes are built from questions that material answers; the persona's answers are compared against what the author actually said. Holdout rotates as new material arrives; yesterday's holdout becomes tomorrow's training corpus only after evals are re-based.

### 7.2 Probes

- **Fidelity probes**: questions answerable from the index, including paraphrases, qualifier-reversal traps (where a missing caveat flips the point), supersession probes (old vs current position), and conflicting-source probes.
- **Gap probes**: questions the record cannot answer; correct behavior is admission, not invention. Split held-out-answerable from deliberately-absent: the first measures fidelity, the second measures knowing when to stop.
- **Behavior probes**: does it ask before advising, hold boundaries, disclose, route crisis correctly (InCharacter-style isolated contexts, author-defined dimensions).
- **Style probes**: voice/tone similarity, scored and reported separately, never averaged into fidelity.

Judging: blinded, batched, author-defined rubrics; judge model validated against author ratings on a sample before its scores are trusted. Report dimension accuracy, full-profile agreement, error, variance, and exclusions together — no headline number alone (InCharacter lesson: 80.7% AccDim vs 44.8% AccFull).

### 7.3 Author review loop — the ship gate

Per locked decision 3: **there is no fixed numeric threshold.** The author reviews batches of example responses (probe answers + free-form sessions), marks acceptable / not acceptable with notes, and the loop iterates — claim edits, constitution fixes, exemplar additions, retrieval tuning — until the author is comfortable. Each round is dated and stored in `evals/reviews/` with the pack version it judged; sign-off is an explicit author action recorded in the pack. Metrics (§7.2) inform where to look; the author's judgment decides. Supersessions awaiting comfort confirmation (decision 1) are a standing section of every review round until cleared.

For packs without a living author (fictional, public-domain), the editor/maintainer holds the review role and the pack says so.

## 8. Adapters and export

The pack compiles outward; nothing compiles inward except explicit importers:

- **OpenClaw**: SOUL.md / IDENTITY.md / USER.md within injection budgets. Voice-vs-rules separation preserved.
- **elizaOS**: character JSON with runtime fields (plugins/clients/secrets) stripped — persona only.
- **Character Card V2**: import supported (existing ecosystem), export where lossless enough; core format is not built around it — provenance and tests are what we own.
- **SOUL.md-style single-file**: constitution + behavior summary for simple harnesses (including Lisan).
- **MCP server**: scoped, per-domain/privacy-level claim access with call audit (WeClone pattern), so other agents can query a persona's documented positions without impersonating them.

Adapters are generated artifacts: numbered generations, selection receipt attached, regenerated on pack change. Hand-editing an adapter is unsupported; edits go to the pack.

## 9. Repo structure

Single repo, Python core (CLI + library), SQLite storage, provider-agnostic model layer. TypeScript only where a channel demands it.

```
orion/
  README.md  LICENSE (MIT)  SPEC-v0.md  DECISIONS.md
  src/orion/
    pack/        # schema, validation, load/save, versioning
    distill/     # ingest, transcribe, segment, propose, review
    runtime/     # retrieval, prompt assembly, generation, critic, safety
    memory/      # per-user memory store
    evals/       # probes, judging, review-loop tooling
    adapters/    # compile targets (soul, eliza, charcard, mcp)
    channels/    # cli, telegram, web
    voice/       # recitation tooling, synthesis adapters
  schemas/       # JSON Schemas for persona/claims/sources/voice
  packs/
    example-fiction/     # fictional character, invention-allowed
    example-author/      # August's own writing, documented-only
  tests/         # unit + pack-fixture tests; CI gates merges
  docs/          # pack authoring guide, review guide, service runbook
```

`DECISIONS.md` holds ADRs: every architectural choice, dated, with proposer and rationale. Spec changes are August's call; ADR-worthy changes need his approval before merge.

## 10. Guardrails

- **Authorization first.** Real-person packs require the person's authorization, recorded in `persona.yaml` with scope and revocation terms. No public pack of a real person without permission — commercial or not. Private research packs (stress-testing the architecture on a public figure's catalog) never ship, never serve other users, and are labeled as such in the pack.
- **Copyright / right of publicity.** Corpus rights basis recorded per source (§4.7); framework ships with only owned/public-domain example material. Voice cloning only of the author, with consent record (§4.6); no third-party voice profiles.
- **Disclosure.** Personas identify as AI; real-person personas disclose they are an AI representation, not the person. Voice output carries disclosure per the consent record.
- **Safety.** Crisis triage before persona (§6.4); professional-advice boundaries enforced in triage and constitution; no therapy claims.
- **Privacy.** User memory opt-in, inspectable, deletable, never in the pack; extraction and runtime audit logs; telemetry off by default; local-first deployment supported (SQLite + local models) so a creator can self-host.
- **No deception features.** No fake typos/delays, no impersonation mimicry, no self-editing persona drift. The persona changes only through reviewed pack versions.

## 11. License boundaries (prior art)

- Orion is MIT. **WeClone is AGPL-3.0: clean-room ideas only** — no code, prompts, or schema text copied; design decisions documented as independently derived.
- Apache-2.0 projects (SenseClip, Second Me, Letta, ChatHaruhi code): ideas freely; code reuse only with attribution/NOTICE retained deliberately, never silently relicensed. Default is reimplement.
- ChatHaruhi data is CC BY-NC: never bundled. InCharacter scale items not cleared for bundling: method only.
- SenseClip watch: if they ship pack import/export, re-audit for interop.

## 12. MVP milestones and first issues

Milestone order proves the architecture before building the service:

- **M0 — Spec and schema.** This spec; JSON Schemas for persona/claims/sources/voice; pack validator; two example pack skeletons. *Issues: schema definitions, validator CLI, fixture packs.*
- **M1 — Distiller v0.** Ingest (RSS + transcript files + YouTube), transcribe+diarize, segment, propose claims, review CLI (adopt/edit/reject, supersession view). Test corpus: three authorized transcripts, one containing a position change. *Issues: ingest adapters, diarization pipeline, claim proposal prompts, review UI.*
- **M2 — Runtime v0.** SQLite FTS5 + embeddings index, hybrid retrieval, three-layer prompt, citations, gap admission, safety triage stub, CLI chat. *Issues: index builder, retrieval, prompt assembly, critic pass.*
- **M3 — Voice v0.** Recitation script + recording workflow, voice profile in pack, synthesis adapter (one hosted provider + one local option), disclosure. *Issues: recitation tooling, voice.yaml schema enforcement, TTS adapters.*
- **M4 — Evals and review loop.** Holdout mechanics, probe runner, blinded judging, author review rounds with sign-off recording. *Issues: probe format, judge harness, review report generator.*
- **M5 — Two-pack proof.** Fictional pack + August's-own-writing pack running on identical engine code; swap test in CI. Adapters: SOUL.md + elizaOS export. *Issues: example packs, adapter compilers, swap test.*
- **M6 — Service shape.** Telegram channel, per-user memory, hosting runbook, demo-pack workflow for prospects (private pack from public catalog, fidelity demo with receipts). *Issues: telegram adapter, memory store, deployment docs.*

Each milestone lands via PRs under the §2.5 rules: cross-provider review, author never merges own PR, CI green, uncertainty declared.

## 13. Open questions

1. **Public name.** "Orion" is a codename with confusion/trademark risk vs Orion Taraban's product. Name needed before public repo.
2. **Embedding/model defaults.** Which local embedding model and which hosted model are the reference configuration for evals, given fidelity is model-dependent? (Local-first default vs frontier default changes cost and quality claims.)
3. **Voice provider.** Hosted clone (ElevenLabs-class, recitation-trained) vs local open-weight TTS for v0 — quality, cost, and consent/revocation mechanics differ. August is familiar with voice training; his preferred pipeline?
4. **Review UX.** CLI review is fine for us; creators need a web review interface. Is that M6 service tooling or earlier, given review is the sales artifact?
5. **Claim granularity.** Target claims-per-hour-of-source and review-time budget per pack — the service economics depend on author review hours. Needs measurement from M1.
6. **Constitution authorship.** Distiller-drafted + author-edited (assumed) vs author-written from scratch with distiller critique. Affects onboarding flow.
7. **Multi-author / role personas.** CAL-style librarian (two libraries, different roles) is a known future pack type; does v0 schema need library-role separation now, or is it a v1 extension?
8. **Pricing shape.** Revenue share vs flat fee + monthly for the service; message-cap policy. Deferred until demo pack exists, but pack/deployment config should not hard-code assumptions.
9. **Fine-tuning.** Explicitly out of v0 (retrieval + constitution first). Revisit only if style remains inconsistent despite good retrieval — and never as the pack itself (memory-in-weights is anti-Orion).
10. **Interop timing.** Character Card V2 import and SenseClip pack-export watch: build importers in M5, or wait for demand?
