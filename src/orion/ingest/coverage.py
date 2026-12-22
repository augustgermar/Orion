"""Coverage report (SPEC-v0.1 §5.3): recall failure must be auditable, not invisible."""
from __future__ import annotations

import json

from orion.pack import spans as _spans

from .extract import SourceExtraction
from .segment import Chunk
from .transcript import Transcript

SAMPLE_N = 5


def _rank_key(s: str) -> str:
    return _spans.sha(s)  # deterministic pseudo-random order


def build_report(t: Transcript, entry: dict, chunks: list[Chunk], ex: SourceExtraction, opt) -> dict:
    from .manifest import author_labels
    author = author_labels(entry)
    by_id = {c.chunk_id: c for c in chunks}
    # --- chunk accounting
    with_m = sorted(c for c, st in ex.chunk_status.items() if st["state"] == "mention")
    skipped = [{"id": c, "reason": st["reason"]} for c, st in sorted(ex.chunk_status.items()) if st["state"] != "mention"]
    reasons: dict[str, int] = {}
    for s in skipped:
        reasons[s["reason"]] = reasons.get(s["reason"], 0) + 1
    sample = sorted(skipped, key=lambda s: _rank_key(s["id"]))[:SAMPLE_N]
    sampled = [{"id": s["id"], "reason": s["reason"], "locator": by_id[s["id"]].locator,
                "speakers": list(by_id[s["id"]].speakers), "excerpt": by_id[s["id"]].text[:240]} for s in sample]
    # --- author speech coverage (absolute-span based, so chunk overlap cannot double count or hide gaps)
    spoken = [m for m in ex.mentions if m["speaker_role"] in ("asserts", "assents")]
    covered_turns = {x.index for m in spoken for x in t.turns_overlapping(*ex.spans[m["id"]])}
    chunk_of_turn: dict[int, list[str]] = {}
    for c in chunks:
        for i in c.turn_indices:
            chunk_of_turn.setdefault(i, []).append(c.chunk_id)
    total = cov = 0
    unc: list[dict] = []
    uncovered_by_reason: dict[str, int] = {}
    for turn in t.turns:
        if turn.label not in author:
            continue
        n = turn.end - turn.body_start
        total += n
        if turn.index in covered_turns:
            cov += n
            continue
        if turn.conf < opt.min_speaker_confidence or turn.overlap > opt.max_overlap_ratio:
            why = "low-speaker-confidence"
        else:
            sts = [ex.chunk_status[c] for c in chunk_of_turn.get(turn.index, []) if c in ex.chunk_status]
            why = next((s["reason"] for s in sts if s["state"] != "mention"), "no-mention") if sts else "not-processed"
            if why == "unaccounted":
                why = "no-mention-unaccounted"
        uncovered_by_reason[why] = uncovered_by_reason.get(why, 0) + n
        unc.append({"turn": turn.index, "chars": n, "reason": why, "locator": turn.ts or f"L{turn.line_start}",
                    "excerpt": t.text[turn.body_start:turn.end][:240]})
    unc_sample = sorted(unc, key=lambda u: _rank_key(f"{t.transcript_hash}:{u['turn']}"))[:SAMPLE_N]
    rej: dict[str, int] = {}
    for r in ex.rejections:
        rej[r["reason"]] = rej.get(r["reason"], 0) + 1
    quals = sum(len(m["qualifiers"]) for m in ex.mentions)
    return {
        "source_id": entry["id"], "generation": entry["generation"], "transcript_hash": t.transcript_hash,
        "chunks": {"chunks_in": len(chunks), "chunks_with_mentions": len(with_m), "chunks_skipped": skipped,
                   "skipped_by_reason": reasons, "sampled_skipped": sampled},
        "author_speech": {"author_chars": total, "chars_with_mention": cov,
                          "share_no_mention": round(1 - cov / total, 4) if total else 0.0,
                          "uncovered_by_reason_chars": uncovered_by_reason, "sampled_uncovered_turns": unc_sample},
        "anchors": {"total": ex.anchors_total, "resolved": ex.anchors_resolved,
                    "resolution_rate": round(ex.anchors_resolved / ex.anchors_total, 4) if ex.anchors_total else None,
                    "unresolved_by_reason": dict(sorted(ex.anchor_failures.items()))},
        "mentions": {"proposed": ex.proposed, "accepted": len(ex.mentions), "duplicates_dropped": ex.duplicates,
                     "rejected": len(ex.rejections), "rejected_by_reason": dict(sorted(rej.items())),
                     "qualifiers_anchored": quals},
        "calls": {"count": len(ex.calls), "retries": sum(c["retries"] for c in ex.calls),
                  "schema_failures": sum(1 for c in ex.calls if not c["validation"]["schema_ok"]),
                  "input_tokens": sum(c["input_tokens"] for c in ex.calls),
                  "output_tokens": sum(c["output_tokens"] for c in ex.calls)},
    }


def render_markdown(r: dict) -> str:
    c, a, an, m = r["chunks"], r["author_speech"], r["anchors"], r["mentions"]
    rate = "n/a" if an["resolution_rate"] is None else f"{an['resolution_rate']:.1%}"
    out = [f"# Coverage: {r['source_id']} (generation {r['generation']})", "",
           f"- chunks: {c['chunks_in']} in, {c['chunks_with_mentions']} with mentions, {len(c['chunks_skipped'])} skipped",
           f"- author speech with no mention: {a['share_no_mention']:.1%} ({a['author_chars'] - a['chars_with_mention']} of {a['author_chars']} chars)",
           f"- anchors: {an['resolved']}/{an['total']} resolved ({rate}); failures {an['unresolved_by_reason'] or 'none'}",
           f"- mentions: {m['accepted']} accepted of {m['proposed']} proposed; rejected {m['rejected_by_reason'] or 'none'}; "
           f"{m['duplicates_dropped']} duplicate(s) dropped; {m['qualifiers_anchored']} qualifier(s) anchored",
           f"- model calls: {r['calls']['count']} ({r['calls']['retries']} retries, {r['calls']['schema_failures']} schema failures)", "",
           "## Skipped chunks by reason", ""]
    out += [f"- {k}: {v}" for k, v in sorted(c["skipped_by_reason"].items())] or ["- none"]
    out += ["", "## Uncovered author speech by reason (chars)", ""]
    out += [f"- {k}: {v}" for k, v in sorted(a["uncovered_by_reason_chars"].items())] or ["- none"]
    out += ["", "## Sampled skipped chunks (audit these for missed positions)", ""]
    out += [f"- `{s['id']}` [{s['locator']}] {s['reason']}: {s['excerpt']!r}" for s in c["sampled_skipped"]] or ["- none"]
    out += ["", "## Sampled uncovered author turns", ""]
    out += [f"- turn {u['turn']} [{u['locator']}] {u['reason']}: {u['excerpt']!r}" for u in a["sampled_uncovered_turns"]] or ["- none"]
    return "\n".join(out) + "\n"


def dumps(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
