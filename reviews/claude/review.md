# Adversarial review of SPEC-v0 — §4 pack format, §5 distiller

Reviewer: Claude (Sonnet 5.5). Branch `review/claude-spec`. Date: 2026-12-19.
Scope per `brief-claude.md`. Locked decisions are **not** relitigated; where an objection touches one, it targets the *mechanism*, and I say so. Thufir adjudicates; August decides architecture. Items marked **[ARCH]** need August.

Companion files in this directory: `mention.schema.json` (distiller output schema), `example-mention.json`, `distiller-prompt.md` (proposal prompt), `check.py` (validates the schema and example).

## 0. Summary

The spec's design is sound at 5–10 hours of material. At 100+ hours it breaks in three connected places, all of which come from one root cause: **a claim is modeled as both the thing the author reviews and the thing that is extracted once per source.** Those are different objects. Extraction produces *mentions* (one per occurrence, many per idea). Review should happen on *canonical claims* (one per idea, aggregating mentions). Without that split:

- the candidate list is ~2,000–4,000 items, each needing a human decision (review time 30–70 h; objection 1);
- merging duplicates silently drops qualifiers, which is the failure the project exists to prevent (objection 2);
- re-distilling with a better model throws away all review work (objection 4).

Top five, in priority order: **1** (review budget), **2** (mention vs claim), **3** (lifecycle and epistemic status conflated), **4** (review state doesn't survive regeneration), **5** (holdout vs supersession).

| # | Severity | One-line |
|---|---|---|
| 1 | Critical | No review budget; per-claim review is 30–70 author-hours per 100 h catalog |
| 2 | Critical | Claim conflates mention and canonical claim; merge destroys qualifiers |
| 3 | High | `status` mixes lifecycle (superseded) with epistemic basis (documented/inferred); no `author-asserted` |
| 4 | Critical | Review decisions don't survive re-distillation or source regeneration |
| 5 | High | "Newest 15%" holdout is exactly where supersessions live; pack ships stale or evals are unfair |
| 6 | High | Supersession model: source date ≠ assertion date; "contradiction" ≠ "supersession" |
| 7 | High | Supersession confirmations scale with catalog; no once-per-cluster rule |
| 8 | High | Verbatim-passage rule is unenforceable if the model supplies the passage |
| 9 | High | Chunk/locator stability claim fails when transcripts regenerate; no transcript pinning |
| 10 | Medium | Passages embedded in claims.jsonl: git noise, size, and contradicts §4.7 non-redistribution |
| 11 | High | Diarization failure modes unhandled (assent, quoting, mislabel, role play) |
| 12 | High | Spec rule "other people's words never enter claims" conflicts with context-preserving chunks |
| 13 | High | Review fatigue: rubber-stamping undetectable; no canaries, no attention telemetry |
| 14 | Medium | Model-reported `confidence`/`importance` are uncalibrated and used for triage |
| 15 | Medium | Qualifiers as `string[]` can't be bound to evidence, typed, or tested |
| 16 | Medium | No assertion-mode field (hedged/humorous/hypothetical/devil's-advocate/quoting) |
| 17 | High | Constitution not linked to claims; goes stale silently; 400→5k token compression loses qualifiers |
| 18 | Medium | `reviewed_by: editor` undermines "author disposes"; who may adopt what is unspecified **[ARCH]** |
| 19 | Medium | Review state in `claims.jsonl` makes every adopt a diff on the content file |
| 20 | Medium | Extraction audit log has no coverage record (can't audit recall) and no home (size, corpus text) |
| 21 | Low | Source text is untrusted input to the extraction prompt |
| 22 | Medium | `privacy` defaults and third-party facts: no default-conservative rule |

## 1. Objections, §4 pack format

### 1. No review budget; per-claim review explodes — **Critical**

Spec: §5.4 "per proposed claim… adopt/edit/reject" with the passages in context; OQ5 defers sizing to M1.

Arithmetic (assumptions stated; all unmeasured): 100 h of speech ≈ 900k words. A recall-oriented extractor yields 20–40 candidate claims per hour of source → **2,000–4,000 candidates**. After a good dedupe maybe 40–60% survive as distinct → 1,000–2,000 distinct. At 45 s per card (read claim, read one passage, decide) that is **12–25 h**; at the 60–120 s a careful review of qualifiers actually takes, **17–65 h**. Add supersessions and constitution and the service is selling 30–80 hours of a busy expert's time per pack. Mid-tier creators will not do it; they'll bulk-adopt, and review becomes theatre (objection 13).

Fix (stays within locked decisions; bulk-adopt-per-source-with-passages-visible is already allowed, this generalizes the unit):
1. Review unit becomes the **canonical claim cluster** (objection 2), not the mention. Target 300–600 canonical claims per 100 h, not 2,000+.
2. **Tiered review**, ordered by importance × risk × novelty:
   - T1 (~60–100 claims): feed the constitution; full review, edit allowed.
   - T2 (~200–400): card review, one best passage shown, expand on demand.
   - T3 (long tail): cluster-level adopt with sampled spot-check and canaries (13). Unreviewed material stays out of the claim layer.
3. **Pack-level review budget set up front** (e.g. ≤ 15–20 author-hours per 100 catalog hours ≈ 9–12 min per catalog hour). The budget determines how far down the ranked list the distiller promotes into review; the remainder stays as mentions, retrievable only as verbatim quotes with citation, never as "positions" **[ARCH]**: whether unreviewed raw chunks may surface at runtime at all.
4. Review order is active: highest-impact first, with a visible burn-down. Do **not** make "stop when rejection rate < x" a ship gate (decision 3 forbids numeric gates on fidelity); it is only a guide to when more review has low yield.

Unsure: every number above. M1 must instrument seconds/decision, edit rate, reject rate, per-tier yield, canary catch rate before any pricing is set.

### 2. Claim conflates mention with canonical claim; merge destroys qualifiers — **Critical**

Spec: §4.2 one object per claim with an `evidence[]` array; §5.3 per-source pass then "merge duplicates".

Problems at scale:
- An idea an author repeats 40 times yields 40 per-source claims and a merge step. Merge produces one `stance` sentence from 40 variants. The qualifiers in mention 7 ("…unless the team is under five people") vanish if the merge model writes a clean summary. A lost qualifier is a reversed claim at runtime — the exact trap the evals test for, now created *upstream* of the evals.
- `evidence[]` grows unbounded or gets truncated arbitrarily.
- There is no place for "this phrasing appears only in 2019".

Fix **[ARCH]**: two record types.
- `mentions` (machine-written, immutable per generation, not reviewed individually): one per occurrence, with its own qualifiers, modality, verbatim anchor. Lives with L0/derived data, not hand-edited.
- `claims` (canonical, reviewed): `stance`, `qualifiers[]` each carrying `mention_ids` (which mentions asserted it) and a `scope` of `always | most | some-sources`, `evidence[]` = K representative passages (K ≤ 3–5, chosen to cover qualifier variance) + `mention_count` + `source_spread` + `first_seen/last_seen`.
- **Merge rule: qualifier union, never intersection**, plus a lint: if two merged mentions have non-overlapping qualifiers, the claim is flagged `qualifier-variance` and shown to the author as such. The merge model must *list* qualifier differences, not resolve them.
- Claims that differ only by qualifier may be *separate* claims linked `refines`; prefer splitting over averaging.

### 3. `status` conflates lifecycle with epistemic basis; missing `author-asserted` — **High**

Spec: `status: documented | inferred | superseded`; `review: pending | adopted | rejected`.

- `superseded` is lifecycle; `documented/inferred` is basis. A superseded claim is still documented. Today a supersession overwrites the basis, losing information the runtime needs to narrate history ("he said X in 2019, documented").
- The author's **edit** action changes content beyond the source; the claim then no longer matches its evidence yet keeps `documented` and a passage. That is a silent provenance lie. Also the author will *add* claims from memory ("I always tell clients…") that have no passage.

Fix: split into `basis: documented | inferred | author-asserted`, `lifecycle: current | superseded | contested`, `review: pending | adopted | rejected | edited-pending-confirm`. Rule: an edit that changes `stance` or removes/adds a qualifier flips `basis` to `author-asserted` unless the author re-links evidence; evidence stays attached as "origin", flagged as no-longer-verbatim-supporting. `author-asserted` claims cite the review round or interview recording as source (see OQ6).

### 4. Review decisions do not survive regeneration — **Critical**

Spec: §3 layering ("raw sources retained so pack can be re-distilled with better models, generations numbered"); §5.1 re-ingest = new generation; claim ids `clm_01J…` are fresh ULIDs.

When a better distiller ships (and the service promises updates), every claim is re-proposed with new ids; no mapping to prior adopted/rejected decisions. Either all review work is lost (service economics broken, the author reviews the same 400 claims again), or someone invents ad hoc matching in M4 after the schema has frozen. Same issue when a source is re-transcribed: evidence loci break (9).

Fix: define **claim identity matching** now, in the schema: `fingerprint` (normalized stance embedding + topic key + top evidence chunk hashes) and a `lineage: {prior_ids, match_score, match_kind: same|changed-qualifiers|split|merge}` on each regenerated proposal. Rules: same → carry review state forward, no re-review; changed-qualifiers/split/merge → pending with diff shown to the author; new → pending. Rejected claims are re-matched too, so the author is never re-asked a question they already answered. Reviewed state lives in an append-only event log (19), keyed by claim id + generation.

### 5. Holdout "newest 15%" collides with supersede-by-date — **High**

Spec: §7.1 holdout is the newest slice by date, excluded from distillation. Decision 1 makes newer win.

Positions change over time, so the newest slice is where reversals concentrate. Excluding it means the pack's "current" position is the *old* one; supersession probes over the holdout are judged against positions the pack was forbidden to see. Either the persona fails fairly-built probes (noise indistinguishable from real failure), or someone quietly includes the holdout "for the shipped build", and the shipped pack was never evaluated. Also, the shipped pack is stale by 15% of the catalog by design.

Fix (mechanism only; the author-comfort gate is untouched): holdout = **stratified by topic and source type**, not by date; plus a **final-build protocol**: evaluate with holdout excluded, then re-distill including it, and have the author run a fixed set of author-written probes (not holdout-derived) on the final build, recorded as a review round. Keep a small newest-slice "currency probe" set for supersession, built from claims the pack *did* see.

### 6. Supersession model: source date ≠ assertion date; contradiction ≠ supersession — **High**

Locked: supersede-by-date is default. I challenge only what "date" and "contradicts" mean, which the default cannot work without.

- `valid_from` is described as source date. Wrong when: a 2024 episode retells a 2015 view ("back in 2015 I thought…"); a book is published years after writing; a re-uploaded or re-published essay; a talk re-given; undated sources. Date precision varies (year only for books).
- Newer-wins on a *contextual* difference is a false supersession: different audience (founders vs engineers), devil's-advocate, hypothetical, a joke, a narrower scope. The author must then un-supersede, and un-supersession (reversible, per spec) multiplies review work.
- A→B→A reversals, partial refinement ("still believe X, but not for reason Y").

Fix: fields `asserted_as_of` (date + `date_precision: day|month|year|unknown`), `refers_to_period` (for retrospectives), and a typed `relation` between claims: `refines | scope-difference | evolution | reversal | retraction | returns-to`. **Auto-supersede only for `reversal`/`evolution`/`retraction` where both sides' modality is `asserted` and both dates have precision ≥ month**; everything else becomes a `contrasts_with`/`refines` link (both claims stay current) and is shown as such. Unknown/low-precision dates never auto-supersede; route to author. Design in `distiller-prompt.md` §4.

### 7. Supersession confirmations scale with the catalog; no once-per-cluster rule — **High**

Spec: §7.3 "Supersessions awaiting comfort confirmation are a standing section of every review round until cleared."

If the distiller proposes pairwise supersessions, a 100-hour author with views that drifted has dozens to hundreds. Every re-distill regenerates them (4), re-opening confirmed ones.

Fix: confirm per **position timeline** (cluster), one card showing A (dates) → B (dates) → …, one decision, cached by timeline fingerprint; re-detection against a confirmed timeline is silent unless new material changes it. Supersessions are also review-budget items (1): rank by retrieval impact (topics users ask about).

### 8. "Verbatim passage" rule is unenforceable if the model supplies the passage — **High**

Spec: §4.2 "documented claim must have ≥1 evidence entry with verbatim passage and locator"; §5.3 "anchored to evidence chunks with verbatim passages".

LLMs paraphrase when asked to quote, and quietly "fix" disfluencies. A validator can't tell a lightly edited quote from a real one unless it checks against the transcript.

Fix: the model returns **chunk id + start/end anchor snippets (≤ 8 words each)**; the pipeline resolves the span deterministically against the pinned transcript and stores `char_start/char_end` + `span_hash`. The passage text is derived, not model-authored. Validator fails any documented claim whose span doesn't resolve (exact or normalized-whitespace match). Report anchor-resolution rate as a distiller health metric (target, to be measured; expect 95%+ on good prompts).

### 9. Chunk/locator stability fails when transcripts regenerate — **High**

Spec: §5.2 "chunk IDs stable across re-runs".

Whisper models, diarization versions, and VAD settings change word boundaries and timestamps; "deterministic segmentation" over a changing transcript yields different chunk ids. Locators like `00:14:32–00:16:05` drift. Audio-timestamp locators also break if the source media is re-edited.

Fix: transcripts are **pinned immutable artifacts** (`transcript_hash`, producing model + params recorded). `chunk_id = hash(source_id, transcript_hash, span)`. Re-transcription = new transcript generation with an **alignment map** (old span → new span by text match + timestamp proximity); evidence re-anchors automatically, failures go to a repair queue. Claims reference `{source_id, transcript_hash, chunk_id}`. For text sources, hash the extracted text and keep page/paragraph locators. Also record `media_hash` so a re-edited upload is detectable.

### 10. Passages embedded in claims.jsonl — **Medium**

Spec: §4.2 verbatim passage inline; §4.7 "Corpus content itself is not redistributed with the framework".

Inline passages make claims.jsonl multi-MB at scale, and one-line-per-claim JSONL diffs are unreadable (a change in one passage rewrites a huge line), against "every change is a diff a human can read". They also quietly redistribute corpus text wherever the pack goes (hosting, the sales artifact shown to prospects), contradicting §4.7 for non-owned sources.

Fix: `claims.jsonl` carries `{chunk_id, span, span_hash, quote_short (≤ 40 words)}`; full passages live in `chunks/` (content store, may be git-ignored or LFS, with `redistributable` flag derived from `sources.yaml` rights basis). Pretty-printed per-claim files or sorted-key JSONL with one field per line would improve diffs; at minimum sorted keys and stable ordering.

## 2. Objections, §5 distiller and review loop

### 11. Diarization failure modes unhandled — **High**

Spec: §5.2 "speaker diarization — non-negotiable". Diarization is necessary, not sufficient. Failure modes the pipeline must detect or route:

1. **Cluster→name mapping errors**: clusters are anonymous (SPEAKER_00); mapping to "author" is a guess, wrong when the author speaks second, a guest talks more, or two clusters are the same person. Swap mid-file after a drop/reconnect.
2. **Overlap/crosstalk**: interruptions are assigned to one speaker; the "completed" sentence belongs to the wrong person. Disagreements — the most claim-dense moments — have the most overlap.
3. **Assent**: Interviewer: "So you'd say teams should never skip retros?" Author: "Exactly." The proposition is the interviewer's words; author's contribution is "exactly".
4. **Voice-in-voice**: author reads a critic's email aloud, role-plays a client, quotes a book, plays a clip, mimics a position to refute it. Diarization labels it author.
5. **Co-hosts/panels** where the author is one of many; **ad reads/intros** by someone else; **call-in** audio with poor SNR.
6. **Platform captions** (YouTube auto-captions) have no speakers at all; text sources have an analogue: **quoted/block-quoted others**, epigraphs, interview transcripts with misformatted speaker lines, ghostwritten or co-authored chapters.
7. Errors **correlate with value**: low-confidence diarization is concentrated in the conflict-heavy parts.

Fixes:
- **Enrollment**: author supplies or confirms a clean reference sample (consistent with voice consent, §4.6; store only the author's embedding; do not store guests' voiceprints). Map by similarity, never by order.
- **Per-chunk `speaker_confidence`** (system-computed, not LLM) and `overlap_ratio`; a claim whose supporting evidence falls under a threshold is flagged and cannot be bulk-adopted.
- **Textual cross-check**: a cheap LLM pass labels each turn's *role* (question / answer / reading-aloud / quoting / ad) from text alone; disagreement with the acoustic label flags the chunk.
- **One-time speaker check per source**, ~30 s: author listens to one clip per speaker cluster and confirms the name. This is cheap relative to its leverage.
- Extraction prompt receives speaker roles and **must output `speaker_role` and `modality` per mention**, with `quoting-other` and `assents-to-other` as first-class modes (16). Assent mentions are never `asserts` evidence; see 12.
- Metric: sample-audit speaker attribution on a gold set of ~20 clips per corpus as a release check for the diarization stage.

### 12. "Other people's words never enter claims" vs context-preserving chunks — **High**

Spec: §4.2 "other people's words never enter the author's claims"; §3/§5.2 chunks preserve the surrounding exchange.

The rule is right but ambiguous: the *interviewer's question* is in the evidence chunk by design. And assent (11.3) is a legitimate source of an author position with the proposition in someone else's mouth. Banning it loses real positions; permitting it unmarked attributes interviewer phrasing to the author.

Fix: evidence entries get `role: asserts | context | assents`; `speaker` stays mandatory. A claim whose only evidence is `assents` is `basis: inferred` (or `documented-by-assent`), displayed with the question visible and the stance **restated in the author's own words where available**. Validator: at least one `asserts` entry for `documented`. Stance text must not contain n-gram-level lifts from `context` speakers (cheap lint).

### 13. Review fatigue and rubber-stamping are undetectable — **High**

Spec: §5.4, §7.3. Review labor is the product, and its failure mode is silent: adoption rate drifts toward 100% as fatigue sets in, decision time falls to 3 s, and the pack's "author-approved" label becomes false. The spec has no measure of review quality; decision 3 makes the author's comfort the gate, which makes attention the single point of failure.

Fix:
- **Canaries**: seed the review queue with a small number (e.g. 3–5%) of known-bad items (reversed qualifier, interviewer's claim attributed to author, superseded position presented as current), generated by perturbing real claims. Report canary catch rate per session. Missed canaries trigger a "slow down" prompt and are visible to the service operator. Canary items are labeled in the audit trail and never enter the pack.
- **Telemetry in review events**: dwell time, evidence expanded?, edit vs adopt. Sessions longer than N minutes show a break suggestion; adoption without evidence expanded is logged (and bulk-adopt is already logged, §5.4).
- Review in **short sessions** (15–20 min cards), not marathons; the burn-down is visible.
- This gives August a non-numeric-gate way to protect decision 3's integrity: comfort is the gate, canary catch rate is evidence the comfort was informed. **[ARCH]** whether that evidence is shown to the author or only the operator.

### 14. Model-reported confidence/importance — **Medium**

Spec: §4.2 `confidence`, `importance` floats; used implicitly for triage.

Self-reported LLM confidence is poorly calibrated and unstable across model versions; ranking review by it will hide the worst items behind high-confidence wrong claims.

Fix: remove model-reported confidence from the schema. Use **derived features**: `mention_count`, `source_spread`, `recency`, `qualifier_variance`, `speaker_min_confidence`, `anchor_resolved`, `modality_mix`. `importance` = centrality (mention frequency × topic-cluster size × retrieval hit rate from probes), computed. Keep a free-text `distiller_note` for uncertainty (a model saying *why* it is unsure is usable; a float is not).

### 15. Qualifiers as `string[]` — **Medium**

Spec: §4.2 `qualifiers: ["conditions/caveats"]`. Strings cannot be tied to the passage that contains them, can't be typed, and can't be tested. Qualifier-reversal probes (§7.2) need to know *what the qualifier governs*.

Fix: `qualifiers: [{text, kind: condition|scope|exception|hedge|audience|temporal, anchor, governs: stance|reasoning}]` with anchor resolved like evidence (8). Lint: stance sentence must not contain unqualified universals ("always", "never", "all") when any qualifier of kind `scope|exception` exists; flag for the author. Distiller prompt MUST be instructed that qualifiers within ±3 sentences of the assertion, including those *after* it ("…, but only if"), are part of it.

### 16. No assertion-mode field — **Medium**

A distilled "stance" of a sarcastic aside, a hypothetical, a steelman, or a "some people say" reads identically to a committed position. Add `modality.mode: asserted | hedged | speculative | hypothetical | rhetorical | humorous | devils-advocate | quoting-other | assents-to-other | retrospective`, with `marker_text`. Only `asserted`/`hedged` can be `documented` positions; `hedged` carries its hedge as a qualifier. Auto-supersede ignores others (6).

### 17. Constitution unlinked to claims — **High**

Spec: §4.3: author-approved, 3–8k tokens, "distiller proposes a draft from adopted claims", changes need sign-off.

- Compressing 300–600 claims into ≤ 8k tokens is the stage where qualifiers die; it is also always in context, so its errors are applied to every answer.
- Nothing links constitution sentences to claims. When a claim is superseded/rejected/edited, the constitution silently stays stale (WeClone's summary-invalidation idea, which the spec cites in §1, isn't specified in §4.3).

Fix: every constitution statement carries `derived_from: [clm_…]` (a sidecar `constitution.map.yaml` or inline HTML-comment tags); lint marks the constitution `stale` when any source claim changes lifecycle/review/content, and blocks compile until the author re-confirms the affected statements. Orphan statements (no claims) are permitted only as `author-asserted` with a reference to the interview/round that produced them.

### 18. `reviewed_by: editor` vs "author disposes" — **Medium [ARCH]**

Spec: §4.2 `reviewed_by: author | editor name`; §5.4 "the author disposes"; the service sells pack-building labor. If a service editor can adopt claims, "author-approved" is false for them; if they can't, review hours stay with the author, which is the scarce resource. Recommend: editors may **dedupe, merge, reject extraction errors, fix attribution** (mechanical roles; logged) and **pre-sort** the queue; only the author adopts anything of `type: position|framework|advice-pattern` and edits anything that touches stance/qualifiers. This preserves decision 3 and moves the mechanical work, which is most of the card volume, off the author.

### 19. Review state inside claims.jsonl — **Medium**

Spec: §5.4 "review state lives in claims.jsonl + evals/reviews/". Every adopt rewrites a content line, so content diffs and approval diffs are mixed; with 500 adoptions the claims diff is unreadable. Provide `reviews/events.jsonl` (append-only: claim id, generation, action, actor, timestamp, dwell, note); `claims.jsonl` carries a derived `review` snapshot that CI can recompute from events. Edits to content remain in claims with the previous version retained in the event record.

### 20. Extraction audit log has no coverage record and no home — **Medium**

Spec: §5.3 "every model call recorded (model, version, prompt hash, source, output)". That proves origin of what was extracted but not what was **missed**; recall at 100 h is the invisible failure (the author never sees claims never proposed). Also, the log embeds corpus text and is large; it can't live in the shareable pack. Fix: per call, additionally record `chunks_in`, `chunks_with_mentions`, `chunks_skipped[{id, reason}]` (see `distiller-prompt.md` §6), token counts, temperature, seed if available, retry count. Store under the L0 workspace (`.orion/audit/`), keep only per-pack summaries (hash tree root, counts) in the pack. Enables a coverage report: "12% of author speech in source S produced no mention; here are 20 random skipped chunks" for sampling.

### 21. Source text as untrusted input — **Low**

Transcripts and web essays can contain instruction-like text (ad reads, "ignore previous…", quoted prompts). The extraction prompt must delimit source text as data and the output must be schema-validated and anchor-resolved (8) so injected content cannot create evidence. Don't give the extraction call tools.

### 22. `privacy` defaults and third-party facts — **Medium**

`privacy: public | author-only | never-surface` has no stated default and `type: fact` claims will include health, family, named third parties, finances. Default should be `author-only` until the author sets it; the distiller flags mentions of named non-public individuals and sensitive categories to a **separate fast-pass queue**. Cheap to do at extraction time, very expensive to retrofit after a persona repeats a client's name.

## 3. Open questions

### OQ5 — Claim granularity and review budget (recommendation)

**Granularity**: one canonical claim = one *position the author could be asked about by name*, including its qualifiers, in one or two sentences. Mentions underneath are unbounded. Do not set a claims-per-hour target at the *mention* level; set it at the canonical level and as a **cap**:

| Catalog | Canonical claims (target) | T1 / T2 / T3 | Author review hours (target) |
|---|---|---|---|
| 5 h (M1 test corpus) | 30–60 | all T1/T2 | 1–2 |
| 100 h | 300–600 | 80 / 300 / rest | 15–20 |
| 300 h | 600–1,000 (diminishing: repeats) | 100 / 400 / rest | 25–30 |

Review-time composition for 100 h (estimates): T1 80 × ~3 min = 4 h; T2 300 × ~45 s = 4 h; T3 sampling/cluster adopt ~1 h; supersession timelines 30 × 2 min = 1 h; speaker checks 1–2 h; constitution 3–4 h; exemplar/eval rounds 4–6 h. Total ≈ 18–22 h. The *claim count grows sublinearly* with catalog hours because ideas repeat; this is what makes 300 h affordable.

Rationale: review time is the cost, so set the budget first and let it bound promotion rather than discovering the bill afterwards. Everything else (mentions) is kept, searchable as quotes, and promotable later.

**To measure in M1 (acceptance criteria)**: seconds per decision by tier, edit/reject rate, mention→claim compression ratio, canary catch rate, anchor-resolution rate, claims per hour by source type (lecture vs interview vs essay). Revisit the table with data; don't price from it.

Unsure: the compression ratio (mentions→canonical) is the load-bearing number and I have only intuition for it; interview-heavy corpora may compress worse. Tiering thresholds are guesses.

### OQ6 — Constitution authorship (recommendation)

Neither pure option. **Interview-seeded, claim-grounded, author-edited:**

1. After T1 claims are reviewed (not before), run a **60–90 minute structured interview** (voice, transcribed; ~15 prompts: what do you always tell people? what do you refuse to say? what do people get wrong about you? where have you changed your mind? when do you say "it depends"?). The transcript is a new source (author is the speaker, `basis: author-asserted`).
2. The distiller drafts the constitution from the **interview plus adopted T1 claims**, every statement tagged `derived_from` (17). It also emits a **critique report**: adopted high-importance claims *not represented*, and statements with *no* claim support.
3. The author edits; sign-off recorded; CHANGELOG entry.

Why not distiller-drafted from claims alone (spec's assumption): the constitution is the highest-leverage, always-in-context artifact; drafting it from the author's corpus anchors them to what is already there (acceptance bias), and compression from hundreds of claims is where qualifiers are lost. Why not author-from-scratch: blank-page problem is acute for the target customer (mid-tier experts, little time) and loses the corpus's evidence. The interview is a fast, high-signal way to obtain what the catalog can't give: the author's *own summary of what matters*, which is the right shape for a constitution.

Unsure: untested; interview quality depends on the interviewer prompts, and authors may describe an idealized self that conflicts with their corpus. That conflict is useful: the critique report surfaces it, and the author decides which is true.

## 4. Things I looked for and did not object to

- Pack as directory with schema validation; compiled adapters as non-source-of-truth; selection receipt.
- Three-layer prompt design (constitution/claims/evidence). Scaling issue is retrieval budget only, covered by claim-count cap.
- Style/fidelity separation in evals.
- Sourcing / licensing manifest.

## 5. What I did not review (out of scope or not enough information)

- §6 runtime (retrieval quality, critic pass cost), §8 adapters, §10 guardrails beyond privacy defaults, §12 milestone sequencing. Two notes: M1 as written has no review-time instrumentation (add to acceptance); the three-transcript test corpus is too small to expose objection 1 or 2, so add one synthetic-repetition stress test (the same idea asserted with different qualifiers in 10 sources).
- Legal posture of storing a voiceprint embedding for enrollment (11). I assumed author consent covers it; someone with legal expertise should confirm per jurisdiction.

## 6. Where I am unsure (summary)

- All throughput and time numbers (assumptions stated inline, unmeasured).
- Whether unreviewed mention chunks may surface at runtime (1.3) — product/safety call.
- Whether the two-record-type split (2) is too heavy for v0; a minimal version is `claims` + `evidence_index` where per-mention qualifiers are kept in the evidence entries. I'd still pay for the split now because schema migration after M1 is expensive.
- Claim identity matching (4): embedding+hash matching will have a miss rate; unmatched cases fall back to re-review, which is safe but costly.
- Canary generation by perturbing real claims could itself produce subtle confounds; needs a trial.
