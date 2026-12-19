"""Deterministic span, hash and id helpers (SPEC-v0.1 §3, §4.2).

Conventions fixed here (the spec leaves them open; see tasks/003 decisions):
- char_start/char_end are offsets into the *chunk text* (half-open).
- span_hash = sha256 of the whitespace-normalized span text.
- chunk_id = "chk_" + first 16 hex of sha256(source_id|transcript_hash|span_start:span_end).
"""
import hashlib
import re

_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _WS.sub(" ", text).strip()


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def span_hash(span_text: str) -> str:
    return sha(normalize(span_text))


def chunk_id(source_id: str, transcript_hash: str, span_start: int, span_end: int) -> str:
    raw = f"{source_id}|{transcript_hash}|{span_start}:{span_end}".encode("utf-8")
    return "chk_" + hashlib.sha256(raw).hexdigest()[:16]


def word_count(text: str) -> int:
    return len(normalize(text).split())
