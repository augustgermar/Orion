from orion.distill.cluster import cluster_mentions, position_timelines
from orion.distill.review import ReviewQueue, ReviewError

def mention(i, source, stance="Remote work works", qualifier=None, date="2024-01", mode="asserted"):
    return {"id": f"men_{i:06d}", "topic_key": "work", "stance_fragment": stance,
            "reasoning_fragment": None, "qualifiers": ([{"text": qualifier, "kind": "condition", "governs": "stance"}] if qualifier else []),
            "modality": {"mode": mode}, "speaker_confidence": 1, "evidence": {"source_id": source},
            "asserted_as_of": date, "date_precision": "month"}

def test_qualifier_union_and_variance():
    claims=cluster_mentions([mention(1,"src_a",qualifier="for small teams"),mention(2,"src_b",qualifier="when trust is high")])
    assert len(claims)==1
    assert {q["text"] for q in claims[0]["qualifiers"]} == {"for small teams", "when trust is high"}
    assert claims[0]["qualifier_variance"] is True

def test_timeline_only_auto_supersedes_month_dated_claims():
    cs=cluster_mentions([mention(1,"src_a",stance="Use offices",date="2020-01"),mention(2,"src_b",stance="Use remote",date="2024-01")])
    # Different stances remain separate clusters; timeline proposes a gated evolution.
    tl=position_timelines(cs)[0]
    assert tl["edges"][0]["auto_supersede"] is True

def test_review_canary_and_author_metrics():
    claims=cluster_mentions([mention(1,"src_a"),mention(2,"src_b")])
    q=ReviewQueue(claims, seed=1); q.start_session("s1")
    q.decide(claims[0]["id"], "reject", dwell_seconds=12, evidence_expanded=True)
    report=q.report()
    assert report["canary_catch_rate"] == 1
    assert report["seconds_per_decision"] == 12

def test_editor_cannot_adopt_position():
    claims=cluster_mentions([mention(1,"src_a")]); q=ReviewQueue(claims, actor="editor")
    try: q.decide(claims[0]["id"], "adopt")
    except ReviewError: pass
    else: raise AssertionError("editor adopted a position")
