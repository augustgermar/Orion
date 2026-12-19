# Brief for Dot/Codex — Orion spec review + runtime design

You are one of three agents building Orion (codename), an MIT open-source persona-pack framework. August owns the spec. Thufir is orchestrator/decider with merge authority. You implement and cross-check; you never merge your own PR; your reviewer is a different provider; CI is the arbiter.

Read first: ~/Code/Orion/SPEC-v0.md, prior-art-audit-2026-12-19.md, prior-art-overview-2026-12-19.md.

Locked decisions (do not relitigate): supersede-by-date default with author comfort confirmation in evaluation; voice in v0 via author recitation training; ship gate = author reviewing example responses until comfortable, no numeric threshold; MIT engine + paid creator service; pack is the product, runtimes are adapters. Model layer is provider-agnostic: frontier for distillation, local (Mac Studio Ultra-class) viable for serving/demo, frontier adapter for scale.

Your assignment:
1. Adversarial review of SPEC-v0.md, focused on §6 runtime and §7 evals. Attack retrieval quality, citation faithfulness, gap admission, safety triage ordering, and per-user memory isolation. Where does a local MoE runtime break the fidelity the pack promises?
2. Design runtime v0: SQLite FTS5 + embeddings hybrid, three-layer prompt assembly, documented/inference/gap classification, Telegram adapter shape, voice adapter interface.
3. Answer open questions 2 (embedding/model defaults) and 3 (voice provider: hosted clone vs local open-weight TTS) with a recommendation and reasoning.

Deliverable: a written review with numbered objections (severity + proposed fix), not a rewrite. Declare what you are unsure about. Thufir adjudicates; August decides architecture.

Model: OpenAI Luna (August's choice to maximize token usage).
