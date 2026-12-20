# Orion

**An open-source framework for building persona packs: versioned, author-reviewable records of what a person argues, how they reason, and how they sound — where every claim carries dated provenance back to a source passage.**

Orion turns an *authorized* body of work — lectures, podcasts, essays, interviews, books — into a **persona pack**. A runtime then answers in that person's framework: citing its sources, labeling inference as inference, admitting where the record runs out, and narrating how a position changed over time instead of presenting one timeless view.

> **Status:** early development. M0 (spec, schema, validator, CI) is complete; M0 and M1 (the distiller) are complete; M2 (runtime) is in progress. License: MIT.

## The problem

AI personas of real experts already exist, and they are good at *sounding like* the person. What they generally cannot do is show their work:

- Asked where a claim comes from, they can't point to an episode, a page, or a date — they operate on a distilled "framework" with no searchable archive behind the answer.
- Asked something the person never addressed, they answer fluently in-voice anyway. Inference is presented as position, unlabeled.
- Asked whether a view changed over the years, they have no temporal model — just a current position, applied consistently, with no record of what superseded what.

Style passing as fidelity is the failure mode. A persona that sounds right but reverses a qualified position, invents a stance, or quotes the interviewer as the author has failed in the way that matters — especially when it speaks in a real person's name.

Orion is built so those failures are mechanically checkable, and so the author — not the model — decides what the persona is allowed to say.

## The persona pack is the product

A pack is a git-versioned directory a human can read, diff, and approve:

```
pack/
  persona.yaml          # identity, disclosure, behavior, boundaries, authorization
  constitution.md       # author-approved core: commitments, reasoning moves, tone (3–8k tokens)
  constitution.map.yaml # every constitution statement linked to its source claims
  claims.jsonl          # canonical claims, one per line, full provenance
  mentions.jsonl        # extracted mentions (machine-written extraction layer)
  chunks/               # evidence passages citations point to
  glossary.yaml         # the author's named concepts, in the author's definitions
  exemplars/            # author-approved good exchanges — and plausible-but-wrong ones
  voice/                # voice profile + consent record (author-trained, revocable)
  sources.yaml          # source manifest: provenance and licensing per item
  reviews/events.jsonl  # append-only author review log
  evals/                # probes, holdout definition, dated author sign-offs
  CHANGELOG.md          # pack versions, supersessions, approvals
```

Runtimes — CLI, Telegram, web, voice — are adapters compiled *from* the pack. They are regenerable, numbered, and never hand-edited. The pack is the source of truth, and it doubles as the sales artifact: a creator can read exactly what the system will and won't say in their name, and approve it before it ever answers a user.

### Mentions and canonical claims

Extraction and review are separate layers, because conflating them destroys qualifiers and makes author review impossibly expensive:

- **Mentions** are what the distiller emits: one per occurrence of an idea in one source, with its own qualifiers, modality (asserted, hedged, hypothetical, quoting someone else, retrospective…), speaker attribution, and a verbatim anchor that resolves deterministically against the pinned transcript. Machine-written, not individually reviewed.
- **Canonical claims** are what the author reviews and the runtime serves: one position the author could be asked about by name, aggregating its mentions. When mentions merge, qualifiers **union, never intersect** — "X, but only if Y" never silently becomes "X." Non-overlapping qualifiers are flagged for the author, not averaged away.

Each claim tracks three independent axes: **basis** (`documented` / `inferred` / `author-asserted`), **lifecycle** (`current` / `superseded` / `contested`), and **review state** (`pending` / `adopted` / `rejected`). A superseded claim stays documented — history narration depends on it. Author edits that change a stance flip the basis to `author-asserted`; there are no silent provenance lies. Model-reported confidence scores are banned from the schema; triage uses derived features (mention count, source spread, recency, qualifier variance, anchor resolution).

### Provenance is mechanical, not decorative

- A `documented` claim must have evidence from the author speaking in their own voice, with a span that **resolves deterministically** against the pinned transcript. Passage text is pipeline-derived, never model-authored.
- Other people's words are labeled, never laundered: evidence carries `asserts | context | assents`, and a claim grounded only in assent is marked inferred, with the question shown.
- At runtime, answers are typed and sentence-linked to evidence IDs; an entailment check verifies speaker attribution, temporal applicability, and qualifier preservation before anything ships. Citation text renders from the stored evidence object, never from model-supplied citation prose.

## How the persona answers

Every answer carries a required classification:

| Classification | Meaning |
|---|---|
| `documented` | Adopted, author-reviewed evidence supports the answer. Cited. |
| `inference` | The author's framework applied to a situation the record doesn't cover. Labeled, linked to the closest claims. |
| `not_in_record` | No supporting evidence. The persona says so. |
| `retrieval_uncertain` | Retrieval failed or was ambiguous. No guessing. |

### Framework decision-making, labeled

Most real questions are novel — the author never addressed that exact situation. Orion's answer is not to refuse, and not to fabricate a position. The constitution captures the author's **reasoning moves**: how they frame problems, what they check first, what they'd refuse to assume. The persona applies that framework to the new situation and says, plainly, that this is inference — here is the closest documented position, and here is how the framework extends to your case.

That distinction — *what they said* vs *what their framework implies* vs *the record is silent* — is the core contract. Documented-only packs can require explicit user opt-in before inference answers are given at all.

### Positions have a history

Claims carry dates (with precision), and relations between them are typed: `refines`, `scope-difference`, `evolution`, `reversal`, `retraction`, `returns-to`. Supersede-by-date is the default — the newer position wins — but only where the mechanism is safe: genuine reversal/evolution/retraction, asserted modality on both sides, dates precise to at least the month. Jokes, hypotheticals, retrospectives, and narrower-scope restatements never auto-supersede. Every supersession surfaces in author review as a per-timeline confirmation, and at runtime a history question gets the change narrated, with both sides cited. A→B→A is `returns-to`, not two silent flips.

### The author is the ship gate

There is no fixed numeric fidelity threshold. The author reviews batches of example responses and iterates — claim edits, constitution fixes, exemplar additions — for as many rounds as they want, until the results are acceptable to them. Metrics inform where to look; the author's judgment decides.

Beneath that gate sits a floor: **zero known critical failures** — safety routing, disclosure, privacy isolation, wrong-speaker citation, qualifier reversal, supersession, gap admission — may ship without a signed author exception recorded in the pack. Fidelity and style are scored separately, always, and reported as a failure matrix by dimension and severity, never as one headline number.

Review itself is engineered around the author's scarcest resource, their time: tiered review (full review for constitution-feeding claims, card review for the middle, sampled spot-checks for the long tail), a pack-level review budget, and a queue seeded with 3–5% known-bad **canaries** — reversed qualifiers, misattributed claims, superseded positions presented as current — with the catch-rate reported to the author, so their comfort is demonstrably informed. Editors may dedupe, merge, and fix attribution; only the author adopts positions. Unreviewed material may surface at runtime only as clearly labeled verbatim quotes, never paraphrased into a position.

## What makes this different

Eleven prior-art projects were audited before the spec was written (SenseClip, MirrorMind, elizaOS, Second Me, WeClone, Open-Self, Letta, OpenClaw, AnythingLLM, ChatHaruhi, InCharacter). They split into runtimes treating persona as config/vibe, clones optimizing sounding-like, and research methods. None ships an author-reviewable pack with dated provenance, supersede semantics, and fidelity evals. The closest, SenseClip, distills viewpoints with citations — but they live in database tables, with no portable pack, no author review, and no supersede; its own roadmap lists pack import/export as not done.

Orion's differentiators, concretely:

- **Author-reviewable pack as the product** — portable, git-versioned, diffable; runtimes are adapters.
- **Dated provenance on every claim**, mechanically resolved to a source passage.
- **Documented / inference / not-in-record labeling** as a required output field, not a vibe.
- **Framework application to novel questions**, explicitly labeled as inference.
- **Supersession with typed relations and author confirmation**, not a timeless blended position.
- **Author-comfort ship gate** with canary-protected review and a zero-known-critical-failure floor.
- **Fidelity scored separately from style**, with stratified holdout and a final-build protocol so the shipped pack is both evaluated and current.
- **Voice with consent provenance** — author-trained by recitation, hosted default plus a local privacy path behind one interface, revocable, disclosed.
- **Local-first option**: SQLite storage, provider-agnostic model layer, local generation and voice paths, so a creator can self-host. Fidelity approval is per deployment profile — a pack signed off on a frontier model does not silently inherit approval on a local one.

## Architecture

Three layers, so the pack can be re-distilled with better models later without throwing away author decisions:

- **L0 — raw**: authorized sources, pinned immutable transcripts, mentions, extraction audit log with coverage reporting (recall failure must be auditable, not invisible).
- **L1 — pack**: reviewed canonical claims, constitution, glossary, exemplars, voice profile, evals.
- **L2 — compiled adapters**: runtime index (SQLite FTS5 + embeddings, deterministic retrieval contract with per-query traces), SOUL.md / elizaOS / Character Card exports, MCP server for scoped claim access. Each compile emits a signed selection receipt: what was included, what policy filtered out, which model/prompt/compiler versions produced it.

The **distiller** ingests feeds, transcripts, and documents; transcribes with speaker diarization plus enrollment, confidence, and textual role cross-checks (an interviewer's words must never become the author's claims); extracts mentions with deterministic anchoring; clusters them into canonical claims; detects typed relations; and presents tiered review. Source text is treated as untrusted input throughout — delimited as data, schema-validated, anchor-resolved — so instruction-like text in a transcript cannot create evidence.

The **runtime** assembles a fixed-template prompt (immutable policy → constitution → retrieved adopted claims → evidence passages → per-user memory → request), behind a fail-closed safety gate that runs before retrieval, memory, generation, and voice. Per-user memory is opt-in, tenant-keyed, inspectable, exportable, and deletable — and lives outside the pack, always. A shared pack never contains private chats, credentials, or executable plugins.

Single repo, Python core (CLI + library), SQLite storage, provider-agnostic model layer. Full design: [`SPEC-v0.1.md`](SPEC-v0.1.md). Architectural decisions: `DECISIONS.md`.

## Model requirements

Orion is designed to run small. The runtime's default generator is extractive — answers are assembled from retrieved, cited claim text — so the full pipeline runs with **no LLM at all**; the only model required is the embedding model (BGE-M3, 568M parameters, ~600MB quantized). Fluent generation is a pluggable layer: a 3–4B instruct model at Q4 (~2–2.5GB) is enough to test end to end, a 7–8B at Q4 (~5GB) makes persona fidelity judgeable, and the named local reference profile (Qwen3-30B-A3B, ~18GB at Q4) is a quality ceiling, not a minimum. Citation checking, gap admission, and the safety gate are mechanical, not model-judged, so a small model's failures are caught rather than trusted.

## Status

As of 2026-12-19:

- **M0 — complete.** Spec (v0.1, after adversarial review), JSON Schemas, pack validator (anchor resolution, basis/lifecycle, privacy defaults, constitution staleness), CI with a fail-closed privacy contract — only records explicitly marked `privacy: public` can surface in public retrieval; missing privacy defaults to author-only. Model candidates recorded as an ADR (embedding, local generation, TTS); adoption is the architecture owner's call, deferred.
- **M1 — complete.** Ingest, mention extraction, clustering, and the review CLI merged under cross-provider review (182 tests; supersession gating, timeline confirmation, canary instrumentation, and can-fail regression coverage verified independently).

Test fixtures are synthetic so far, declared as such. Real authorized transcripts are the next corpus step.

## Milestones

- **M0 — Spec and schema.** ✅ Spec, schemas, validator, example pack skeletons, CI.
- **M1 — Distiller v0.** 🔄 Ingest, transcribe/diarize, mention extraction, clustering, tiered review CLI with canaries and review-time instrumentation. Acceptance includes measuring author review cost — no service pricing from unmeasured numbers.
- **M2 — Runtime v0.** Retrieval index with deterministic contract and traces, prompt assembly, citation entailment check, typed gap admission, safety gate, tenant-keyed memory, CLI chat.
- **M3 — Voice v0.** Recitation workflow, voice profile in pack, hosted + local synthesis adapters, disclosure, revocation.
- **M4 — Evals and review loop.** Stratified holdout, probe runner across all failure classes, blinded judging, failure-matrix reporting, author sign-off recording.
- **M5 — Two-pack proof.** A fictional pack and a real-author pack on identical engine code, swap-tested in CI; SOUL.md and elizaOS export adapters.
- **M6 — Service shape.** Telegram channel, hosting runbook, demo-pack workflow, creator web review interface decision.

The eventual business is a service for mid-tier creators — experts with a real back catalog and no tech team — where the engine stays MIT and the paid work is pack building with author review, hosting, safety, and updates.

## Guardrails

- **Authorization first.** Real-person packs require the person's authorization, recorded in the pack with scope and revocation terms. No public pack of a real person without permission, commercial or not. Private research packs never ship and never serve other users.
- **Rights recorded per source.** If a source's licensing basis can't be stated, it doesn't enter the corpus. The framework ships only with owned or public-domain example material.
- **Disclosure.** Personas identify as AI representations, not the person. Voice output carries disclosure. Unreviewed quotes are labeled wherever rendered.
- **Safety.** Fail-closed gate before everything; professional-advice boundaries enforced in the gate, not left to the prompt; no therapy claims.
- **Privacy.** Claim privacy defaults conservative, with a fast-pass queue for named-third-party and sensitive material. User memory is opt-in, isolated, and deletable. Telemetry off by default.
- **No deception features.** No fake typos or delays, no impersonation mimicry, no self-editing persona drift. The persona changes only through reviewed pack versions.
- **License boundaries.** Orion is MIT. AGPL prior art (WeClone) is clean-room ideas only — no code, prompts, or schema text copied. Apache-2.0 projects: ideas freely, code reuse only with attribution deliberately retained; default is reimplement.

## Development

Orion is built in iterative multi-agent loops: a human architecture owner, an orchestrator holding merge authority, and implementers from different model providers who cross-review each other's work — the author of a PR never merges it, CI is the arbiter, and every PR declares what changed, what was not done, and what its author is unsure about. Work state lives in task files and checkpoint commits, so a session hitting its token limit pauses and resumes instead of losing work. The loop has already earned its keep: every milestone PR so far was caught at least once by cross-provider review — a privacy leak, a validator bypass, canaries mutating real claims — before merge.

See `WORKFLOW.md` for the checkpoint/recovery protocol and `tasks/` for per-issue state.

## License

MIT.
