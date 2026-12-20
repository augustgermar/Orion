from orion.distill.cluster import cluster_mentions, position_timelines
from orion.distill.review import ReviewQueue, ReviewError
import copy, json
import pytest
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


# ---------------------------------------------------------------------------
# Supersession gates, one at a time.  `_edge` builds a two-claim topic whose
# baseline is a *real* auto-supersession (change marker, asserted, month dates,
# confidence 1).  Each gate test first proves the baseline supersedes, then
# flips exactly one input and requires the edge to remain (relation refines) but
# stop superseding.  A gate that regressed would make these tests fail.

OLD, NEW = "Estimate stories", "Estimate stories with ranges"


def _edge(old=None, new=None, *, old_kw=None, new_kw=None, marker=True):
    a = mention(1, "src_a", stance=OLD, date="2020-01", **(old_kw or {}))
    b = mention(2, "src_b", stance=NEW, date="2021-01", **(new_kw or {}))
    b["change_marker"] = marker
    for m, patch in ((a, old), (b, new)):
        m.update(patch or {})
    edges = position_timelines(cluster_mentions([a, b]))[0]["edges"]
    assert len(edges) == 1, edges
    return edges[0]


def _blocked(edge):
    assert edge["relation"] == "refines" and edge["auto_supersede"] is False


def test_gate_baseline_supersedes():
    edge = _edge()
    assert edge["relation"] == "evolution" and edge["auto_supersede"] is True


def test_gate_requires_change_marker():
    _blocked(_edge(marker=False))


def test_gate_hypothetical_alone():
    _blocked(_edge(new_kw={"mode": "hypothetical"}))


def test_gate_quoting_other_alone():
    _blocked(_edge(new_kw={"mode": "quoting-other"}))


def test_gate_retrospective_alone():
    _blocked(_edge(new_kw={"mode": "retrospective"}))


def test_gate_old_side_hypothetical_alone():
    _blocked(_edge(old_kw={"mode": "hypothetical"}))


def test_gate_refers_to_period_alone():
    _blocked(_edge(new={"refers_to_period": "In 2019"}))


def test_gate_mixed_modes_alone():
    # Two mentions of one claim with different (both safe) modes -> mode "mixed".
    a = mention(1, "src_a", stance=OLD, date="2020-01")
    b1 = mention(2, "src_b", stance=NEW, date="2021-01")
    b2 = mention(3, "src_c", stance=NEW, date="2021-01", mode="hedged")
    for m in (b1, b2):
        m["change_marker"] = True
    _blocked(position_timelines(cluster_mentions([a, b1, b2]))[0]["edges"][0])


def test_gate_mixed_refs_alone():
    # One of the claim's mentions is a reference to another period.
    a = mention(1, "src_a", stance=OLD, date="2020-01")
    b1 = mention(2, "src_b", stance=NEW, date="2021-01")
    b2 = mention(3, "src_c", stance=NEW, date="2021-01")
    b2["refers_to_period"] = "In 2019"
    for m in (b1, b2):
        m["change_marker"] = True
    _blocked(position_timelines(cluster_mentions([a, b1, b2]))[0]["edges"][0])


def test_gate_low_confidence_new_side_alone():
    _blocked(_edge(new={"speaker_confidence": .5}))


def test_gate_low_confidence_old_side_alone():
    _blocked(_edge(old={"speaker_confidence": .5}))


@pytest.mark.parametrize("which", ["old", "new", "both"])
def test_gate_year_precision_alone(which):
    old = {"date_precision": "year", "asserted_as_of": "2020"} if which in {"old", "both"} else {}
    new = {"date_precision": "year", "asserted_as_of": "2021"} if which in {"new", "both"} else {}
    _blocked(_edge(old=old, new=new))


def test_gate_equal_date_alone_is_author_held_tie_not_supersession():
    # Different sources, same date: order is unknowable, so author-held tie.
    edge = _edge(old={"asserted_as_of": "2021-01"})
    assert edge["auto_supersede"] is False and edge["relation"] == "refines"
    assert edge["author_hold"] is True and edge["tie"] is True


def test_equal_date_ties_are_deterministic_under_input_order():
    ms = [mention(1, "a", stance=OLD, date="2020-01"), mention(2, "b", stance=NEW, date="2020-01")]
    forward = position_timelines(cluster_mentions(ms))[0]
    backward = position_timelines(cluster_mentions(ms[::-1]))[0]
    assert forward["edges"] == backward["edges"] and len(forward["edges"]) == 1
    edge = forward["edges"][0]
    assert edge["from"] < edge["to"]  # canonical by claim id; direction is not temporal


def test_equal_date_claims_sharing_a_source_are_co_held_without_edge():
    ms = [mention(1, "a", stance=OLD, date="2020-01"), mention(2, "a", stance=NEW, date="2020-01")]
    ms[1]["change_marker"] = True
    assert position_timelines(cluster_mentions(ms))[0]["edges"] == []


def test_change_marker_string_false_is_false():
    edge = _edge(marker="false")
    _blocked(edge)


def test_only_asserted_hedged_month_dated_claims_are_in_scope_of_evolution():
    # Unrelated stances produce no edge at all (continuity is required).
    cs = cluster_mentions([mention(1, "a", stance="Use offices", date="2020-01"),
                           mention(2, "b", stance="Hire slowly", date="2024-01")])
    assert position_timelines(cs)[0]["edges"] == []


# ---------------------------------------------------------------------------
# Adjacency and A -> B -> A.

def test_edges_join_consecutive_dates_only_and_never_skip():
    ms = [mention(1, "a", stance="Plan with planning signals", date="2019-01"),
          mention(2, "b", stance="Plan with delivery signals", date="2020-01"),
          mention(3, "c", stance="Plan with bounded signals", date="2021-01")]
    claims = cluster_mentions(ms)
    by_date = {c["asserted_as_of"]: c["id"] for c in claims}
    edges = position_timelines(claims)[0]["edges"]
    assert {(e["from"], e["to"]) for e in edges} == {
        (by_date["2019-01"], by_date["2020-01"]), (by_date["2020-01"], by_date["2021-01"])}


def test_marker_never_bridges_an_intervening_claim():
    ms = [mention(1, "a", stance="Choose a planning signal", date="2019-01"),
          mention(2, "b", stance="Choose a delivery signal", date="2020-01"),
          mention(3, "c", stance="Choose a planning signal with a bounded window", date="2021-01")]
    ms[-1]["change_marker"] = True
    claims = cluster_mentions(ms)
    by_date = {c["asserted_as_of"]: c["id"] for c in claims}
    edges = position_timelines(claims)[0]["edges"]
    assert not any(e["from"] == by_date["2019-01"] and e["to"] == by_date["2021-01"] for e in edges)
    # the marker still classifies the genuinely adjacent pair
    assert [(e["from"], e["to"], e["relation"]) for e in edges if e["to"] == by_date["2021-01"]] == [
        (by_date["2020-01"], by_date["2021-01"], "evolution")]


def test_verbatim_a_to_b_to_a_is_an_author_hold_returns_to():
    ms = [mention(1, "a", stance="Use remote work", date="2019-01"),
          mention(2, "b", stance="Use offices", date="2021-01"),
          mention(3, "c", stance="Use remote work", date="2023-01")]
    claims = cluster_mentions(ms)
    assert len(claims) == 2
    a = next(c for c in claims if c["stance"] == "Use remote work")
    b = next(c for c in claims if c["stance"] == "Use offices")
    edges = position_timelines(claims)[0]["edges"]
    assert edges == [{"from": b["id"], "to": a["id"], "relation": "returns-to",
                      "auto_supersede": False, "confirmed": False, "author_hold": True}]


def test_verbatim_return_over_a_refinement_is_not_a_return():
    # B refines A, so the later verbatim A is not a departure-and-return.
    ms = [mention(1, "a", stance="Write a design doc for cross team changes", date="2019-01"),
          mention(2, "b", stance="Write a one page design doc for cross team changes", date="2021-01"),
          mention(3, "c", stance="Write a design doc for cross team changes", date="2023-01")]
    edges = position_timelines(cluster_mentions(ms))[0]["edges"]
    assert edges and not any(e["relation"] == "returns-to" or e.get("author_hold") for e in edges)


def test_reworded_return_is_not_detected_verbatim_only_scope_pin():
    # SCOPE PIN: only VERBATIM returns are detected.  A reworded A' after B is
    # NOT a returns-to and gets no author hold; it must never auto-supersede.
    reworded = [mention(1, "a", stance="Use remote work", date="2019-01"),
                mention(2, "b", stance="Use offices", date="2021-01"),
                mention(3, "c", stance="Remote work should be used", date="2023-01")]
    assert position_timelines(cluster_mentions(reworded))[0]["edges"] == []
    shared = [mention(1, "a", stance="Deploy on Fridays freely", date="2019-01"),
              mention(2, "b", stance="Freeze deploys on Fridays strictly", date="2021-01"),
              mention(3, "c", stance="Deploy on Fridays freely always", date="2023-01")]
    edges = position_timelines(cluster_mentions(shared))[0]["edges"]
    assert [e["relation"] for e in edges] == ["refines", "refines"]
    assert not any(e["relation"] == "returns-to" or e.get("author_hold") or e["auto_supersede"] for e in edges)


# ---------------------------------------------------------------------------
# Gold pipeline: gold ids -> clustered claims -> timeline edges.

GOLD_DATES = {"src_m1_talk2019": "2019-01", "src_m1_pod2021": "2021-01", "src_m1_int2023": "2023-01"}


def gold_mentions(patch=None):
    """One mention per gold position, using the gold position id as mention id."""
    out = []
    for source, when in GOLD_DATES.items():
        gold = json.loads((CORPUS / "gold" / f"{source}.gold.json").read_text())
        for p in gold["positions"]:
            m = mention(0, source, stance=p["stance_fragment"], date=when, mode=p["modality"]["mode"])
            m.update(id=p["id"], topic_key=p["topic_key"], qualifiers=p["qualifiers"],
                     refers_to_period=p.get("refers_to_period"), change_marker=p.get("change_marker", False),
                     speaker_role=p["speaker_role"])
            if patch:
                patch(m)
            out.append(m)
    return out


def run_gold(patch=None):
    claims = cluster_mentions(gold_mentions(patch))
    claim_of = {mid: c["id"] for c in claims for mid in c["mention_ids"]}
    return claims, {t["topic"]: t for t in position_timelines(claims)}, claim_of


def assert_gold(timelines, claim_of):
    gold = json.loads((CORPUS / "gold" / "timelines.gold.json").read_text())["timelines"]
    by_topic = {g["topic_key"]: g for g in gold}
    autos = []
    for topic, tl in timelines.items():
        autos += [(e["from"], e["to"]) for e in tl["edges"] if e["auto_supersede"]]
        assert all(e["relation"] == "evolution" for e in tl["edges"] if e["auto_supersede"])
        assert all(e["relation"] != "evolution" or e["auto_supersede"] for e in tl["edges"])
    # evolution is the only auto-superseding edge, and it is p21-est -> i23-ranges
    assert autos == [(claim_of["p21-est"], claim_of["i23-ranges"])]
    est = timelines["estimation"]["edges"]
    [evo] = [e for e in est if e["from"] == claim_of["p21-est"] and e["to"] == claim_of["i23-ranges"]]
    assert evo["relation"] == "evolution" and evo["auto_supersede"] is True
    [ref] = [e for e in est if e["from"] == claim_of["t19-est"] and e["to"] == claim_of["p21-est"]]
    assert ref["relation"] == "refines" and ref["auto_supersede"] is False
    # every gold step maps to a real edge (either direction: a cluster spanning
    # two dates sits at its latest date) with the gold relation
    for topic, g in by_topic.items():
        for prev, nxt in zip(g["ordered"], g["ordered"][1:]):
            a, b = claim_of[prev["gold_id"]], claim_of[nxt["gold_id"]]
            expected = "refines" if nxt["relation_to_prev"] in {"refines", "same"} else nxt["relation_to_prev"]
            if a == b:
                assert nxt["relation_to_prev"] == "same"
                continue
            joining = [e for e in timelines[topic]["edges"] if {e["from"], e["to"]} == {a, b}]
            assert joining and all(e["relation"] == expected for e in joining), (topic, prev, nxt, joining)
    for topic in ("design-docs", "on-call"):
        for e in timelines[topic]["edges"]:
            assert e["relation"] == "refines" and not e["auto_supersede"] and not e.get("author_hold"), (topic, e)


def test_gold_pipeline_edges_match_gold_timelines():
    claims, timelines, claim_of = run_gold()
    assert {"t19-est", "p21-est", "i23-ranges", "t19-doc", "i23-doc", "p21-doc", "t19-oncall", "i23-oncall"} <= set(claim_of)
    assert "p21-assent" not in claim_of and "t19-joke" not in claim_of  # non-author roles never become claims
    assert claim_of["t19-doc"] == claim_of["i23-doc"]  # verbatim repeat merges
    assert_gold(timelines, claim_of)


def _mutations():
    def drop_edges(tl):
        for t in tl.values(): t["edges"] = []
    def drop_evolution(tl):
        tl["estimation"]["edges"] = [e for e in tl["estimation"]["edges"] if not e["auto_supersede"]]
    def all_returns(tl):
        for t in tl.values():
            for e in t["edges"]: e.update(relation="returns-to", author_hold=True, auto_supersede=False)
    def all_evolution(tl):
        for t in tl.values():
            for e in t["edges"]: e.update(relation="evolution", auto_supersede=True)
    def hold_on_design_docs(tl):
        tl["design-docs"]["edges"][0].update(author_hold=True)
    def second_supersede(tl):
        [e for e in tl["estimation"]["edges"] if not e["auto_supersede"]][0].update(relation="evolution", auto_supersede=True)
    def relabel_refines(tl):
        [e for e in tl["estimation"]["edges"] if e["relation"] == "evolution"][0].update(relation="refines")
    return [drop_edges, drop_evolution, all_returns, all_evolution, hold_on_design_docs, second_supersede, relabel_refines]


@pytest.mark.parametrize("mutate", _mutations(), ids=lambda f: f.__name__)
def test_gold_assertions_fail_when_output_edges_are_mutated(mutate):
    _, timelines, claim_of = run_gold()
    mutate(timelines)
    with pytest.raises(AssertionError):
        assert_gold(timelines, claim_of)


@pytest.mark.parametrize("gold_id,flag", [("p21-est", True), ("i23-ranges", False), ("t19-doc", True)])
def test_gold_assertions_fail_when_input_change_markers_are_mutated(gold_id, flag):
    # Changing extraction metadata changes real pipeline output and breaks the gold check.
    def patch(m):
        if m["id"] == gold_id:
            m["change_marker"] = flag
    _, timelines, claim_of = run_gold(patch)
    with pytest.raises(AssertionError):
        assert_gold(timelines, claim_of)


def test_gold_evolution_needs_marker_not_vocabulary():
    # Remove every marker: no mention vocabulary can supply the evolution edge.
    def patch(m):
        m["change_marker"] = False
    _, timelines, _ = run_gold(patch)
    assert not any(e["auto_supersede"] or e["relation"] == "evolution" for t in timelines.values() for e in t["edges"])


# ---------------------------------------------------------------------------
# Fingerprints and CLI.

def _fingerprint_fixture():
    a = mention(1, "a", stance="Estimate stories", date="2020-01", qualifier="for small teams")
    b = mention(2, "b", stance="Estimate stories with ranges", date="2021-01", qualifier="when work crosses teams")
    b["reasoning_fragment"] = "Ranges show uncertainty"
    return cluster_mentions([a, b])


def _confirmed(claims, tmp_path):
    cache = tmp_path / "t.jsonl"
    ReviewQueue(claims).confirm_timeline(position_timelines(claims)[0], cache_path=cache)
    return ReviewQueue.confirmed_fingerprints(cache)


def test_unedited_claims_keep_their_confirmation(tmp_path):
    claims = _fingerprint_fixture()
    assert position_timelines(claims, _confirmed(claims, tmp_path))[0]["confirmed"] is True


def test_qualifier_edit_invalidates_confirmation(tmp_path):
    claims = _fingerprint_fixture(); confirmed = _confirmed(claims, tmp_path)
    claims[1]["qualifiers"][0]["text"] = "never"
    assert position_timelines(claims, confirmed)[0]["confirmed"] is False


def test_reasoning_edit_invalidates_confirmation(tmp_path):
    claims = _fingerprint_fixture(); confirmed = _confirmed(claims, tmp_path)
    claims[1]["reasoning"] = "Because I said so"
    assert position_timelines(claims, confirmed)[0]["confirmed"] is False


def test_stance_edit_invalidates_confirmation(tmp_path):
    claims = _fingerprint_fixture(); confirmed = _confirmed(claims, tmp_path)
    claims[1]["stance"] = "Do not estimate"
    assert position_timelines(claims, confirmed)[0]["confirmed"] is False


def _cli_fixture(tmp_path):
    claims = cluster_mentions([mention(1, "a", stance="Estimate work", date="2020-01"),
                               mention(2, "b", stance="Estimate work in ranges", date="2021-01")])
    claims_path = tmp_path / "claims.jsonl"
    claims_path.write_text("\n".join(json.dumps(c) for c in claims) + "\n")
    timeline = position_timelines(claims)[0]
    timeline_path = tmp_path / "timeline.json"; timeline_path.write_text(json.dumps(timeline))
    return claims, claims_path, timeline, timeline_path


def _confirm_args(timeline_path, claims_path, cache, *extra):
    return ["confirm-timeline", str(timeline_path), "--claims", str(claims_path), "--cache", str(cache), *extra]


def test_confirm_timeline_cli_author_success(tmp_path, capsys):
    _, claims_path, timeline, timeline_path = _cli_fixture(tmp_path)
    cache = tmp_path / "cache" / "timelines.jsonl"
    assert pack_main(_confirm_args(timeline_path, claims_path, cache)) == 0
    [record] = [json.loads(x) for x in cache.read_text().splitlines()]
    assert record["fingerprint"] == timeline["fingerprint"] and record["confirmed"] and record["confirmed_by"] == "author"
    assert json.loads(capsys.readouterr().out)["fingerprint"] == timeline["fingerprint"]
    assert timeline["fingerprint"] in ReviewQueue.confirmed_fingerprints(cache)


def test_confirm_timeline_cli_fingerprint_mismatch(tmp_path, capsys):
    claims, claims_path, _, timeline_path = _cli_fixture(tmp_path)
    claims[1]["stance"] = "Estimate work in buckets"  # claims drifted after the timeline was shown
    claims_path.write_text("\n".join(json.dumps(c) for c in claims) + "\n")
    cache = tmp_path / "cache"
    assert pack_main(_confirm_args(timeline_path, claims_path, cache)) == 2
    assert "timeline fingerprint does not match current claims" in capsys.readouterr().err
    assert not cache.exists()


def test_confirm_timeline_cli_editor_is_refused(tmp_path, capsys):
    _, claims_path, _, timeline_path = _cli_fixture(tmp_path)
    cache = tmp_path / "cache"
    assert pack_main(_confirm_args(timeline_path, claims_path, cache, "--role", "editor")) == 2
    assert "only author confirms timelines" in capsys.readouterr().err
    assert not cache.exists()


def test_confirm_timeline_cli_malformed_claims(tmp_path, capsys):
    _, _, _, timeline_path = _cli_fixture(tmp_path)
    bad = tmp_path / "bad.jsonl"; bad.write_text('{"x": 1}\n')
    cache = tmp_path / "cache"
    assert pack_main(_confirm_args(timeline_path, bad, cache)) == 2
    assert "error:" in capsys.readouterr().err and not cache.exists()


def _review_fixture(tmp_path):
    claims = cluster_mentions([mention(1, "a", stance="Estimate work", date="2020-01")])
    path = tmp_path / "claims.jsonl"; path.write_text(json.dumps(claims[0]) + "\n")
    return claims[0], path


def test_review_cli_adopt_persists_claim_events_and_report(tmp_path, capsys):
    claim, path = _review_fixture(tmp_path); events = tmp_path / "events.jsonl"
    rc = pack_main(["review", str(path), claim["id"], "adopt", "--events", str(events), "--dwell-seconds", "7", "--evidence-expanded"])
    assert rc == 0
    assert json.loads(path.read_text())["review"] == "adopted"
    [event] = [json.loads(x) for x in events.read_text().splitlines()]
    assert (event["action"], event["actor"], event["tier"], event["dwell_seconds"], event["evidence_expanded"]) == ("adopt", "author", "T2", 7, True)
    report = json.loads(capsys.readouterr().out)
    assert report["decisions"] == 1 and report["evidence_expansion_rate"] == 1 and report["seconds_per_decision"] == 7


def test_review_cli_edit_keeps_prior_version(tmp_path):
    claim, path = _review_fixture(tmp_path); events = tmp_path / "events.jsonl"
    rc = pack_main(["review", str(path), claim["id"], "edit", "--events", str(events), "--edit-json", '{"stance": "Estimate in ranges"}'])
    assert rc == 0
    saved = json.loads(path.read_text())
    assert saved["stance"] == "Estimate in ranges" and saved["review"] == "edited-pending-confirm" and saved["basis"] == "author-asserted"
    [event] = [json.loads(x) for x in events.read_text().splitlines()]
    assert event["prior_version"]["stance"] == "Estimate work"


def test_review_cli_editor_cannot_adopt_position(tmp_path, capsys):
    claim, path = _review_fixture(tmp_path); events = tmp_path / "events.jsonl"; before = path.read_text()
    assert pack_main(["review", str(path), claim["id"], "adopt", "--role", "editor", "--events", str(events)]) == 2
    assert "editor cannot adopt" in capsys.readouterr().err
    assert path.read_text() == before and not events.exists()


def test_review_cli_unknown_claim_and_edit_without_payload(tmp_path, capsys):
    claim, path = _review_fixture(tmp_path)
    assert pack_main(["review", str(path), "clm_missing", "reject"]) == 2
    assert pack_main(["review", str(path), claim["id"], "edit"]) == 2
    assert capsys.readouterr().err.count("error:") == 2


# ---------------------------------------------------------------------------
# Canaries over >= 20 real claims.

def _many_claims(n):
    return cluster_mentions([
        dict(mention(i, f"src_{i % 5}", stance=f"Position number {i} about subject {i}", date="2021-01",
                     qualifier=("when it applies" if i % 2 else None)), topic_key=f"topic-{i}")
        for i in range(n)])


def test_canaries_are_generated_within_three_to_five_percent():
    claims = _many_claims(100); q = ReviewQueue(claims, seed=3)
    assert 3 <= len(q.canaries) <= 5 and q.report()["canary_count"] == len(q.canaries)
    assert len(_many_claims(25)) == 25 and len(ReviewQueue(_many_claims(25), seed=1).canaries) == 1
    assert [c["id"] for c in q.canaries] == [c["id"] for c in ReviewQueue(claims, seed=3).canaries]  # deterministic


def test_canaries_are_perturbed_copies_of_real_claims_covering_each_kind():
    claims = _many_claims(100); real = {c["id"]: c for c in claims}
    canaries = ReviewQueue(claims, seed=3).canaries
    assert {c["canary_kind"] for c in canaries} == {"reversed-qualifier", "misattributed", "superseded-as-current"}
    for c in canaries:
        src = real[c["id"].removeprefix("canary_")]
        assert c["id"] not in real and c["canary_expected"] == "reject" and c["stance"] == src["stance"]
        if c["canary_kind"] == "reversed-qualifier": assert c["qualifiers"] != src["qualifiers"]
        if c["canary_kind"] == "misattributed": assert all(e["speaker"] == "interviewer" for e in c["evidence"]) and src["evidence"][0]["speaker"] == "author"
        if c["canary_kind"] == "superseded-as-current": assert c["valid_to"] == "1999-01" and src["valid_to"] is None and c["lifecycle"] == "current"


def test_canary_caught_and_missed_drive_catch_rate_and_slow_down(tmp_path):
    claims = _many_claims(100); q = ReviewQueue(claims, seed=3)
    assert q.report()["canary_catch_rate"] is None and q.report()["slow_down_prompt"] is False  # nothing decided yet
    first, second = q.canaries[0], q.canaries[1]
    q.decide(first["id"], "reject")
    assert q.report()["canary_catch_rate"] == 1 and q.report()["slow_down_prompt"] is False
    q.decide(second["id"], "adopt")  # rubber-stamped canary
    report = q.report()
    assert report["canary_decisions"] == 2 and report["canary_catch_rate"] == .5 and report["slow_down_prompt"] is True
    assert [e["caught"] for e in q.canary_events] == [True, False]
    path = tmp_path / "events.jsonl"; q.write_events(path)
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    assert [r["canary"] for r in rows] == [True, True] and rows[1]["caught"] is False


def test_canaries_never_mutate_or_enter_claims():
    claims = _many_claims(100); before = copy.deepcopy(claims)
    q = ReviewQueue(claims, seed=3)
    for c in q.canaries: q.decide(c["id"], "reject")
    assert claims == before and q.claims == before
    assert not any(c["id"].startswith("canary_") for c in q.claims)
    assert q.report()["decisions"] == 0 and q.report()["claims_remaining"] == 100  # canary decisions are not claim decisions
    assert all(c["review"] == "pending" for c in claims)


def test_tiny_queue_has_no_canaries_and_no_fake_catch_rate():
    q = ReviewQueue(_many_claims(19), seed=1)
    assert q.canaries == [] and q.report()["canary_count"] == 0 and q.report()["canary_catch_rate"] is None
