"""Builders for runtime tests: real claim/chunk record shapes (SPEC §4.2) fed through the real index loader."""
from orion.runtime import Runtime, RuntimeConfig

ZERO = "sha256:" + "0" * 64


def ev(chunk_id, source="src_t", locator="p.1", role="asserts", speaker="author", quote="x"):
    return {"source_id": source, "transcript_hash": ZERO, "chunk_id": chunk_id, "locator": locator, "role": role,
            "speaker": speaker, "char_start": 0, "char_end": 5, "span_hash": ZERO, "quote_short": quote}


def claim(cid, stance, *, topic="weirs", chunk="chk_00000000000000a1", review="adopted", privacy="public", lifecycle="current",
          qualifiers=(), relations=(), valid_to=None):
    return {"id": cid, "topic": topic, "stance": stance, "reasoning": None, "review": review, "privacy": privacy,
            "lifecycle": lifecycle, "qualifiers": [{"text": q, "kind": "condition", "governs": "stance", "mention_ids": [], "scope": "always"} for q in qualifiers],
            "evidence": [ev(chunk)], "mention_ids": [], "relations": list(relations), "asserted_as_of": "2020-01-01",
            "valid_from": "2020-01-01", "valid_to": valid_to}


def chunk(cid, text, locator="p.1"):
    return {"chunk_id": cid, "source_id": "src_t", "locator": locator, "text": text, "speakers": ["author"], "redistributable": True}


def mention(mid, quote, cid="chk_00000000000000b1"):
    return {"id": mid, "stance_fragment": "a paraphrase that must never surface", "speaker": "author",
            "evidence": {"source_id": "src_t", "locator": "p.9", "chunk_id": cid, "quote_short": quote}}


A1 = "chk_00000000000000a1"
STANCE = "Weirs help teams share load."


def basic(**kw):
    return Runtime.from_records([claim("clm_a", STANCE)], [], [chunk(A1, STANCE)], **kw)
