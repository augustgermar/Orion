"""Deterministic hybrid retrieval over an Orion index (SPEC-v0.1 §6.1).

Contract summary (normative text lives in tasks/013-m2-index-retrieval.md):
privacy/lifecycle/lane filters are applied in SQL *before* candidate limits;
FTS and embedding candidates are fused by reciprocal rank; ties break by doc id;
lanes are never mixed; the trace never names or counts hidden documents.
"""

from __future__ import annotations

import json as _json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .documents import LANE_CLAIM, LANE_EVIDENCE, LANE_UNREVIEWED, TenantContext, TenantKey
from .errors import EmbeddingError, QueryError, TenantContextError
from .providers import EmbeddingProvider, safe_embed
from .store import open_index, unpack_vec

TRACE_VERSION = 1
MAX_QUERY_CHARS = 2000
UNREVIEWED_LABEL = "unreviewed verbatim quote"
_TERM = re.compile(r'"([^"]*)"|(\w+)', re.UNICODE)
_WORD = re.compile(r"\w+", re.UNICODE)

AUDIENCE_PRIVACY = {"public": ("public",), "author": ("public", "author-only")}


@dataclass(frozen=True)
class RetrievalConfig:
    fts_limit: int = 20
    embedding_limit: int = 20
    rrf_k: int = 60
    final_k: int = 5                     # per lane
    evidence_budget_chars: int = 4000    # evidence lane only; prefix rule
    min_coverage: int = 1                # selected claim+evidence items needed to answer
    embedding_min_score: float | None = None  # cosine floor; None = no floor (uncalibrated)
    allow_unreviewed_quotes: bool = True
    degrade_to_fts: bool = False         # explicit opt-in; recorded in trace
    reranker: None = None                # not implemented in this slice

    def validated(self) -> "RetrievalConfig":
        for name in ("fts_limit", "embedding_limit", "final_k", "evidence_budget_chars"):
            v = getattr(self, name)
            if not isinstance(v, int) or isinstance(v, bool) or v < 1:
                raise QueryError(f"{name} must be a positive integer")
        if not isinstance(self.rrf_k, int) or self.rrf_k < 1:
            raise QueryError("rrf_k must be a positive integer")
        if not isinstance(self.min_coverage, int) or self.min_coverage < 0:
            raise QueryError("min_coverage must be a non-negative integer")
        if self.reranker is not None:
            raise QueryError("reranker is not implemented in this slice")
        return self


def parse_query(query: str) -> list[str]:
    """Raw query -> ordered unique FTS terms. Operators never reach SQLite."""
    if not isinstance(query, str):
        raise QueryError("query must be a string")
    if len(query) > MAX_QUERY_CHARS:
        raise QueryError(f"query exceeds {MAX_QUERY_CHARS} characters")
    terms: list[str] = []
    for m in _TERM.finditer(query):
        if m.group(2):
            term = m.group(2)
        else:  # quoted phrase: keep its word sequence; empty/punctuation-only phrases are ignored
            term = " ".join(_WORD.findall(m.group(1)))
        term = term.casefold()
        if term and term not in terms:
            terms.append(term)
    if not terms:
        raise QueryError("query has no searchable terms")
    return terms


def _fts_expr(terms: list[str]) -> str:
    return " OR ".join('"' + t + '"' for t in terms)  # \w+ only: no quote chars possible


def _sig(x: float) -> float:
    return float(f"{x:.12g}") + 0.0


def _round(x: float, n: int) -> float:
    return round(x, n) + 0.0  # +0.0 normalises -0.0


def retrieve(path: str | Path, ctx: TenantContext, query: str, provider: EmbeddingProvider, *,
             audience: str = "public", include_history: bool = False,
             config: RetrievalConfig | None = None) -> dict[str, Any]:
    if not isinstance(ctx, TenantContext):
        raise TenantContextError("a TenantContext(deployment_id, persona_id, user_id) is required")
    if audience not in AUDIENCE_PRIVACY:
        raise QueryError(f"audience must be one of {sorted(AUDIENCE_PRIVACY)}")
    cfg = (config or RetrievalConfig()).validated()
    terms = parse_query(query)

    conn, meta = open_index(path, ctx.pack_key, provider)
    try:
        privacy_ok = AUDIENCE_PRIVACY[audience]
        history = ("current", "contested") + (("superseded",) if include_history else ())
        lifecycle_by_lane = {LANE_CLAIM: history, LANE_EVIDENCE: history, LANE_UNREVIEWED: ("unreviewed",)}
        lanes = [LANE_CLAIM, LANE_EVIDENCE] + ([LANE_UNREVIEWED] if cfg.allow_unreviewed_quotes else [])

        qvec, emb_status = None, "used"
        try:
            qvec = safe_embed(provider, [query])[0]
        except EmbeddingError as exc:
            if not cfg.degrade_to_fts:
                raise
            emb_status = f"degraded: {type(exc).__name__}"

        fts_table = "fts_public" if audience == "public" else "fts_author"
        expr = _fts_expr(terms)
        cand_trace: dict[str, dict] = {}
        fused: dict[str, dict] = {}
        docs: dict[str, dict] = {}

        for lane in lanes:
            lc = lifecycle_by_lane[lane]
            ph_p, ph_l = ",".join("?" * len(privacy_ok)), ",".join("?" * len(lc))
            # Order in Python on a 12-significant-digit score so float noise cannot reorder ties.
            fts_rows = conn.execute(
                f"SELECT d.doc_id, bm25({fts_table}) FROM {fts_table} JOIN docs d ON d.rowid = {fts_table}.rowid "
                f"WHERE {fts_table} MATCH ? AND d.lane = ? AND d.privacy IN ({ph_p}) AND d.lifecycle IN ({ph_l})",
                (expr, lane, *privacy_ok, *lc)).fetchall()
            ranked = sorted(((i, _sig(-s)) for i, s in fts_rows), key=lambda t: (-t[1], t[0]))[:cfg.fts_limit]
            fts = [{"id": i, "rank": r + 1, "score": s} for r, (i, s) in enumerate(ranked)]

            emb: list[dict] = []
            if qvec is not None:
                rows = conn.execute(
                    f"SELECT d.doc_id, v.vec FROM docs d JOIN vectors v ON v.rowid = d.rowid "
                    f"WHERE d.lane = ? AND d.privacy IN ({ph_p}) AND d.lifecycle IN ({ph_l})",
                    (lane, *privacy_ok, *lc)).fetchall()
                scored = []
                for doc_id, blob in rows:
                    s = _round(sum(a * b for a, b in zip(qvec, unpack_vec(blob))), 9)
                    if cfg.embedding_min_score is None or s >= cfg.embedding_min_score:
                        scored.append((doc_id, s))
                scored.sort(key=lambda t: (-t[1], t[0]))
                emb = [{"id": i, "rank": r + 1, "score": s} for r, (i, s) in enumerate(scored[:cfg.embedding_limit])]
            cand_trace[lane] = {"fts": fts, "embedding": emb}

            for src, items in (("fts", fts), ("embedding", emb)):
                for it in items:
                    f = fused.setdefault(it["id"], {"lane": lane, "score": 0.0, "fts_rank": None, "fts_score": None,
                                                    "embedding_rank": None, "embedding_score": None})
                    f["score"] += 1.0 / (cfg.rrf_k + it["rank"])
                    f[f"{src}_rank"], f[f"{src}_score"] = it["rank"], it["score"]

        # Select per lane.
        selected, dropped = [], []
        by_lane: dict[str, list[tuple[str, dict]]] = {l: [] for l in lanes}
        for doc_id, f in fused.items():
            by_lane[f["lane"]].append((doc_id, f))
        for lane in lanes:
            ordered = sorted(by_lane[lane], key=lambda t: (-_round(t[1]["score"], 12), t[0]))[:cfg.final_k]
            budget = cfg.evidence_budget_chars
            for pos, (doc_id, f) in enumerate(ordered):
                row = conn.execute("SELECT doc_id, lane, lifecycle, text, citations, meta FROM docs WHERE doc_id = ?", (doc_id,)).fetchone()
                if lane == LANE_EVIDENCE:
                    if len(row[3]) > budget:
                        dropped.extend({"id": d, "reason": "evidence_budget"} for d, _ in ordered[pos:])
                        break
                    budget -= len(row[3])
                docs[doc_id] = row
                selected.append((doc_id, f))

        results: dict[str, list[dict]] = {"claims": [], "evidence": [], "unreviewed_quotes": []}
        trace_selected = []
        for doc_id, f in selected:
            _, lane, lifecycle, text, cites, dmeta = docs[doc_id]
            m, citations = _json.loads(dmeta), _json.loads(cites)
            score = _round(f["score"], 12)
            if lane == LANE_CLAIM:
                item = {"id": doc_id, "kind": "position", "text": text, "lifecycle": lifecycle, "citations": citations,
                        "qualifiers": m.get("qualifiers", []), "asserted_as_of": m.get("asserted_as_of"),
                        "valid_from": m.get("valid_from"), "valid_to": m.get("valid_to"), "basis": m.get("basis"), "cited_as": m.get("cited_as", []),
                        "score": score}
                results["claims"].append(item)
            elif lane == LANE_EVIDENCE:
                results["evidence"].append({"id": doc_id, "kind": "evidence", "text": text, "lifecycle": lifecycle,
                                            "citations": citations, "speakers": m.get("speakers", []),
                                            "cited_as": m.get("cited_as", []), "score": score})
            else:
                results["unreviewed_quotes"].append({"id": doc_id, "kind": "unreviewed_quote", "label": UNREVIEWED_LABEL,
                                                     "text": text, "citations": citations, "speakers": m.get("speakers", []),
                                                     "score": score})
            trace_selected.append({"id": doc_id, "lane": lane, "fused_score": score,
                                   **{k: f[k] for k in ("fts_rank", "fts_score", "embedding_rank", "embedding_score")}})

        # Ambiguity: contested claims and selected contrasts_with pairs (both sides cited).
        ambiguities = []
        claim_ids = {c["id"] for c in results["claims"]}
        for c in results["claims"]:
            if c["lifecycle"] == "contested":
                ambiguities.append({"kind": "contested", "ids": [c["id"]]})
            for other in _json.loads(docs[c["id"]][5]).get("contrasts_with", []):
                if other in claim_ids:
                    pair = sorted([c["id"], other])
                    entry = {"kind": "contrasts_with", "ids": pair}
                    if entry not in ambiguities:
                        ambiguities.append(entry)
        ambiguities.sort(key=lambda a: (a["kind"], a["ids"]))

        # Coverage counts only *supported* documented items: an FTS hit, or a cosine at/above an explicitly
        # configured floor. A dense retriever always returns its top-N, so without a calibrated floor
        # embedding-only items are selectable but never count as coverage (conservative: toward gap admission).
        documented = [f for d, f in selected if f["lane"] in (LANE_CLAIM, LANE_EVIDENCE)]
        supported = sum(1 for f in documented if f["fts_rank"] is not None or (
            cfg.embedding_min_score is not None and f["embedding_score"] is not None))
        coverage = {"selected": len(documented), "supported": supported, "minimum": cfg.min_coverage,
                    "met": supported >= cfg.min_coverage}
        trace = {
            "trace_version": TRACE_VERSION,
            "tenant": {"deployment_id": ctx.deployment_id, "persona_id": ctx.persona_id, "user_id": ctx.user_id},
            "audience": audience, "include_history": include_history,
            "index": {"fingerprint": meta["fingerprint"], "schema_version": meta["schema_version"], "profile_id": meta["profile_id"]},
            "config": {**asdict(cfg)},
            "query": {"raw": query, "terms": terms},
            "filters": {"privacy_allowed": list(privacy_ok), "lifecycle_allowed_by_lane": {l: list(lifecycle_by_lane[l]) for l in lanes},
                        "lanes": lanes},
            "embedding": {"status": emb_status},
            "candidates": cand_trace, "selected": trace_selected, "dropped": dropped,
            "ambiguities": ambiguities, "coverage": coverage,
        }
        return {"results": results, "ambiguities": ambiguities, "coverage": coverage,
                "route": "answer" if coverage["met"] else "gap_admission", "trace": trace}
    finally:
        conn.close()
