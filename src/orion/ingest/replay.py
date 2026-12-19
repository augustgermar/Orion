"""Offline extractors for tests/demos (no network, no model).

GoldReplayExtractor plays a *perfect* model: it reads the window out of the prompt (like a real model would),
and emits the gold positions whose anchors resolve in a window chunk. It exists to exercise the whole pipeline
deterministically; it says nothing about real model quality. Measure real models with the same gold files.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import anchors
from .model import ModelRequest, ModelResponse

_CHUNK = re.compile(r"\[chunk (chk_[0-9a-f]{16}) [^\]\n]*\]\n(.*?)\n\[/chunk\]", re.S)


def parse_window(user_prompt: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2).replace("<\\/source", "</source")) for m in _CHUNK.finditer(user_prompt)]


class GoldReplayExtractor:
    def __init__(self, *gold_dirs):
        self.gold = {}
        for d in gold_dirs:
            for p in Path(d).glob("*.gold.json"):
                g = json.loads(p.read_text())
                if "positions" in g:
                    self.gold[g["source_id"]] = g
        self.calls = 0

    def __call__(self, req: ModelRequest) -> ModelResponse:
        self.calls += 1
        win = parse_window(req.user)
        g = self.gold[req.meta["source_id"]]
        mentions, hit = [], set()
        for p in g["positions"]:
            for cid, text in win:
                if not anchors.resolve(text, p["start_snippet"], p["end_snippet"]).ok:
                    continue
                quals = []
                for q in p["qualifiers"]:
                    qcid = next((c for c, tx in ([(cid, text)] + win) if anchors.resolve(tx, q["start_snippet"], q["end_snippet"]).ok), cid)
                    quals.append({"text": q["text"], "kind": q["kind"], "governs": q["governs"], "chunk_id": qcid,
                                  "start_snippet": q["start_snippet"], "end_snippet": q["end_snippet"]})
                mentions.append({
                    "topic_key": p["topic_key"], "stance_fragment": p["stance_fragment"],
                    "reasoning_fragment": p.get("reasoning_fragment"), "modality": p["modality"],
                    "speaker_role": p["speaker_role"], "qualifiers": quals,
                    "evidence": {"chunk_id": cid, "start_snippet": p["start_snippet"], "end_snippet": p["end_snippet"]},
                    "refers_to_period": p.get("refers_to_period"), "privacy_flags": [], "distiller_note": None})
                hit.add(cid)
                break
        skipped = [{"chunk_id": cid, "reason": "no-position"} for cid, _ in win if cid not in hit]
        out = json.dumps({"mentions": mentions, "skipped": skipped})
        return ModelResponse(text=out, model="gold-replay", model_version="0", input_tokens=len(req.user) // 4,
                             output_tokens=len(out) // 4)
