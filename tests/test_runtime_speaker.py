"""Speaker metadata end to end: records/pack -> IndexDocument -> SQLite index -> retrieval -> runtime -> critic/prompt."""
import json
import re
import sqlite3
from pathlib import Path

import pytest
from orion.index import (HashedNgramEmbedder, TenantContext, TenantKey, build_index, documents_from_pack, documents_from_records,
                         retrieve, verify_index)
from orion.index.errors import InvalidRecordError
from orion.runtime import Runtime, RuntimeConfig
from runtime_support import A1, STANCE, chunk, claim, ev, mention

PACK = Path(__file__).resolve().parents[1] / "packs" / "example-author"
G1 = "chk_00000000000000c1"
N1 = "chk_00000000000000d1"
SOURCES = [{"id": "src_t", "speakers": [{"label": "MARLOWE", "person": "M", "is_author": True},
                                         {"label": "GUEST", "person": "G", "is_author": False}]}]
EMB = HashedNgramEmbedder(256)
AUTHOR = RuntimeConfig(audience="author")


def with_speaker(c, who):
    return {**c, "speakers": who}


def guest_records():
    cl = claim("clm_a", STANCE)
    cl["evidence"] = [ev(A1), ev(G1, role="context", speaker="guest")]
    chunks = [with_speaker(chunk(A1, STANCE), ["MARLOWE"]), with_speaker(chunk(G1, STANCE, "p.2"), ["GUEST"]),
              with_speaker(chunk("chk_00000000000000e1", "Unreviewed aside about weirs from the guest.", "p.3"), ["GUEST"])]
    return [cl], [mention("men_1", "Weirs again, said the author.")], chunks


def built(tmp_path, claims, mentions, chunks, sources=SOURCES):
    docs = documents_from_records(claims, mentions, chunks, sources)
    path = tmp_path / "i.sqlite"
    build_index(path, TenantKey("d", "p"), docs, EMB)
    return path, docs


def ask(path, q="weirs"):
    return retrieve(path, TenantContext("d", "p", "u"), q, EMB, audience="author")["results"]


# ---- document -> SQLite -> retrieval ------------------------------------------------------------------
def test_speaker_and_author_flag_survive_document_sqlite_and_retrieval(tmp_path):
    path, docs = built(tmp_path, *guest_records())
    by = {d.doc_id: d for d in docs}
    assert by[A1].meta["speakers"] == [{"label": "MARLOWE", "is_author": True}]
    assert by[G1].meta["speakers"] == [{"label": "GUEST", "is_author": False}]
    raw = sqlite3.connect(path).execute("SELECT meta FROM docs WHERE doc_id = ?", (G1,)).fetchone()[0]
    assert json.loads(raw)["speakers"] == [{"label": "GUEST", "is_author": False}]  # really persisted in the index file
    r = ask(path)
    ev_ = {e["id"]: e for e in r["evidence"]}
    assert ev_[A1]["speakers"] == [{"label": "MARLOWE", "is_author": True}] and ev_[G1]["speakers"] == [{"label": "GUEST", "is_author": False}]
    assert {(x["role"], x["speaker"]) for x in ev_[G1]["cited_as"]} == {("context", "guest")}
    assert r["claims"][0]["cited_as"] == [{"claim_id": "clm_a", "chunk_id": A1, "role": "asserts", "speaker": "author"},
                                          {"claim_id": "clm_a", "chunk_id": G1, "role": "context", "speaker": "guest"}]
    uq = {q["id"]: q for q in r["unreviewed_quotes"]}
    assert uq["chk_00000000000000e1"]["speakers"] == [{"label": "GUEST", "is_author": False}]
    assert uq["men_1"]["speakers"] == [{"label": "author", "is_author": True}]


def test_speaker_metadata_is_integrity_checked_by_the_index(tmp_path):
    path, _ = built(tmp_path, *guest_records())
    verify_index(path, TenantKey("d", "p"))
    con = sqlite3.connect(path)
    row = con.execute("SELECT meta FROM docs WHERE doc_id = ?", (G1,)).fetchone()[0]
    con.execute("UPDATE docs SET meta = ? WHERE doc_id = ?", (row.replace('"is_author": false', '"is_author": true').replace('"is_author":false', '"is_author":true'), G1))
    con.commit(); con.close()
    with pytest.raises(Exception):  # flipping the author flag in place is detected, not served
        verify_index(path, TenantKey("d", "p"))


def test_without_a_manifest_the_flag_is_unknown_not_guessed(tmp_path):
    _, docs = built(tmp_path, *guest_records(), sources=None)
    assert {d.doc_id: d.meta["speakers"] for d in docs if d.doc_id == G1}[G1] == [{"label": "GUEST", "is_author": None}]


def test_malformed_manifest_speakers_fail_closed():
    for bad in ([{"id": "src_t", "speakers": [{"label": "X"}]}], [{"id": "src_t", "speakers": [{"label": "X", "is_author": "yes"}]}], [{"speakers": []}], ["s"]):
        with pytest.raises(InvalidRecordError):
            documents_from_records(*guest_records(), bad)


def test_real_pack_loading_preserves_manifest_speakers_and_claim_roles():
    docs = {d.doc_id: d for d in documents_from_pack(PACK)}
    evidence = [d for d in docs.values() if d.lane == "evidence"]
    flags = {d.doc_id: {s["label"]: s["is_author"] for s in d.meta["speakers"]} for d in docs.values() if d.lane != "claim" and "speakers" in d.meta}
    assert evidence and all(any(f.values()) for f in flags.values() if "MARLOWE" in f)
    assert flags["chk_d287500f38f50d0a"] == {"HOST": False, "MARLOWE": True}  # a mixed chunk keeps who is NOT the author
    assert all(d.meta["cited_as"] and all(e["role"] and e["speaker"] for e in d.meta["cited_as"]) for d in evidence)
    assert any(e["role"] != "asserts" for d in evidence for e in d.meta["cited_as"])  # non-asserting roles are kept, not flattened
    claims = [d for d in docs.values() if d.lane == "claim"]
    assert claims and all("basis" in d.meta and d.meta["cited_as"] for d in claims)


# ---- runtime / critic ------------------------------------------------------------------------------------
def test_wrong_speaker_probe_is_rejected_at_runtime_and_the_id_stays_visible():
    cl, mn, ch = guest_records()
    probe = lambda ctx: [{"text": STANCE, "evidence_ids": ["clm_a", G1], "claim_id": "clm_a"}]
    a = Runtime.from_records(cl, mn, ch, sources=SOURCES, generator=probe).answer("u", "weirs")
    assert (a["classification"], a["reason"]["code"]) == ("retrieval_uncertain", "critic_failed")
    assert a["sentences"] == [] and a["reason"]["detail"]["misattributed_ids"] == [G1]
    assert "wrong_speaker" in a["reason"]["detail"]["reasons"] and G1 in a["text"]
    assert a["trace"]["critic"][-1]["findings"][0]["misattributed_ids"] == [G1]


def test_default_generator_never_offers_a_guest_passage_as_the_authors_support():
    cl, mn, ch = guest_records()
    a = Runtime.from_records(cl, mn, ch, sources=SOURCES).answer("u", "weirs")
    assert (a["classification"], a["reason"]["code"]) == ("documented", "adopted_evidence_supports")
    assert a["sentences"][0]["evidence_ids"] == ["clm_a", A1] and G1 not in a["text"].split("Sources:")[0]


def test_missing_manifest_and_missing_roles_fail_closed_for_a_cited_passage():
    cl, mn, ch = guest_records()
    cl[0]["evidence"] = [ev(A1)]  # G1 is retrieved only via... no claim cites it -> it is not documented support at all
    a = Runtime.from_records(cl, mn, ch, sources=SOURCES, generator=lambda c: [{"text": STANCE, "evidence_ids": ["clm_a", G1]}]).answer("u", "weirs")
    assert a["classification"] == "retrieval_uncertain" and G1 not in a["sentences"].__repr__()


def test_prompt_labels_carry_speaker_role_and_basis():
    cl, mn, ch = guest_records()
    cl[0]["basis"] = "documented"
    p = Runtime.from_records(cl, mn, ch, sources=SOURCES, config=AUTHOR).answer("u", "weirs")["prompt"]
    layer = lambda tag: json.loads(re.sub(r"\\u([0-9a-f]{4})", lambda m: chr(int(m.group(1), 16)), re.search(rf"<{tag}>\n(.*?)\n</{tag}>", p, re.S).group(1)))
    claims, evidence, unrev = layer("ADOPTED_CLAIMS"), layer("EVIDENCE_PASSAGES"), layer("UNREVIEWED_QUOTES")
    assert claims[0]["basis"] == "documented" and {(x["role"], x["speaker"]) for x in claims[0]["evidence_roles"]} == {("asserts", "author"), ("context", "guest")}
    assert {e["id"]: e["speakers"][0] for e in evidence}[G1] == {"label": "GUEST", "is_author": False}
    assert any(q["speakers"] == [{"label": "GUEST", "is_author": False}] for q in unrev)


def test_unreviewed_quote_rendering_names_its_speaker():
    a = Runtime.from_records(*guest_records(), sources=SOURCES, config=AUTHOR).answer("u", "weirs")
    assert "(speaker: GUEST)" in a["text"] and "(speaker: author)" in a["text"]
    assert all(q["speakers"] for q in a["unreviewed_quotes"])


def test_engine_scopes_evidence_roles_to_retrieved_claims_so_hidden_claim_ids_do_not_leak():
    cl, mn, ch = guest_records()
    hidden = claim("clm_hidden", "Zzyzx secret.", privacy="author-only")
    hidden["evidence"] = [ev(A1)]
    p = Runtime.from_records(cl + [hidden], mn, ch, sources=SOURCES).answer("u", "weirs")["prompt"]
    assert "clm_hidden" not in p
