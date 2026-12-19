"""Extraction audit log (SPEC-v0.1 §5.3). Full records live in <out>/.orion/audit/, never in the pack;
the pack keeps only a per-source summary (counts + hash-tree root)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from orion.pack import spans


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def hash_tree_root(leaves: list[str]) -> str:
    """Merkle root over sha256 leaves (sorted for order-independence); empty -> hash of ''."""
    level = sorted(leaves)
    if not level:
        return spans.sha("")
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [spans.sha(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


class AuditLog:
    def __init__(self, out_dir):
        self.root = Path(out_dir) / ".orion" / "audit"
        (self.root / "calls").mkdir(parents=True, exist_ok=True)
        (self.root / "raw").mkdir(parents=True, exist_ok=True)
        self.records: list[dict] = []

    def write_call(self, record: dict, raw_outputs: list[str]) -> dict:
        """raw_outputs: every attempt's raw model text (retries included)."""
        cid = record["call_id"]
        raw_path = self.root / "raw" / f"{cid}.json"
        raw_path.write_text(json.dumps({"attempts": raw_outputs}, indent=2, ensure_ascii=False) + "\n")
        record = dict(record, output_path=f"raw/{cid}.json")
        (self.root / "calls" / f"{cid}.json").write_text(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        self.records.append(record)
        return record

    def summary(self, source_id: str) -> dict:
        rs = [r for r in self.records if r["source_id"] == source_id]
        return {"source_id": source_id, "calls": len(rs), "retries": sum(r["retries"] for r in rs),
                "input_tokens": sum(r["input_tokens"] for r in rs), "output_tokens": sum(r["output_tokens"] for r in rs),
                "hash_tree_root": hash_tree_root([r["output_hash"] for r in rs])}
