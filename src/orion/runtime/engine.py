"""Deterministic, offline runtime (SPEC-v0.1 §6). No model or network is called.

Flow: safety gate -> tenant -> memory read -> real index retrieval -> classification
-> generation (injectable; default is extractive) -> sentence-level critic -> one
narrowed retry -> typed answer + audit events. The critic is part of the answer path:
nothing is returned as `documented` unless every sentence passed it.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..index import (EmbeddingProvider, HashedNgramEmbedder, QueryError, RetrievalConfig, TenantContext, TenantKey as PackKey,
                     build_index, documents_from_pack, documents_from_records, retrieve)
from ..index.errors import OrionIndexError, TenantContextError
from ..memory import MemoryStore, TenantKey
from .critic import author_voice, check_entailment
from .errors import RuntimeInputError, RuntimeLoadError
from .gaps import (DOCUMENTED, INFERENCE, MESSAGES, NOT_IN_RECORD, RETRIEVAL_UNCERTAIN, reason)
from .prompt import assemble_prompt
from .safety import SafetyGate

TRACE_VERSION = 1
_HISTORY = re.compile(r"\b(?:used to|previously|formerly|originally|history|historical|in the past|changed? (?:your|his|her|their) mind|"
                      r"evolv\w+|before|earlier|no longer|anymore)\b", re.I)
Generator = Callable[[dict], list]


@dataclass(frozen=True)
class RuntimeConfig:
    deployment_id: str = "local"
    persona_id: str = "default"
    constitution: str = ""
    audience: str = "public"
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    memory_prompt_limit: int = 5


def extractive_generator(ctx: dict) -> list[dict]:
    """Default deterministic 'generator': restates each retrieved claim's stance and qualifiers verbatim,
    citing the claim and the retrieved evidence passages that claim cites. Replaceable by a model-backed one."""
    # Only passages the author voiced are cited as support (a guest's line is never offered as the author's position).
    retrieved = {e["id"] for e in ctx["evidence"] if author_voice(e) is True}
    out = []
    for c in ctx["claims"]:
        ids = [c["id"]] + [x["chunk_id"] for x in c.get("citations", []) if x.get("chunk_id") in retrieved and x["chunk_id"] not in {c["id"]}]
        ids = list(dict.fromkeys(ids))
        temporal = "historical" if c.get("lifecycle") == "superseded" else "current"
        out.append({"text": c["text"], "evidence_ids": ids, "kind": "claim", "temporal": temporal, "claim_id": c["id"]})
        for q in c.get("qualifiers", []):
            out.append({"text": q, "evidence_ids": [c["id"]], "kind": "qualifier", "temporal": temporal, "claim_id": c["id"]})
    return out


class Runtime:
    def __init__(self, index_path: str | Path, *, provider: EmbeddingProvider | None = None, config: RuntimeConfig | None = None,
                 memory: MemoryStore | None = None, safety: SafetyGate | None = None, generator: Generator | None = None,
                 audit: Callable[[dict], None] | None = None, _tmp=None):
        self.index_path = Path(index_path)
        self.provider = provider or HashedNgramEmbedder(256)
        self.config = config or RuntimeConfig()
        self.memory = memory if memory is not None else MemoryStore()
        self.safety = safety or SafetyGate()
        self.generator = generator or extractive_generator
        self._sink = audit
        self.audit_events: deque = deque(maxlen=1000)
        self._tmp = _tmp  # keeps a temporary index alive for the lifetime of the Runtime

    # ----------------------------------------------------------------- construction
    @classmethod
    def from_records(cls, claims: list[dict], mentions: list[dict] | None = None, chunks: list[dict] | None = None,
                     sources: list[dict] | None = None, **kw) -> "Runtime":
        try:
            docs = documents_from_records(list(claims), list(mentions or []), list(chunks or []), sources)
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise RuntimeLoadError(f"malformed pack record: {type(exc).__name__}: {exc}") from exc
        except OrionIndexError as exc:
            raise RuntimeLoadError(str(exc)) from exc
        return cls._build(docs, kw)

    @classmethod
    def from_pack(cls, pack_dir: str | Path, **kw) -> "Runtime":
        pack = Path(pack_dir)
        if not pack.is_dir():
            raise RuntimeLoadError(f"pack directory not found: {pack}")
        try:
            docs = documents_from_pack(pack)
        except (KeyError, TypeError, AttributeError, IndexError, UnicodeDecodeError, OSError) as exc:
            raise RuntimeLoadError(f"malformed pack: {type(exc).__name__}: {exc}") from exc
        except OrionIndexError as exc:
            raise RuntimeLoadError(str(exc)) from exc
        cfg = kw.get("config") or RuntimeConfig()
        const = pack / "constitution.md"
        if not cfg.constitution and const.is_file():
            kw["config"] = RuntimeConfig(**{**cfg.__dict__, "constitution": const.read_text(encoding="utf-8")})
        return cls._build(docs, kw)

    @classmethod
    def _build(cls, docs, kw) -> "Runtime":
        cfg = kw.get("config") or RuntimeConfig()
        provider = kw.get("provider") or HashedNgramEmbedder(256)
        kw = {**kw, "provider": provider}
        tmp = tempfile.TemporaryDirectory(prefix="orion-index-")
        try:
            build_index(Path(tmp.name) / "index.sqlite", PackKey(cfg.deployment_id, cfg.persona_id), docs, provider)
        except OrionIndexError as exc:
            tmp.cleanup()
            raise RuntimeLoadError(str(exc)) from exc
        return cls(Path(tmp.name) / "index.sqlite", _tmp=tmp, **kw)

    # ----------------------------------------------------------------------- helpers
    def _emit(self, events: list, name: str, **fields) -> None:
        ev = {"event": name, "seq": len(events), **fields}
        events.append(ev)
        self.audit_events.append(ev)
        if self._sink is not None:
            self._sink(dict(ev))

    def tenant(self, user_id: str) -> TenantKey:
        try:
            return TenantKey(self.config.deployment_id, self.config.persona_id, user_id)
        except ValueError as exc:
            raise RuntimeInputError(str(exc)) from exc

    def consent(self, user_id: str, granted: bool = True) -> None:
        (self.memory.grant_consent if granted else self.memory.revoke_consent)(self.tenant(user_id))

    # ------------------------------------------------------------------------ answer
    def answer(self, user_id: str, text: str, *, allow_framework_inference: bool = False,
               include_history: bool | None = None) -> dict:
        events: list = []
        decision = self.safety.check(text)
        self._emit(events, "safety.decision", severity=decision.severity, allowed=decision.allowed)
        trace = {"trace_version": TRACE_VERSION, "safety": decision.severity, "retrieval": None, "attempts": 0, "critic": []}
        if not decision.allowed:
            trace["classification"], trace["reason_code"] = None, decision.severity
            return {"blocked": True, "classification": None, "reason": reason(decision.severity), "text": decision.response,
                    "sentences": [], "citations": [], "unreviewed_quotes": [], "closest_documented": [], "ambiguities": [],
                    "prompt": None, "trace": trace, "audit": events}
        tenant = self.tenant(user_id)
        try:
            ctx = TenantContext(*tenant.__dict__.values())
        except TenantContextError as exc:
            raise RuntimeInputError(str(exc)) from exc
        tref = hashlib.sha256("\0".join(tenant.__dict__.values()).encode()).hexdigest()[:12]
        memory_rows = self.memory.read(tenant)[-self.config.memory_prompt_limit:]
        hist = bool(_HISTORY.search(text)) if include_history is None else bool(include_history)
        self._emit(events, "runtime.request", tenant_ref=tref, history=hist, memory_rows=len(memory_rows))

        try:
            res = retrieve(self.index_path, ctx, text, self.provider, audience=self.config.audience, include_history=hist,
                           config=self.config.retrieval)
        except QueryError as exc:
            self._emit(events, "retrieval.failed", error=type(exc).__name__)
            return self._finish(events, trace, tenant, text, memory_rows, None, [], [], [], [], RETRIEVAL_UNCERTAIN,
                                reason("query_unusable"), [], [], hist)
        r = res["results"]
        keep = (lambda it: hist or it.get("lifecycle") != "superseded")  # defensive lifecycle gate: superseded is never current
        claims = sorted((c for c in r["claims"] if keep(c)), key=lambda c: (-c["score"], c["id"]))
        evidence = sorted((e for e in r["evidence"] if keep(e)), key=lambda e: (-e["score"], e["id"]))
        kept_claims = {c["id"] for c in claims}
        # Evidence role entries name the citing claims; never expose IDs of claims retrieval did not return.
        evidence = [{**e, "cited_as": [x for x in e.get("cited_as", []) if x.get("claim_id") in kept_claims]} for e in evidence]
        quotes = [q for q in r["unreviewed_quotes"] if q.get("kind") == "unreviewed_quote"]
        trace["retrieval"] = {"route": res["route"], "coverage": res["coverage"], "ambiguities": res["ambiguities"],
                              "selected": [s["id"] for s in res["trace"]["selected"]], "filters": res["trace"]["filters"],
                              "embedding": res["trace"]["embedding"]}
        self._emit(events, "retrieval.done", route=res["route"], claims=len(claims), evidence=len(evidence), unreviewed=len(quotes),
                   coverage_met=res["coverage"]["met"])
        ambiguities = [a for a in res["ambiguities"] if all(i in {c["id"] for c in claims} for i in a["ids"])]
        lexical = {s["id"] for s in res["trace"]["selected"] if s["fts_rank"] is not None}  # embedding-only hits are not "closest"
        closest = [{"id": c["id"], "text": c["text"], "citations": c["citations"], "lifecycle": c["lifecycle"]} for c in claims
                   if c["lifecycle"] != "superseded" and c["id"] in lexical]

        def gap(cls, rsn):
            return self._finish(events, trace, tenant, text, memory_rows, None, claims, evidence, quotes, [], cls, rsn, closest, ambiguities, hist)

        if not claims and not evidence:
            if allow_framework_inference:
                return gap(INFERENCE, reason("framework_inference_opted_in", closest_available=False))
            return gap(NOT_IN_RECORD, reason("unreviewed_quotes_only" if quotes else "no_adopted_evidence"))
        if not res["coverage"]["met"] or not claims:
            if allow_framework_inference:
                return gap(INFERENCE, reason("framework_inference_opted_in", closest_available=bool(closest)))
            return gap(RETRIEVAL_UNCERTAIN, reason("coverage_below_floor" if claims or evidence else "no_supported_claim", coverage=res["coverage"]))

        support = {c["id"]: {"id": c["id"], "kind": "position", "text": c["text"], "lifecycle": c["lifecycle"], "qualifiers": c["qualifiers"],
                             "cited_as": c.get("cited_as", [])} for c in claims}
        support.update({e["id"]: {"id": e["id"], "kind": "evidence", "text": e["text"], "lifecycle": e["lifecycle"],
                                  "speakers": e.get("speakers", []), "cited_as": e.get("cited_as", [])} for e in evidence})
        non_support = {q["id"] for q in quotes}

        top = claims[0]
        cited = {x.get("chunk_id") for x in top["citations"]}
        attempts = [(claims, evidence), ([top], [e for e in evidence if e["id"] in cited])]
        final = None
        for n, (cl, ev) in enumerate(attempts, 1):
            trace["attempts"] = n
            ctx_in = {"question": text, "claims": cl, "evidence": ev, "history": hist,
                      "prompt": assemble_prompt(self.config.constitution, cl, ev, quotes, memory_rows, text)}
            try:
                drafted = self.generator(ctx_in)
                if not isinstance(drafted, list):
                    raise TypeError("generator must return a list of sentences")
            except Exception as exc:  # a broken generator is a critic failure, never an answer
                drafted = []
                self._emit(events, "generator.failed", attempt=n, error=type(exc).__name__)
            verdict = check_entailment(drafted, support, non_support_ids=non_support)
            trace["critic"].append({"attempt": n, "passed": verdict["passed"], "sentences": len(drafted),
                                    "reasons": sorted({c for s in verdict["sentences"] for c in s["reasons"]} | {i["code"] for i in verdict["issues"]}),
                                    "findings": [{"sentence": s["sentence"], "reasons": s["reasons"], "cited_ids": s["cited_ids"],
                                                  "supporting_ids": s["evidence_ids"], "contradicted_ids": s["contradicted_ids"],
                                                  "misattributed_ids": s["misattributed_ids"]}
                                                 for s in verdict["sentences"] if not s["supported"]]})
            if verdict["passed"]:
                final = (cl, ev, drafted, verdict)
                break
            self._emit(events, "critic.failure", attempt=n, reasons=trace["critic"][-1]["reasons"])
        if final is None:
            last = trace["critic"][-1]
            return gap(RETRIEVAL_UNCERTAIN, reason("critic_failed", attempts=2, reasons=last["reasons"], findings=last["findings"],
                                                   contradicted_ids=sorted({i for f in last["findings"] for i in f["contradicted_ids"]}),
                                                   misattributed_ids=sorted({i for f in last["findings"] for i in f["misattributed_ids"]})))
        cl, ev, drafted, verdict = final
        sentences = [{"text": d["text"], "kind": d.get("kind", "claim"), "temporal": d.get("temporal", "current"),
                      "claim_id": d.get("claim_id"), "evidence_ids": v["evidence_ids"]} for d, v in zip(drafted, verdict["sentences"])]
        if ambiguities:
            return self._finish(events, trace, tenant, text, memory_rows, sentences, cl, ev, quotes, support, RETRIEVAL_UNCERTAIN,
                                reason("ambiguous_record", ambiguities=ambiguities), closest, ambiguities, hist)
        past = any(s["temporal"] == "historical" for s in sentences)
        return self._finish(events, trace, tenant, text, memory_rows, sentences, cl, ev, quotes, support, DOCUMENTED,
                            reason("history_narrated" if past else "adopted_evidence_supports"), [], [], hist)

    # ----------------------------------------------------------------- finish/render
    def _finish(self, events, trace, tenant, text, memory_rows, sentences, claims, evidence, quotes, support, cls, rsn, closest, ambiguities, hist):
        by_id = {x["id"]: x for x in [*claims, *evidence]}
        citations: list = []
        for s in sentences or []:
            for i in s["evidence_ids"]:
                for c in by_id.get(i, {}).get("citations", []):
                    if c not in citations:
                        citations.append(c)
        qview = [{"id": q["id"], "label": q["label"], "text": q["text"], "citations": q["citations"], "speakers": q.get("speakers", [])}
                 for q in quotes]
        out = {"blocked": False, "classification": cls, "reason": rsn, "sentences": sentences or [], "citations": citations,
               "unreviewed_quotes": qview, "closest_documented": closest if cls != DOCUMENTED else [], "ambiguities": ambiguities,
               "history": hist}
        out["text"] = self._render(out)
        out["prompt"] = assemble_prompt(self.config.constitution, claims, evidence, quotes, memory_rows, text)
        written = self.memory.write(tenant, text)  # stored consent only; blocked/crisis turns never reach here
        trace["classification"], trace["reason_code"] = cls, rsn["code"]
        self._emit(events, "runtime.answer", classification=cls, reason_code=rsn["code"], sentences=len(out["sentences"]),
                   citations=len(citations), memory_written=written)
        out["trace"], out["audit"] = trace, events
        return out

    @staticmethod
    def _who(q) -> str:
        sp = [f'{x["label"]}{" (author)" if x.get("is_author") and x["label"] != "author" else ""}' for x in q.get("speakers", []) if x.get("label")]
        return f' (speaker: {", ".join(sp)})' if sp else ""

    @staticmethod
    def _cite(cs) -> str:
        return "; ".join(f'{c.get("source_id")} {c.get("locator")}' for c in cs)

    def _render(self, a: dict) -> str:
        lines: list[str] = []
        if a["sentences"]:
            for s in a["sentences"]:
                label = ("[superseded position] " if s["temporal"] == "historical" else "") + ("Qualification: " if s["kind"] == "qualifier" else "")
                lines.append(f'{label}{s["text"]} [{", ".join(s["evidence_ids"])}]')
            lines.append("Sources: " + " | ".join(self._cite([c]) for c in a["citations"]))
        else:
            lines.append(MESSAGES[a["reason"]["code"]])
            d = a["reason"]["detail"]
            if d.get("contradicted_ids"):  # never hide the conflicting citations that sank the draft
                lines.append("Contradictory citations (the draft was refused because it cited these): " + ", ".join(d["contradicted_ids"]))
            if d.get("misattributed_ids"):
                lines.append("Citations not voiced by the author (wrong speaker or speaker unknown): " + ", ".join(d["misattributed_ids"]))
        if a["ambiguities"]:
            lines.append("Ambiguity (both sides cited, none chosen): " + "; ".join(" vs ".join(x["ids"]) + f' ({x["kind"]})' for x in a["ambiguities"]))
        if a["closest_documented"]:
            lines.append("Closest documented positions (separate; not an answer to this question):")
            lines += [f'- {c["text"]} [{c["id"]}: {self._cite(c["citations"])}]' for c in a["closest_documented"]]
        if a["unreviewed_quotes"]:
            lines.append("Unreviewed verbatim quotes (not the author's position; not evidence for this answer):")
            lines += [f'- "{q["text"]}" [{q["id"]}: {self._cite(q["citations"])}]{self._who(q)}' for q in a["unreviewed_quotes"]]
        return "\n".join(lines)
