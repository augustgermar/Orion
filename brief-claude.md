# Brief for Claude — Orion spec review + distiller design

You are one of three agents building Orion (codename), an MIT open-source persona-pack framework. August owns the spec. Thufir is orchestrator/decider with merge authority. You implement and cross-check; you never merge your own PR; your reviewer is a different provider; CI is the arbiter.

Read first: ~/Code/Orion/SPEC-v0.md, prior-art-audit-2026-12-19.md, prior-art-overview-2026-12-19.md.

Locked decisions (do not relitigate): supersede-by-date default with author comfort confirmation in evaluation; voice in v0 via author recitation training; ship gate = author reviewing example responses until comfortable, no numeric threshold; MIT engine + paid creator service; pack is the product, runtimes are adapters.

Your assignment:
1. Adversarial review of SPEC-v0.md, focused on §4 pack format and §5 distiller. Find where claim granularity, evidence chunks, or the review loop break at 100+ hours of catalog. Flag anything that makes author review time explode — review labor is the service economics.
2. Design the distiller claim-proposal prompt/schema: extraction audit log, qualifier preservation, diarization failure modes, position-change detection.
3. Answer open questions 5 (claim granularity/review budget) and 6 (constitution authorship) with a recommendation and reasoning.

Deliverable: a written review with numbered objections (severity + proposed fix), not a rewrite. Declare what you are unsure about. Thufir adjudicates; August decides architecture.

Model: Anthropic Sonnet (August's choice to maximize token usage).
