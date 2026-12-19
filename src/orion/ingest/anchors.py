"""Deterministic anchor resolution: model-supplied <=8-word snippets -> char offsets (SPEC-v0.1 §4.2, §5.3).

The model never supplies offsets, hashes or quotes. A (start_snippet, end_snippet) pair resolves
iff exactly one distinct span in the chunk text matches. Matching is exact except that runs of
whitespace are interchangeable and typographic quotes/dashes are folded 1:1 (offsets preserved).
Ambiguous or missing snippets are *unresolved*; the caller drops the mention and counts it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_SNIPPET_WORDS = 8
MAX_SPAN_CHARS = 900
_FOLD = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u00a0": " "})


@dataclass(frozen=True)
class AnchorResult:
    ok: bool
    start: int = -1
    end: int = -1
    reason: str = ""


def fold(text: str) -> str:
    return text.translate(_FOLD)


def _occurrences(folded_text: str, snippet: str) -> list[tuple[int, int]]:
    toks = fold(snippet).split()
    if not toks:
        return []
    rx = re.compile(r"\s+".join(re.escape(t) for t in toks))
    return [(m.start(), m.end()) for m in _finditer_overlapping(rx, folded_text)]


def _finditer_overlapping(rx, text):
    pos = 0
    while True:
        m = rx.search(text, pos)
        if not m:
            return
        yield m
        pos = m.start() + 1


def resolve(chunk_text: str, start_snippet: str, end_snippet: str, *, max_span_chars: int = MAX_SPAN_CHARS) -> AnchorResult:
    if not isinstance(start_snippet, str) or not isinstance(end_snippet, str):
        return AnchorResult(False, reason="snippet-not-string")
    for s in (start_snippet, end_snippet):
        if not s.split():
            return AnchorResult(False, reason="empty-snippet")
        if len(s.split()) > MAX_SNIPPET_WORDS:
            return AnchorResult(False, reason="snippet-too-long")
    text = fold(chunk_text)
    starts = _occurrences(text, start_snippet)
    if not starts:
        return AnchorResult(False, reason="start-not-found")
    ends = _occurrences(text, end_snippet)
    if not ends:
        return AnchorResult(False, reason="end-not-found")
    cands = set()
    for s0, s1 in starts:
        for e0, e1 in ends:
            if e0 >= s0 and e1 >= s1:
                cands.add((s0, e1))
                break
    if not cands:
        return AnchorResult(False, reason="end-before-start")
    if len(cands) > 1:
        return AnchorResult(False, reason="ambiguous-anchor")
    a, b = next(iter(cands))
    if b - a > max_span_chars:
        return AnchorResult(False, reason="span-too-long")
    return AnchorResult(True, a, b)
