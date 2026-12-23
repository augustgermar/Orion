"""Pack validator (SPEC-v0.1 §12 M0).

Layers: (1) JSON Schema per file; (2) cross-file semantic rules JSON Schema
cannot express: anchor resolution, basis/lifecycle, privacy defaults,
constitution staleness, assent laundering, modality gating, merge rules.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from . import spans

SCHEMA_DIR = Path(__file__).resolve().parents[3] / "schemas"
UNIVERSALS = re.compile(r"\b(always|never|all|every|none|no one|nobody)\b", re.I)
NGRAM = 6


@dataclass(frozen=True)
class Issue:
    severity: str  # "error" | "warning"
    code: str
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.severity.upper():7} {self.code:18} {self.where}: {self.message}"


def _schema(name: str) -> Draft202012Validator:
    s = json.loads((SCHEMA_DIR / name).read_text())
    return Draft202012Validator(s)


def claim_state_hash(c: dict) -> str:
    """Content hash a constitution statement is confirmed against (§4.3)."""
    core = {
        "id": c["id"], "stance": c["stance"], "reasoning": c.get("reasoning"),
        "qualifiers": sorted((q["kind"], q["governs"], q["scope"], q["text"]) for q in c["qualifiers"]),
        "basis": c["basis"], "lifecycle": c["lifecycle"], "review": c["review"],
    }
    return spans.sha(json.dumps(core, sort_keys=True, separators=(",", ":")))


class _Ctx:
    def __init__(self, root: Path):
        self.root = root
        self.issues: list[Issue] = []

    def add(self, sev, code, where, msg):
        self.issues.append(Issue(sev, code, where, msg))

    def err(self, code, where, msg):
        self.add("error", code, where, msg)

    def warn(self, code, where, msg):
        self.add("warning", code, where, msg)

    def schema_check(self, validator, obj, where, code="SCHEMA") -> bool:
        ok = True
        for e in sorted(validator.iter_errors(obj), key=lambda e: list(map(str, e.path))):
            loc = "/".join(map(str, e.path)) or "<root>"
            self.err(code, f"{where}#{loc}", e.message[:300])
            ok = False
        return ok


def _load_yaml(ctx, rel):
    p = ctx.root / rel
    if not p.exists():
        ctx.err("MISSING", rel, "required file missing")
        return None
    try:
        return yaml.safe_load(p.read_text())
    except yaml.YAMLError as e:
        ctx.err("PARSE", rel, str(e).splitlines()[0])
        return None


def _load_jsonl(ctx, rel):
    p = ctx.root / rel
    if not p.exists():
        ctx.err("MISSING", rel, "required file missing")
        return []
    out, prev_id, raw_lines = [], None, p.read_text().splitlines()
    for i, line in enumerate(raw_lines, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            ctx.err("PARSE", f"{rel}:{i}", str(e))
            continue
        if not isinstance(obj, dict):
            ctx.err("SCHEMA", f"{rel}:{i}", f"record must be a JSON object, got {type(obj).__name__}")
            continue
        canon = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if canon != line.strip():
            ctx.warn("ORDER", f"{rel}:{i}", "keys not sorted/compact (§4.2 stable diffs)")
        rid = obj.get("id") if isinstance(obj, dict) else None
        if rid and prev_id and rid < prev_id:
            ctx.warn("ORDER", f"{rel}:{i}", "records not sorted by id")
        prev_id = rid or prev_id
        obj["__line"] = i
        out.append(obj)
    return out


def _resolve(ctx, where, chunks, ev: dict, sources: dict, *, check_quote=True):
    """Resolve one evidence/anchor against its chunk. Returns True if resolved."""
    cid = ev["chunk_id"]
    ch = chunks.get(cid)
    if ch is None:
        ctx.err("ANCHOR", where, f"chunk {cid} not in chunks/")
        return False
    a, b = ev["char_start"], ev["char_end"]
    text = ch["text"]
    if not (0 <= a < b <= len(text)):
        ctx.err("ANCHOR", where, f"span {a}:{b} outside chunk text (len {len(text)})")
        return False
    sp = text[a:b]
    if spans.span_hash(sp) != ev["span_hash"]:
        ctx.err("ANCHOR", where, "span_hash does not match chunk text slice")
        return False
    if "source_id" in ev:
        if ev["source_id"] != ch["source_id"] or ev["transcript_hash"] != ch["transcript_hash"]:
            ctx.err("ANCHOR", where, "source_id/transcript_hash disagree with chunk")
            return False
        s = sources.get(ev["source_id"])
        if s is None:
            ctx.err("SOURCE", where, f"unknown source {ev['source_id']}")
            return False
        if _pinned_hash(s) != ev["transcript_hash"]:
            ctx.err("ANCHOR", where, "transcript_hash differs from sources.yaml (stale generation?)")
            return False
    if check_quote and "quote_short" in ev:
        q = ev["quote_short"]
        if spans.word_count(q) > 40:
            ctx.err("QUOTE", where, "quote_short exceeds 40 words")
        if spans.normalize(q) not in spans.normalize(sp):
            ctx.err("QUOTE", where, "quote_short is not text from the resolved span (never model-authored)")
    return True


def validate_pack(root) -> list[Issue]:
    root = Path(root)
    ctx = _Ctx(root)
    if not root.is_dir():
        ctx.err("MISSING", str(root), "pack directory not found")
        return ctx.issues

    persona = _load_yaml(ctx, "persona.yaml")
    srcdoc = _load_yaml(ctx, "sources.yaml")
    claims = _load_jsonl(ctx, "claims.jsonl")
    mentions = _load_jsonl(ctx, "mentions.jsonl")

    _check_persona(ctx, persona)
    sources = _check_sources(ctx, srcdoc)
    chunks = _load_chunks(ctx, sources)
    mmap = _check_mentions(ctx, mentions, chunks, sources)
    cmap = _check_claims(ctx, claims, mmap, chunks, sources, persona)
    _check_constitution(ctx, cmap)
    return ctx.issues


# ---------------------------------------------------------------- persona
def _check_persona(ctx, p):
    if p is None:
        return
    if not ctx.schema_check(_schema("persona.schema.json"), p, "persona.yaml"):
        return
    if p["kind"] == "real-person":
        if not p["disclosure"].strip():
            ctx.err("PERSONA", "persona.yaml#disclosure", "disclosure must be non-empty for real-person packs (§4.1)")
        if "authorization" not in p and not p.get("private_research"):
            ctx.err("PERSONA", "persona.yaml#authorization",
                    "real-person packs require authorization (§10) unless labeled private_research")
    if p["invention_policy"] == "invention-allowed" and p["kind"] != "fictional":
        ctx.warn("PERSONA", "persona.yaml#invention_policy",
                 "invention-allowed is for fiction/explicit opt-in (§4.1); non-fictional pack")
    if p["kind"] != "fictional" and not p["disclosure"].strip():
        ctx.warn("PERSONA", "persona.yaml#disclosure", "empty disclosure (§10: personas identify as AI)")


def _pinned_hash(source: dict) -> str:
    """Canonical-text hash pin: transcript_hash, or text_hash for book/essay sources."""
    if "text" in source:
        return source["text"]["text_hash"]
    return source["transcript"]["transcript_hash"]


# ---------------------------------------------------------------- sources/chunks
def _check_sources(ctx, doc):
    if doc is None:
        return {}
    if not ctx.schema_check(_schema("sources.schema.json"), doc, "sources.yaml"):
        return {}
    out = {}
    for s in doc["sources"]:
        if s["id"] in out:
            ctx.err("DUP", "sources.yaml", f"duplicate source id {s['id']}")
        out[s["id"]] = s
        if s.get("speakers") and not any(sp["is_author"] for sp in s["speakers"]):
            ctx.warn("SOURCE", f"sources.yaml#{s['id']}", "no speaker marked is_author")
    return out


def _load_chunks(ctx, sources):
    out = {}
    d = ctx.root / "chunks"
    if not d.is_dir():
        ctx.err("MISSING", "chunks/", "chunk store directory missing")
        return out
    v = _schema("chunk.schema.json")
    for p in sorted(d.glob("*.json")):
        rel = f"chunks/{p.name}"
        try:
            ch = json.loads(p.read_text())
        except json.JSONDecodeError as e:
            ctx.err("PARSE", rel, str(e))
            continue
        if not ctx.schema_check(v, ch, rel):
            continue
        if p.stem != ch["chunk_id"]:
            ctx.err("CHUNK", rel, "filename must equal chunk_id")
        want = spans.chunk_id(ch["source_id"], ch["transcript_hash"], ch["span_start"], ch["span_end"])
        if want != ch["chunk_id"]:
            ctx.err("CHUNK", rel, f"chunk_id != hash(source_id, transcript_hash, span); expected {want}")
        s = sources.get(ch["source_id"])
        if s is None:
            ctx.err("SOURCE", rel, f"unknown source {ch['source_id']}")
        else:
            if _pinned_hash(s) != ch["transcript_hash"]:
                ctx.err("CHUNK", rel, "transcript_hash differs from sources.yaml")
            if ch["redistributable"] and s["rights_basis"]["kind"] == "licensed":
                ctx.err("RIGHTS", rel, "redistributable=true but source rights basis is 'licensed' (§4.2/§4.7)")
        out[ch["chunk_id"]] = ch
    return out


# ---------------------------------------------------------------- mentions
def _check_mentions(ctx, mentions, chunks, sources):
    v = _schema("mention.schema.json")
    out = {}
    for m in mentions:
        line = m.pop("__line")
        where = f"mentions.jsonl:{line}"
        if not ctx.schema_check(v, m, where):
            continue
        if m["id"] in out:
            ctx.err("DUP", where, f"duplicate mention id {m['id']}")
        out[m["id"]] = m
        ev = m["evidence"]
        ok = _resolve(ctx, f"{where}#evidence", chunks, ev, sources)
        m["__ok"] = ok
        for i, q in enumerate(m["qualifiers"]):
            _resolve(ctx, f"{where}#qualifiers/{i}", chunks, q["anchor"], sources, check_quote=False)
            if ev["chunk_id"] != q["anchor"]["chunk_id"]:
                ctx.warn("QUAL", f"{where}#qualifiers/{i}", "qualifier anchored in a different chunk than the assertion (qualifier-far-from-assertion)")
        mode, role = m["modality"]["mode"], m["speaker_role"]
        if (mode == "assents-to-other") != (role == "assents"):
            ctx.err("MODALITY", where, "speaker_role 'assents' iff modality 'assents-to-other'")
        if mode == "hedged" and not any(q["kind"] == "hedge" for q in m["qualifiers"]):
            ctx.err("MODALITY", where, "hedged mention must carry its hedge as a qualifier (§4.2)")
        if mode in ("hedged", "quoting-other", "assents-to-other") and not m["modality"].get("marker_text"):
            ctx.warn("MODALITY", where, f"mode '{mode}' without marker_text")
        if mode in ("asserted", "hedged") and role != "asserts":
            ctx.err("MODALITY", where, f"mode '{mode}' requires speaker_role 'asserts'")
        if m["speaker_confidence"] is not None and not (0 <= m["speaker_confidence"] <= 1):
            ctx.err("RANGE", where, "speaker_confidence out of range")
        _date_precision(ctx, where, m["asserted_as_of"], m["date_precision"])
        s = sources.get(ev["source_id"])
        if s and m["asserted_as_of"] != s["date"]:
            ctx.warn("DATE", where, f"asserted_as_of {m['asserted_as_of']} != source date {s['date']} (retrospective?)")
    return out


def _date_precision(ctx, where, d, prec):
    n = {"day": 10, "month": 7, "year": 4}
    if d is None:
        if prec != "unknown":
            ctx.err("DATE", where, "date null requires date_precision 'unknown'")
    elif prec == "unknown" or len(d) != n[prec]:
        ctx.err("DATE", where, f"date '{d}' inconsistent with precision '{prec}'")


# ---------------------------------------------------------------- claims
def _check_claims(ctx, claims, mmap, chunks, sources, persona):
    v = _schema("claim.schema.json")
    out = {}
    for c in claims:
        line = c.pop("__line")
        where = f"claims.jsonl:{line}"
        if not ctx.schema_check(v, c, where):
            continue
        if c["id"] in out:
            ctx.err("DUP", where, f"duplicate claim id {c['id']}")
        out[c["id"]] = c
        c["__where"] = where

    for c in out.values():
        _one_claim(ctx, c, c["__where"], out, mmap, chunks, sources, persona)
    return out


def _one_claim(ctx, c, where, cmap, mmap, chunks, sources, persona):
    # --- mentions
    ms = []
    for mid_ in c["mention_ids"]:
        if mid_ not in mmap:
            ctx.err("MENTION", where, f"mention_ids references unknown mention {mid_}")
        else:
            ms.append(mmap[mid_])
    for q in c["qualifiers"]:
        for mid_ in q["mention_ids"]:
            if mid_ not in c["mention_ids"]:
                ctx.err("MENTION", where, f"qualifier cites mention {mid_} not in claim.mention_ids")
    # --- relations
    for r in c["relations"]:
        if r["target"] not in cmap:
            ctx.err("RELATION", where, f"relation target {r['target']} not found")
        if r["target"] == c["id"]:
            ctx.err("RELATION", where, "relation targets itself")
    # --- evidence resolution (every entry, not only documented)
    resolved = True
    for i, ev in enumerate(c["evidence"]):
        resolved &= _resolve(ctx, f"{where}#evidence/{i}", chunks, ev, sources)
    # --- basis / evidence rules
    roles = [e["role"] for e in c["evidence"]]
    author_asserts = [e for e in c["evidence"] if e["role"] == "asserts" and e["speaker"] == "author"
                      and not e.get("no_longer_verbatim_supporting")]
    if c["basis"] == "documented":
        if not author_asserts:
            ctx.err("BASIS", where, "documented claim needs >=1 evidence with role 'asserts', speaker 'author' (§4.2)")
        elif not resolved:
            ctx.err("BASIS", where, "documented claim has an evidence span that does not resolve")
        if c["type"] == "position":
            grounding = [m for m in ms if m["modality"]["mode"] in ("asserted", "hedged") and m["speaker_role"] == "asserts"]
            if ms and not grounding:
                ctx.err("MODALITY", where, "documented position grounded only by non-asserted/hedged mentions (§4.2 modality gate)")
            if not ms:
                ctx.err("MODALITY", where, "documented position has no mentions")
        if any(e["role"] == "assents" for e in c["evidence"]) and not author_asserts:
            ctx.err("ASSENT", where, "assent-only evidence cannot be 'documented'; use basis 'inferred'")
    elif c["basis"] == "inferred":
        if "assents" in roles and "asserts" not in roles and "context" not in roles:
            ctx.err("ASSENT", where, "assent evidence must show the context (question) alongside (§4.2)")
    elif c["basis"] == "author-asserted":
        # evidence cites the interview / review-round source; resolution already checked above
        if not any(sources.get(e["source_id"], {}).get("type") == "interview" for e in c["evidence"]):
            ctx.warn("BASIS", where, "author-asserted claim does not cite an interview source")
    # --- lifecycle / review / privacy
    if c["lifecycle"] == "superseded":
        if not c["valid_to"]:
            ctx.err("LIFECYCLE", where, "superseded claim needs valid_to")
        linked = any(r["kind"] in ("reversal", "retraction", "evolution", "refines") and r["target"] == c["id"]
                     for o in cmap.values() for r in o["relations"])
        if not linked:
            ctx.err("LIFECYCLE", where, "superseded claim has no incoming reversal/retraction/evolution/refines relation")
    elif c["lifecycle"] == "current" and c["valid_to"]:
        ctx.err("LIFECYCLE", where, "current claim must have valid_to null")
    if c["valid_from"] and c["valid_to"] and c["valid_to"] < c["valid_from"]:
        ctx.err("LIFECYCLE", where, "valid_to precedes valid_from")
    if c["privacy"] != "author-only" and c["review"] not in ("adopted",):
        ctx.err("PRIVACY", where, f"privacy '{c['privacy']}' before author adoption; default is author-only (§4.2)")
    if c["review"] == "rejected" and c["privacy"] == "public":
        ctx.err("PRIVACY", where, "rejected claim cannot be public")
    for m in ms:
        if m.get("privacy_flags") and c["privacy"] == "public":
            ctx.err("PRIVACY", where, f"public claim built on privacy-flagged mention {m['id']}; author must set explicitly (fast-pass)")
    for r in c["relations"]:
        if r["confirmed_by"] != "author" and c["lifecycle"] == "superseded" and c["review"] == "adopted":
            ctx.warn("LIFECYCLE", where, "adopted superseded claim with relation not yet author-confirmed (§5.4 per-timeline confirm)")
    # --- derived consistency
    if c["mention_count"] != len(c["mention_ids"]) or c["derived"]["mention_count"] != len(c["mention_ids"]):
        ctx.err("DERIVED", where, "mention_count != len(mention_ids)")
    if ms and len(ms) == len(c["mention_ids"]):
        spread = len({m["evidence"]["source_id"] for m in ms})
        if c["source_spread"] != spread or c["derived"]["source_spread"] != spread:
            ctx.err("DERIVED", where, f"source_spread should be {spread}")
        dates = sorted(m["asserted_as_of"] for m in ms if m["asserted_as_of"])
        if dates and (c["first_seen"] != dates[0] or c["last_seen"] != dates[-1]):
            ctx.err("DERIVED", where, f"first_seen/last_seen should be {dates[0]}/{dates[-1]}")
        confs = [m["speaker_confidence"] for m in ms]
        if c["derived"]["speaker_min_confidence"] != min(confs):
            ctx.err("DERIVED", where, f"speaker_min_confidence should be {min(confs)}")
        mix = {}
        for m in ms:
            mix[m["modality"]["mode"]] = mix.get(m["modality"]["mode"], 0) + 1
        mix = {k: round(n / len(ms), 4) for k, n in mix.items()}
        got = {k: round(n, 4) for k, n in c["derived"]["modality_mix"].items()}
        if got != mix:
            ctx.err("DERIVED", where, f"modality_mix should be {mix}")
        qsets = {frozenset((q["kind"], spans.normalize(q["text"]).lower()) for q in m["qualifiers"]) for m in ms}
        var = len(qsets) > 1
        if c["qualifier_variance"] != var or c["derived"]["qualifier_variance"] != var:
            ctx.warn("VARIANCE", where, f"qualifier_variance should be {var} (mention qualifier sets {'differ' if var else 'agree'}; §4.2)")
        for m in ms:
            for mq in m["qualifiers"]:
                if not any(mid_ == m["id"] and spans.normalize(cq["text"]).lower() == spans.normalize(mq["text"]).lower()
                           and cq["kind"] == mq["kind"] and cq["governs"] == mq["governs"]
                           for cq in c["qualifiers"] for mid_ in cq["mention_ids"]):
                    ctx.err("MERGE", where, f"mention {m['id']} qualifier ({mq['kind']}/{mq['governs']}) '{mq['text']}' missing from claim with same kind and governs (merge is qualifier union, §4.2)")
    if c["derived"]["anchor_resolved"] != resolved:
        ctx.err("DERIVED", where, f"anchor_resolved should be {resolved}")
    # --- no model confidence anywhere
    # (schema additionalProperties:false already bans stray confidence fields)
    # --- lints (warnings)
    univ = UNIVERSALS.search(c["stance"])
    if univ and any(q["kind"] in ("scope", "exception") for q in c["qualifiers"]):
        ctx.warn("LINT-UNIVERSAL", where, f"stance has unqualified universal '{univ.group(0)}' while scope/exception qualifiers exist")
    stance_words = spans.normalize(c["stance"]).lower().split()
    grams = {tuple(stance_words[i:i + NGRAM]) for i in range(len(stance_words) - NGRAM + 1)}
    for e in c["evidence"]:
        if e["role"] == "context":
            w = spans.normalize(e["quote_short"]).lower().split()
            if grams & {tuple(w[i:i + NGRAM]) for i in range(len(w) - NGRAM + 1)}:
                ctx.warn("LINT-LIFT", where, f"stance shares a {NGRAM}-gram with context speaker '{e['speaker']}' (§4.2 assent laundering)")
    if persona and persona.get("invention_policy") == "documented-only" and c["basis"] == "inferred" and c["review"] == "adopted":
        ctx.warn("POLICY", where, "adopted inferred claim in documented-only pack: runtime must require user opt-in (§6.3)")


# ---------------------------------------------------------------- constitution
def _check_constitution(ctx, cmap):
    md, mp = ctx.root / "constitution.md", ctx.root / "constitution.map.yaml"
    if not md.exists() and not mp.exists():
        ctx.warn("CONSTITUTION", "constitution.md", "no constitution yet (allowed for skeleton packs)")
        return
    if md.exists() != mp.exists():
        ctx.err("CONSTITUTION", "constitution.md", "constitution.md and constitution.map.yaml must both exist")
        return
    text = md.read_text()
    toks = int(len(text.split()) * 1.33)
    if toks > 8000:
        ctx.err("CONSTITUTION", "constitution.md", f"~{toks} tokens exceeds 8k budget (§4.3)")
    elif toks < 3000:
        ctx.warn("CONSTITUTION", "constitution.md", f"~{toks} tokens below 3k target (§4.3)")
    doc = _load_yaml(ctx, "constitution.map.yaml")
    if doc is None:
        return
    if not isinstance(doc, dict) or not isinstance(doc.get("statements"), list):
        ctx.err("CONSTITUTION", "constitution.map.yaml", "expected mapping with 'statements' list")
        return
    ntext = spans.normalize(text)
    # coverage: every body line of constitution.md must be a mapped statement
    mapped = [spans.normalize(st["text"]) for st in doc["statements"] if isinstance(st, dict) and st.get("text")]
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    for ln in body.splitlines():
        t = spans.normalize(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", ln))
        if not t or ln.lstrip().startswith("#"):
            continue
        rest = t
        for m_ in sorted(mapped, key=len, reverse=True):
            rest = rest.replace(m_, " ")
        if rest.strip(" \t.;,:-*"):
            ctx.err("CONSTITUTION", "constitution.md", f"unmapped constitution text (no statement in map): {t[:80]!r}")
    for st in doc["statements"]:
        sid = st.get("id", "?")
        w = f"constitution.map.yaml#{sid}"
        if not st.get("id") or not st.get("text"):
            ctx.err("CONSTITUTION", w, "statement needs id and text")
            continue
        if spans.normalize(st["text"]) not in ntext:
            ctx.err("CONSTITUTION", w, "statement text not found in constitution.md (map out of sync)")
        df = st.get("derived_from") or []
        if not df:
            o = st.get("origin") or {}
            if o.get("kind") != "author-asserted" or not o.get("reference"):
                ctx.err("CONSTITUTION", w, "orphan statement: needs derived_from or origin {kind: author-asserted, reference}")
            continue
        conf = st.get("confirmed_against") or {}
        for cid_ in df:
            c = cmap.get(cid_)
            if c is None:
                ctx.err("CONSTITUTION", w, f"derived_from unknown claim {cid_}")
                continue
            if c["review"] != "adopted":
                ctx.err("CONSTITUTION", w, f"derives from {cid_} which is '{c['review']}', not adopted")
            elif conf.get(cid_) != claim_state_hash(c):
                ctx.err("STALE", w, f"source claim {cid_} changed since author confirmation; constitution stale, compile blocked (§4.3)")
