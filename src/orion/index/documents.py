"""Index documents, privacy normalisation, tenant keys, and the pack loader."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .errors import InvalidRecordError, TenantContextError

LANE_CLAIM = "claim"
LANE_EVIDENCE = "evidence"
LANE_UNREVIEWED = "unreviewed_quote"
LANES = (LANE_CLAIM, LANE_EVIDENCE, LANE_UNREVIEWED)

# Restrictiveness order: later is more restrictive.
PRIVACY_ORDER = ("public", "author-only", "never-surface")
LIFECYCLES = ("current", "contested", "superseded")
UNREVIEWED_LIFECYCLE = "unreviewed"


def normalize_privacy(value: Any) -> str:
    """Missing -> author-only (SPEC §4.2/§10). Unknown/non-string -> error (fail closed).

    Matching is exact: ' public' or 'Public' is an error, not a silent downgrade
    to author-only that would hide a data bug.
    """
    if value is None:
        return "author-only"
    if isinstance(value, str) and value in PRIVACY_ORDER:
        return value
    raise InvalidRecordError(f"unknown privacy value {value!r}; expected one of {PRIVACY_ORDER} or absent")


def most_restrictive(values: Iterable[str]) -> str:
    vals = list(values)
    if not vals:
        return "author-only"
    return max(vals, key=PRIVACY_ORDER.index)


def _nonempty(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise TenantContextError(f"{name} is required and must be a non-empty string without surrounding whitespace")
    return value


@dataclass(frozen=True)
class TenantKey:
    """Pack-index key. One index file per key."""
    deployment_id: str
    persona_id: str

    def __post_init__(self):
        _nonempty("deployment_id", self.deployment_id)
        _nonempty("persona_id", self.persona_id)


@dataclass(frozen=True)
class TenantContext:
    """Full runtime key (SPEC §6.4). user_id is mandatory even though the shared
    pack index holds no per-user rows: a request without it is rejected, and it is
    carried into the trace. Per-user memory itself is a later slice."""
    deployment_id: str
    persona_id: str
    user_id: str

    def __post_init__(self):
        _nonempty("deployment_id", self.deployment_id)
        _nonempty("persona_id", self.persona_id)
        _nonempty("user_id", self.user_id)

    @property
    def pack_key(self) -> TenantKey:
        return TenantKey(self.deployment_id, self.persona_id)


@dataclass(frozen=True)
class IndexDocument:
    doc_id: str
    lane: str
    text: str                 # display text (verbatim for evidence/unreviewed lanes)
    search_text: str          # what FTS and embeddings see
    privacy: str | None = None
    lifecycle: str = "current"
    citations: tuple = ()     # tuple of dicts {source_id, locator, chunk_id}
    meta: dict = field(default_factory=dict)

    def validated(self) -> "IndexDocument":
        if not isinstance(self.doc_id, str) or not self.doc_id:
            raise InvalidRecordError("doc_id must be a non-empty string")
        if self.lane not in LANES:
            raise InvalidRecordError(f"{self.doc_id}: lane {self.lane!r} is not indexable (per-user memory is never indexed)")
        if not isinstance(self.text, str) or not self.text.strip():
            raise InvalidRecordError(f"{self.doc_id}: empty text")
        if not isinstance(self.search_text, str) or not self.search_text.strip():
            raise InvalidRecordError(f"{self.doc_id}: empty search_text")
        priv = normalize_privacy(self.privacy)
        allowed = (UNREVIEWED_LIFECYCLE,) if self.lane == LANE_UNREVIEWED else LIFECYCLES
        if self.lifecycle not in allowed:
            raise InvalidRecordError(f"{self.doc_id}: lifecycle {self.lifecycle!r} invalid for lane {self.lane}")
        if self.lane != LANE_UNREVIEWED and not self.citations:
            raise InvalidRecordError(f"{self.doc_id}: documented lanes require a citation")
        return IndexDocument(self.doc_id, self.lane, self.text, self.search_text, priv, self.lifecycle,
                             tuple(dict(c) for c in self.citations), dict(self.meta))


# ---------------------------------------------------------------- pack loader

def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise InvalidRecordError(f"{path.name}:{n}: invalid JSON ({exc.msg})") from exc
    return out


def _cite(source_id: str, locator: str, chunk_id: str | None) -> dict:
    return {"source_id": source_id, "locator": locator, "chunk_id": chunk_id}


def _dedupe(items) -> tuple:
    out: list[dict] = []
    for it in items:
        if it not in out:
            out.append(it)
    return tuple(out)


def _author_labels(sources: list[dict] | None) -> dict[str, dict[str, bool]]:
    """sources.yaml `speakers[{label, person, is_author}]` -> {source_id: {label: is_author}}. Malformed -> error."""
    out: dict[str, dict[str, bool]] = {}
    for s in sources or []:
        if not isinstance(s, dict) or not isinstance(s.get("id"), str):
            raise InvalidRecordError("sources entry needs a string id")
        labels: dict[str, bool] = {}
        if "text" in s:
            # Attribution role labels from book structure; no manifest speakers exist.
            labels.update({"author": True, "quoted-other": False, "epigraph": False,
                           "footnote": False, "editor": False})
        for sp in s.get("speakers") or []:
            if not isinstance(sp, dict) or not isinstance(sp.get("label"), str) or not isinstance(sp.get("is_author"), bool):
                raise InvalidRecordError(f"{s['id']}: speakers entries need a string label and boolean is_author")
            labels[sp["label"]] = sp["is_author"]
        out[s["id"]] = labels
    return out


def _speakers(labels: list, known: dict[str, bool]) -> list[dict]:
    """[{label, is_author}]; is_author is None when the source manifest does not say (never guessed)."""
    return [{"label": str(l), "is_author": known.get(l)} for l in labels]


def documents_from_pack(pack_dir: str | Path) -> list[IndexDocument]:
    """Map a pack folder to index documents. Does not schema-validate (run
    `orion-pack validate` first); it does enforce what retrieval depends on."""
    pack = Path(pack_dir)
    claims = _jsonl(pack / "claims.jsonl")
    mentions = _jsonl(pack / "mentions.jsonl")
    chunks = []
    for f in sorted((pack / "chunks").glob("*.json")) if (pack / "chunks").is_dir() else []:
        try:
            chunks.append(json.loads(f.read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            raise InvalidRecordError(f"{f.name}: invalid JSON ({exc.msg})") from exc
    sources = None
    sp = pack / "sources.yaml"
    if sp.is_file():
        import yaml
        try:
            loaded = yaml.safe_load(sp.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise InvalidRecordError(f"sources.yaml: invalid YAML ({exc})") from exc
        if not isinstance(loaded, dict) or not isinstance(loaded.get("sources", []), list):
            raise InvalidRecordError("sources.yaml: expected a mapping with a sources list")
        sources = loaded.get("sources", [])
    return documents_from_records(claims, mentions, chunks, sources)


def documents_from_records(claims: list[dict], mentions: list[dict], chunks: list[dict],
                           sources: list[dict] | None = None) -> list[IndexDocument]:
    """`sources` (optional, the sources.yaml list) supplies the manifest speaker->is_author flags."""
    author_of = _author_labels(sources)
    docs: list[IndexDocument] = []
    adopted_mentions: set[str] = set()
    rejected_mentions: set[str] = set()
    cited_by_adopted: dict[str, list[dict]] = {}
    chunk_refs_rejected: set[str] = set()

    for c in claims:
        review = c.get("review")
        if review == "adopted":
            adopted_mentions.update(c.get("mention_ids", []))
            for ev in c.get("evidence", []):
                cited_by_adopted.setdefault(ev["chunk_id"], []).append(c)
        elif review == "rejected":
            rejected_mentions.update(c.get("mention_ids", []))
            chunk_refs_rejected.update(ev["chunk_id"] for ev in c.get("evidence", []))

    chunk_by_id = {ch["chunk_id"]: ch for ch in chunks}
    for c in claims:
        if c.get("review") != "adopted":
            continue
        quals = [q["text"] for q in c.get("qualifiers", [])]
        # Structural context (book chapter/section titles) rides in search_text only;
        # claim display text stays the stance verbatim.
        sections = []
        for e in c.get("evidence", []):
            st = (chunk_by_id.get(e["chunk_id"]) or {}).get("structure") or {}
            title = " > ".join(st.get("section") or [])
            if title and title not in sections:
                sections.append(title)
        search = " ".join(filter(None, [c.get("topic"), c.get("stance"), c.get("reasoning"), *quals, *sections]))
        contrasts = sorted(r["target"] for r in c.get("relations", []) if r.get("kind") == "contrasts_with")
        docs.append(IndexDocument(
            doc_id=c["id"], lane=LANE_CLAIM, text=c["stance"], search_text=search,
            privacy=c.get("privacy"), lifecycle=c.get("lifecycle", "current"),
            citations=_dedupe(_cite(e["source_id"], e["locator"], e["chunk_id"]) for e in c.get("evidence", [])),
            meta={"topic": c.get("topic"), "qualifiers": quals, "asserted_as_of": c.get("asserted_as_of"),
                  "valid_from": c.get("valid_from"), "valid_to": c.get("valid_to"),
                  "contrasts_with": contrasts, "basis": c.get("basis"),
                  "cited_as": [{"claim_id": c["id"], "chunk_id": e["chunk_id"], "role": e.get("role"), "speaker": e.get("speaker")}
                               for e in c.get("evidence", [])],
                  "evidence_ids": list(dict.fromkeys(e["chunk_id"] for e in c.get("evidence", [])))},
        ))

    for ch in chunks:
        cid = ch["chunk_id"]
        citing = cited_by_adopted.get(cid)
        cite = (_cite(ch["source_id"], ch["locator"], cid),)
        if citing:
            lifecycles = {c.get("lifecycle", "current") for c in citing}
            lifecycle = "current" if lifecycles & {"current", "contested"} else "superseded"
            privacy = most_restrictive(normalize_privacy(c.get("privacy")) for c in citing)
            cited_as = [{"claim_id": c["id"], "chunk_id": cid, "role": e.get("role"), "speaker": e.get("speaker")}
                        for c in citing for e in c.get("evidence", []) if e["chunk_id"] == cid]
            docs.append(IndexDocument(cid, LANE_EVIDENCE, ch["text"], ch.get("search_text") or ch["text"],
                                      privacy, lifecycle, cite,
                                      {"speakers": _speakers(ch.get("speakers", []), author_of.get(ch["source_id"], {})),
                                       "cited_as": cited_as, "cited_by": sorted({c["id"] for c in citing})}))
        elif cid in chunk_refs_rejected:
            continue  # tied to author-rejected material: not retrievable at all
        else:
            # Uncited chunk: the schema has no public flag for it -> author-only.
            docs.append(IndexDocument(cid, LANE_UNREVIEWED, ch["text"], ch.get("search_text") or ch["text"],
                                      "author-only",
                                      UNREVIEWED_LIFECYCLE, cite,
                                      {"speakers": _speakers(ch.get("speakers", []), author_of.get(ch["source_id"], {}))}))

    for m in mentions:
        if m["id"] in adopted_mentions or m["id"] in rejected_mentions:
            continue
        ev = m["evidence"]
        # Verbatim, pipeline-resolved quote only; never the stance paraphrase.
        docs.append(IndexDocument(m["id"], LANE_UNREVIEWED, ev["quote_short"], ev["quote_short"], "author-only",
                                  UNREVIEWED_LIFECYCLE, (_cite(ev["source_id"], ev["locator"], ev.get("chunk_id")),),
                                  {"speaker": m.get("speaker"),
                                   # mention.speaker is the pipeline-normalised role ("author" or not); not a manifest label
                                   "speakers": [{"label": m.get("speaker"), "is_author": m.get("speaker") == "author"}]
                                   if isinstance(m.get("speaker"), str) else []}))
    return docs
