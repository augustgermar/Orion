import json
import sqlite3

import pytest

from index_support import *  # noqa: F401,F403
from orion.index import (EmbeddingError, IndexNotBuiltError, ProfileMismatchError, QueryError, RetrievalConfig,
                         TenantContext, TenantContextError, TenantMismatchError, parse_query, retrieve)
from orion.index.store import pack_vec


def ids(res, lane="claims"):
    return [i["id"] for i in res["results"][lane]]


def R(path, q, **kw):
    prov = kw.pop("provider", EMB)
    ctx = kw.pop("ctx", CTX)
    return retrieve(path, ctx, q, prov, **kw)


LEX = RetrievalConfig(embedding_min_score=0.999)   # isolates the lexical path (cosine floor excludes everything)


def corpus():
    return [
        claim("clm_01", "Spring tides crest higher near the equinox", n=1),
        claim("clm_02", "Harbour pilots refuse night crossings of the bar", n=2),
        claim("clm_03", "Neap tides are the weakest of the lunar month", n=3),
        claim("clm_90", "Dockside ledger entries for the harbour master", privacy="author-only", n=4),
        evidence("chk_a1", "The pilot said the bar is unsafe after dark, harbour rules apply.", n=5),
        quote("men_q1", "I would not cross the harbour bar at night.", n=6),
    ]


# ------------------------------------------------------------------ query parsing

@pytest.mark.parametrize("raw,terms", [
    ("tides harbour", ["tides", "harbour"]),
    ('"night crossings" bar', ["night crossings", "bar"]),
    ("Tides TIDES tides", ["tides"]),
    ("AND OR NOT NEAR", ["and", "or", "not", "near"]),
    ('col:foo -bar baz* (x)', ["col", "foo", "bar", "baz", "x"]),
    ('unterminated "quote here', ["unterminated", "quote", "here"]),
    ('"single" word', ["single", "word"]),
    ("Zürich café", ["zürich", "café"]),
])
def test_parse_query(raw, terms):
    assert parse_query(raw) == terms


@pytest.mark.parametrize("raw", ["", "   ", "!!! ???", '""', "-", "x" * 2001, None, 5])
def test_unusable_queries_raise_query_error(raw):
    with pytest.raises(QueryError):
        parse_query(raw)


@pytest.mark.parametrize("raw", ['AND', 'a OR', 'NEAR(a b)', 'col:x', 'x*', '"', "'", 'a" OR "b', "tides)(", "\\", "a\x00b"])
def test_hostile_queries_never_reach_sqlite_as_syntax(tmp_path, raw):
    path, _ = build(tmp_path, corpus())
    try:
        R(path, raw)
    except QueryError:
        pass  # allowed: no searchable terms. Any sqlite3.* error would fail the test.


def test_diacritics_and_case_fold(tmp_path):
    path, _ = build(tmp_path, [claim("clm_c", "Café quays flood at spring tide", n=1)])
    assert ids(R(path, "CAFE")) == ["clm_c"]
    assert ids(R(path, "café")) == ["clm_c"]


def test_exact_phrase_outranks_scattered_words(tmp_path):
    scattered = claim("clm_a", "crossings by pilots are refused at night", n=1)
    phrase = claim("clm_z", "Pilots refuse night crossings", n=2)
    path, _ = build(tmp_path, [scattered, phrase])
    res = R(path, '"night crossings"', config=RetrievalConfig(embedding_limit=1))
    # clm_z contains the phrase; clm_a only contains the words (different order/adjacency)
    assert ids(res)[0] == "clm_z"
    top = res["trace"]["candidates"]["claim"]["fts"]
    assert [c["id"] for c in top] == ["clm_z"]          # phrase must not decay into loose words


# ------------------------------------------------------------------ privacy

def test_public_audience_sees_only_public(tmp_path):
    path, _ = build(tmp_path, corpus())
    for cfg in (None, LEX):    # default config lets embedding fill the lists: hidden docs must not appear that way either
        res = R(path, "harbour", config=cfg)
        assert "clm_90" not in ids(res) and "chk_a1" in ids(res, "evidence")
        assert ids(res, "unreviewed_quotes") == []         # author-only quote hidden
    assert ids(R(path, "harbour", config=LEX)) == ["clm_02"]


def test_author_audience_sees_author_only_but_never_never_surface(tmp_path):
    secret = "zebrafish"
    path, _ = build(tmp_path, corpus() + [claim("clm_nv", f"harbour {secret} payroll", privacy="never-surface", n=7)])
    res = R(path, "harbour payroll", audience="author", config=LEX)
    assert {"clm_90", "clm_02"} <= set(ids(res))
    assert "clm_nv" not in ids(res)       # it would match both query terms, so absence is meaningful
    assert "men_q1" in ids(res, "unreviewed_quotes")
    assert secret not in json.dumps(res)


def test_filter_runs_before_candidate_limit(tmp_path):
    hidden = [claim(f"clm_h{i:02d}", "harbour harbour harbour harbour pilots", privacy="author-only", n=1) for i in range(12)]
    visible = claim("clm_pub", "a single harbour mention among many other words about quays and cranes", n=2)
    path, _ = build(tmp_path, hidden + [visible])
    cfg = RetrievalConfig(fts_limit=3, embedding_limit=3, final_k=3)
    assert ids(R(path, "harbour", config=cfg)) == ["clm_pub"]
    # control: the same limits DO crowd the visible doc out when the audience may see the hidden ones
    assert "clm_pub" not in ids(R(path, "harbour", audience="author", config=cfg))


def test_public_trace_and_scores_are_identical_with_or_without_hidden_documents(tmp_path):
    base = [d for d in corpus() if d.privacy == "public"]
    hidden = [claim("clm_hid1", "harbour harbour pilots ledger secret", privacy="author-only", n=11),
              claim("clm_hid2", "tides harbour ledger", privacy="never-surface", n=12),
              quote("men_hid", "harbour tides night", n=13)]
    p1, _ = build(tmp_path, base, name="a.sqlite")
    p2, _ = build(tmp_path, base + hidden, name="b.sqlite")
    for q in ("harbour", "tides", "night crossings bar", "ledger"):
        a, b = R(p1, q), R(p2, q)
        a["trace"]["index"] = b["trace"]["index"] = None           # fingerprints legitimately differ
        assert a == b, q
        assert "hid" not in json.dumps(b)


def test_sql_level_guard_blocks_an_injected_never_surface_row(tmp_path):
    path, _ = build(tmp_path, corpus())
    c = sqlite3.connect(path)
    c.execute("INSERT INTO docs(doc_id,lane,privacy,lifecycle,text,search_text,citations,meta,content_hash) VALUES "
              "('clm_evil','claim','never-surface','current','harbour leak','harbour leak','[]','{}','x')")
    rid = c.execute("SELECT rowid FROM docs WHERE doc_id='clm_evil'").fetchone()[0]
    c.execute("INSERT INTO fts_author(rowid, search_text) VALUES (?, 'harbour leak')", (rid,))
    c.execute("INSERT INTO fts_public(rowid, search_text) VALUES (?, 'harbour leak')", (rid,))
    c.execute("INSERT INTO vectors(rowid, content_hash, vec) VALUES (?, 'x', ?)", (rid, pack_vec([1.0] + [0.0] * 63)))
    c.commit(); c.close()
    for aud in ("public", "author"):
        assert "clm_evil" not in json.dumps(R(path, "harbour leak", audience=aud))


def test_invalid_audience_is_rejected_not_defaulted(tmp_path):
    path, _ = build(tmp_path, corpus())
    for bad in ("admin", "", None, "Public", "author-only"):
        with pytest.raises(QueryError):
            R(path, "harbour", audience=bad)


def test_privacy_parity_with_m0_policy_layer(tmp_path):
    """The M0 `retrieval_contract.retrieve` and the index must agree on who may see what."""
    from orion.retrieval_contract import retrieve as m0
    privs = [("public", "public"), (None, None), ("author-only", "author-only"), ("never-surface", "never-surface")]
    records, docs = [], []
    for n, (p, _) in enumerate(privs):
        rid = f"clm_{n}"
        rec = {"id": rid, "topic": "kelp", "review": "adopted", "stance": f"kelp harvest rule {n}", "quote": f"kelp harvest rule {n}",
               "citation": {"source_id": "src_1", "locator": "0"}}
        if p is not None:
            rec["privacy"] = p
        records.append(rec)
        docs.append(claim(rid, rec["stance"], privacy=p, topic="kelp", n=1))
    path, _ = build(tmp_path, docs)
    assert sorted(ids(R(path, "kelp"))) == sorted(r["id"] for r in m0(records, "kelp")) == ["clm_0"]


# ------------------------------------------------------------------ lanes, lifecycle, ambiguity

def test_unreviewed_lane_is_separate_verbatim_and_labelled(tmp_path):
    path, _ = build(tmp_path, [claim("clm_1", "Kelp forests buffer storm surge", n=1),
                               quote("men_1", "Kelp saved the pier in 2011, I swear.", privacy="public", n=2)])
    res = R(path, "kelp")
    assert ids(res) == ["clm_1"] and ids(res, "unreviewed_quotes") == ["men_1"]
    q = res["results"]["unreviewed_quotes"][0]
    assert q["label"] == "unreviewed verbatim quote" and q["kind"] == "unreviewed_quote"
    assert q["text"] == "Kelp saved the pier in 2011, I swear."
    assert not {"stance", "qualifiers", "lifecycle"} & set(q)
    assert all(i["id"] != "men_1" for i in res["results"]["claims"] + res["results"]["evidence"])


def test_unreviewed_quotes_can_be_switched_off(tmp_path):
    path, _ = build(tmp_path, [quote("men_1", "Kelp saved the pier.", privacy="public")])
    res = R(path, "kelp", config=RetrievalConfig(allow_unreviewed_quotes=False))
    assert res["results"]["unreviewed_quotes"] == []
    assert "unreviewed_quote" not in res["trace"]["candidates"]


def test_unreviewed_never_counts_toward_coverage(tmp_path):
    path, _ = build(tmp_path, [quote("men_1", "Kelp saved the pier.", privacy="public")])
    res = R(path, "kelp")
    assert ids(res, "unreviewed_quotes") == ["men_1"]
    assert res["coverage"] == {"selected": 0, "supported": 0, "minimum": 1, "met": False} and res["route"] == "gap_admission"


def test_coverage_floor_routes_to_gap_admission(tmp_path):
    path, _ = build(tmp_path, [claim("clm_1", "Kelp forests buffer storm surge", n=1)])
    assert R(path, "kelp")["route"] == "answer"
    assert R(path, "kelp", config=RetrievalConfig(min_coverage=2))["route"] == "gap_admission"
    assert R(path, "plankton", config=RetrievalConfig(min_coverage=0))["route"] == "answer"
    miss = R(path, "plankton")
    # embeddings always return their top-N, so the doc is *selected* but unsupported -> no coverage
    assert miss["coverage"] == {"selected": 1, "supported": 0, "minimum": 1, "met": False}
    assert miss["route"] == "gap_admission"


def test_embedding_only_hit_counts_as_coverage_only_with_an_explicit_floor(tmp_path):
    emb = TableEmbedder({"kelp alpha": [1, 0, 0, 0], "q": [0.9, 0.1, 0, 0]}, default=[0, 0, 0, 1])
    path, _ = build(tmp_path, [claim("clm_a", "alpha", topic="kelp")], provider=emb)
    assert R(path, "q", provider=emb)["route"] == "gap_admission"
    r = R(path, "q", provider=emb, config=RetrievalConfig(embedding_min_score=0.5))
    assert ids(r) == ["clm_a"] and r["route"] == "answer" and r["coverage"]["supported"] == 1


def test_superseded_excluded_by_default_included_with_history(tmp_path):
    path, _ = build(tmp_path, [
        claim("clm_old", "Moorings use hemp rope", lifecycle="superseded", n=1),
        claim("clm_new", "Moorings use steel chain", n=2),
        evidence("chk_old", "Hemp rope for the mooring, 1990.", lifecycle="superseded", n=3),
    ])
    assert ids(R(path, "moorings")) == ["clm_new"] and ids(R(path, "hemp", lane="x") if False else R(path, "hemp"), "evidence") == []
    h = R(path, "moorings hemp", include_history=True)
    assert set(ids(h)) == {"clm_old", "clm_new"} and ids(h, "evidence") == ["chk_old"]
    assert {c["id"]: c["lifecycle"] for c in h["results"]["claims"]}["clm_old"] == "superseded"


def test_contested_claims_and_contrasts_are_surfaced_as_ambiguity(tmp_path):
    path, _ = build(tmp_path, [
        claim("clm_a", "Reefs recover within a decade", lifecycle="contested", contrasts=["clm_b"], n=1),
        claim("clm_b", "Reefs never fully recover", contrasts=["clm_a"], n=2),
        claim("clm_c", "Reefs attract divers", contrasts=["clm_zzz"], n=3),
    ])
    res = R(path, "reefs", config=LEX)
    assert res["ambiguities"] == [{"kind": "contested", "ids": ["clm_a"]}, {"kind": "contrasts_with", "ids": ["clm_a", "clm_b"]}]
    assert res["trace"]["ambiguities"] == res["ambiguities"]
    only_b = R(path, "never fully", config=LEX)
    assert only_b["ambiguities"] == []      # partner not selected -> no pair claimed


def test_evidence_budget_drops_overflow_with_trace(tmp_path):
    ev = [evidence(f"chk_{i}", "kelp " + "w" * 40, n=i + 1) for i in range(4)]
    path, _ = build(tmp_path, ev)
    res = R(path, "kelp", config=RetrievalConfig(evidence_budget_chars=100))
    kept = ids(res, "evidence")
    assert len(kept) == 2 and sum(len(i["text"]) for i in res["results"]["evidence"]) <= 100
    dropped = [d["id"] for d in res["trace"]["dropped"]]
    assert dropped == sorted(dropped) and not set(dropped) & set(kept) and len(dropped) == 2
    assert {d["reason"] for d in res["trace"]["dropped"]} == {"evidence_budget"}


# ------------------------------------------------------------------ ranking / determinism

def test_input_order_does_not_change_results_or_trace(tmp_path):
    docs = corpus()
    a, _ = build(tmp_path, docs, name="a.sqlite")
    b, _ = build(tmp_path, list(reversed(docs)), name="b.sqlite")
    for q in ("harbour", "tides night", '"night crossings"'):
        assert R(a, q, audience="author") == R(b, q, audience="author")


def test_repeated_queries_are_identical(tmp_path):
    path, _ = build(tmp_path, corpus())
    assert R(path, "tides harbour") == R(path, "tides harbour")


def test_equal_scores_break_ties_by_doc_id(tmp_path):
    docs = [claim(f"clm_{c}", "identical wording about kelp", n=i + 1) for i, c in enumerate("dbca")]
    path, _ = build(tmp_path, docs)
    res = R(path, "identical kelp")
    assert ids(res) == ["clm_a", "clm_b", "clm_c", "clm_d"]
    cands = res["trace"]["candidates"]["claim"]
    assert len({c["score"] for c in cands["fts"]}) == 1 and len({c["score"] for c in cands["embedding"]}) == 1
    # raw scores really were tied in both lists; otherwise this test proves nothing


def test_rrf_arithmetic_and_cross_list_tie_break(tmp_path):
    # FTS sees only words; embeddings see only the explicit table.
    t = {"alpha kelp": [1, 0, 0, 0], "beta kelp": [0, 1, 0, 0], "gamma": [0, 0, 1, 0], "kelp": [0.6, 0.8, 0, 0]}
    emb = TableEmbedder(t)
    docs = [claim("clm_a", "alpha", topic="kelp"), claim("clm_b", "beta", topic="kelp"), claim("clm_g", "gamma", topic="kelp")]
    # search_text for claim() is "kelp alpha" etc, so provide a table keyed on those:
    emb.table = {"kelp alpha": [1, 0, 0, 0], "kelp beta": [0, 1, 0, 0], "kelp gamma": [0, 0, 1, 0], "kelp": [0.6, 0.8, 0, 0]}
    path, _ = build(tmp_path, docs, provider=emb)
    res = R(path, "kelp", provider=emb, config=RetrievalConfig(rrf_k=10))
    sel = {s["id"]: s for s in res["trace"]["selected"]}
    # embedding cosines vs query [.6,.8,0,0]: clm_b .8 (rank1), clm_a .6 (rank2), clm_g 0 (rank3)
    assert (sel["clm_b"]["embedding_rank"], sel["clm_a"]["embedding_rank"], sel["clm_g"]["embedding_rank"]) == (1, 2, 3)
    assert (sel["clm_b"]["embedding_score"], sel["clm_a"]["embedding_score"]) == (0.8, 0.6)
    # all three match "kelp" in FTS with identical bm25 -> tie -> ranks 1,2,3 by doc id: a, b, g
    assert (sel["clm_a"]["fts_rank"], sel["clm_b"]["fts_rank"], sel["clm_g"]["fts_rank"]) == (1, 2, 3)
    exp = {"clm_a": 1 / 11 + 1 / 12, "clm_b": 1 / 12 + 1 / 11, "clm_g": 1 / 13 + 1 / 13}
    for k, v in exp.items():
        assert sel[k]["fused_score"] == pytest.approx(v, abs=1e-11)
    # a and b tie exactly (1/11+1/12 both ways) -> doc id; g is lower
    assert ids(res) == ["clm_a", "clm_b", "clm_g"]


def test_embedding_only_hit_is_found_without_lexical_overlap(tmp_path):
    table = {"kelp alpha": [1, 0, 0, 0], "storm surge defence": [0.9, 0.1, 0, 0]}
    emb = TableEmbedder(table, default=[0, 0, 0, 1])
    path, _ = build(tmp_path, [claim("clm_a", "alpha", topic="kelp"), claim("clm_z", "zzz", topic="kelp")], provider=emb)
    res = R(path, "storm surge defence", provider=emb)
    assert ids(res)[0] == "clm_a"
    sel = res["trace"]["selected"][0]
    assert sel["fts_rank"] is None and sel["embedding_rank"] == 1
    assert res["trace"]["candidates"]["claim"]["fts"] == []


def test_embedding_min_score_floor(tmp_path):
    table = {"kelp alpha": [1, 0, 0, 0], "q": [0.9, 0.1, 0, 0]}
    emb = TableEmbedder(table, default=[0, 0, 0, 1])
    path, _ = build(tmp_path, [claim("clm_a", "alpha", topic="kelp"), claim("clm_z", "zzz", topic="kelp")], provider=emb)
    low = R(path, "q", provider=emb)
    assert set(ids(low)) == {"clm_a", "clm_z"}
    hi = R(path, "q", provider=emb, config=RetrievalConfig(embedding_min_score=0.5))
    assert ids(hi) == ["clm_a"]


def test_final_k_and_limits_are_respected_per_lane(tmp_path):
    docs = [claim(f"clm_{i:02d}", "kelp note", n=1) for i in range(8)] + [evidence(f"chk_{i:02d}", "kelp passage", n=2) for i in range(8)]
    path, _ = build(tmp_path, docs)
    res = R(path, "kelp", config=RetrievalConfig(final_k=3, fts_limit=5, embedding_limit=4))
    assert len(ids(res)) == 3 and len(ids(res, "evidence")) == 3
    for lane in ("claim", "evidence"):
        c = res["trace"]["candidates"][lane]
        assert (len(c["fts"]), len(c["embedding"])) == (5, 4)


# ------------------------------------------------------------------ tenant / errors

def test_tenant_context_is_mandatory_and_must_match_the_index(tmp_path):
    path, _ = build(tmp_path, corpus())
    for bad in (None, {"deployment_id": "dep1", "persona_id": "per1", "user_id": "u"}, ("dep1", "per1", "u"), TENANT):
        with pytest.raises(TenantContextError):
            retrieve(path, bad, "harbour", EMB)
    with pytest.raises(TenantMismatchError):
        R(path, "harbour", ctx=TenantContext("dep1", "per2", "usr1"))
    with pytest.raises(TenantMismatchError):
        R(path, "harbour", ctx=TenantContext("dep2", "per1", "usr1"))


def test_user_id_is_recorded_in_trace_but_does_not_change_results(tmp_path):
    path, _ = build(tmp_path, corpus())
    a = R(path, "harbour", ctx=TenantContext("dep1", "per1", "alice"))
    b = R(path, "harbour", ctx=TenantContext("dep1", "per1", "bob"))
    assert a["trace"]["tenant"]["user_id"] == "alice" and b["trace"]["tenant"]["user_id"] == "bob"
    assert a["results"] == b["results"]


def test_two_tenants_in_one_directory_do_not_see_each_other(tmp_path):
    pa, _ = build(tmp_path, [claim("clm_a", "tenant A only wording about kelp")], tenant=TENANT, name="a.sqlite")
    other = TenantKey("dep1", "per2")
    pb, _ = build(tmp_path, [claim("clm_b", "tenant B only wording about kelp")], tenant=other, name="b.sqlite")
    assert ids(R(pa, "kelp")) == ["clm_a"]
    assert ids(R(pb, "kelp", ctx=TenantContext("dep1", "per2", "u"))) == ["clm_b"]
    with pytest.raises(TenantMismatchError):
        R(pb, "kelp")                      # persona-1 context against persona-2 index


def test_index_not_built_and_profile_mismatch(tmp_path):
    with pytest.raises(IndexNotBuiltError):
        R(tmp_path / "none.sqlite", "kelp")
    path, _ = build(tmp_path, corpus())
    from orion.index import HashedNgramEmbedder
    with pytest.raises(ProfileMismatchError):
        R(path, "harbour", provider=HashedNgramEmbedder(32))


def test_embedding_failure_raises_unless_degrade_is_explicit(tmp_path):
    path, _ = build(tmp_path, corpus())

    class Down:
        profile = EMB.profile
        def embed(self, texts):
            raise RuntimeError("down")
    with pytest.raises(EmbeddingError):
        R(path, "harbour", provider=Down())
    res = R(path, "harbour", provider=Down(), config=RetrievalConfig(degrade_to_fts=True))
    assert ids(res) == ["clm_02"]
    assert res["trace"]["embedding"]["status"].startswith("degraded")
    assert all(c["embedding"] == [] for c in res["trace"]["candidates"].values())
    ok = R(path, "harbour")
    assert ok["trace"]["embedding"]["status"] == "used"


@pytest.mark.parametrize("kw", [{"fts_limit": 0}, {"embedding_limit": -1}, {"final_k": 0}, {"rrf_k": 0}, {"min_coverage": -1},
                                {"evidence_budget_chars": 0}, {"fts_limit": True}, {"fts_limit": 1.5}])
def test_bad_config_is_rejected(tmp_path, kw):
    path, _ = build(tmp_path, corpus())
    with pytest.raises(QueryError):
        R(path, "harbour", config=RetrievalConfig(**kw))


# ------------------------------------------------------------------ trace

TRACE_KEYS = {"trace_version", "tenant", "audience", "include_history", "index", "config", "query", "filters", "embedding",
              "candidates", "selected", "dropped", "ambiguities", "coverage"}


def test_trace_shape_and_json_serialisable(tmp_path):
    path, rep = build(tmp_path, corpus())
    res = R(path, '"night crossings" tides')
    t = res["trace"]
    assert set(t) == TRACE_KEYS and t["trace_version"] == 1
    assert json.loads(json.dumps(res)) == res
    assert t["tenant"] == {"deployment_id": "dep1", "persona_id": "per1", "user_id": "usr1"}
    assert t["index"] == {"fingerprint": rep.fingerprint, "schema_version": "1", "profile_id": EMB.profile.profile_id}
    assert t["query"] == {"raw": '"night crossings" tides', "terms": ["night crossings", "tides"]}
    assert t["filters"]["privacy_allowed"] == ["public"]
    assert t["filters"]["lifecycle_allowed_by_lane"]["claim"] == ["current", "contested"]
    assert t["config"]["rrf_k"] == 60 and t["config"]["reranker"] is None
    assert {s["id"] for s in t["selected"]} == set(ids(res)) | set(ids(res, "evidence")) | set(ids(res, "unreviewed_quotes"))
    for s in t["selected"]:
        assert set(s) == {"id", "lane", "fused_score", "fts_rank", "fts_score", "embedding_rank", "embedding_score"}
    for lane, c in t["candidates"].items():
        for src in ("fts", "embedding"):
            assert [x["rank"] for x in c[src]] == list(range(1, len(c[src]) + 1))


def test_history_flag_changes_the_recorded_filters(tmp_path):
    path, _ = build(tmp_path, corpus())
    t = R(path, "harbour", include_history=True, audience="author")["trace"]
    assert t["include_history"] is True and t["audience"] == "author"
    assert t["filters"]["privacy_allowed"] == ["public", "author-only"]
    assert "superseded" in t["filters"]["lifecycle_allowed_by_lane"]["claim"]


# ------------------------------------------------------------------ tie-breaks must not depend on storage order

def reverse_rowids(path):
    c = sqlite3.connect(path)
    for t in ("docs", "fts_public", "fts_author", "vectors"):
        c.execute(f"UPDATE {t} SET rowid = 1000 + (100 - rowid)")
    c.commit(); c.close()


def test_ties_break_by_doc_id_even_when_storage_order_is_reversed(tmp_path):
    docs = [claim(f"clm_{c}", "identical wording about kelp", n=i + 1) for i, c in enumerate("abcd")]
    path, _ = build(tmp_path, docs)
    reverse_rowids(path)
    from orion.index import verify_index
    verify_index(path, TENANT)                         # still a consistent index, just stored backwards
    res = R(path, "identical kelp")
    assert ids(res) == ["clm_a", "clm_b", "clm_c", "clm_d"]
    c = res["trace"]["candidates"]["claim"]
    assert [x["id"] for x in c["fts"]] == [x["id"] for x in c["embedding"]] == ["clm_a", "clm_b", "clm_c", "clm_d"]


def test_equal_fused_scores_across_lists_break_by_doc_id(tmp_path):
    # clm_z is the only FTS match; clm_a is the best embedding match. With one candidate per list both fuse to 1/(k+1).
    emb = TableEmbedder({"kelp aaa": [1, 0, 0, 0], "kelp zed": [0, 1, 0, 0], "zed": [0.9, 0.1, 0, 0]})
    path, _ = build(tmp_path, [claim("clm_a", "aaa", topic="kelp"), claim("clm_z", "zed", topic="kelp")], provider=emb)
    res = R(path, "zed", provider=emb, config=RetrievalConfig(fts_limit=1, embedding_limit=1))
    sel = {s["id"]: s for s in res["trace"]["selected"]}
    assert sel["clm_z"]["fts_rank"] == 1 and sel["clm_z"]["embedding_rank"] is None
    assert sel["clm_a"]["embedding_rank"] == 1 and sel["clm_a"]["fts_rank"] is None
    assert sel["clm_a"]["fused_score"] == sel["clm_z"]["fused_score"]
    assert ids(res) == ["clm_a", "clm_z"]
