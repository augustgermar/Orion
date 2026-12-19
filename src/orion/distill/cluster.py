from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import date
from typing import Any


def _id(prefix: str, value: str) -> str:
    return f"{prefix}_{hashlib.sha256(value.encode()).hexdigest()[:12]}"


def _month_precision(m: dict[str, Any]) -> bool:
    return m.get("date_precision") in {"month", "year"} and bool(m.get("asserted_as_of"))


def _scope(q: dict[str, Any]) -> str:
    return q.get("scope", "some-sources")


def cluster_mentions(mentions: list[dict[str, Any]], *, generation: int = 1) -> list[dict[str, Any]]:
    """Cluster by topic and normalized stance, retaining every qualifier.

    This deliberately does not semantically average text: the first stable stance is
    retained and qualifiers are unioned with mention provenance. Divergence is made
    visible through ``qualifier_variance``.
    """
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for m in mentions:
        key = (m["topic_key"], re.sub(r"\W+", " ", m["stance_fragment"].casefold()).strip())
        groups[key].append(m)
    claims = []
    for (topic, _), ms in sorted(groups.items()):
        ms = sorted(ms, key=lambda m: m["id"])
        qmap: dict[tuple[str, str, str], dict[str, Any]] = {}
        for m in ms:
            for q in m.get("qualifiers", []):
                key = (q["text"].casefold(), q["kind"], q["governs"])
                item = qmap.setdefault(key, {"text": q["text"], "kind": q["kind"], "governs": q["governs"], "mention_ids": [], "scope": "always"})
                item["mention_ids"].append(m["id"])
                if len(item["mention_ids"]) < len(ms):
                    item["scope"] = "some-sources"
        dates = [m.get("asserted_as_of") for m in ms if m.get("asserted_as_of")]
        evidence = [m["evidence"] for m in ms[:5]]
        fingerprint = _id("fp", topic + "|" + ms[0]["stance_fragment"])
        claims.append({
            "id": _id("clm", fingerprint), "topic": topic, "type": "position",
            "stance": ms[0]["stance_fragment"], "reasoning": ms[0].get("reasoning_fragment"),
            "qualifiers": sorted(qmap.values(), key=lambda q: (q["kind"], q["text"])),
            "basis": "documented" if any(m["modality"]["mode"] in {"asserted", "hedged"} for m in ms) else "inferred",
            "lifecycle": "current", "review": "pending", "tier": "T1" if len(ms) >= 3 else "T2",
            "privacy": "author-only", "asserted_as_of": dates[-1] if dates else None,
            "date_precision": ms[-1].get("date_precision", "unknown"), "valid_from": dates[0] if dates else None,
            "valid_to": None, "relations": [], "mention_ids": [m["id"] for m in ms],
            "mention_count": len(ms), "source_spread": len({m["evidence"]["source_id"] for m in ms}),
            "first_seen": min(dates) if dates else None, "last_seen": max(dates) if dates else None,
            "qualifier_variance": any(len(q["mention_ids"]) < len(ms) for q in qmap.values()),
            "evidence": evidence, "fingerprint": fingerprint,
            "lineage": {"prior_ids": [], "match_score": 0.0, "match_kind": "new"},
            "derived": {"mention_count": len(ms), "source_spread": len({m["evidence"]["source_id"] for m in ms}),
                        "qualifier_variance": any(len(q["mention_ids"]) < len(ms) for q in qmap.values()),
                        "speaker_min_confidence": min(m.get("speaker_confidence", 0) for m in ms),
                        "anchor_resolved": True, "modality_mix": {}, "importance": 0.0}, "notes": "",
        })
    return claims


def position_timelines(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build topic timelines and only propose safe, date-qualified supersession."""
    out = []
    for topic in sorted({c["topic"] for c in claims}):
        cs = sorted((c for c in claims if c["topic"] == topic), key=lambda c: (c.get("asserted_as_of") or "9999", c["id"]))
        edges = []
        for old, new in zip(cs, cs[1:]):
            mode_old = {"asserted", "hedged"}; mode_new = {"asserted", "hedged"}
            eligible = old.get("date_precision") in {"month", "year"} and new.get("date_precision") in {"month", "year"}
            kind = "evolution" if eligible else "contrasts_with"
            edges.append({"from": old["id"], "to": new["id"], "relation": kind, "auto_supersede": eligible, "confirmed": False})
        out.append({"id": _id("tl", topic), "topic": topic, "claim_ids": [c["id"] for c in cs], "edges": edges, "confirmed": False})
    return out
