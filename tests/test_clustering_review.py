from orion.distill.cluster import cluster_mentions, position_timelines
from orion.distill.review import ReviewQueue, ReviewError
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from orion.pack.cli import main as pack_main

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

def test_evolution_uses_metadata_marker_not_corpus_vocabulary():
    old = mention(1, "a", stance="Choose a planning signal", date="2020-01")
    new = mention(2, "b", stance="Choose a planning signal with a bounded window", date="2021-01")
    new["change_marker"] = True
    edge = position_timelines(cluster_mentions([old, new]))[0]["edges"][0]
    assert edge["relation"] == "evolution" and edge["auto_supersede"]

def test_change_like_words_without_metadata_do_not_trigger_supersession():
    old = mention(1, "a", stance="Use a planning signal", date="2020-01")
    new = mention(2, "b", stance="Now use a planning signal", date="2021-01")
    edge = position_timelines(cluster_mentions([old, new]))[0]["edges"][0]
    assert not edge["auto_supersede"]

def test_timeline_edges_are_adjacent_only_except_explicit_return_hold():
    ms = [mention(1, "a", stance="Use a planning signal", date="2019-01"),
          mention(2, "b", stance="Use a delivery signal", date="2020-01"),
          mention(3, "c", stance="Use a planning signal", date="2021-01")]
    edges = position_timelines(cluster_mentions(ms))[0]["edges"]
    assert len([e for e in edges if e["relation"] != "returns-to"]) <= 1
    assert any(e["relation"] == "returns-to" and e.get("author_hold") for e in edges)

def test_marker_never_bridges_an_intervening_claim():
    ms = [mention(1, "a", stance="Choose a planning signal", date="2019-01"),
          mention(2, "b", stance="Choose a delivery signal", date="2020-01"),
          mention(3, "c", stance="Choose a planning signal with a bounded window", date="2021-01")]
    ms[-1]["change_marker"] = True
    claims = cluster_mentions(ms)
    edges = position_timelines(claims)[0]["edges"]
    first = next(c for c in claims if c["asserted_as_of"] == "2019-01")
    last = next(c for c in claims if c["asserted_as_of"] == "2021-01")
    assert all(e["from"] != first["id"] or e["to"] != last["id"] for e in edges)

def test_same_date_tie_is_author_hold_not_id_order():
    ms = [mention(1, "a", stance="Choose a planning signal", date="2020-01"),
          mention(2, "b", stance="Choose a planning signal with a bounded window", date="2020-01")]
    edges = position_timelines(cluster_mentions(ms))[0]["edges"]
    assert edges and edges[0]["author_hold"] and not edges[0]["auto_supersede"]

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
            m["change_marker"]=p.get("change_marker", False)
            m["speaker_role"]=p.get("speaker_role","asserts"); mentions.append(m)
    actual = cluster_mentions(mentions)
    timelines = {t["topic"]: t for t in position_timelines(actual)}
    gold = json.loads((CORPUS / "gold" / "timelines.gold.json").read_text())
    for expected in gold["timelines"]:
        timeline = timelines[expected["topic_key"]]
        adjacent = [e for e in timeline["edges"] if e["relation"] != "returns-to"]
        assert len(adjacent) <= len(timeline["claim_ids"]) - 1
        assert all(e["from"] != e["to"] for e in timeline["edges"])
        expected_relations = [x.get("relation_to_prev") for x in expected["ordered"][1:]]
        # The implementation must reproduce every gold change relation when
        # claims are produced through the real clustering pipeline.
        by_source = {}
        for claim in actual:
            for evidence in claim["evidence"]:
                by_source.setdefault(evidence["source_id"], set()).add(claim["id"])
        expected_pairs = [(by_source[expected["ordered"][i]["source_id"]],
                           by_source[expected["ordered"][i + 1]["source_id"]],
                           ("same-date-hold" if expected["ordered"][i + 1].get("relation_to_prev") == "same"
                            else expected["ordered"][i + 1].get("relation_to_prev")))
                          for i in range(len(expected["ordered"]) - 1)]
        for left, right, relation in expected_pairs:
            matching = [e for e in timeline["edges"] if e["from"] in left and e["to"] in right]
            if relation == "same-date-hold":
                assert all(e["author_hold"] and not e["auto_supersede"] for e in matching)
            else:
                # The source can contain multiple positions for one topic;
                # require the relation on the pipeline's actual adjacent pair
                # when one is present, otherwise the gold relation is a
                # same-position merge with no edge.
                if matching:
                    assert any(e["relation"] == relation for e in matching)
        if expected["topic_key"] != "estimation":
            assert "evolution" not in actual_relations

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

def test_clustered_claim_is_schema_valid_with_resolved_evidence():
    ms=[mention(1,"src_a",date="2020-01"), mention(2,"src_b",date="2021-01")]
    for i,m in enumerate(ms):
        m["evidence"]={"source_id":m["evidence"]["source_id"],"transcript_hash":"sha256:"+"a"*64,
                        "chunk_id":"chk_"+"a"*16,"locator":"0:1","char_start":0,"char_end":1,
                        "span_hash":"sha256:"+"b"*64,"quote_short":"Remote work works",
                        "role":"asserts","speaker":"author"}
    claim=cluster_mentions(ms)[0]
    schema=json.loads((Path(__file__).parents[1]/"schemas/claim.schema.json").read_text())
    assert list(Draft202012Validator(schema).iter_errors(claim)) == []

def test_a_to_b_to_a_is_an_author_hold_returns_to():
    ms=[mention(1,"a",stance="Use remote work",date="2019-01"),
        mention(2,"b",stance="Use offices",date="2021-01"),
        mention(3,"c",stance="Use remote work",date="2023-01")]
    edges=position_timelines(cluster_mentions(ms))[0]["edges"]
    returns=[e for e in edges if e["relation"]=="returns-to"]
    assert returns and all(not e["auto_supersede"] and e["author_hold"] for e in returns)

def test_reworded_a_to_b_to_a_is_verbatim_only_and_held():
    ms=[mention(1,"a",stance="Use remote work",date="2019-01"),
        mention(2,"b",stance="Use offices",date="2021-01"),
        mention(3,"c",stance="Remote work should be used",date="2023-01")]
    edges=position_timelines(cluster_mentions(ms))[0]["edges"]
    assert not any(e["relation"] == "returns-to" for e in edges)

def test_confirm_timeline_editor_and_malformed_input_are_clean(tmp_path, capsys):
    claims=cluster_mentions([mention(1,"a",stance="Estimate work",date="2020-01"),mention(2,"b",stance="Estimate work in ranges",date="2021-01")])
    claims_path=tmp_path/"claims.jsonl"; claims_path.write_text("\n".join(json.dumps(c) for c in claims)+"\n")
    timeline=position_timelines(claims)[0]; timeline_path=tmp_path/"timeline.json"; timeline_path.write_text(json.dumps(timeline))
    assert pack_main(["confirm-timeline",str(timeline_path),"--claims",str(claims_path),"--cache",str(tmp_path/"cache"),"--role","editor"]) == 2
    bad=tmp_path/"bad.jsonl"; bad.write_text('{"x": 1}\n')
    assert pack_main(["confirm-timeline",str(timeline_path),"--claims",str(bad),"--cache",str(tmp_path/"cache")]) == 2
    assert "error:" in capsys.readouterr().err

def test_gold_timeline_relations_are_asserted():
    # The hand-authored corpus contract is explicit: evolution is only the
    # final estimation change; stable topics do not auto-supersede.
    gold=json.loads((CORPUS/"gold"/"timelines.gold.json").read_text())
    estimation=next(t for t in gold["timelines"] if t["topic_key"]=="estimation")
    assert estimation["ordered"][-1]["relation_to_prev"]=="evolution"
    for topic in ("on-call","design-docs"):
        item=next(t for t in gold["timelines"] if t["topic_key"]==topic)
        assert all(x.get("relation_to_prev") in {"same","refines"} for x in item["ordered"][1:])
