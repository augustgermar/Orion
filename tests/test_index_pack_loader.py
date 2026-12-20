import json
from pathlib import Path

import pytest

from index_support import *  # noqa: F401,F403
from orion.index import InvalidRecordError, RetrievalConfig, documents_from_pack, documents_from_records, retrieve

REPO = Path(__file__).resolve().parents[1]
EV = lambda cid, src="src_1": {"source_id": src, "transcript_hash": "sha256:" + "0" * 64, "chunk_id": cid, "locator": "L-" + cid[-2:],
                               "role": "asserts", "speaker": "author", "char_start": 0, "char_end": 5, "span_hash": "sha256:" + "0" * 64,
                               "quote_short": "x"}


def C(cid, review="adopted", privacy="public", lifecycle="current", chunks=("chk_00000000000000a1",), mentions=(), **kw):
    d = {"id": cid, "topic": "weirs", "stance": f"Stance for {cid}", "reasoning": None, "qualifiers": [], "review": review,
         "privacy": privacy, "lifecycle": lifecycle, "evidence": [EV(c) for c in chunks], "mention_ids": list(mentions),
         "relations": [], "asserted_as_of": "2020-01-01", "valid_from": None, "valid_to": None}
    d.update(kw)
    if privacy is None:
        del d["privacy"]
    return d


def CH(cid, text="verbatim passage"):
    return {"chunk_id": cid, "source_id": "src_1", "locator": "L-" + cid[-2:], "text": text, "speakers": ["author"], "redistributable": True}


def M(mid, cid="chk_00000000000000b1", quote="exact words spoken", stance="a paraphrased stance"):
    return {"id": mid, "stance_fragment": stance, "speaker": "author",
            "evidence": {"source_id": "src_1", "locator": "L-b1", "chunk_id": cid, "quote_short": quote}}


def by_id(docs):
    return {d.doc_id: d for d in docs}


def test_only_adopted_claims_become_claim_documents():
    docs = by_id(documents_from_records(
        [C("clm_a", "adopted"), C("clm_p", "pending", privacy="author-only"), C("clm_r", "rejected"),
         C("clm_e", "edited-pending-confirm", privacy="author-only")], [], []))
    assert {i for i, d in docs.items() if d.lane == "claim"} == {"clm_a"}


def test_claim_privacy_lifecycle_and_missing_privacy_are_carried_exactly():
    docs = by_id(documents_from_records([C("clm_a", privacy=None), C("clm_b", privacy="never-surface", lifecycle="contested"),
                                         C("clm_c", privacy="public", lifecycle="superseded")], [], []))
    assert docs["clm_a"].privacy is None            # normalised to author-only at validation, never to public
    assert docs["clm_a"].validated().privacy == "author-only"
    assert (docs["clm_b"].privacy, docs["clm_b"].lifecycle) == ("never-surface", "contested")
    assert docs["clm_c"].lifecycle == "superseded"


def test_unknown_claim_privacy_fails_the_build():
    with pytest.raises(InvalidRecordError):
        build_docs = documents_from_records([C("clm_a", privacy="team")], [], [])
        from orion.index import build_index
        import tempfile, pathlib
        build_index(pathlib.Path(tempfile.mkdtemp()) / "i.sqlite", TENANT, build_docs, EMB)


def test_cited_chunk_inherits_most_restrictive_citing_privacy_and_lifecycle():
    cid = "chk_00000000000000a1"
    claims = [C("clm_a", privacy="public", lifecycle="superseded", chunks=(cid,)),
              C("clm_b", privacy="author-only", lifecycle="current", chunks=(cid,))]
    ev = by_id(documents_from_records(claims, [], [CH(cid)]))[cid]
    assert (ev.lane, ev.privacy, ev.lifecycle) == ("evidence", "author-only", "current")
    only_old = by_id(documents_from_records(claims[:1], [], [CH(cid)]))[cid]
    assert (only_old.privacy, only_old.lifecycle) == ("public", "superseded")
    nv = by_id(documents_from_records([C("clm_c", privacy="never-surface", chunks=(cid,)), claims[0]], [], [CH(cid)]))[cid]
    assert nv.privacy == "never-surface"


def test_chunk_only_cited_by_non_adopted_claims_is_unreviewed_author_only_or_dropped():
    pend, rej = "chk_00000000000000a2", "chk_00000000000000a3"
    docs = by_id(documents_from_records([C("clm_p", "pending", privacy="author-only", chunks=(pend,)),
                                         C("clm_r", "rejected", chunks=(rej,))], [], [CH(pend), CH(rej), CH("chk_00000000000000a4")]))
    assert (docs[pend].lane, docs[pend].privacy) == ("unreviewed_quote", "author-only")
    assert rej not in docs                                   # tied only to author-rejected material
    assert docs["chk_00000000000000a4"].privacy == "author-only"   # uncited chunk: no public flag exists


def test_mentions_are_verbatim_quotes_unless_already_covered():
    docs = by_id(documents_from_records(
        [C("clm_a", mentions=("men_covered",)), C("clm_r", "rejected", mentions=("men_rejected",)),
         C("clm_p", "pending", privacy="author-only", mentions=("men_pending",))],
        [M("men_covered"), M("men_rejected"), M("men_pending"), M("men_free", quote="loose remark")], []))
    assert set(i for i, d in docs.items() if d.lane == "unreviewed_quote") == {"men_pending", "men_free"}
    d = docs["men_free"]
    assert d.text == d.search_text == "loose remark" and "paraphrased" not in d.search_text   # never the stance paraphrase
    assert d.privacy == "author-only"


def test_duplicate_evidence_entries_are_deduplicated():
    cid = "chk_00000000000000a1"
    d = by_id(documents_from_records([C("clm_a", chunks=(cid, cid))], [], [CH(cid)]))
    assert len(d["clm_a"].citations) == 1 and d["clm_a"].meta["evidence_ids"] == [cid]
    assert d[cid].meta["cited_by"] == ["clm_a"]


def test_bad_json_in_pack_files_is_a_typed_error(tmp_path):
    (tmp_path / "claims.jsonl").write_text('{"id": "clm_a"}\n{broken\n')
    with pytest.raises(InvalidRecordError):
        documents_from_pack(tmp_path)
    (tmp_path / "claims.jsonl").write_text("")
    (tmp_path / "chunks").mkdir()
    (tmp_path / "chunks" / "chk_x.json").write_text("{nope")
    with pytest.raises(InvalidRecordError):
        documents_from_pack(tmp_path)


def test_empty_pack_builds_an_empty_but_valid_index(tmp_path):
    path, rep = build(tmp_path, documents_from_pack(tmp_path))
    assert rep.documents == 0
    res = retrieve(path, CTX, "anything", EMB)
    assert res["route"] == "gap_admission" and res["results"] == {"claims": [], "evidence": [], "unreviewed_quotes": []}


# --- end to end on the repo's own example pack (M0 fixture), which carries a superseded claim and a pending one

def test_example_pack_end_to_end(tmp_path):
    docs = documents_from_pack(REPO / "packs/example-author")
    lanes = sorted((d.lane, d.privacy or "none") for d in docs)
    # expected (hand-derived from claims.jsonl/mentions.jsonl/chunks/): 3 adopted claims, 4 evidence chunks,
    # 1 chunk + 1 mention that only a pending claim touches
    assert lanes.count(("claim", "public")) == 3 and sum(1 for l, _ in lanes if l == "evidence") == 4
    assert sorted(lanes)[-2:] == [("unreviewed_quote", "author-only")] * 2 and len(docs) == 9
    path, _ = build(tmp_path, docs)
    lex = RetrievalConfig(embedding_min_score=0.999)
    now = retrieve(path, CTX, "retrospectives", EMB, config=lex)
    assert [c["id"] for c in now["results"]["claims"]] == ["clm_B00001"]        # A is superseded
    hist = retrieve(path, CTX, "retrospectives", EMB, include_history=True, config=lex)
    assert {c["id"] for c in hist["results"]["claims"]} == {"clm_A00001", "clm_B00001"}
    assert now["results"]["unreviewed_quotes"] == []                              # pending-only material is author-only
    auth = retrieve(path, CTX, "safe", EMB, audience="author", config=lex)
    assert [q["id"] for q in auth["results"]["unreviewed_quotes"]]
    assert all(c["id"] != "clm_C00001" for c in auth["results"]["claims"])        # pending claim never a position
    for item in now["results"]["claims"] + now["results"]["evidence"]:
        assert item["citations"] and all(c["source_id"].startswith("src_") for c in item["citations"])
