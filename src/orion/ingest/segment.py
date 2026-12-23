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


# Chunk size is a per-source-type parameter (August, Dec 21 2026): book arguments run
# longer than spoken turns. Defaults, in chars of canonical text per chunk:
# - transcript 1500: ~250 words, one exchange (question/answer/qualifier).
# - book 3000: ~500 words, roughly 3-5 paragraphs — a claim, its reasoning and the
#   qualifying paragraph after it usually share a chunk, while the chunk stays a
#   readable evidence passage and a quarter of the 12k extraction window.
# - essay 2400: essays argue denser and shorter than books; ~400 words.
DEFAULT_MAX_CHARS = {"transcript": 1500, "lecture": 1500, "podcast": 1500,
                     "interview": 1500, "book": 3000, "essay": 2400}


def default_max_chars(source_type: str) -> int:
    return DEFAULT_MAX_CHARS.get(source_type, 1500)


@dataclass(frozen=True)
class SegmentOptions:
    max_chars: int | None = None  # None -> per-source-type default (see above)
    question_max_chars: int = 300

    def resolved(self, source_type: str) -> int:
        return self.max_chars if self.max_chars is not None else default_max_chars(source_type)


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
    roles: tuple[str, ...] = ()          # book sources: attribution roles present
    structure: dict | None = None        # book sources: {section: [...], paragraphs: [a, b]}
    search_text: str | None = None       # enriched for retrieval; text stays verbatim

    def to_json(self) -> dict:
        out = {"chunk_id": self.chunk_id, "source_id": self.source_id, "transcript_hash": self.transcript_hash,
               "span_start": self.span_start, "span_end": self.span_end, "locator": self.locator,
               "speakers": list(self.speakers), "text": self.text, "redistributable": self.redistributable}
        if self.roles:
            out["roles"] = list(self.roles)
        if self.structure:
            out["structure"] = self.structure
        if self.search_text:
            out["search_text"] = self.search_text
        return out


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


def _units(t: Transcript, max_chars: int) -> list[_Unit]:
    limit = max(max_chars // 2, 1)
    out: list[_Unit] = []
    for turn in t.turns:
        if turn.end - turn.start <= max_chars:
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
    author_labels = {s["label"] for s in entry.get("speakers", []) if s["is_author"]}
    max_chars = opt.resolved(entry.get("type", "transcript"))
    units = _units(t, max_chars)
    n = len(units)
    redistributable = is_redistributable(entry)
    chunks: list[Chunk] = []
    i, prev_j = 0, 0
    while i < n:
        j, size = i, 0
        while j < n and (j == i or units[j].end - units[i].start <= max_chars):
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


# ---------------------------------------------------------------- book sources

def _book_units(book, max_chars: int):
    """Paragraph-aware units: whole blocks, sentence pieces for over-long blocks.
    Editor/heading blocks produce no units and break contiguity (see segment_book)."""
    from .book import CHUNK_ROLES
    units = []  # (start, end, block)
    for b in book.blocks:
        if b.role not in CHUNK_ROLES:
            units.append(None)  # contiguity break: chunks never span excluded text
            continue
        if b.end - b.start <= max_chars:
            units.append((b.start, b.end, b))
        else:
            body = book.text[b.start:b.end]
            bounds = [m.end() for m in _SENT.finditer(body)] + [len(body)]
            limit = max(max_chars // 2, 1)
            pieces, piece_start, prev = [], 0, 0
            for c in bounds:
                if c - piece_start > limit and prev > piece_start:
                    pieces.append((piece_start, prev))
                    piece_start = prev
                prev = c
            pieces.append((piece_start, len(body)))
            units.extend((b.start + a, b.start + z, b) for a, z in pieces)
    return units


def _clean_for_search(text: str) -> str:
    """Strip markdown quote/heading markers for search_text; display text is untouched."""
    return re.sub(r"(?m)^>\s?", "", text)


def segment_book(book, entry: dict, opt: SegmentOptions = SegmentOptions()) -> list[Chunk]:
    """Same chunk contract as transcripts: stable ids from (source_id, text_hash, span),
    one-unit overlap so a claim and its qualifying next paragraph are never cut apart
    in both chunks, and a chunk never ends on a short non-author block (quote/epigraph/
    footnote) whose author commentary follows. Chunks never span editor/heading blocks,
    so excluded prose cannot leak into evidence text."""
    from .manifest import is_redistributable
    max_chars = opt.resolved(entry.get("type", "book"))
    units = _book_units(book, max_chars)
    redistributable = is_redistributable(entry)
    chunks: list[Chunk] = []
    i, n, prev_j = 0, len(units), 0
    while i < n:
        if units[i] is None:
            i += 1
            prev_j = i
            continue
        j = i
        while j < n and units[j] is not None and (j == i or units[j][1] - units[i][0] <= max_chars):
            j += 1
        if (j < n and units[j] is not None and j - 1 > max(i, prev_j)
                and units[j - 1][2].role != "author"
                and units[j - 1][1] - units[j - 1][0] <= opt.question_max_chars):
            j -= 1
        a, b = units[i][0], units[j - 1][1]
        blocks, seen = [], set()
        for u in units[i:j]:
            if u[2].index not in seen:
                seen.add(u[2].index)
                blocks.append(u[2])
        first, last = blocks[0], blocks[-1]
        section = list(first.section)
        locator = (f"{' > '.join(section) if section else 'Front matter'}, "
                   f"¶{first.paragraph}" + (f"–¶{last.paragraph}" if last.paragraph != first.paragraph else ""))
        roles = tuple(dict.fromkeys(x.role for x in blocks))
        text = book.text[a:b]
        # search_text carries structural context (section path) the verbatim text may
        # not repeat; display/evidence text stays exactly as printed.
        search = " ".join(filter(None, [" > ".join(section), _clean_for_search(text)]))
        chunks.append(Chunk(
            chunk_id=spans.chunk_id(book.source_id, book.text_hash, a, b),
            source_id=book.source_id, transcript_hash=book.text_hash,
            span_start=a, span_end=b, locator=locator, speakers=roles, text=text,
            redistributable=redistributable, turn_indices=tuple(x.index for x in blocks),
            roles=roles, structure={"section": section,
                                    "paragraphs": [first.paragraph, last.paragraph]},
            search_text=search))
        prev_j = j
        if j >= n:
            break
        if units[j] is None:
            i = j  # chapter/section break: no overlap unit to carry across
        else:
            i = j - 1 if j - 1 > i else j
    return chunks
