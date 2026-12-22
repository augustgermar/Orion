"""Mention extraction with deterministic anchoring (SPEC-v0.1 §4.2, §5.3).

Trust boundary: model output is parsed, schema-checked, and every anchor re-resolved against the pinned
transcript chunk. Offsets, span hashes, quotes, ids, speaker/confidence/overlap, dates and the
speaker-is-author check are all computed here from the transcript + manifest, never taken from the model.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from jsonschema import Draft202012Validator

from orion.pack import spans
from orion.pack import validate as _pv

from . import anchors, prompt
from .audit import AuditLog, canonical_json
from .model import Extractor, ModelRequest
from .segment import Chunk
from .transcript import Transcript

MODEL_OUTPUT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["mentions", "skipped"],
    "properties": {
        "mentions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["topic_key", "stance_fragment", "modality", "speaker_role", "evidence", "qualifiers"],
            "properties": {
                "topic_key": {"type": "string", "minLength": 1}, "stance_fragment": {"type": "string", "minLength": 1},
                "reasoning_fragment": {"type": ["string", "null"]},
                "modality": {"type": "object", "additionalProperties": False, "required": ["mode"], "properties": {
                    "mode": {"enum": ["asserted", "hedged", "speculative", "hypothetical", "rhetorical", "humorous",
                                      "devils-advocate", "quoting-other", "assents-to-other", "retrospective"]},
                    "marker_text": {"type": ["string", "null"]}}},
                "speaker_role": {"enum": ["asserts", "context", "assents"]},
                "evidence": {"type": "object", "additionalProperties": False,
                             "required": ["chunk_id", "start_snippet", "end_snippet"],
                             "properties": {k: {"type": "string"} for k in ("chunk_id", "start_snippet", "end_snippet")}},
                "qualifiers": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["text", "kind", "governs", "chunk_id", "start_snippet", "end_snippet"],
                    "properties": {"text": {"type": "string", "minLength": 1},
                                   "kind": {"enum": ["condition", "scope", "exception", "hedge", "audience", "temporal"]},
                                   "governs": {"enum": ["stance", "reasoning"]},
                                   **{k: {"type": "string"} for k in ("chunk_id", "start_snippet", "end_snippet")}}}},
                "refers_to_period": {"type": ["string", "null"]},
                "privacy_flags": {"type": "array", "uniqueItems": True,
                                  "items": {"enum": ["named-third-party", "sensitive-category"]}},
                "distiller_note": {"type": ["string", "null"]}}}},
        "skipped": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["chunk_id", "reason"],
            "properties": {"chunk_id": {"type": "string"}, "reason": {"type": "string", "minLength": 1}}}}}}
_OUT_V = Draft202012Validator(MODEL_OUTPUT_SCHEMA)
_MENTION_V = Draft202012Validator(json.loads((_pv.SCHEMA_DIR / "mention.schema.json").read_text()))
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


@dataclass(frozen=True)
class ExtractOptions:
    window_chars: int = 12000
    min_speaker_confidence: float = 0.8
    max_overlap_ratio: float = 0.2
    retries: int = 1


@dataclass
class SourceExtraction:
    mentions: list[dict] = field(default_factory=list)
    rejections: list[dict] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)
    chunk_status: dict[str, dict] = field(default_factory=dict)  # chunk_id -> {"state": mention|skipped, "reason": str}
    anchors_total: int = 0
    anchors_resolved: int = 0
    anchor_failures: dict[str, int] = field(default_factory=dict)
    proposed: int = 0
    duplicates: int = 0
    low_confidence_turns: set[int] = field(default_factory=set)
    spans: dict[str, tuple[int, int]] = field(default_factory=dict)  # mention id -> absolute transcript span


def windows(chunks: list[Chunk], window_chars: int) -> list[list[Chunk]]:
    out, i, n = [], 0, len(chunks)
    while i < n:
        j, tot = i, 0
        while j < n and (j == i or tot + len(chunks[j].text) <= window_chars):
            tot += len(chunks[j].text)
            j += 1
        out.append(chunks[i:j])
        if j >= n:
            break
        i = j - 1 if j - 1 > i else j
    return out


def _author_labels(entry):
    from .manifest import author_labels
    return author_labels(entry)


def pipeline_chunk_flags(t: Transcript, entry: dict, chunks: list[Chunk], opt: ExtractOptions) -> dict[str, dict]:
    """Deterministic pre-classification: chunks with no author speech, or only low-confidence author speech."""
    author = _author_labels(entry)
    flags = {}
    for c in chunks:
        at = [t.turns[i] for i in c.turn_indices if t.turns[i].label in author]
        if not at:
            if t.kind == "book":
                flags[c.chunk_id] = {"reason": "no-author-text",
                                     "prompt": "no author narration (quoted/epigraph/footnote context only)"}
            else:
                flags[c.chunk_id] = {"reason": "no-author-speech", "prompt": "no author speech (context only)"}
        elif all(x.conf < opt.min_speaker_confidence or x.overlap > opt.max_overlap_ratio for x in at):
            flags[c.chunk_id] = {"reason": "low-speaker-confidence",
                                 "prompt": "LOW SPEAKER CONFIDENCE: do not extract"}
    return flags


def _parse(text: str) -> tuple[dict | None, list[str]]:
    try:
        obj = json.loads(_FENCE.sub("", text.strip()))
    except json.JSONDecodeError as e:
        return None, [f"output is not valid JSON: {e.msg} at {e.pos}"]
    errs = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message[:160]}" for e in _OUT_V.iter_errors(obj)]
    return (None, errs[:8]) if errs else (obj, [])


def _quote_short(span_text: str) -> str:
    words = list(re.finditer(r"\S+", span_text))
    cut = span_text[:words[39].end()] if len(words) > 40 else span_text
    return spans.normalize(cut)


def mention_id(entry, t: Transcript, abs_a, abs_b, topic_key, stance) -> str:
    raw = canonical_json([entry["id"], t.transcript_hash, entry["generation"], abs_a, abs_b,
                          topic_key.strip().lower(), spans.normalize(stance)])
    import hashlib
    return "men_" + hashlib.sha256(raw.encode()).hexdigest()[:16]


class _Reject(Exception):
    def __init__(self, reason, detail=""):
        self.reason, self.detail = reason, detail


def _resolve_anchor(ex: SourceExtraction, win: dict[str, Chunk], chunk_id, s, e):
    ex.anchors_total += 1
    ch = win.get(chunk_id)
    if ch is None:
        r = anchors.AnchorResult(False, reason="unknown-chunk")
    else:
        r = anchors.resolve(ch.text, s, e)
    if r.ok:
        ex.anchors_resolved += 1
    else:
        ex.anchor_failures[r.reason] = ex.anchor_failures.get(r.reason, 0) + 1
        raise _Reject(f"anchor-{r.reason}", f"{chunk_id}: {s!r}..{e!r}")
    return ch, r


def build_mention(raw: dict, *, entry: dict, t: Transcript, win: dict[str, Chunk], ex: SourceExtraction,
                  opt: ExtractOptions, model_tag: str) -> dict:
    author = _author_labels(entry)
    people = {s["label"]: s["person"] for s in entry.get("speakers", [])}
    people.setdefault("author", entry.get("author", "author"))
    for role in ("quoted-other", "epigraph", "footnote", "editor", "heading"):
        people.setdefault(role, role)
    role, mode = raw["speaker_role"], raw["modality"]["mode"]
    if (mode == "assents-to-other") != (role == "assents"):
        raise _Reject("role-modality-mismatch", f"role={role} mode={mode}")
    ev = raw["evidence"]
    ch, r = _resolve_anchor(ex, win, ev["chunk_id"], ev["start_snippet"], ev["end_snippet"])
    a, b = ch.span_start + r.start, ch.span_start + r.end
    turns = t.turns_overlapping(a, b)
    labels = {x.label for x in turns}
    if role in ("asserts", "assents"):
        if not labels <= author:
            raise _Reject("speaker-not-author", f"evidence spans speakers {sorted(labels)}")
        if min(x.conf for x in turns) < opt.min_speaker_confidence or max(x.overlap for x in turns) > opt.max_overlap_ratio:
            ex.low_confidence_turns.update(x.index for x in turns)
            raise _Reject("low-speaker-confidence", f"turns {[x.index for x in turns]}")
    if role == "context" and labels and labels <= {"quoted-other", "epigraph",
                                                     "footnote", "editor", "heading"}:
        # Book attribution: quoted/footnote/editor words alone are not context
        # for an author position; context requires author narration in span.
        raise _Reject("context-without-author",
                      f"evidence spans only non-author roles {sorted(labels)}")
    if role == "assents":
        prev = turns[0].index - 1
        if prev < 0 or t.turns[prev].label in author:
            raise _Reject("assent-without-context", "no preceding turn by another speaker")
    quals = []
    for q in raw["qualifiers"]:
        qc, qr = _resolve_anchor(ex, win, q["chunk_id"], q["start_snippet"], q["end_snippet"])
        quals.append({"text": q["text"].strip(), "kind": q["kind"], "governs": q["governs"],
                      "anchor": {"chunk_id": qc.chunk_id, "char_start": qr.start, "char_end": qr.end,
                                 "span_hash": spans.span_hash(qc.text[qr.start:qr.end])}})
    period = raw.get("refers_to_period")
    note = raw.get("distiller_note")
    if period and anchors.fold(period).lower() not in anchors.fold(ch.text).lower():
        note = "; ".join(x for x in (note, f"refers_to_period {period!r} not found in chunk text; dropped") if x)
        period = None
    first = turns[0]
    span_text = ch.text[r.start:r.end]
    m = {
        "id": mention_id(entry, t, a, b, raw["topic_key"], raw["stance_fragment"]),
        "generation": entry["generation"], "topic_key": raw["topic_key"].strip(),
        "stance_fragment": raw["stance_fragment"].strip(), "reasoning_fragment": raw.get("reasoning_fragment"),
        "qualifiers": quals,
        "modality": {"mode": mode, "marker_text": raw["modality"].get("marker_text")},
        "speaker": "author" if first.label in author else people[first.label], "speaker_role": role,
        "speaker_confidence": min(x.conf for x in turns), "overlap_ratio": max(x.overlap for x in turns),
        "asserted_as_of": entry["date"], "date_precision": entry["date_precision"], "refers_to_period": period,
        "evidence": {"source_id": entry["id"], "transcript_hash": t.transcript_hash, "chunk_id": ch.chunk_id,
                     "locator": ch.locator, "char_start": r.start, "char_end": r.end,
                     "span_hash": spans.span_hash(span_text), "quote_short": _quote_short(span_text)},
        "privacy_flags": sorted(raw.get("privacy_flags") or []), "proposed_by": model_tag, "distiller_note": note,
    }
    errs = list(_MENTION_V.iter_errors(m))
    if errs:
        raise _Reject("schema-invalid", errs[0].message[:200])
    m["__abs"] = (a, b)
    return m


def _best(old: dict | None, new: dict) -> dict:
    rank = {"mention": 3, "skipped": 2, "unaccounted": 1}
    return new if old is None or rank[new["state"]] > rank[old["state"]] else old


def extract_source(t: Transcript, entry: dict, chunks: list[Chunk], extractor: Extractor, audit: AuditLog,
                   opt: ExtractOptions = ExtractOptions(), clock: Callable[[], datetime] | None = None) -> SourceExtraction:
    clock = clock or (lambda: datetime.now(timezone.utc))
    ex = SourceExtraction()
    author_label = sorted(_author_labels(entry))[0]
    flags = pipeline_chunk_flags(t, entry, chunks, opt)
    seen: set[tuple] = set()
    for win_chunks in windows(chunks, opt.window_chars):
        win = {c.chunk_id: c for c in win_chunks}
        system = prompt.system_prompt(author_label, t.kind)
        user = prompt.user_prompt(entry, win_chunks, {k: v["prompt"] for k, v in flags.items()}, author_label, t.kind)
        ph = prompt.prompt_hash(system, user, t.kind)
        started, t0 = clock(), time.monotonic()
        attempts, raws, errors, parsed, in_tok, out_tok, resp = 0, [], [], None, 0, 0, None
        while attempts <= opt.retries:
            u = user if not errors else user + "\n\nYour previous output was rejected: " + "; ".join(errors) + "\nReturn corrected JSON only."
            resp = extractor(ModelRequest(system=system, user=u, params={"temperature": 0},
                                          meta={"source_id": entry["id"], "chunk_ids": list(win), "attempt": attempts}))
            raws.append(resp.text)
            in_tok, out_tok = in_tok + resp.input_tokens, out_tok + resp.output_tokens
            parsed, errors = _parse(resp.text)
            if parsed is not None:
                break
            attempts += 1
        retries = min(attempts, opt.retries)
        model_tag = f"{resp.model}@{resp.model_version or 'unversioned'} {prompt.prompt_version(t.kind)}"
        a0, r0 = ex.anchors_total, ex.anchors_resolved
        call_mentions: list[dict] = []
        call_rejects: list[dict] = []
        skipped_by_model: dict[str, str] = {}
        if parsed is not None:
            for raw in parsed["mentions"]:
                ex.proposed += 1
                try:
                    m = build_mention(raw, entry=entry, t=t, win=win, ex=ex, opt=opt, model_tag=model_tag)
                except _Reject as rj:
                    call_rejects.append({"reason": rj.reason, "detail": rj.detail, "topic_key": raw.get("topic_key")})
                    continue
                key = (m["__abs"], m["topic_key"].lower())
                if key in seen:
                    ex.duplicates += 1
                    continue
                seen.add(key)
                ex.spans[m["id"]] = m.pop("__abs")
                call_mentions.append(m)
            for s in parsed["skipped"]:
                if s["chunk_id"] in win:
                    skipped_by_model.setdefault(s["chunk_id"], s["reason"])
        ex.mentions.extend(call_mentions)
        ex.rejections.extend(dict(x, call_window=win_chunks[0].chunk_id) for x in call_rejects)
        with_m = {m["evidence"]["chunk_id"] for m in call_mentions}
        skipped = []
        for c in win_chunks:
            cid = c.chunk_id
            if cid in flags:
                st = {"state": "skipped", "reason": flags[cid]["reason"]}
            elif cid in with_m:
                st = {"state": "mention", "reason": ""}
            elif parsed is None:
                st = {"state": "skipped", "reason": "extraction-failed"}
            elif cid in skipped_by_model:
                st = {"state": "skipped", "reason": skipped_by_model[cid]}
            else:
                st = {"state": "unaccounted", "reason": "unaccounted"}
            if st["state"] != "mention":
                skipped.append({"id": cid, "reason": st["reason"]})
            ex.chunk_status[cid] = _best(ex.chunk_status.get(cid), st)
        call_id = "call_" + ph[7:23]
        rec = audit.write_call({
            "call_id": call_id, "stage": "pass-a", "model": resp.model, "model_version": resp.model_version,
            "params": {"temperature": 0, "seed": resp.seed}, "prompt_hash": ph,
            "prompt_template_version": prompt.prompt_version(t.kind), "source_id": entry["id"],
            "source_generation": entry["generation"], "transcript_hash": t.transcript_hash,
            "window": {"first_chunk": win_chunks[0].chunk_id, "last_chunk": win_chunks[-1].chunk_id},
            "input_tokens": in_tok, "output_tokens": out_tok, "retries": retries,
            "output_hash": spans.sha(raws[-1]),
            "validation": {"schema_ok": parsed is not None, "anchors_resolved": ex.anchors_resolved - r0,
                           "anchors_total": ex.anchors_total - a0,
                           "coverage_ok": all(s["reason"] not in ("unaccounted", "extraction-failed") for s in skipped),
                           "mentions_proposed": len(parsed["mentions"]) if parsed else 0,
                           "mentions_accepted": len(call_mentions), "rejections": call_rejects,
                           "errors": errors if parsed is None else []},
            "chunks_in": len(win_chunks), "chunks_with_mentions": len(with_m),
            "chunks_skipped": skipped, "started_at": started.isoformat(),
            "duration_ms": int((time.monotonic() - t0) * 1000)}, raws)
        ex.calls.append(rec)
    ex.mentions.sort(key=lambda m: m["id"])
    return ex
