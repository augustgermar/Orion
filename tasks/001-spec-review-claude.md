# Task: Claude spec review (pack + distiller)
Goal: adversarial review per brief-claude.md
Acceptance criteria: numbered objections with severity + fix; open questions 5,6 answered
Status: in-review
Assigned: Claude
Branch: review/claude-spec
## Checklist
- [x] Read SPEC-v0 + audits + brief + workflow
- [x] Draft §A objections (pack/claims/evidence)
- [x] Draft §B objections (distiller/review loop)
- [x] Distiller claim-proposal schema + prompt (reviews/claude/)
- [x] Answer OQ5 and OQ6
- [x] Run checks (JSON validity of schema examples)
- [x] Push + open PR (do not merge): https://github.com/augustgermar/Orion/pull/2
- [ ] Review delivered
## Decisions made
- Review unit = canonical claim cluster; mentions split from claims (review.md #2). Flagged [ARCH] for August.
- Did not relitigate locked decisions; #5/#6/#7 target mechanisms only.
- check.py needs jsonschema; ran it in a scratchpad venv (not installed system-wide).
## Dead ends tried
- System python lacks jsonschema; no repo CI exists yet, so no CI result to cite.
## Files touched
- tasks/001-spec-review-claude.md
- reviews/claude/review.md (deliverable)
- reviews/claude/mention.schema.json, example-mention.json, check.py (checked: passes; mutated example fails as expected)
- reviews/claude/distiller-prompt.md
## Handoff note
Done: review, schema/prompt design, OQ5/OQ6 written and checked; push + PR next
Next: Thufir adjudicates; August decides [ARCH] items (#1.3 unreviewed chunks at runtime, #2 mention/claim split, #13 canary visibility, #18 editor role)
Unsure: all throughput numbers are unmeasured assumptions; compression ratio; voiceprint legal posture
