"""Deterministic, context-preserving segmentation into evidence chunks (SPEC-v0.1 §3, §5.2).

Rules (all pure functions of the pinned transcript + options, so chunk ids are stable):
- A chunk is a contiguous slice of the canonical transcript made of whole turns (or whole-sentence
  pieces of a very long turn), up to ``max_chars``.
- Consecutive chunks overlap by one unit, so the exchange around an utterance (question -> answer ->
  qualifier) is never cut between a unit and its neighbour in *both* chunks.
- A chunk never ends on a short non-author turn (a question) when its answer follows: the question
  moves to the next chunk, where it opens the exchange.
- chunk_id = hash(source_id, transcript_hash, span) via orion.pack.spans.chunk_id.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from orion.pack import spans

from .transcript import Transcript, Turn

SEGMENTER_VERSION = "seg-0.1"
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])")


@dataclass(frozen=True)
class SegmentOptions:
    max_chars: int = 1500
    question_max_chars: int = 300


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    source_id: str
    transcript_hash: str
    span_start: int
    span_end: int
    locator: str
    speakers: tuple[str, ...]
    text: str
    redistributable: bool
    turn_indices: tuple[int, ...]

    def to_json(self) -> dict:
        return {"chunk_id": self.chunk_id, "source_id": self.source_id, "transcript_hash": self.transcript_hash,
                "span_start": self.span_start, "span_end": self.span_end, "locator": self.locator,
                "speakers": list(self.speakers), "text": self.text, "redistributable": self.redistributable}


@dataclass(frozen=True)
class _Unit:
    start: int
    end: int
    turn: Turn


def _split_turn(t: Transcript, turn: Turn, limit: int) -> list[_Unit]:
    """Split one over-long turn into whole-sentence pieces of about ``limit`` chars."""
    body = t.text[turn.start:turn.end]
    bounds = [m.end() for m in _SENT.finditer(body)] + [len(body)]
    pieces, piece_start, prev = [], 0, 0
    for c in bounds:
        if c - piece_start > limit and prev > piece_start:
            pieces.append((piece_start, prev))
            piece_start = prev
        prev = c
    pieces.append((piece_start, len(body)))
    return [_Unit(turn.start + a, turn.start + b, turn) for a, b in pieces]


def _units(t: Transcript, opt: SegmentOptions) -> list[_Unit]:
    limit = max(opt.max_chars // 2, 1)
    out: list[_Unit] = []
    for turn in t.turns:
        if turn.end - turn.start <= opt.max_chars:
            out.append(_Unit(turn.start, turn.end, turn))
        else:
            out.extend(_split_turn(t, turn, limit))
    return out


def _locator(turns: list[Turn]) -> str:
    stamps = [x.ts for x in turns if x.ts]
    if stamps:
        return stamps[0] if len(set(stamps)) == 1 else f"{stamps[0]}-{stamps[-1]}"
    a, b = turns[0].line_start, turns[-1].line_end
    return f"L{a}" if a == b else f"L{a}-L{b}"


def segment(t: Transcript, entry: dict, opt: SegmentOptions = SegmentOptions()) -> list[Chunk]:
    from .manifest import is_redistributable
    author_labels = {s["label"] for s in entry["speakers"] if s["is_author"]}
    units = _units(t, opt)
    n = len(units)
    redistributable = is_redistributable(entry)
    chunks: list[Chunk] = []
    i, prev_j = 0, 0
    while i < n:
        j, size = i, 0
        while j < n and (j == i or units[j].end - units[i].start <= opt.max_chars):
            j += 1
        # (only if the shortened chunk still adds a unit beyond the previous chunk; otherwise it would be redundant)
        if (j < n and j - 1 > max(i, prev_j) and units[j - 1].turn.label not in author_labels
                and units[j - 1].end - units[j - 1].start <= opt.question_max_chars):
            j -= 1
        a, b = units[i].start, units[j - 1].end
        tl, seen = [], set()
        for u in units[i:j]:
            if u.turn.index not in seen:
                seen.add(u.turn.index)
                tl.append(u.turn)
        speakers = tuple(dict.fromkeys(x.label for x in tl))
        chunks.append(Chunk(
            chunk_id=spans.chunk_id(t.source_id, t.transcript_hash, a, b), source_id=t.source_id,
            transcript_hash=t.transcript_hash, span_start=a, span_end=b, locator=_locator(tl),
            speakers=speakers, text=t.text[a:b], redistributable=redistributable,
            turn_indices=tuple(x.index for x in tl)))
        prev_j = j
        if j >= n:
            break
        i = j - 1 if j - 1 > i else j
    return chunks
