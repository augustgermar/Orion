# Task: 015 book / long-form text adapter
Goal: TXT/Markdown book/essay sources enter the existing pipeline (segment -> extract -> cluster -> review -> index) with provenance at least as strong as transcripts. August decision Dec 21, 2026; Thufir implementing personally.
Acceptance criteria:
- Structure parsing: headings/chapters/sections, paragraphs, block quotes, epigraphs, footnotes; chapter+paragraph locators round-trip to exact paragraph.
- Attribution roles author vs quoted-other vs epigraph vs footnote vs editor; editor front matter excluded by default; non-author never silently author (can-fail tests).
- Canonical pinned artifact: hash/generation/media-hash/producer discipline identical to transcripts; overwrite of different content under same generation refused.
- Manifest book/essay type without fake speakers; rights gate unchanged.
- Paragraph-aware segmentation into existing chunk contract; chunk size per-source-type parameter; book default reported with rationale (not silently 1500).
- Extraction prompt prose-aware; quoted-other/editor spans cannot become author mentions (pipeline-enforced, not prompt-only).
- search_text enriched with structural context; display text verbatim.
- Synthetic fictional book fixture; retrieval probe top-k under FTS alone; end-to-end fixture through clustering + review queue; existing suite green; tests assert.
Status: in-review
Assigned: Thufir (implement); cross-review Dot/Claude after, neither merges
Branch: m2/book-adapter
## Checklist
- [x] Baseline suite green (468 passed at 9931eac)
- [x] book.py parser + pinned artifact
- [x] manifest/schema text source type
- [x] segmentation (per-type chunk size) + chunk search_text/structure
- [x] extraction/coverage/prompt prose roles
- [x] pipeline + CLI dispatch by source type
- [x] index documents search_text enrichment
- [x] synthetic fixture + gold + tests incl. retrieval probe + e2e review
- [x] full suite green, handoff note
## Decisions made
- Book blocks reuse the Turn-shaped unit contract internally with role labels
  (author/quoted-other/epigraph/footnote/editor/heading) derived from
  structure; manifest carries no speakers for book/essay. Canonical text is
  verbatim book text (no synthetic label prefixes polluting evidence).
- Chunks never span excluded (editor/heading) blocks: contiguous-slice
  chunk text must not leak editor prose into evidence.
- Footnotes default to context-only (non-assertable): editor footnotes are
  common; author-footnote positions are a spec question for August.
## Dead ends tried
## Files touched
## Handoff note (update before ending any session)
Done: full v0 scope. 484 tests green (468 baseline + 16 new). CLI smoke:
orion-ingest run on corpus/book gold replay -> 4 mentions, anchors 5/5.
Book chunk default 3000 chars (~500 words, 3-5 paragraphs: claim +
reasoning + qualifying paragraph share a chunk; quarter of extraction
window); essay 2400; transcript unchanged 1500.
Retrieval probe: chapter questions retrieve that chapter's claim/evidence
top-3 with embedding lane degraded (FTS alone), asserted in tests.
Next: cross-review (Dot/Claude), Thufir adjudicates/merges. No push/PR yet.
Unsure (August/spec questions): (1) footnotes default context-only —
author footnotes may carry positions; (2) introduction/preface/foreword/
afterword headings default editor unless manifest author_sections or
role marker — author-written prefaces need the override; (3) inline
quotation inside author paragraphs relies on extraction modality, not
deterministic splitting.
