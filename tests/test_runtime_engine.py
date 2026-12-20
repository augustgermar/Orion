import json
from pathlib import Path
import pytest
import orion.runtime.engine as engine
from orion.index import retrieve as real_retrieve
from orion.runtime import CLASSIFICATIONS, REASON_CODES, Runtime, RuntimeConfig, RuntimeLoadError, extractive_generator
from runtime_support import A1, STANCE, basic, chunk, claim, mention

PACK = Path(__file__).resolve().parents[1] / "packs" / "example-author"
AUTHOR = RuntimeConfig(audience="author")


def rt(claims, chunks=(), mentions=(), **kw):
    return Runtime.from_records(claims, list(mentions), list(chunks), **kw)


def typed(a):
    assert a["classification"] in CLASSIFICATIONS and a["reason"]["code"] in REASON_CODES[a["classification"]]
    return a["classification"], a["reason"]["code"]


# --- 1. critic wired into the answer path -----------------------------------------------------------
def test_documented_answer_has_sentence_level_evidence_ids_and_stored_citations():
    a = basic().answer("u", "weirs")
    assert typed(a) == ("documented", "adopted_evidence_supports")
    s = a["sentences"][0]
    assert s["text"] == STANCE and s["evidence_ids"] == ["clm_a", A1]
    assert a["citations"] == [{"source_id": "src_t", "locator": "p.1", "chunk_id": A1}]  # rendered from the stored object
    assert STANCE in a["text"] and "[clm_a" in a["text"]


def test_contradicting_generator_is_refused_not_returned():
    bad = lambda ctx: [{"text": "Weirs never help teams share load.", "evidence_ids": ["clm_a"]}]
    a = basic(generator=bad).answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "critic_failed") and a["sentences"] == [] and "never" not in a["text"]
    assert a["trace"]["attempts"] == 2 and a["trace"]["critic"][-1]["reasons"] == ["contradiction"]
    assert any(e["event"] == "critic.failure" for e in a["audit"])


def _two(gen):
    return rt([claim("clm_a", STANCE), claim("clm_b", "Gates close channels quickly.")], [chunk(A1, STANCE)], generator=gen)


def test_qualifier_reversal_is_caught_at_runtime():
    a = _two(lambda c: [{"text": "Weirs always help teams share load.", "evidence_ids": ["clm_a"]}]).answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "critic_failed") and "qualifier_reversal" in a["reason"]["detail"]["reasons"]


def test_citation_swap_is_caught_at_runtime():
    a = _two(lambda c: [{"text": STANCE, "evidence_ids": ["clm_b"]}]).answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "critic_failed") and "low_coverage" in a["reason"]["detail"]["reasons"]


def test_failed_first_draft_is_retried_once_with_a_narrower_evidence_set():
    calls = []
    def gen(ctx):
        calls.append(len(ctx["claims"]))
        return extractive_generator(ctx) if len(ctx["claims"]) == 1 else [{"text": "Weirs never help.", "evidence_ids": [ctx["claims"][0]["id"]]}]
    a = rt([claim("clm_a", STANCE), claim("clm_b", "Weirs reduce risk for teams.")], [chunk(A1, STANCE)], generator=gen).answer("u", "weirs")
    assert typed(a) == ("documented", "adopted_evidence_supports")
    assert calls == [2, 1] and a["trace"]["attempts"] == 2 and len({s["claim_id"] for s in a["sentences"]}) == 1


def test_dropping_a_qualifier_or_a_crashing_generator_never_yields_an_answer():
    c = claim("clm_a", "Skip retrospectives.", topic="weirs", qualifiers=["only if the team is under five people"])
    drop = lambda ctx: [{"text": "Skip retrospectives.", "evidence_ids": ["clm_a"]}]
    assert typed(rt([c], [chunk(A1, "Skip retrospectives.")], generator=drop).answer("u", "weirs"))[1] == "critic_failed"
    full = rt([c], [chunk(A1, "Skip retrospectives.")]).answer("u", "weirs")
    assert typed(full)[0] == "documented" and [s["kind"] for s in full["sentences"]] == ["claim", "qualifier"]
    def crash(ctx): raise RuntimeError("model down")
    a = basic(generator=crash).answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "critic_failed") and any(e["event"] == "generator.failed" for e in a["audit"])
    assert typed(basic(generator=lambda c: "not a list").answer("u", "weirs"))[1] == "critic_failed"


# --- 2. unreviewed quotes, lifecycle, privacy, real retrieval --------------------------------------------
def test_unreviewed_quotes_are_labelled_verbatim_and_never_support():
    r = rt([], [], [mention("men_1", "Kelp farms soften storm surges")], config=AUTHOR)
    a = r.answer("u", "kelp")
    assert typed(a) == ("not_in_record", "unreviewed_quotes_only")
    assert a["sentences"] == [] and a["citations"] == []
    assert a["unreviewed_quotes"][0]["label"] == "unreviewed verbatim quote" and a["unreviewed_quotes"][0]["text"] == "Kelp farms soften storm surges"
    assert 'Unreviewed verbatim quotes (not the author\'s position' in a["text"] and '"Kelp farms soften storm surges"' in a["text"]
    assert "a paraphrase that must never surface" not in a["text"] + a["prompt"]


def test_unreviewed_quote_beside_an_adopted_claim_stays_in_its_own_section():
    r = rt([claim("clm_a", STANCE)], [chunk(A1, STANCE)], [mention("men_1", "Weirs once flooded my street")], config=AUTHOR)
    a = r.answer("u", "weirs")
    assert typed(a)[0] == "documented"
    assert all("flooded" not in s["text"] for s in a["sentences"]) and "men_1" not in {i for s in a["sentences"] for i in s["evidence_ids"]}
    head, _, tail = a["text"].partition("Unreviewed verbatim quotes")
    assert "flooded" not in head and "flooded" in tail
    cite = a["unreviewed_quotes"][0]["citations"][0]
    assert cite not in a["citations"]


def test_generator_citing_an_unreviewed_id_fails_the_critic():
    r = rt([claim("clm_a", STANCE)], [chunk(A1, STANCE)], [mention("men_1", "Weirs once flooded my street")], config=AUTHOR,
           generator=lambda c: [{"text": "Weirs once flooded my street.", "evidence_ids": ["men_1"]}])
    a = r.answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "critic_failed") and "cites_unreviewed" in a["reason"]["detail"]["reasons"]


def test_superseded_claims_are_not_current_and_history_narrates_them_labelled():
    old = claim("clm_old", "Weirs must be built yearly.", lifecycle="superseded", valid_to="2021-01-01", chunk="chk_00000000000000a2")
    cur = claim("clm_new", "Weirs should be built as needed.")
    r = rt([old, cur], [chunk(A1, "Weirs should be built as needed."), chunk("chk_00000000000000a2", "Weirs must be built yearly.")])
    now = r.answer("u", "weirs")
    assert "yearly" not in now["text"] and "clm_old" not in json.dumps(now["sentences"])
    past = r.answer("u", "what did you used to say about weirs")
    assert typed(past) == ("documented", "history_narrated") and past["history"]
    line = next(s for s in past["sentences"] if s["claim_id"] == "clm_old")
    assert line["temporal"] == "historical" and "[superseded position] Weirs must be built yearly." in past["text"]
    assert "[superseded position] Weirs should" not in past["text"]


def test_runtime_gate_drops_a_superseded_claim_even_if_retrieval_returned_it(monkeypatch):
    def leaky(*a, **k):
        res = real_retrieve(*a, **{**k, "include_history": True})
        return res
    r = rt([claim("clm_old", "Weirs must be built yearly.", lifecycle="superseded"), claim("clm_new", "Weirs should be built as needed.")],
           [chunk(A1, "Weirs must be built yearly.")])
    monkeypatch.setattr(engine, "retrieve", leaky)
    a = r.answer("u", "weirs")
    assert "yearly" not in a["text"] and "clm_old" not in a["prompt"]


def test_privacy_is_enforced_in_answers_and_prompts():
    cs = [claim("clm_pub", "Weirs help teams share load."), claim("clm_auth", "Secretword stays private.", privacy="author-only", chunk="chk_00000000000000a2"),
          claim("clm_never", "Neverword must never surface.", privacy="never-surface", chunk="chk_00000000000000a3")]
    chunks = [chunk(A1, "Weirs help teams share load."), chunk("chk_00000000000000a2", "Secretword stays private."), chunk("chk_00000000000000a3", "Neverword must never surface.")]
    for word, hidden_text, audience, visible in (("secretword", "stays private", "public", False), ("secretword", "stays private", "author", True),
                                                 ("neverword", "must never surface", "public", False), ("neverword", "must never surface", "author", False)):
        a = rt(cs, chunks, config=RuntimeConfig(audience=audience)).answer("u", word)
        assert (hidden_text in a["text"] + a["prompt"]) is visible, (word, audience)  # the request itself may echo the query word
    gap = rt(cs, chunks).answer("u", "secretword")  # only the public claim is retrievable, via embedding alone -> below the floor
    assert typed(gap) == ("retrieval_uncertain", "coverage_below_floor") and gap["sentences"] == []


def test_runtime_consumes_the_real_index_retrieval(monkeypatch):
    seen = []
    def spy(path, ctx, query, provider, **k):
        seen.append((str(path), ctx.user_id, k["audience"]))
        return real_retrieve(path, ctx, query, provider, **k)
    r = basic(); monkeypatch.setattr(engine, "retrieve", spy)
    r.answer("u", "weirs")
    assert seen == [(str(r.index_path), "u", "public")] and r.index_path.suffix == ".sqlite"
    assert not hasattr(engine, "retrieval_contract")


def test_real_example_pack_loads_with_evidence_and_answers_with_qualifiers():
    r = Runtime.from_pack(PACK)
    a = r.answer("u", "retrospectives small teams")
    assert typed(a) == ("documented", "adopted_evidence_supports")
    texts = [s["text"] for s in a["sentences"]]
    assert "Small teams should skip formal retrospectives and rely on daily conversation." in texts and "only if the team is under five people" in texts
    assert {"source_id": "src_pod2022", "locator": "00:14:32-00:15:10", "chunk_id": "chk_d287500f38f50d0a"} in a["citations"]
    assert all("clm_A00001" not in s["evidence_ids"] and "Every team should" not in s["text"] for s in a["sentences"])  # superseded
    assert "clm_C00001" not in a["prompt"] and "Feedback practices only" not in a["prompt"]  # pending claim never loaded
    assert "constitution" in a["prompt"].lower() and r.config.constitution


# --- 3/4. classification, ambiguity, gaps -------------------------------------------------------------
def test_not_in_record_and_coverage_floor_and_unusable_query():
    r = basic()
    assert typed(r.answer("u", "blockchain")) == ("retrieval_uncertain", "coverage_below_floor")
    assert typed(rt([]).answer("u", "weirs")) == ("not_in_record", "no_adopted_evidence")
    assert r.answer("u", "???")["trace"]["safety"] == "invalid_input"  # no searchable content: rejected before retrieval


def test_contested_and_contrasting_claims_are_ambiguity_with_both_sides_cited():
    rel = [{"kind": "contrasts_with", "target": "clm_b", "scope": "x", "rationale": "x", "confirmed_by": "author"}]
    a = rt([claim("clm_a", "Weirs help teams share load.", relations=rel), claim("clm_b", "Weirs harm teams share load.", chunk="chk_00000000000000a2")],
           [chunk(A1, "Weirs help teams share load."), chunk("chk_00000000000000a2", "Weirs harm teams share load.")]).answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "ambiguous_record")
    assert a["ambiguities"] == [{"kind": "contrasts_with", "ids": ["clm_a", "clm_b"]}]
    assert {s["claim_id"] for s in a["sentences"]} == {"clm_a", "clm_b"} and "none chosen" in a["text"]
    c = rt([claim("clm_a", STANCE, lifecycle="contested")], [chunk(A1, STANCE)]).answer("u", "weirs")
    assert typed(c)[1] == "ambiguous_record"


def test_framework_inference_requires_opt_in_and_is_labelled_without_sourced_text():
    r = rt([claim("clm_a", STANCE)], [chunk(A1, STANCE)])
    off = r.answer("u", "blockchain tides")
    assert off["classification"] != "inference"
    on = r.answer("u", "blockchain tides", allow_framework_inference=True)
    assert typed(on) == ("inference", "framework_inference_opted_in")
    assert on["sentences"] == [] and on["citations"] == [] and "not a documented position" in on["text"]
    assert typed(rt([]).answer("u", "anything", allow_framework_inference=True))[0] == "inference"
    assert typed(rt([]).answer("u", "anything"))[0] == "not_in_record"


# --- 5. loading, malformed input, trace/audit ------------------------------------------------------------
def test_malformed_pack_records_raise_clean_load_errors():
    for claims, chunks in (([{"id": "x", "review": "adopted"}], []), ([{**claim("clm_a", STANCE), "evidence": [{"source_id": "s"}]}], []),
                           ([claim("clm_a", STANCE), claim("clm_a", STANCE)], []), ([claim("clm_a", STANCE, privacy="team")], []),
                           ([claim("clm_a", STANCE)], [{"chunk_id": "chk_x"}]), (["not a dict"], []), ([claim("clm_a", STANCE)], [None])):
        with pytest.raises(RuntimeLoadError): Runtime.from_records(claims, [], chunks)
    with pytest.raises(RuntimeLoadError): Runtime.from_pack(PACK / "nope")


def test_malformed_requests_are_handled_not_crashed():
    r = basic()
    for bad in (None, "", "   ", 7, b"weirs", "x" * 20_001):
        a = r.answer("u", bad)
        assert a["blocked"] and a["trace"]["safety"] == "invalid_input" and a["classification"] is None
    long_q = "weirs " + "z" * 2100
    assert typed(r.answer("u", long_q)) == ("retrieval_uncertain", "query_unusable")  # retrieval query bound, not a crash


def test_trace_and_audit_events_have_the_documented_shape_and_no_raw_identifiers():
    sink = []
    r = basic(audit=sink.append)
    a = r.answer("user-secret-id", "weirs")
    names = [e["event"] for e in a["audit"]]
    assert names == ["safety.decision", "runtime.request", "retrieval.done", "runtime.answer"] and sink == a["audit"]
    assert [e["seq"] for e in a["audit"]] == [0, 1, 2, 3]
    assert a["trace"]["classification"] == "documented" and a["trace"]["retrieval"]["route"] == "answer" and a["trace"]["critic"][0]["passed"]
    blob = json.dumps([a["audit"], a["trace"]])
    assert "user-secret-id" not in blob


# --- contradictory citations (round 3) -----------------------------------------------------------------------
B1 = "chk_00000000000000b9"


def contradicted(gen=None):
    cl = claim("clm_a", STANCE)
    cl["evidence"] = [*cl["evidence"], {**cl["evidence"][0], "chunk_id": B1}]
    return rt([cl], [chunk(A1, STANCE), chunk(B1, "Weirs do not help teams share load.")], generator=gen)


def test_sentence_citing_supporting_and_contradictory_evidence_is_refused_with_both_ids_visible():
    gen = lambda ctx: [{"text": STANCE, "evidence_ids": ["clm_a", A1, B1], "claim_id": "clm_a"}]
    a = contradicted(gen).answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "critic_failed") and a["sentences"] == []
    assert a["reason"]["detail"]["contradicted_ids"] == [B1] and "contradiction" in a["reason"]["detail"]["reasons"]
    f = a["trace"]["critic"][-1]["findings"][0]
    assert f["contradicted_ids"] == [B1] and f["supporting_ids"] == ["clm_a", A1] and f["cited_ids"] == ["clm_a", A1, B1]
    assert B1 in a["text"] and "Contradictory citations" in a["text"]      # rendered, not swallowed
    assert any(e["event"] == "critic.failure" for e in a["audit"])


def test_default_extractive_generator_cannot_launder_a_contradicting_cited_passage():
    a = contradicted().answer("u", "weirs")
    assert typed(a) == ("retrieval_uncertain", "critic_failed") and a["reason"]["detail"]["contradicted_ids"] == [B1]
    assert a["sentences"] == [] and "Sources:" not in a["text"] and not a["text"].startswith(STANCE)  # no answer block asserts the claim


def test_control_without_the_contradicting_citation_is_documented():
    gen = lambda ctx: [{"text": STANCE, "evidence_ids": ["clm_a", A1], "claim_id": "clm_a"}]
    a = contradicted(gen).answer("u", "weirs")
    assert typed(a) == ("documented", "adopted_evidence_supports") and "Contradictory" not in a["text"]


def test_contradictory_id_is_not_listed_as_support_in_a_passing_answer_either():
    a = basic().answer("u", "weirs")
    assert a["reason"]["detail"].get("contradicted_ids") is None and all(not s.get("contradicted_ids") for s in a["sentences"])
