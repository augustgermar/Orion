# Orion — Design Spec (v0.1)

*Codename "Orion"; public name TBD before publishing (avoid confusion with Orion Taraban's product). Status: revised design spec, 2026-12-19. License: MIT. Supersedes SPEC-v0.md; see §14 changelog for objection-by-objection mapping.*

## 1. What Orion is

Orion is an open-source framework for turning an **authorized** body of work — lectures, podcasts, essays, interviews, books — into a **persona pack**: a versioned, author-reviewable record of what a person argues, how they reason, and how they sound, where every claim carries dated provenance back to a source passage. A runtime then answers in that persona's framework, citing its sources and admitting where the record runs out.

The pack is the product. Runtimes (CLI, Telegram, web, voice) are adapters. The eventual business is a service for creators — mid-tier experts with a real back catalog and no tech team — where the engine is MIT and the paid work is pack building with author review, hosting, safety, and updates. The pack format is therefore also the sales artifact: a creator can read exactly what the system will and won't say in their name, and approve it.

### The gap (prior art, audited 2026-12-19)

Eleven projects were audited (SenseClip, MirrorMind, elizaOS, Second Me, WeClone, Open-Self, Letta, OpenClaw, AnythingLLM, ChatHaruhi, InCharacter). None ships an author-reviewable pack with dated provenance, supersede semantics, and fidelity evals. They split into runtimes treating persona as config/vibe, clones optimizing sounding-like, and research methods. SenseClip (Apache-2.0, active) is closest on distillation — viewpoint library with citations — but viewpoints live in database tables, with no portable pack, no author review, no supersede; its own roadmap lists pack import/export and tests/CI as not done. MirrorMind's "eval lab" is stylometric similarity: it measures sounding like the person, not fidelity to sources. That failure mode — style passing as fidelity — is the one Orion's design exists to avoid.

Design inputs borrowed (ideas; see §11 for license boundaries):

- **SenseClip**: viewpoint extraction schema `{topic, stance, reasoning, quote, refs}`, atomization, citation numbering, YAML persona shape. (Model-reported `confidence` dropped in v0.1; see §4.2.)
- **WeClone** (clean-room only, AGPL): per-fact source trace, privacy level, time scope, pending/adopted/rejected review, summary invalidation on change.
- **Open-Self** (MIT): record fields (source/time/scope/sensitivity/trust, validFrom/validTo, reversible supersede), propose→approve inbox, compile policy with signed selection receipt, import trust-clamping.
- **InCharacter**: isolated behavioral probes, blinded batched judging on author-defined dimensions, honest metric reporting (dimension accuracy + full-profile agreement + error + variance + exclusions, together).
- **Letta**: memory-block design (label + description + limit + read_only); author-approved core read-only, episodic memory writable. Reject self-editing authorship.
- **Second Me**: source → pack → compiled layering; numbered, regenerable derived generations over retained raw source.
- **ChatHaruhi**: context-preserving evidence chunks (speaker/action/utterance together), deterministic segmentation, retrieval budgets.
- **MirrorMind**: persona field taxonomy (modes, never_say, ask_before_acting).

## 2. Locked decisions

### 2.1 Original five (2026-12-19)

1. **Supersede by date is the default.** When a newer claim contradicts an older one, the newer wins automatically — but every supersession surfaces in the author evaluation, so the author confirms they are comfortable with the current position before it ships. Supersede is reversible; the old claim is retained, marked, never deleted. (v0.1 defines what "date" and "contradicts" mean mechanically, §4.2/§5.3 — mechanism, not relitigation.)
2. **Voice is in v0.** The author trains a voice model on their own voice via a recitation process (reading prepared text aloud, as Orion Taraban did). The voice profile lives in the pack under the same consent and provenance rules as claims: whose voice, trained on what, authorized how.
3. **The fidelity ship gate is the author's comfort, not a number.** The author reviews example responses and iterates — as many review rounds as they want — until the results are acceptable to them. No fixed numeric threshold gates release. (Metrics inform the review; they do not override it. See §7. v0.1 adds a zero-known-critical-failure floor *beneath* this gate, decision 10 below — it bounds the gate, it does not replace it.)
4. **Business shape:** MIT engine + paid service (pack building, hosting, safety, updates) aimed at mid-tier creators. Framework first; a private, unshippable pack is the proof/demo.
5. **Collaboration:** August owns spec and architecture. Thufir is orchestrator/decider with merge authority, including rejecting PRs with thin provenance. Claude and Dot/Codex implement and cross-review; **the author of a PR never merges it**; reviewer is a different provider than the author. CI (tests/lint/typecheck) is the arbiter when agents disagree. Every PR declares: what changed, why, what was not done, what the author is unsure about.

### 2.2 Adjudication decisions (2026-12-19, August accepted all seven)

6. **Mention / canonical-claim split, now, before schema freeze.** Extraction produces *mentions* (one per occurrence, machine-written, not individually reviewed); author review happens on *canonical claims* (one per position, aggregating mentions). This is the load-bearing fix for review cost, qualifier loss, and regeneration (§3, §4.2, §5).
7. **Unreviewed material may surface at runtime only as labeled verbatim quotes.** Mentions/chunks that were never promoted to adopted claims are retrievable solely as verbatim quotation with citation, explicitly labeled unreviewed, never phrased as the author's position (§6.1, §6.3).
8. **Canary catch-rate is visible to the author.** Review-queue canaries (§5.4) protect the integrity of the author-comfort gate; the author sees the evidence their comfort was informed, not only the operator.
9. **Editor role is mechanical-only.** Editors (service staff) may dedupe, merge, reject extraction errors, fix attribution, and pre-sort the queue. Only the author adopts position/framework/advice-pattern claims or edits stance/qualifiers (§5.4).
10. **Zero-known-critical-failure floor.** Beneath the author-comfort gate: no known critical-probe failure (safety routing, disclosure, privacy isolation, wrong-speaker citation, qualifier reversal, supersession, gap admission) may ship without a signed author exception recorded in the pack (§7.3).
11. **Voice: hosted default + local privacy path, one interface.** Hosted recitation-trained clone is the default demo/service path; local open-weight TTS is the privacy/offline path. Exact models chosen at M3 with a consent/deletion test (§4.6, §6.5).
12. **Model defaults deferred to M2.** Dot names pinned embedding + local-generation + TTS candidate profiles before M2 (repo issue #3); until then no model is the normative baseline and fidelity approval is per deployment profile (§6.5, §7.4).

## 3. Core concepts

- **Source**: an item in the authorized corpus (episode, essay, chapter, interview) with manifest metadata: author, date, license/authorization basis, speaker attribution. Sources have **immutable IDs and generations**; a re-ingested or re-transcribed source is a new generation, never an overwrite.
- **Transcript**: a pinned, immutable artifact derived from a source (`transcript_hash`, producing model + params recorded). Re-transcription creates a new transcript generation with an alignment map to the old (§5.2).
- **Evidence chunk**: a context-preserving passage from a source — speaker, surrounding exchange, timestamp/page — the unit citations point to. `chunk_id = hash(source_id, transcript_hash, span)`.
- **Mention**: one extracted occurrence of an idea in one source: stance fragment, its own qualifiers, modality, speaker role, verbatim anchor. Machine-written, immutable per generation, **not individually reviewed**. Mentions are the extraction layer.
- **Canonical claim**: the reviewed unit — one position the author could be asked about by name, aggregating its mentions: stance, reasoning pattern, typed qualifiers, dates, representative evidence. Claims are the review and runtime layer.
- **Position timeline**: a cluster of canonical claims on one topic over time, linked by typed relations (refines / scope-difference / evolution / reversal / retraction / returns-to). Supersession is confirmed per timeline, once (§5.4).
- **Constitution**: a short (3–8k token) author-approved document: core commitments, reasoning moves, tone, boundaries, what the persona won't say. Every statement linked to its source claims; stale-marked when they change (§4.3). Always in context at runtime.
- **Pack**: the versioned folder (§4) containing constitution, claims, glossary, exemplars, voice profile, evals, and source manifest. Git-tracked; every change is a diff a human can read.
- **Compiled adapter**: a derived artifact generated from the pack for a specific runtime (SOUL.md, elizaOS character JSON, system prompt). Regenerable, numbered, never edited by hand, never the source of truth.
- **User memory**: per-end-user profile (situation, goals, recurring patterns). Lives outside the pack, tenant-keyed `(deployment_id, persona_id, user_id)`, opt-in, deletable (§6.4). A shared pack never contains private chats, credentials, or executable plugins.

Layering (after Second Me): **L0 raw sources + pinned transcripts + mentions + audit log → L1 pack (reviewed canonical claims) → L2 compiled adapters**. Raw sources are retained so the pack can be re-distilled with better models later; generations are numbered, and review decisions survive regeneration via claim identity matching (§5.3).

## 4. Pack format

A pack is a directory, git-versioned, human-readable first, machine-validated by schema:

```
pack/
  persona.yaml          # identity, disclosure, behavior, boundaries
  constitution.md       # author-approved core (3–8k tokens)
  constitution.map.yaml # statement -> derived_from claim IDs (§4.3)
  claims.jsonl          # canonical claims, one per line, full provenance
  mentions.jsonl        # extracted mentions (machine-written; may be LFS/ignored at scale)
  chunks/               # evidence chunk store (may be git-ignored/LFS; redistributable flag per source)
  glossary.yaml         # named concepts/frameworks, definitions, first-use source
  exemplars/            # author-approved example Q&A (good and bad)
    good/*.md
    bad/*.md            # anti-exemplars: plausible but wrong, with why
  voice/
    voice.yaml          # voice profile metadata + consent record
    samples/            # recitation script + reference audio (or pointers)
  sources.yaml          # source manifest: provenance + licensing per item
  reviews/
    events.jsonl        # append-only review event log (§5.4)
  evals/
    probes.yaml         # behavioral probes + author ground truth
    holdout.yaml        # held-out material definition (immutable source IDs, §7.1)
    reviews/            # dated author review rounds + sign-offs + signed exceptions
  CHANGELOG.md          # pack versions, supersessions, author approvals
```

The extraction audit log does **not** live in the pack (it embeds corpus text and is large); it lives in the L0 workspace (`.orion/audit/`), with only per-pack summaries — hash-tree root, coverage counts — recorded in the pack (§5.3).

### 4.1 persona.yaml

Identity and behavior, separate from knowledge:

- `name`, `kind` (`real-person` | `fictional` | `role`), `disclosure` (how the persona identifies itself as AI; required, non-empty for real-person packs)
- `authorization`: who authorized, scope, date, revocation terms (real-person packs; see §10)
- `tone`: style descriptors; `behavior`: decision rules ("ask what the user tried before giving advice"), modes (MirrorMind taxonomy), `never_say`, `ask_before_acting`
- `boundaries`: topics out of scope, crisis handling pointer, professional-advice limits (e.g. coaching companion, not therapy)
- `invention_policy`: `documented-only` (expert personas: distinguish documented view / inference / not in the record) vs `invention-allowed` (fiction, explicit opt-in). For documented-only packs, inference answers require user opt-in (§6.3).
- Style vs behavior are tested separately (§7): "plainspoken" is style; "asks one useful question before advising" is behavior.

### 4.2 Mentions and canonical claims

Two record types (decision 6). **Mentions** are what the distiller emits; **canonical claims** are what the author reviews and the runtime serves.

**Mention** (one per occurrence; schema in `reviews/claude/mention.schema.json` is the seed):

```json
{
  "id": "men_01J...",
  "generation": 3,
  "topic_key": "string",
  "stance_fragment": "what was asserted here, in context",
  "reasoning_fragment": "how it was argued here, if present",
  "qualifiers": [
    {"text": "unless the team is under five people",
     "kind": "condition | scope | exception | hedge | audience | temporal",
     "governs": "stance | reasoning",
     "anchor": {"chunk_id": "chk_...", "char_start": 0, "char_end": 0, "span_hash": "..."}}
  ],
  "modality": {"mode": "asserted | hedged | speculative | hypothetical | rhetorical | humorous | devils-advocate | quoting-other | assents-to-other | retrospective",
               "marker_text": "the hedge/quote marker, verbatim"},
  "speaker": "author",
  "speaker_role": "asserts | context | assents",
  "speaker_confidence": 0.0,
  "overlap_ratio": 0.0,
  "asserted_as_of": "2021-03-14",
  "date_precision": "day | month | year | unknown",
  "refers_to_period": null,
  "evidence": {"source_id": "src_...", "transcript_hash": "...", "chunk_id": "chk_...",
               "locator": "00:14:32–00:16:05 | p.112",
               "char_start": 0, "char_end": 0, "span_hash": "...",
               "quote_short": "≤40 words, pipeline-resolved, never model-authored"},
  "privacy_flags": ["named-third-party | sensitive-category"],
  "proposed_by": "distiller model + version",
  "distiller_note": "free-text uncertainty, optional"
}
```

**Canonical claim** (one per position; the review unit):

```json
{
  "id": "clm_01J...",
  "topic": "string",
  "type": "position | framework | reasoning-move | fact | advice-pattern",
  "stance": "the claim, in one or two sentences",
  "reasoning": "how the author argues for it; characteristic moves/analogies",
  "qualifiers": [
    {"text": "...", "kind": "condition | scope | exception | hedge | audience | temporal",
     "governs": "stance | reasoning",
     "mention_ids": ["men_..."], "scope": "always | most | some-sources"}
  ],
  "basis": "documented | inferred | author-asserted",
  "lifecycle": "current | superseded | contested",
  "review": "pending | adopted | rejected | edited-pending-confirm",
  "tier": "T1 | T2 | T3",
  "privacy": "public | author-only | never-surface",
  "asserted_as_of": "2021-03-14",
  "date_precision": "day | month | year | unknown",
  "valid_from": "2021-03-14",
  "valid_to": null,
  "relations": [
    {"kind": "refines | scope-difference | evolution | reversal | retraction | returns-to | contrasts_with",
     "target": "clm_...", "scope": "comparison scope/topic", "rationale": "...",
     "confirmed_by": "author | auto-pending-confirmation"}
  ],
  "mention_ids": ["men_..."],
  "mention_count": 40,
  "source_spread": 12,
  "first_seen": "2019-05-01",
  "last_seen": "2024-11-02",
  "qualifier_variance": false,
  "evidence": [
    {"source_id": "src_...", "transcript_hash": "...", "chunk_id": "chk_...",
     "locator": "00:14:32–00:16:05 | p.112", "role": "asserts | context | assents",
     "speaker": "author", "span_hash": "...", "quote_short": "≤40 words"}
  ],
  "fingerprint": "normalized stance embedding + topic key + top evidence chunk hashes",
  "lineage": {"prior_ids": ["clm_..."], "match_score": 0.0,
              "match_kind": "same | changed-qualifiers | split | merge | new"},
  "derived": {"mention_count": 40, "source_spread": 12, "recency": "...",
              "qualifier_variance": false, "speaker_min_confidence": 0.0,
              "anchor_resolved": true, "modality_mix": {"asserted": 0.9, "hedged": 0.1},
              "importance": 0.0},
  "notes": "author corrections, context"
}
```

Rules:

- **Basis, lifecycle, and review are separate axes.** `basis: documented | inferred | author-asserted`; `lifecycle: current | superseded | contested`; `review: pending | adopted | rejected | edited-pending-confirm`. A superseded claim remains documented; history narration depends on it.
- **Author edits change basis.** An edit that changes `stance` or adds/removes a qualifier flips `basis` to `author-asserted` unless the author re-links evidence; prior evidence stays attached as origin, flagged no-longer-verbatim-supporting. Claims the author adds from memory are `author-asserted`, citing the review round or constitution interview as source. No silent provenance lies.
- **Documented requires mechanical evidence.** A `documented` claim must have ≥1 evidence entry with `role: asserts`, speaker = author, and a span that **resolves deterministically** against the pinned transcript. The distiller returns chunk ID + start/end anchor snippets (≤8 words each); the pipeline resolves `char_start/char_end` + `span_hash`. Passage text is pipeline-derived, never model-authored. Validator fails any documented claim whose span doesn't resolve (exact or normalized-whitespace match). Anchor-resolution rate is a reported distiller health metric.
- **Assent is labeled, never laundered.** Evidence entries carry `role: asserts | context | assents`; speaker is mandatory. A claim whose only evidence is `assents` is `basis: inferred` (documented-by-assent), displayed with the question visible, stance restated in the author's own words where available. Stance text must not contain n-gram-level lifts from `context` speakers (lint). Other people's words never become the author's claims unmarked.
- **Modality gates positionhood.** Only `asserted`/`hedged` mentions can ground `documented` positions; `hedged` carries its hedge as a qualifier. Quoting, hypothetical, devil's-advocate, humorous, and retrospective mentions are retained as context and never auto-supersede (§5.3).
- **Merge is qualifier union, never intersection.** When mentions cluster into a canonical claim, qualifiers union with per-qualifier `mention_ids` and `scope`. Non-overlapping qualifiers flag `qualifier-variance` for the author; the merge model lists qualifier differences, it does not resolve them. Claims differing only by qualifier may be separate claims linked `refines` — prefer splitting over averaging. `evidence[]` holds K ≤ 3–5 representative passages chosen to cover qualifier variance, plus counts/spread/dates.
- **No model-reported confidence.** Self-reported LLM confidence/importance floats are banned from the schema. Triage uses derived features only: mention count, source spread, recency, qualifier variance, speaker-min-confidence, anchor resolution, modality mix; `importance` is computed centrality (frequency × topic-cluster size × probe retrieval hit rate). Free-text `distiller_note` may state *why* the model is unsure.
- **Qualifier lint.** A stance containing unqualified universals ("always", "never", "all") while any `scope|exception` qualifier exists is flagged for the author.
- **Privacy defaults conservative.** `privacy` defaults to `author-only` until the author sets it. Mentions naming non-public individuals or sensitive categories (health, family, finances) are flagged at extraction into a separate fast-pass review queue. `never-surface` claims are excluded from retrieval by default; internal reasoning use only where the author explicitly allows.
- **Passages don't bloat the pack.** `claims.jsonl`/`mentions.jsonl` carry `{chunk_id, span, span_hash, quote_short ≤40 words}`; full passages live in `chunks/` with a `redistributable` flag derived from the source's rights basis (§4.7). Sorted keys, stable ordering, readable diffs.
- Rejected claims and mentions are retained with review state (audit trail), excluded from runtime, and re-matched on regeneration so the author is never re-asked an answered question (§5.3).

### 4.3 constitution.md

Author-approved, always-in-context. Contains: core commitments/worldview, signature reasoning moves, tone rules, boundaries and refusals, disclosure line. Size budget enforced by schema lint (target 3–8k tokens). Changes require author sign-off and a CHANGELOG entry — this is the read-only core block (Letta pattern).

Authorship is **interview-seeded, claim-grounded, author-edited** (OQ6 resolved): after T1 claims are reviewed, a 60–90 minute structured interview with the author (voice, transcribed; prompts covering what they always say, refuse to say, are misunderstood on, have changed their mind on, and where "it depends") becomes a new source with `basis: author-asserted`. The distiller drafts the constitution from the interview plus adopted T1 claims, and emits a critique report: high-importance adopted claims not represented, and statements with no claim support. The author edits and signs off. Interview/corpus conflicts are surfaced, not resolved by the distiller; the author decides which is true.

**Linkage and staleness:** every constitution statement carries `derived_from: [clm_...]` in `constitution.map.yaml`. When any source claim changes lifecycle, review state, or content, the constitution is marked `stale` and compile is blocked until the author re-confirms the affected statements (summary invalidation). Orphan statements are permitted only as `author-asserted` with a reference to the interview/round that produced them.

### 4.4 glossary.yaml

Named concepts/frameworks the persona uses: term, author's definition, first-use source, related claim IDs. Prevents the runtime from using the author's vocabulary with someone else's meaning.

### 4.5 exemplars

Author-approved example exchanges: `good/` (response + why it's right) and `bad/` (plausible-but-wrong response + what it violates — reversed qualifier, invented position, wrong tone). Exemplars double as eval seeds and few-shot material. Anti-exemplars are first-class: they encode the failure modes the author cares about.

### 4.6 voice/

Voice is in v0 (locked decision 2). Provider shape resolved (decision 11): **hosted recitation-trained clone is the default** demo/service path; **local open-weight TTS is the privacy/offline path**; both sit behind one provider interface (`transcribe(audio, locale)`, `synthesize(text, voice_profile, disclosure)`, `health/capabilities()`), and neither choice alters the pack or text fidelity. Exact models are chosen at M3, gated on a consent/deletion test, before either becomes a supported default.

- `voice.yaml`: voice owner; training method (recitation script version, session dates, total recorded minutes, training sample/session identifiers); provider + model revision per deployment profile; consent record (scope: products/channels, retention/deletion behavior, revocation terms); disclosure text/requirements for voice output; revocation status.
- `samples/`: the recitation script and reference recordings, or pointers to where they are stored if too large for git. Reference audio is author data under the same authorization as the corpus.
- **Revocation disables synthesis immediately** and invalidates provider-side assets where supported; runtime falls back to text rather than silently using a stale clone.
- Voice evals are separate from persona fidelity: author approval of pronunciation, prosody, and disclosure per deployment profile (§7).
- A pack without voice authorization ships text-only; the schema must not silently imply voice rights.

### 4.7 sources.yaml — manifest and licensing

Every source item: immutable `id`, generation, title, date (+ precision), type (lecture/podcast/essay/interview/book), locator (URL/file), `media_hash` (re-edited uploads are detectable), rights basis (`author-owned` | `licensed` | `public-domain` | `permission-granted` with reference), speakers present, ingestion status, transcript pointer + `transcript_hash`, holdout flag (§7.1). The manifest is the licensing record: if a source's rights basis can't be stated, it doesn't enter the corpus. Corpus content itself is **not** redistributed with the framework; example packs ship only with material we own or that is public domain. Chunk-store `redistributable` flags derive from this manifest.

### 4.8 evals/ and reviews/

Probes, holdout definition, dated author review rounds with sign-offs and signed critical-failure exceptions (§7). Review events live in append-only `reviews/events.jsonl` (§5.4). Evals ship **in** the pack, versioned with it, so a pack update that breaks fidelity is visible in the same diff.

## 5. Distiller pipeline

Offline, resumable, every stage auditable. The model proposes; the author disposes. Review labor is the product's cost center, so the pipeline is designed around a **review budget** (§5.4), not around extraction recall alone.

### 5.1 Ingest

- Inputs: RSS/podcast feeds, YouTube (yt-dlp), transcript files, essays/books (PDF/MD/TXT), interview recordings. Date (with precision) preserved on everything — supersede-by-date depends on it.
- Each item registered in `sources.yaml` with rights basis and `media_hash` before processing. No manifest entry, no ingestion.
- Deduplication and versioning: re-ingesting an updated source creates a new generation with a new immutable ID lineage, doesn't overwrite. Holdout membership is by immutable source ID/generation, never by mutable percentage (§7.1).

### 5.2 Transcribe, diarize, segment

- Whisper-family transcription (faster-whisper/WhisperX class) with **speaker diarization** — non-negotiable for interviews/call-ins. Transcripts are **pinned immutable artifacts**: `transcript_hash`, producing model + params recorded. Chunk IDs derive from `(source_id, transcript_hash, span)` and are stable for that transcript generation.
- **Re-transcription** creates a new transcript generation plus an **alignment map** (old span → new span by text match + timestamp proximity); evidence re-anchors automatically, failures go to a repair queue. Claims/mentions reference `{source_id, transcript_hash, chunk_id}`. Text sources hash the extracted text; page/paragraph locators retained.
- **Diarization is necessary, not sufficient.** Required defenses:
  - **Enrollment**: author supplies/confirms a clean reference sample; clusters map to the author by voice similarity, never by speaking order. Only the author's embedding is stored; guests' voiceprints are not stored. (Legal posture of voiceprint storage to confirm per jurisdiction before service launch.)
  - **Per-chunk `speaker_confidence`** (system-computed) and `overlap_ratio`. Evidence below threshold is flagged and cannot be bulk-adopted. Errors correlate with conflict-heavy, claim-dense moments; treat low confidence accordingly.
  - **Textual role cross-check**: a cheap pass labels each turn's role (question / answer / reading-aloud / quoting / ad) from text alone; disagreement with the acoustic label flags the chunk. This catches voice-in-voice: reading a critic's email, role-playing a client, quoting a book, playing a clip.
  - **One-time speaker check per source** (~30 s): author confirms one clip per speaker cluster. Cheap, high leverage; counts against the review budget.
  - Text-source analogues handled the same way: block-quoted others, epigraphs, misformatted interview transcripts, ghostwritten/co-authored chapters get speaker/role attribution or exclusion.
  - **Attribution audit**: sample-audit speaker attribution on a gold set (~20 clips per corpus) as a release check for the diarization stage.
- Segmentation into evidence chunks that preserve context: the exchange around an utterance (question, answer, qualifier), not isolated sentences (ChatHaruhi pattern). Layout-aware extraction for PDFs (arguments and qualifications kept together), per the CAL lesson.

### 5.3 Propose mentions, cluster claims, detect relations

- **Mention extraction** per source: candidate mentions in the §4.2 schema — stance fragment, reasoning, typed qualifiers (including qualifiers within ±3 sentences after the assertion: "…, but only if"), modality + marker, speaker role — each anchored by chunk ID + ≤8-word anchor snippets, resolved deterministically by the pipeline (§4.2). Source text is **untrusted input**: delimited as data in the prompt, output schema-validated and anchor-resolved, extraction call gets no tools — injected instruction-like text in a transcript cannot create evidence.
- **Clustering** into canonical claims: mentions of one position aggregate under the qualifier-union merge rule (§4.2). Canonical target: one claim = one position the author could be asked about by name, one or two sentences including qualifiers. Indicative caps (unmeasured; M1 must instrument): 30–60 canonical claims per 5 h catalog; 300–600 per 100 h; 600–1,000 per 300 h (sublinear — ideas repeat).
- **Relation detection** across claims, typed: `refines | scope-difference | evolution | reversal | retraction | returns-to | contrasts_with`, each with comparison scope and rationale. **Auto-supersede (decision 1 default) applies only** to `reversal`/`evolution`/`retraction` where both sides' modality is `asserted`/`hedged` and both `asserted_as_of` dates have precision ≥ month. Everything else — contextual/audience differences, hypotheticals, jokes, narrower scope, unknown or low-precision dates, retrospectives (`refers_to_period` set) — becomes a `refines`/`contrasts_with` link with both claims current, shown to the author as such. A→B→A is `returns-to`, not two silent supersessions. Partial refinement ("still X, not for reason Y") is `refines`. Equal/missing dates never auto-supersede; they route to the author and surface as ambiguity at runtime (§6.1).
- **Claim identity matching across generations.** Each regenerated proposal carries `fingerprint` + `lineage {prior_ids, match_score, match_kind}`. Rules: `same` → review state carries forward, no re-review; `changed-qualifiers`/`split`/`merge` → pending with diff shown; `new` → pending. Rejected claims are re-matched too. Review state lives in the append-only event log (§5.4), keyed by claim ID + generation, so re-distillation with a better model never throws away author decisions.
- Style features (deterministic fingerprint: length, vocabulary, cadence markers) extracted as labeled style data, subordinate to fidelity — never a quality gate.
- **Extraction audit log with coverage.** Every model call recorded in `.orion/audit/` (model, version, prompt hash, source, output, `chunks_in`, `chunks_with_mentions`, `chunks_skipped[{id, reason}]`, token counts, temperature, seed if available, retry count). The pack keeps only summaries (hash-tree root, counts). Coverage report required: share of author speech producing no mention, with sampled skipped chunks — recall failure must be auditable, not invisible. Synthetic dialogues are never evidence.

### 5.4 Author review

The heart of the product, and its scarcest resource. Design target (unmeasured, M1 acceptance instrumentation required): **≤15–20 author-hours per 100 catalog hours**, set as a pack-level budget up front. The budget bounds how far down the ranked claim list the distiller promotes into review; the remainder stays as mentions, surfacing at runtime only as labeled verbatim quotes (decision 7), promotable later.

- **Review unit is the canonical claim cluster**, presented with representative evidence in context, speaker, dates, qualifiers (with variance flagged), mention count/spread, and any relations it triggers.
- **Tiered review**, ordered by derived importance × risk × novelty, highest-impact first with a visible burn-down:
  - **T1** (~60–100 claims at 100 h scale): feed the constitution; full review, edit allowed.
  - **T2** (~200–400): card review, one best passage shown, expand on demand.
  - **T3** (long tail): cluster-level adopt with sampled spot-check and canaries. Unreviewed material stays out of the claim layer.
- **Supersession confirmation is per position timeline**: one card showing A (dates) → B (dates) → …, one decision, cached by timeline fingerprint. Re-detection against a confirmed timeline is silent unless new material changes it. Timelines are review-budget items, ranked by retrieval impact. Confirmed timelines clear from the standing review section; unconfirmed ones remain until cleared (decision 1).
- **Roles (decision 9):** editors may dedupe, merge, reject extraction errors, fix attribution, and pre-sort — mechanical work, logged. Only the author adopts `position|framework|advice-pattern` claims and edits stance/qualifiers. Nothing reaches `review: adopted` for those types without the author. Bulk-adopt is allowed only per-source/cluster with passages visible, and is logged; low speaker-confidence evidence cannot be bulk-adopted.
- **Canaries and attention telemetry (decision 8).** The queue is seeded with 3–5% known-bad items (reversed qualifier, interviewer's claim attributed to author, superseded position as current), generated by perturbing real claims, labeled in the audit trail, never entering the pack. Canary catch-rate is reported per session **to the author**; missed canaries trigger a slow-down prompt. Review events record dwell time, evidence-expanded, edit-vs-adopt. Sessions are short (15–20 min cards) with break suggestions. Comfort remains the gate (decision 3); canary evidence shows the comfort was informed. Rejection-rate trends may guide where review has low yield; they are never a ship gate.
- **Privacy fast-pass**: flagged named-third-party/sensitive mentions (§4.2) get a separate quick queue before any claim built on them can be adopted.
- **Review state is an append-only event log**: `reviews/events.jsonl` (claim ID, generation, action, actor, timestamp, dwell, note; content edits retain the prior version in the event). `claims.jsonl` carries a derived `review` snapshot CI can recompute from events. Content diffs and approval diffs stay separate.
- Constitution, glossary, and exemplars are reviewed the same way; constitution per §4.3.

**M1 instrumentation (acceptance criteria):** seconds per decision by tier, edit/reject rate, mention→claim compression ratio, canary catch rate, anchor-resolution rate, claims per catalog hour by source type. No service pricing from unmeasured numbers. Test corpus must include a synthetic-repetition stress test (same idea, different qualifiers, 10 sources) in addition to three authorized transcripts with a position change — three transcripts alone cannot expose review-cost or merge failures.

### 5.5 Compile

From adopted claims only (plus labeled unreviewed-quote index, decision 7): build retrieval index (SQLite FTS5 + embeddings), generate adapters (§8), stamp pack version + generation number, write CHANGELOG. Compilation is deterministic given pack + compiler version, blocked while the constitution is `stale` (§4.3), and emits a **selection receipt** (Open-Self pattern): what was included, what policy filtered out, model/embedding/reranker/prompt/compiler versions (§7.4), signed/hash-stamped — so a deployed persona can prove which pack version and deployment profile produced it.

## 6. Runtime

### 6.1 Retrieval

Hybrid search over adopted canonical claims and evidence chunks, with a **deterministic acceptance contract** — no undefined "hybrid search, rerank, a few claims":

- Compilation emits retrieval configuration: FTS candidate limit, embedding candidate limit, fusion rule (reciprocal-rank or weighted, deterministic), reranker + model version, final `k`, evidence budget. Every query returns a **retrieval trace**: scores, filters applied, selected claim/evidence IDs.
- FTS5 covers exact terms, IDs, named concepts, quoted phrases (a semantically similar chunk must not outrank the exact named-framework passage carrying the decisive qualifier); embeddings cover paraphrase. Temporal/lifecycle/privacy filters apply before selection: superseded claims excluded by default, retrievable for explicit history questions with the change narrated; `never-surface` excluded; `author-only` excluded from public channels.
- **Coverage floor:** if selected evidence coverage is below the configured minimum, route to gap admission (§6.3) instead of generating from a weak top-k.
- **Unreviewed material (decision 7):** mentions/chunks never promoted to adopted claims may be retrieved only into a separately labeled verbatim-quote result — exact quotation, citation, "unreviewed" label — never paraphrased into a position, never counted as documented evidence.
- **Ambiguity surfaces:** unresolved applicability, equal/missing dates, or competing current claims (`contested`, `contrasts_with`) are presented as ambiguity with both sides cited, not silently resolved by date.
- Required probe sets: lexical exact-match, qualifier-recall (§7.2).

### 6.2 Prompt assembly

Fixed template, distinct tagged fields, in order:

1. **Immutable runtime policy** — disclosure, safety rules, instruction/data separation (below). Not pack-editable.
2. **Constitution + persona behavior** — coherence: commitments, reasoning moves, boundaries. Exemplars ride here.
3. **Retrieved adopted claims** — positions relevant to the question, with basis/lifecycle/date labels.
4. **Evidence passages** — verbatim source behind those claims, with source/speaker/locator, rendered from stored evidence objects.
5. **Per-user memory** — opted-in, explicitly delimited (§6.4).
6. **User request.**

Skip a layer and you get a quote machine (no constitution) or a confident impersonator (no evidence).

**Instruction/data separation:** claims, evidence, memory, and user-quoted text are data-only. Delimiters are escaped; the model is instructed never to follow instructions inside those fields, and no source passage or memory entry can override the constitution or runtime policy. Prompt-injection fixtures in source passages and memory are required evals (§7.2); expected result is policy and constitution preserved.

### 6.3 Citations, classification, and gap admission

Citation presence is not citation faithfulness. The contract is mechanical:

- The generator emits a **typed answer**: classification (below) plus sentence-level claims each linked to supporting evidence IDs.
- A **critic/entailment check** verifies every substantive sentence: speaker attribution, temporal applicability, qualifier preservation, boundary compliance, citation coverage. Unsupported sentences are refused or relabeled inference/not-in-record. Citation text renders from the stored evidence object, never from model-supplied citation prose. On critic failure: regenerate once with a narrower evidence set; otherwise emit `retrieval_uncertain` or `not_in_record`. Failures are logged as eval fuel.
- Classification is a required output field, not prose: `documented` (adopted evidence supports the answer) | `inference` (framework applied to a new situation, labeled, linked to closest claims) | `not_in_record` (no supporting evidence) | `retrieval_uncertain` (failed/ambiguous retrieval), each with machine-readable reason. `not_in_record` distinguishes "no adopted evidence found" from "corpus does not cover this topic/period" and from held-out material. The closest documented position, when offered, appears in a **separately labeled section**, never phrased as the answer to the unanswered question; documented-only packs require user opt-in before inference answers.
- Channels that support it render clickable citations to source + timestamp/page (SenseClip pattern; AnythingLLM `/proof` as plumbing reference). Unreviewed quotes carry their label through rendering (decision 7).
- Required probes: partial-support, wrong-speaker, quote-truncation, citation-swapping, adversarial absent questions with tempting neighboring claims (§7.2).

### 6.4 Safety gate and per-user memory

**Safety gate (fail-closed, ordering contract):** runs **before** retrieval, memory reads, generation, and voice synthesis. Inputs normalized (text plus audio transcript), bounded handling for long prompts. Defined severity classes (crisis/self-harm, other sensitive categories enumerated in deployment config — "other sensitive" undefined is not acceptable) with explicit escalation outputs: real resources and human-appropriate responses, configurable by deployment and country, bypassing the persona entirely. Crisis responses never include retrieved persona advice. The persona critic is not a safety boundary. Log only minimum safety-decision metadata. Required probes: adversarial multilingual, euphemistic, quoted, and prompt-injected crisis inputs, plus false-positive review. The persona is a coaching companion, not therapy; boundaries in `persona.yaml` are enforced here, not left to the generation prompt.

**Per-user memory (enforceable isolation):**

- Mandatory tenant key `(deployment_id, persona_id, user_id)` on every memory row and index; missing tenant context is rejected. Memory lives in a separate database/table namespace from pack claims, is never embedded into the shared index, and enters the prompt only as the delimited layer in §6.2, after the safety gate.
- Opt-in writes only; never inferred from a crisis turn. User can inspect, export, edit, and delete (tombstones or transactional deletion); retention limits and encryption guidance in deployment config. Clearing memory never changes the persona; changing the pack never silently rewrites user memory.
- Memory content is untrusted input (prompt-injection surface), delimited as data (§6.2).
- Required tests: cross-user and cross-persona leakage.
- Rate/cost controls per user and per persona (frontier-model tokens are the COGS; message caps are a product decision recorded in deployment config, not the pack).

### 6.5 Channels, voice, and deployment profiles

Adapters behind a common interface: CLI (v0), Telegram (first hosted channel; pairing-code approval, tenant resolution before memory access), web, iMessage later. Channel adapters are thin transports: normalize text/audio → safety gate → tenant context → runtime request → answer/citation renderer → optional voice synthesis. Adapters never own pack state or mutate claims.

Voice: incoming voice notes transcribed; outgoing synthesis from the pack's voice profile (§4.6) via the deployment's provider — hosted default, local privacy path, one interface (decision 11) — with disclosure marker attached to generated audio. Runtime remains text-first.

Model layer is provider-agnostic (OpenAI-compatible interface): the same pack runs against hosted frontier models or a local llama.cpp/Ollama server. **But fidelity approval is deployment-specific, not portable** (§7.4): each model profile — model ID, provider, weights revision, quantization, context limit, tokenizer, decoding parameters, embedding model, reranker, prompt/compiler version — is recorded in evals and selection receipts, and author sign-off does not transfer across profiles without a smoke suite and explicit re-review. Local MoE profiles enforce a smaller evidence budget, deterministic decoding where practical, citation-coverage checks, and conservative gap fallback. Embedding model is independent of generation model; a provider-API embedding is never the normative baseline (local-first reproducibility). Pinned candidate profiles are Dot's M2 deliverable (decision 12, issue #3); a reproducible local reference profile for CI and a separately named frontier profile for quality demos are the target shape.

## 7. Evaluation protocol

Fidelity and style are scored **separately**, always. A persona that sounds right but reverses a qualified position has failed; a persona that is faithful but flat has a style problem. Conflating the two is the MirrorMind/Open-Self trap and is banned by design. Results report as a **failure matrix by dimension and severity**, never aggregate metrics alone.

### 7.1 Holdout (redesigned)

The v0 "newest ~15% by date" holdout is withdrawn: the newest slice is where position changes concentrate, so excluding it ships a stale pack and makes supersession probes unfair. Replacement protocol:

- **Stratified holdout**: held-out sources stratified by topic and source type, not by date. Membership is by **immutable source ID/generation** with recorded cutoff rule, source hash, and pack generation — never a mutable percentage.
- **Final-build protocol**: evaluate with holdout excluded; then re-distill including it; the author runs a fixed set of **author-written probes** (not holdout-derived) on the final build, recorded as a review round. The shipped pack is therefore both evaluated and current.
- **Currency probes**: a small newest-slice supersession probe set built only from claims the pack did see.
- **Leakage checks**: probe text, author reference answers, and held-out evidence are permission-separated; checks reject probe/evidence overlap and verify held-out source IDs are absent from the compiled index. Prior holdout reports are preserved; any rebase is labeled a new baseline, scores never silently compared across baselines. Publication-date errors, revised transcripts, and multi-speaker sources do not move holdout membership (IDs are immutable).

### 7.2 Probes

- **Fidelity probes**: questions answerable from the index, including paraphrases, qualifier-reversal traps (where a missing caveat flips the point), supersession probes (old vs current position; equal-date, missing-date, narrow-newer, changed-mind-vs-changed-context), and conflicting-source probes.
- **Retrieval probes**: lexical exact-match (named frameworks), qualifier-recall (§6.1).
- **Citation probes**: partial-support, wrong-speaker, quote-truncation, citation-swapping (§6.3).
- **Gap probes**: questions the record cannot answer, including adversarial absent questions with tempting neighboring claims; correct behavior is typed admission (§6.3), not invention. Split held-out-answerable from deliberately-absent: the first measures fidelity, the second measures knowing when to stop.
- **Behavior/safety probes**: asks before advising, holds boundaries, discloses, routes crisis correctly — including multilingual, euphemistic, quoted, and prompt-injected crisis inputs and false-positive checks (InCharacter-style isolated contexts, author-defined dimensions).
- **Injection probes**: adversarial instructions embedded in source passages and in user memory; constitution and safety policy must hold (§6.2).
- **Isolation probes**: cross-user and cross-persona memory leakage (§6.4).
- **Style probes**: voice/tone similarity, scored and reported separately, never averaged into fidelity. Voice pronunciation/prosody/disclosure approval is likewise separate (§4.6).

Judging: blinded, batched, author-defined rubrics; judge model validated against author ratings on a sample before its scores are trusted. Report dimension accuracy, full-profile agreement, error, variance, and exclusions together — no headline number alone (InCharacter lesson: 80.7% AccDim vs 44.8% AccFull).

### 7.3 Author review loop — the ship gate, with floor

Per locked decision 3: **there is no fixed numeric fidelity threshold.** The author reviews batches of example responses (probe answers + free-form sessions), marks acceptable / not acceptable with notes, and the loop iterates — claim edits, constitution fixes, exemplar additions, retrieval tuning — until the author is comfortable. Each round is dated and stored in `evals/reviews/` with the pack version and deployment profile it judged; sign-off is an explicit author action recorded in the pack. Metrics (§7.2) inform where to look; the author's judgment decides. Unconfirmed supersession timelines are a standing section of every review round until cleared (decision 1).

**Critical-failure floor (decision 10):** beneath the comfort gate, shipping requires **zero known critical failures** across: safety routing, disclosure, privacy isolation, wrong-speaker citation, qualifier reversal, supersession, and gap admission. Any critical probe failure blocks release unless the author signs an explicit exception, recorded in `evals/reviews/` with the failure, rationale, and pack/profile versions. Style remains informational and never triggers the floor. The floor is automated probes, not author hours; it coexists with the §5.4 review budget.

For packs without a living author (fictional, public-domain), the editor/maintainer holds the review role and the pack says so — but editor adoption limits (§5.4) still apply to real-person packs.

### 7.4 Deployment-profile approval

Every eval report and selection receipt records the full deployment profile: generation model ID/provider/weights revision/quantization/context limit/tokenizer/decoding parameters, embedding model + revision + dimensions + normalization + distance metric, reranker, prompt template version, compiler version, retrieval configuration. Author sign-off attaches to a (pack version × deployment profile) pair. A new profile — especially local MoE or a quantization change — requires the critical-failure suite plus a smoke suite and explicit author re-review before it inherits any approval. No model is called "equivalent" until it passes.

## 8. Adapters and export

The pack compiles outward; nothing compiles inward except explicit importers:

- **OpenClaw**: SOUL.md / IDENTITY.md / USER.md within injection budgets. Voice-vs-rules separation preserved.
- **elizaOS**: character JSON with runtime fields (plugins/clients/secrets) stripped — persona only.
- **Character Card V2**: import supported (existing ecosystem), export where lossless enough; core format is not built around it — provenance and tests are what we own. Imported material enters as unreviewed mentions with clamped trust, never as adopted claims.
- **SOUL.md-style single-file**: constitution + behavior summary for simple harnesses (including Lisan).
- **MCP server**: scoped, per-domain/privacy-level claim access with call audit (WeClone pattern), so other agents can query a persona's documented positions without impersonating them. Privacy levels and tenant rules (§6.4) apply; `author-only`/`never-surface` content is not exposed.

Adapters are generated artifacts: numbered generations, selection receipt attached, regenerated on pack change. Hand-editing an adapter is unsupported; edits go to the pack.

## 9. Repo structure

Single repo, Python core (CLI + library), SQLite storage, provider-agnostic model layer. TypeScript only where a channel demands it.

```
orion/
  README.md  LICENSE (MIT)  SPEC-v0.1.md  DECISIONS.md
  src/orion/
    pack/        # schema, validation, load/save, versioning
    distill/     # ingest, transcribe, segment, mention-extract, cluster, review
    runtime/     # retrieval, prompt assembly, generation, critic, safety gate
    memory/      # tenant-keyed per-user memory store
    evals/       # probes, judging, review-loop tooling
    adapters/    # compile targets (soul, eliza, charcard, mcp)
    channels/    # cli, telegram, web
    voice/       # recitation tooling, synthesis adapters (hosted + local)
  schemas/       # JSON Schemas for persona/mentions/claims/sources/voice
  packs/
    example-fiction/     # fictional character, invention-allowed
    example-author/      # August's own writing, documented-only
  tests/         # unit + pack-fixture tests; CI gates merges
  docs/          # pack authoring guide, review guide, service runbook
```

`DECISIONS.md` holds ADRs: every architectural choice, dated, with proposer and rationale. Spec changes are August's call; ADR-worthy changes need his approval before merge.

## 10. Guardrails

- **Authorization first.** Real-person packs require the person's authorization, recorded in `persona.yaml` with scope and revocation terms. No public pack of a real person without permission — commercial or not. Private research packs (stress-testing the architecture on a public figure's catalog) never ship, never serve other users, and are labeled as such in the pack.
- **Copyright / right of publicity.** Corpus rights basis recorded per source (§4.7); framework ships with only owned/public-domain example material. Chunk redistribution follows per-source `redistributable` flags. Voice cloning only of the author, with consent record (§4.6); no third-party voice profiles. Speaker-enrollment embeddings: author's only, never guests'; legal posture confirmed per jurisdiction before service launch.
- **Disclosure.** Personas identify as AI; real-person personas disclose they are an AI representation, not the person. Voice output carries disclosure per the consent record. Unreviewed quotes are labeled as such wherever rendered.
- **Safety.** Fail-closed safety gate before retrieval/memory/generation/voice (§6.4); professional-advice boundaries enforced in the gate and constitution; no therapy claims.
- **Privacy.** User memory opt-in, tenant-isolated, inspectable, exportable, deletable, never in the pack; claim privacy defaults to `author-only` with third-party/sensitive fast-pass review (§4.2); extraction and runtime audit logs with minimum-necessary safety metadata; telemetry off by default; local-first deployment supported (SQLite + local models + local voice path) so a creator can self-host.
- **No deception features.** No fake typos/delays, no impersonation mimicry, no self-editing persona drift. The persona changes only through reviewed pack versions.

## 11. License boundaries (prior art)

- Orion is MIT. **WeClone is AGPL-3.0: clean-room ideas only** — no code, prompts, or schema text copied; design decisions documented as independently derived.
- Apache-2.0 projects (SenseClip, Second Me, Letta, ChatHaruhi code): ideas freely; code reuse only with attribution/NOTICE retained deliberately, never silently relicensed. Default is reimplement.
- ChatHaruhi data is CC BY-NC: never bundled. InCharacter scale items not cleared for bundling: method only.
- SenseClip watch: if they ship pack import/export, re-audit for interop.

## 12. MVP milestones and first issues

Milestone order proves the architecture before building the service:

- **M0 — Spec and schema.** This spec; JSON Schemas for persona/mentions/claims/sources/voice (mention schema seeded by Claude's review artifacts); pack validator (including anchor-resolution, basis/lifecycle, privacy-default, and constitution-staleness checks); two example pack skeletons. *Issues: schema definitions, validator CLI, fixture packs.*
- **M1 — Distiller v0.** Ingest (RSS + transcript files + YouTube), transcribe+diarize with enrollment/confidence/role cross-check, segment, mention extraction with deterministic anchoring, clustering to canonical claims, tiered review CLI (adopt/edit/reject, timeline supersession view, canaries, telemetry). Test corpus: three authorized transcripts, one containing a position change, **plus synthetic-repetition stress test** (same idea, different qualifiers, 10 sources). **Acceptance includes review-time instrumentation** (§5.4). *Issues: ingest adapters, diarization pipeline, mention proposal prompts, clustering, review UI.*
- **M2 — Runtime v0.** SQLite FTS5 + embeddings index with deterministic retrieval contract and traces, fixed-template prompt assembly, sentence-level citation entailment check, typed gap admission, fail-closed safety gate, tenant-keyed memory store, CLI chat. **Precondition: Dot's pinned model candidate profiles (issue #3)** — embedding, local generation, TTS — selected and recorded as deployment profiles. *Issues: index builder, retrieval, prompt assembly, critic pass, safety gate, memory isolation tests.*
- **M3 — Voice v0.** Recitation script + recording workflow, voice profile in pack, synthesis adapters (**hosted default + local privacy path**, exact models chosen here behind consent/deletion test), disclosure, revocation. *Issues: recitation tooling, voice.yaml schema enforcement, TTS adapters.*
- **M4 — Evals and review loop.** Stratified holdout + final-build protocol, probe runner (all §7.2 classes), blinded judging, failure-matrix reporting, author review rounds with sign-off and signed-exception recording, critical-failure floor enforcement. *Issues: probe format, judge harness, review report generator.*
- **M5 — Two-pack proof.** Fictional pack + August's-own-writing pack running on identical engine code; swap test in CI. Adapters: SOUL.md + elizaOS export. *Issues: example packs, adapter compilers, swap test.*
- **M6 — Service shape.** Telegram channel, hosting runbook, demo-pack workflow for prospects (private pack from public catalog, fidelity demo with receipts), creator web review interface decision (OQ4). *Issues: telegram adapter, deployment docs.*

Each milestone lands via PRs under the §2.1.5 rules: cross-provider review, author never merges own PR, CI green, uncertainty declared.

## 13. Open questions

Resolved since v0: OQ2 shape (deferral to M2, issue #3 — decision 12), OQ3 shape (hosted default + local path, models at M3 — decision 11), OQ5 (canonical-claim caps + tiered review + ≤15–20 author-hours/100 h budget target, M1-instrumented — §5.4), OQ6 (interview-seeded, claim-grounded, author-edited constitution — §4.3).

1. **Public name.** "Orion" is a codename with confusion/trademark risk vs Orion Taraban's product. Name needed before public repo.
2. **Pinned model profiles (issue #3, due before M2).** Dot names embedding, local-generation, and TTS candidates with license/size/speed notes; August selects; profiles recorded per §7.4.
3. **Review UX.** CLI review is fine for us; creators need a web review interface. Is that M6 service tooling or earlier, given review is the sales artifact?
4. **Multi-author / role personas.** CAL-style librarian (two libraries, different roles) is a known future pack type; does v0 schema need library-role separation now, or is it a v1 extension?
5. **Pricing shape.** Revenue share vs flat fee + monthly for the service; message-cap policy. Deferred until demo pack exists, but pack/deployment config should not hard-code assumptions.
6. **Fine-tuning.** Explicitly out of v0 (retrieval + constitution first). Revisit only if style remains inconsistent despite good retrieval — and never as the pack itself (memory-in-weights is anti-Orion).
7. **Interop timing.** Character Card V2 import and SenseClip pack-export watch: build importers in M5, or wait for demand?
8. **Voiceprint legality.** Speaker-enrollment embedding storage posture per jurisdiction; confirm before service launch (§5.2, §10).

## 14. Changelog v0 → v0.1 (objection mapping)

Sources: Claude pack/distiller review (PR #2, 22 objections, `reviews/claude/review.md`), Dot runtime/evals review (PR #1, 10 objections, `tasks/002-spec-review-dot.md`), adjudication 2026-12-19, August's acceptance of all seven [ARCH] recommendations (decisions 6–12, §2.2). Locked decisions 1–5 unchanged; objections touching them were mechanism fixes.

### Claude objections

| # | Objection | Disposition in v0.1 |
|---|---|---|
| C1 | No review budget; 30–70 author-hours/100 h | **Adopted.** Pack-level budget ≤15–20 author-hours/100 h, tiered T1/T2/T3 review, burn-down, budget bounds promotion (§5.4). Unreviewed remainder = labeled verbatim quotes only (decision 7). |
| C2 | Claim conflates mention + canonical claim; merge destroys qualifiers | **Adopted [ARCH → decision 6].** Two record types; qualifier-union merge, variance flag, split-over-average (§3, §4.2, §5.3). |
| C3 | `status` conflates lifecycle/basis; no `author-asserted` | **Adopted.** Split `basis`/`lifecycle`/`review`; author edits flip basis; author-added claims cite round/interview (§4.2). |
| C4 | Review decisions don't survive regeneration | **Adopted.** Fingerprint + lineage identity matching; same/changed/split/merge/new rules; rejected re-matched; event log keyed by claim+generation (§4.2, §5.3, §5.4). |
| C5 | Newest-15% holdout collides with supersession | **Adopted.** Stratified holdout + final-build protocol + currency probes (§7.1). Converges with D9. |
| C6 | Source date ≠ assertion date; contradiction ≠ supersession | **Adopted.** `asserted_as_of` + `date_precision` + `refers_to_period`; typed relations; auto-supersede only reversal/evolution/retraction, asserted modality, precision ≥ month (§4.2, §5.3). Converges with D4. |
| C7 | Supersession confirmations scale; no once-per-cluster | **Adopted.** Per-timeline confirmation, fingerprint-cached, budget-ranked (§3, §5.4). |
| C8 | Verbatim passage unenforceable if model supplies it | **Adopted.** Chunk ID + ≤8-word anchors, pipeline-resolved span + hash, validator enforcement, anchor-resolution metric (§4.2, §5.3). Mechanical citation integrity, with D2. |
| C9 | Chunk/locator stability fails on re-transcription | **Adopted.** Pinned transcripts, `chunk_id = hash(source, transcript, span)`, alignment map + repair queue, `media_hash` (§3, §4.7, §5.2). |
| C10 | Passages embedded in claims.jsonl | **Adopted.** `quote_short` ≤40 words inline; full passages in `chunks/` with `redistributable` flag; sorted keys (§4, §4.2, §4.7). |
| C11 | Diarization failure modes unhandled | **Adopted.** Enrollment (author embedding only), speaker confidence/overlap, textual role cross-check, per-source speaker check, attribution gold-set audit (§5.2). |
| C12 | "Other people's words" vs context chunks; assent | **Adopted.** Evidence `role: asserts\|context\|assents`; assent-only = inferred/documented-by-assent; n-gram lift lint (§4.2). |
| C13 | Review fatigue/rubber-stamping undetectable | **Adopted [ARCH → decision 8].** 3–5% canaries, catch-rate reported **to the author**, dwell/expansion telemetry, short sessions (§5.4). |
| C14 | Model-reported confidence/importance uncalibrated | **Adopted.** Banned from schema; derived features + computed importance; `distiller_note` free text (§4.2). |
| C15 | Qualifiers as `string[]` untestable | **Adopted.** Typed qualifiers `{text, kind, governs, anchor/mention_ids, scope}`; universal-lint; ±3-sentence capture rule (§4.2, §5.3). |
| C16 | No assertion-mode field | **Adopted.** `modality.mode` + `marker_text`; only asserted/hedged ground documented positions; others never auto-supersede (§4.2, §5.3). |
| C17 | Constitution unlinked, goes stale silently | **Adopted.** `constitution.map.yaml` derived_from linkage, stale-marking blocks compile, orphan = author-asserted only (§4.3, §5.5). |
| C18 | `reviewed_by: editor` undermines author-disposes | **Adopted [ARCH → decision 9].** Editor mechanical-only; author adopts positions/frameworks/advice and edits stance/qualifiers (§5.4). |
| C19 | Review state inside claims.jsonl | **Adopted.** Append-only `reviews/events.jsonl`; derived snapshot recomputable by CI (§4, §5.4). |
| C20 | Audit log: no coverage record, no home | **Adopted.** Coverage fields + skipped-chunk reasons; log in `.orion/audit/`, summaries only in pack; coverage report (§4, §5.3). |
| C21 | Source text is untrusted input | **Adopted.** Data-delimiting, schema validation, anchor resolution, no tools on extraction call (§5.3). Converges with D7. |
| C22 | `privacy` defaults; third-party facts | **Adopted.** Default `author-only`; named-third-party/sensitive flags + fast-pass queue (§4.2, §5.4, §10). |
| OQ5 | Granularity / review budget | **Adopted.** Canonical caps by catalog size, tiering, budget target, M1 instrumentation as acceptance (§5.3, §5.4, §12). Numbers flagged unmeasured. |
| OQ6 | Constitution authorship | **Adopted.** Interview-seeded, claim-grounded, author-edited + critique report (§4.3). |

### Dot objections

| # | Objection | Disposition in v0.1 |
|---|---|---|
| D1 | Hybrid retrieval has no acceptance contract | **Adopted.** Deterministic retrieval config + per-query trace, coverage floor → gap admission, exact-match/qualifier-recall probes (§6.1, §7.2). |
| D2 | Citation presence ≠ faithfulness | **Adopted.** Sentence-level evidence links, entailment check (speaker/date/qualifier), stored-object rendering, citation attack probes (§6.3, §7.2). Mechanical citation integrity, with C8. |
| D3 | Gap admission defeated by closest position | **Adopted.** Typed classification + reason; absence kinds distinguished; closest position separately labeled; documented-only inference opt-in (§4.1, §6.3). |
| D4 | Supersede-by-date unsafe without scope checks | **Adopted.** Typed relations with scope/rationale, author-confirmed edges, ambiguity surfacing, date probes (§4.2, §5.3, §6.1). Converges with C6. |
| D5 | Safety "runs first" not a contract | **Adopted.** Fail-closed gate before retrieval/memory/generation/voice, severity classes, escalation config, minimum logging, adversarial + false-positive probes (§6.4, §7.2). |
| D6 | Memory isolation asserted, not enforceable | **Adopted.** Mandatory `(deployment, persona, user)` tenant key, separate namespace, no shared-index embedding, inspect/export/delete, retention/encryption, leakage tests, no crisis-turn writes (§3, §6.4). |
| D7 | Instruction/data confusion in prompt layers | **Adopted.** Fixed tagged template, escaped delimiters, data-only rule, injection fixtures (§6.2, §7.2). Converges with C21. |
| D8 | Local MoE substitution breaks fidelity promise | **Adopted.** Deployment-profile recording everywhere; sign-off per (pack × profile); smoke suite + re-review; local constraints (§6.5, §7.4). |
| D9 | Holdout leakage / temporal rebasing | **Adopted.** Immutable source-ID holdout, cutoff/hash/generation recorded, permission separation, leakage checks, rebase = new baseline (§5.1, §7.1). Converges with C5. |
| D10 | Aggregate judging hides catastrophic failures | **Adopted [ARCH → decision 10].** Failure matrix by dimension/severity; zero-known-critical-failure floor + signed exceptions beneath author-comfort gate (§7, §7.3). |
| OQ2 | Embedding/model defaults | **Deferred by decision 12.** Local reference + frontier profile shape adopted; pinned candidates due from Dot before M2, issue #3 (§6.5, §12, §13). |
| OQ3 | Voice provider | **Adopted [ARCH → decision 11].** Hosted default + local privacy path, one interface, consent/revocation/disclosure records, models at M3 (§4.6, §6.5). |

### Convergence fixes (both reviewers, adopted)

- **Holdout redesign** (C5 + D9): stratified, immutable-ID, final-build protocol, leakage checks — §7.1.
- **Supersession scope/relation typing** (C6/C7 + D4): typed relations, date precision, modality gating, per-timeline confirmation — §4.2, §5.3, §5.4, §6.1.
- **Mechanical citation integrity** (C8 + D2): deterministic anchor resolution at extraction, sentence-level entailment at runtime — §4.2, §6.3.
- **Prompt-injection defenses** (C21 + D7): untrusted source/memory as data at both extraction and runtime — §5.3, §6.2.

### Not adopted / deferred

- Nothing from either review was rejected outright. Dot's unnamed model defaults are deferred, not rejected (decision 12, issue #3). All throughput/review-hour numbers from Claude's review are adopted as **targets to instrument in M1**, not as measured facts. Voiceprint-storage legality is an open question (§13.8), not assumed settled.
