from orion.distill.cluster import cluster_mentions, position_timelines
from orion.distill.review import ReviewQueue, ReviewError
import json
from pathlib import Path

CORPUS = Path(__file__).parents[1] / "corpus" / "m1"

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
    assert tl["edges"] == []

def test_supersession_requires_assertion_scope_confidence_and_continuity():
    old=mention(1,"a",stance="Estimate stories",date="2020-01")
    new=mention(2,"b",stance="Estimate stories with ranges",date="2021-01",mode="hypothetical")
    new["refers_to_period"]="In 2020"
    new["speaker_confidence"]=.2
    edge=position_timelines(cluster_mentions([old,new]))[0]["edges"][0]
    assert not edge["auto_supersede"]

def test_timeline_confirmation_reads_and_invalidates_content_fingerprint(tmp_path):
    claims=cluster_mentions([mention(1,"a",stance="Estimate stories",date="2020-01"),mention(2,"b",stance="Estimate stories with ranges",date="2021-01")])
    cache=tmp_path/"timelines.jsonl"; q=ReviewQueue(claims)
    timeline=position_timelines(claims)[0]; q.confirm_timeline(timeline,cache_path=cache)
    assert len(cache.read_text().splitlines()) == 1
    assert position_timelines(claims, q.confirmed_fingerprints(cache))[0]["confirmed"]
    claims[1]["stance"]="Unrelated position"
    assert not position_timelines(claims, q.confirmed_fingerprints(cache))[0]["confirmed"]

def test_review_events_include_tier_and_instrumentation(tmp_path):
    claims=cluster_mentions([mention(1,"a")]); q=ReviewQueue(claims); q.decide(claims[0]["id"],"reject",dwell_seconds=15)
    path=tmp_path/"events.jsonl"; q.write_events(path); q.write_events(path)
    assert len(path.read_text().splitlines()) == 1
    report=q.report(); assert report["seconds_per_decision_by_tier"]["T2"] == 15
    assert "burn_down_by_tier" in report and "budget_signal" in report

def test_position_gold_runs_through_pipeline():
    mentions=[]
    for source in ["src_m1_talk2019","src_m1_pod2021","src_m1_int2023"]:
        gold=json.loads((CORPUS/"gold"/f"{source}.gold.json").read_text())
        date={"src_m1_talk2019":"2019-01","src_m1_pod2021":"2021-01","src_m1_int2023":"2023-01"}[source]
        for i,p in enumerate(gold["positions"]):
            m=mention(i,source,stance=p["stance_fragment"],date=date,mode=p["modality"]["mode"])
            m["topic_key"] = p["topic_key"]
            m["refers_to_period"]=p.get("refers_to_period")
            m["speaker_role"]=p.get("speaker_role","asserts"); mentions.append(m)
    estimation=[c for c in cluster_mentions(mentions) if c["topic"]=="estimation"]
    edges=position_timelines(estimation)[0]["edges"]
    assert any(e["auto_supersede"] for e in edges)
    assert all(e["from"] != next(c["id"] for c in estimation if c["stance"].startswith("In 2019")) or not e["auto_supersede"] for e in edges)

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

def test_issue10_shared_corpus_has_three_authorized_transcripts_and_position_change():
    manifest = (CORPUS / "sources.yaml").read_text()
    source_ids = {line.removeprefix("  id: ") for line in manifest.splitlines() if line.startswith("  id:")}
    assert source_ids == {"src_m1_talk2019", "src_m1_pod2021", "src_m1_int2023"}
    assert all((CORPUS / "transcripts" / f"{source_id}.txt").exists() for source_id in source_ids)

    timeline = json.loads((CORPUS / "gold" / "timelines.gold.json").read_text())
    estimation = next(t for t in timeline["timelines"] if t["topic_key"] == "estimation")
    assert [item["source_id"] for item in estimation["ordered"]] == [
        "src_m1_talk2019", "src_m1_pod2021", "src_m1_int2023"
    ]
    assert estimation["ordered"][-1]["relation_to_prev"] == "evolution"

def test_issue10_stress_corpus_clusters_all_repeated_mentions_deterministically():
    variants = json.loads((CORPUS / "stress" / "variants.json").read_text())["variants"]
    mentions = []
    for i, variant in enumerate(variants):
        for repeat in range(2):
            item = mention(i * 2 + repeat, variant["source_id"],
                           stance="Review pull requests within one business day.",
                           date=variant["date"], mode=variant["mode"])
            item["qualifiers"] = [dict(q, governs="stance") for q in variant["qualifiers"]]
            mentions.append(item)
    claims = cluster_mentions(mentions)
    assert len(claims) == 1
    assert claims[0]["mention_count"] == 20
    assert claims[0]["source_spread"] == 10
    assert claims[0]["qualifier_variance"] is True
    assert len(claims[0]["qualifiers"]) == 9
    assert claims[0]["id"].startswith("clm_")
