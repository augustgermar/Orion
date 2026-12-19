"""Shared helpers for M1 ingest tests (temp sources + scripted model doubles)."""
import hashlib
import json
from pathlib import Path

import yaml

from orion.ingest import transcript as tr
from orion.ingest.model import ModelRequest, ModelResponse
from orion.ingest.replay import parse_window

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "corpus" / "m1"


def make_source(tmp_path: Path, text: str, *, sid="src_t1", speakers=(("INES", True), ("HOST", False)),
                rights=None, name="t.txt", holdout=False):
    f = tmp_path / name
    f.write_text(text)
    raw = f.read_bytes()
    entry = {
        "id": sid, "generation": 1, "title": "t", "author": "Ines", "date": "2020-01-02", "date_precision": "day",
        "type": "interview", "locator": "synthetic://t", "media_hash": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "rights_basis": rights or {"kind": "author-owned", "reference": "test"},
        "speakers": [{"label": l, "person": l.title(), "is_author": a} for l, a in speakers],
        "ingestion_status": "pending",
        "transcript": {"pointer": "t.txt", "transcript_hash": tr.sha256_text(tr.canonicalize(text))}, "holdout": holdout}
    m = tmp_path / "sources.yaml"
    m.write_text(yaml.safe_dump({"schema_version": "0.1", "sources": [entry]}))
    return m, f, entry


class Scripted:
    """Model double: `fn(window_chunks, attempt) -> str|dict` returns the raw model output."""

    def __init__(self, fn):
        self.fn, self.requests = fn, []

    def __call__(self, req: ModelRequest) -> ModelResponse:
        self.requests.append(req)
        out = self.fn(parse_window(req.user), req.meta["attempt"])
        text = out if isinstance(out, str) else json.dumps(out)
        return ModelResponse(text=text, model="scripted", model_version="1", input_tokens=10, output_tokens=5)


def mention(chunk_id, s, e, *, role="asserts", mode="asserted", quals=(), topic="t", stance="stance", period=None):
    return {"topic_key": topic, "stance_fragment": stance, "modality": {"mode": mode, "marker_text": None},
            "speaker_role": role, "evidence": {"chunk_id": chunk_id, "start_snippet": s, "end_snippet": e},
            "qualifiers": [dict(q, chunk_id=chunk_id) for q in quals], "refers_to_period": period}


def out(mentions=(), skipped=()):
    return {"mentions": list(mentions), "skipped": [{"chunk_id": c, "reason": r} for c, r in skipped]}
