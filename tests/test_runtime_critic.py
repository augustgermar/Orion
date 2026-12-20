import pytest
from orion.runtime.critic import check_entailment

AUTH = [{"claim_id": None, "role": "asserts", "speaker": "author"}]  # stored metadata: the author asserted this
S = {
    "a": {"id": "a", "kind": "position", "text": "Feedback loops help teams.", "cited_as": AUTH, "lifecycle": "current", "qualifiers": []},
    "z": {"id": "z", "kind": "evidence", "text": "unrelated", "cited_as": AUTH, "lifecycle": "current"},
    "w": {"id": "w", "kind": "position", "text": "Every team should run a retrospective every week, no exceptions.", "cited_as": AUTH, "lifecycle": "current", "qualifiers": []},
    "s": {"id": "s", "kind": "position", "text": "Teams sometimes skip retrospectives.", "cited_as": AUTH, "lifecycle": "current", "qualifiers": []},
    "c": {"id": "c", "kind": "position", "text": "Skip retrospectives.", "cited_as": AUTH, "lifecycle": "current", "qualifiers": ["only if the team is under five people"]},
    "o": {"id": "o", "kind": "position", "text": "Skip retrospectives only if the team is under five people.", "cited_as": AUTH, "lifecycle": "current", "qualifiers": []},
    "old": {"id": "old", "kind": "position", "text": "Weekly retrospectives are required.", "cited_as": AUTH, "lifecycle": "superseded", "qualifiers": []},
}


def one(text, ids, support=S, **kw):
    r = check_entailment([{"text": text, "evidence_ids": ids, **kw}], support, non_support_ids={"u"})
    return r["sentences"][0], r


def test_exact_sentence_passes_and_reports_only_the_supporting_id():
    s, r = one("Feedback loops help teams.", ["a", "z"])
    assert r["passed"] and s["supported"] and s["evidence_ids"] == ["a"]  # not every cited id is credited


@pytest.mark.parametrize("text,ids,reason", [
    ("Feedback loops never help teams.", ["a"], "contradiction"),
    ("Feedback loops do not help teams.", ["a"], "contradiction"),
    ("Feedback", ["a"], "too_short"),
    ("a is on a", ["z"], "too_short"),
    ("Cats run banks.", ["a"], "low_coverage"),
    ("Feedback loops help teams.", ["z"], "low_coverage"),                       # citation swap
    ("Feedback loops help teams.", ["nope"], "unknown_evidence"),
    ("Feedback loops help teams.", ["u"], "cites_unreviewed"),                    # unreviewed is never support
    ("Feedback loops help teams.", [], "no_citation"),
    ("Feedback loops always help teams.", ["a"], "qualifier_reversal"),           # strengthened
    ("Teams should always run a retrospective every week.", ["s"], "low_coverage"),
    ("Teams always skip retrospectives.", ["s"], "qualifier_reversal"),           # sometimes -> always
    ("Teams never skip retrospectives.", ["s"], "contradiction"),                 # sometimes -> never
    ("Teams sometimes run a retrospective every week.", ["w"], "qualifier_reversal"),
    ("Skip retrospectives.", ["o"], "qualifier_dropped"),                         # condition dropped
])
def test_each_unfaithful_sentence_fails_with_a_machine_reason(text, ids, reason):
    s, r = one(text, ids)
    assert not s["supported"] and reason in s["reasons"] and not r["passed"]


def test_always_no_exceptions_vs_sometimes_is_reversal_both_ways():
    s, _ = one("Every team sometimes runs a retrospective every week.", ["w"])
    assert not s["supported"] and "qualifier_reversal" in s["reasons"]
    ok, _ = one("Every team should run a retrospective every week, no exceptions.", ["w"])
    assert ok["supported"]


def test_superseded_claim_cannot_be_asserted_as_current_but_can_be_narrated_historically():
    cur, _ = one("Weekly retrospectives are required.", ["old"])
    assert not cur["supported"] and cur["reasons"] == ["superseded_claim_as_current"]
    past, _ = one("Weekly retrospectives are required.", ["old"], temporal="historical")
    assert past["supported"]


def test_qualifiers_must_be_carried_by_the_answer():
    only = check_entailment([{"text": "Skip retrospectives.", "evidence_ids": ["c"]}], S)
    assert not only["passed"] and only["issues"] == [{"code": "qualifier_dropped", "claim_id": "c", "qualifier": "only if the team is under five people"}]
    both = check_entailment([{"text": "Skip retrospectives.", "evidence_ids": ["c"]},
                             {"text": "Only if the team is under five people", "evidence_ids": ["c"], "kind": "qualifier"}], S)
    assert both["passed"]
    fake = check_entailment([{"text": "Skip retrospectives.", "evidence_ids": ["c"]},
                             {"text": "unless nobody minds", "evidence_ids": ["c"], "kind": "qualifier"}], S)
    assert not fake["passed"] and "qualifier_mismatch" in fake["sentences"][1]["reasons"]


def test_substring_matching_is_gone_and_malformed_sentences_fail_closed():
    assert not one("an ana", ["z"])[0]["supported"]
    for bad in (None, {}, {"text": "x"}, {"text": "Feedback loops help teams.", "evidence_ids": "a"}, "str"):
        assert not check_entailment([bad], S)["passed"]
    assert not check_entailment([], S)["passed"]


# ---- contradictory citations: ANY contradicting cited item fails the sentence ---------------------------------
CATS = {
    "a": {"id": "a", "kind": "evidence", "text": "Cats are calm", "lifecycle": "current", "cited_as": AUTH},
    "b": {"id": "b", "kind": "evidence", "text": "Cats are not calm", "lifecycle": "current", "cited_as": AUTH},
    "r": {"id": "r", "kind": "evidence", "text": "Cats are sometimes calm", "lifecycle": "current", "cited_as": AUTH},
    "n": {"id": "n", "kind": "evidence", "text": "Dogs bark loudly", "lifecycle": "current", "cited_as": AUTH},
}


def test_supporting_plus_contradictory_citation_fails_and_keeps_both_ids_visible():
    s, r = one("Cats are calm", ["a", "b"], CATS)
    assert not r["passed"] and not s["supported"] and s["reasons"] == ["contradiction"]
    assert s["contradicted_ids"] == ["b"] and s["evidence_ids"] == ["a"] and s["cited_ids"] == ["a", "b"]  # nothing silently dropped


def test_order_of_citations_does_not_matter_for_the_contradiction_rule():
    for ids in (["a", "b"], ["b", "a"]):
        assert not one("Cats are calm", ids, CATS)[1]["passed"]


def test_qualifier_reversal_among_the_citations_also_fails_the_whole_sentence():
    agree = {**CATS, "q": {**CATS["a"], "id": "q"}}
    assert one("Cats are calm", ["a", "q"], agree)[0]["supported"]  # control: agreeing items pass
    s, _ = one("Cats always are calm", ["a", "r"], CATS)
    assert not s["supported"] and "qualifier_reversal" in s["reasons"] and s["contradicted_ids"] == ["a", "r"]


def test_an_unrelated_extra_citation_is_not_a_contradiction_but_is_not_credited():
    s, r = one("Cats are calm", ["a", "n"], CATS)
    assert r["passed"] and s["evidence_ids"] == ["a"] and s["cited_ids"] == ["a", "n"] and s["contradicted_ids"] == []


def test_contradictory_only_citation_still_fails_with_its_id_reported():
    s, _ = one("Cats are calm", ["b"], CATS)
    assert not s["supported"] and s["reasons"] == ["contradiction"] and s["contradicted_ids"] == ["b"]


# ---- speaker attribution ----------------------------------------------------------------------------------
GUEST = [{"claim_id": "k", "role": "context", "speaker": "guest"}]
SPK = {
    "g": {"id": "g", "kind": "evidence", "text": "Weirs help teams share load.", "lifecycle": "current", "cited_as": GUEST},
    "m": {"id": "m", "kind": "evidence", "text": "Weirs help teams share load.", "lifecycle": "current", "speakers": [{"label": "MARLOWE", "is_author": True}]},
    "x": {"id": "x", "kind": "evidence", "text": "Weirs help teams share load.", "lifecycle": "current", "speakers": [{"label": "GUEST", "is_author": False}]},
    "nm": {"id": "nm", "kind": "evidence", "text": "Weirs help teams share load.", "lifecycle": "current"},
    "t": {"id": "t", "kind": "evidence", "text": "Weirs help teams share load.", "lifecycle": "current", "speakers": [{"label": "?", "is_author": None}]},
    "p": {"id": "p", "kind": "position", "text": "Weirs help teams share load.", "lifecycle": "current", "qualifiers": [],
          "cited_as": [{"claim_id": "p", "role": "asserts", "speaker": "author"}, {"claim_id": "p", "role": "context", "speaker": "guest"}]},
}


@pytest.mark.parametrize("cid,reason", [("g", "wrong_speaker"), ("x", "wrong_speaker"), ("nm", "speaker_unknown"), ("t", "speaker_unknown")])
def test_wrong_or_unknown_speaker_citation_is_rejected(cid, reason):
    s, r = one("Weirs help teams share load.", [cid], SPK)
    assert not r["passed"] and s["reasons"] == [reason] and s["misattributed_ids"] == [cid]


def test_author_manifest_speaker_passes_and_wrong_speaker_poisons_a_mixed_citation():
    assert one("Weirs help teams share load.", ["m"], SPK)[1]["passed"]
    s, r = one("Weirs help teams share load.", ["p", "g"], SPK)
    assert not r["passed"] and s["misattributed_ids"] == ["g"] and s["evidence_ids"] == ["p"]


def test_span_level_role_for_the_named_claim_beats_other_claims_entries():
    sup = {"e": {"id": "e", "kind": "evidence", "text": "Weirs help teams share load.", "lifecycle": "current",
                 "cited_as": [{"claim_id": "k1", "role": "asserts", "speaker": "author"}, {"claim_id": "k2", "role": "assents", "speaker": "guest"}]}}
    ok = check_entailment([{"text": "Weirs help teams share load.", "evidence_ids": ["e"], "claim_id": "k1"}], sup)
    bad = check_entailment([{"text": "Weirs help teams share load.", "evidence_ids": ["e"], "claim_id": "k2"}], sup)
    assert ok["passed"] and not bad["passed"] and bad["sentences"][0]["reasons"] == ["wrong_speaker"]
