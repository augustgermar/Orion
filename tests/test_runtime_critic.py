import pytest
from orion.runtime.critic import check_entailment

S = {
    "a": {"id": "a", "kind": "position", "text": "Feedback loops help teams.", "lifecycle": "current", "qualifiers": []},
    "z": {"id": "z", "kind": "evidence", "text": "unrelated", "lifecycle": "current"},
    "w": {"id": "w", "kind": "position", "text": "Every team should run a retrospective every week, no exceptions.", "lifecycle": "current", "qualifiers": []},
    "s": {"id": "s", "kind": "position", "text": "Teams sometimes skip retrospectives.", "lifecycle": "current", "qualifiers": []},
    "c": {"id": "c", "kind": "position", "text": "Skip retrospectives.", "lifecycle": "current", "qualifiers": ["only if the team is under five people"]},
    "o": {"id": "o", "kind": "position", "text": "Skip retrospectives only if the team is under five people.", "lifecycle": "current", "qualifiers": []},
    "old": {"id": "old", "kind": "position", "text": "Weekly retrospectives are required.", "lifecycle": "superseded", "qualifiers": []},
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
