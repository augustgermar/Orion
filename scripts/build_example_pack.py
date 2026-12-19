"""Regenerate packs/example-author from synthetic, repo-owned text.

All content is invented for this repo (MIT): "Marlowe Quill" is not a real
person. Hashes/ids are computed so the pack passes `orion-pack validate`.
Usage: python scripts/build_example_pack.py   (from repo root)
"""
import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from orion.pack import spans  # noqa: E402
from orion.pack.validate import claim_state_hash  # noqa: E402

OUT = Path("packs/example-author")
if OUT.exists():
    shutil.rmtree(OUT)
(OUT / "chunks").mkdir(parents=True)

SRC = {
    "src_essay2019": dict(title="Why every team retros weekly", date="2019-05-01", date_precision="day", type="essay", loc="synthetic://essay-2019"),
    "src_pod2022": dict(title="Episode 41: Do small teams need retros?", date="2022-03-14", date_precision="day", type="podcast", loc="synthetic://pod-41"),
    "src_int2022": dict(title="Constitution interview", date="2022-06-01", date_precision="day", type="interview", loc="synthetic://interview-1"),
}
CH = {  # key -> (source, text)
    "essay1": ("src_essay2019", "Every team I coach runs a retrospective every single week. No exceptions. The ritual is how a team learns; skip it and you drift."),
    "pod1": ("src_pod2022", "HOST: So should small teams run retros at all or not?\nMARLOWE: I'd say skip them, but only if the team is under five people. Everyone already talks every day, and the ceremony costs more than it returns."),
    "pod2": ("src_pod2022", "MARLOWE: I used to make every team run weekly retrospectives. I don't anymore. When I started coaching I thought the ritual was the point."),
    "pod3": ("src_pod2022", "HOST: Feedback of any kind only works once people feel safe, right?\nMARLOWE: Exactly."),
    "int1": ("src_int2022", "MARLOWE: What people misread about me is that I never say retros are bad. I say a ceremony has to earn its place."),
}
th = {s: spans.sha("transcript:" + s) for s in SRC}
chunks = {}
for k, (s, t) in CH.items():
    cid = spans.chunk_id(s, th[s], 0, len(t))
    chunks[k] = dict(chunk_id=cid, source_id=s, transcript_hash=th[s], span_start=0, span_end=len(t),
                     locator={"essay1": "p.1", "pod1": "00:14:32-00:15:10", "pod2": "00:22:05-00:22:40",
                              "pod3": "00:31:00-00:31:12", "int1": "00:03:10-00:03:25"}[k],
                     speakers=sorted({l.split(":")[0] for l in t.split("\n") if ":" in l[:10]}) or ["MARLOWE"],
                     text=t, redistributable=True)
    (OUT / "chunks" / f"{cid}.json").write_text(json.dumps(chunks[k], indent=2, sort_keys=True) + "\n")


def anchor(k, phrase):
    t = chunks[k]["text"]
    a = t.index(phrase)
    return dict(chunk_id=chunks[k]["chunk_id"], char_start=a, char_end=a + len(phrase), span_hash=spans.span_hash(phrase)), phrase


def ev_m(k, phrase):
    a, ph = anchor(k, phrase)
    c = chunks[k]
    return dict(source_id=c["source_id"], transcript_hash=c["transcript_hash"], chunk_id=c["chunk_id"], locator=c["locator"],
                char_start=a["char_start"], char_end=a["char_end"], span_hash=a["span_hash"], quote_short=ph)


def ev_c(k, phrase, role, speaker):
    return dict(ev_m(k, phrase), role=role, speaker=speaker)


def q_m(k, phrase, kind, text=None):
    a, ph = anchor(k, phrase)
    return dict(text=text or ph, kind=kind, governs="stance", anchor=a)


def mention(i, topic, stance, k, phrase, mode, marker, quals, as_of, source_date_prec="day", role="asserts", note=None, period=None):
    return dict(id=f"men_{i}", generation=1, topic_key=topic, stance_fragment=stance,
                reasoning_fragment=None, qualifiers=quals, modality=dict(mode=mode, marker_text=marker),
                speaker="author", speaker_role=role, speaker_confidence=0.97, overlap_ratio=0.0,
                asserted_as_of=as_of, date_precision=source_date_prec, refers_to_period=period,
                evidence=ev_m(k, phrase), proposed_by="example-fixture (hand-written)", distiller_note=note)


m_a = mention("A00001", "retrospectives", "Every team should run a retrospective every week, no exceptions.", "essay1",
              "Every team I coach runs a retrospective every single week. No exceptions.", "asserted", None, [], "2019-05-01")
m_b1 = mention("B00001", "retrospectives", "Small teams should skip retros.", "pod1",
               "I'd say skip them, but only if the team is under five people.", "hedged", "I'd say",
               [q_m("pod1", "I'd say", "hedge"), q_m("pod1", "only if the team is under five people", "scope")], "2022-03-14")
m_b2 = mention("B00002", "retrospectives", "Small teams skip retros: daily talk already does the job and ceremony costs more than it returns.", "pod1",
               "Everyone already talks every day, and the ceremony costs more than it returns.", "asserted", None,
               [], "2022-03-14")
m_ret = mention("B00003", "retrospectives", "The author used to require weekly retros and no longer does.", "pod2",
                "I used to make every team run weekly retrospectives. I don't anymore.", "retrospective", "I used to", [], "2022-03-14",
                period="when I started coaching", note="Retrospective: context for the change, never auto-supersedes (§5.3).", role="context")
m_c = mention("C00001", "feedback-safety", "Assents that feedback of any kind needs psychological safety first.", "pod3",
              "Exactly.", "assents-to-other", "Exactly", [], "2022-03-14", role="assents")
m_d = mention("D00001", "ceremony", "A ceremony has to earn its place.", "int1",
              "I say a ceremony has to earn its place.", "asserted", None, [], "2022-06-01")
mentions = [m_a, m_b1, m_b2, m_ret, m_c, m_d]
# retrospective mention fix: role must not be 'asserts' with mode 'retrospective'? allowed (only asserted/hedged need asserts)
mid = {m["id"]: m for m in mentions}


def derived(ms, anchor_resolved=True):
    mix = {}
    for m in ms:
        mix[m["modality"]["mode"]] = mix.get(m["modality"]["mode"], 0) + 1
    qs = {frozenset((q["kind"], q["text"].lower()) for q in m["qualifiers"]) for m in ms}
    dates = sorted(m["asserted_as_of"] for m in ms)
    return dict(mention_count=len(ms), source_spread=len({m["evidence"]["source_id"] for m in ms}), recency=dates[-1],
                qualifier_variance=len(qs) > 1, speaker_min_confidence=min(m["speaker_confidence"] for m in ms),
                anchor_resolved=anchor_resolved, modality_mix={k: round(n / len(ms), 4) for k, n in mix.items()}, importance=None)


def claim(cid, topic, typ, stance, reasoning, quals, basis, lifecycle, review, tier, privacy, ms, evidence, rel=(), valid_from=None, valid_to=None, notes=None, lineage_kind="new"):
    d = derived(ms)
    dates = sorted(m["asserted_as_of"] for m in ms)
    return dict(id=cid, topic=topic, type=typ, stance=stance, reasoning=reasoning, qualifiers=quals, basis=basis,
                lifecycle=lifecycle, review=review, tier=tier, privacy=privacy, asserted_as_of=dates[0], date_precision="day",
                valid_from=valid_from, valid_to=valid_to, relations=list(rel), mention_ids=[m["id"] for m in ms],
                mention_count=len(ms), source_spread=d["source_spread"], first_seen=dates[0], last_seen=dates[-1],
                qualifier_variance=d["qualifier_variance"], evidence=evidence,
                fingerprint="fixture:" + cid, lineage=dict(prior_ids=[], match_score=None, match_kind=lineage_kind),
                derived=d, notes=notes)


def cq(text, kind, ms, scope="always"):
    return dict(text=text, kind=kind, governs="stance", mention_ids=[m["id"] for m in ms], scope=scope)


clm_a = claim("clm_A00001", "retrospectives", "position",
              "Every team should run a retrospective every week, no exceptions.",
              "A ritual is how a team learns; skipping it lets the team drift.", [], "documented", "superseded", "adopted", "T1", "public",
              [m_a], [ev_c("essay1", "Every team I coach runs a retrospective every single week. No exceptions.", "asserts", "author")],
              valid_from="2019-05-01", valid_to="2022-03-14", notes="Superseded by clm_B00001; retained for history narration.")
clm_b = claim("clm_B00001", "retrospectives", "position",
              "Small teams should skip formal retrospectives and rely on daily conversation.",
              "Ceremony costs more than it returns when everyone already talks every day.",
              [cq("I'd say", "hedge", [m_b1]), cq("only if the team is under five people", "scope", [m_b1])],
              "documented", "current", "adopted", "T1", "public", [m_b1, m_b2, m_ret],
              [ev_c("pod1", "HOST: So should small teams run retros at all or not?", "context", "host"),
               ev_c("pod1", "I'd say skip them, but only if the team is under five people.", "asserts", "author"),
               ev_c("pod2", "I used to make every team run weekly retrospectives. I don't anymore.", "context", "author")],
              rel=[dict(kind="reversal", target="clm_A00001", scope="retrospective cadence for teams", rationale="Author states in ep.41 that they no longer require weekly retros.", confirmed_by="author")],
              valid_from="2022-03-14", lineage_kind="new")
clm_c = claim("clm_C00001", "feedback-safety", "position",
              "Feedback practices only work once people feel safe.",
              None, [], "inferred", "current", "pending", "T2", "author-only", [m_c],
              [ev_c("pod3", "HOST: Feedback of any kind only works once people feel safe, right?", "context", "host"),
               ev_c("pod3", "Exactly.", "assents", "author")],
              notes="Documented-by-assent: author agreed to the host's proposition.")
clm_d = claim("clm_D00001", "ceremony", "framework",
              "A ceremony has to earn its place; no process is good in itself.", None, [], "author-asserted", "current", "adopted", "T1", "public",
              [m_d], [ev_c("int1", "I say a ceremony has to earn its place.", "asserts", "author")],
              notes="Author-asserted in the constitution interview.")
claims = sorted([clm_a, clm_b, clm_c, clm_d], key=lambda c: c["id"])
mentions.sort(key=lambda m: m["id"])
# the retrospective mention's evidence role per claim is 'context'; mention speaker_role stays 'context' (set above)


def jl(rows):
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows)


(OUT / "mentions.jsonl").write_text(jl(mentions))
(OUT / "claims.jsonl").write_text(jl(claims))

sources = dict(schema_version="0.1", sources=[
    dict(id=s, generation=1, title=v["title"], author="Marlowe Quill (fictional)", date=v["date"], date_precision=v["date_precision"],
         type=v["type"], locator=v["loc"], media_hash=spans.sha("media:" + s),
         rights_basis=dict(kind="author-owned", reference="synthetic text written for this repo (MIT)"),
         speakers=[dict(label="MARLOWE", person="Marlowe Quill", is_author=True)] + ([dict(label="HOST", person="Podcast host", is_author=False)] if s == "src_pod2022" else []),
         ingestion_status="segmented", transcript=dict(pointer=f"chunks/ ({s})", transcript_hash=th[s]), holdout=(s == "src_int2022" and False))
    for s, v in SRC.items()])
(OUT / "sources.yaml").write_text("# Synthetic example sources (invented for this repo). See SPEC-v0.1 §4.7.\n" + yaml.safe_dump(sources, sort_keys=True, allow_unicode=True))

persona = dict(schema_version="0.1", name="Marlowe Quill (fictional coach)", kind="fictional",
               disclosure="I'm an AI persona built from a fictional author's writing. I am not a real person.",
               tone=["plainspoken", "dry humor", "short sentences"],
               behavior=dict(decision_rules=["Ask what the team has already tried before giving advice."],
                             modes=["coach", "explainer"],
                             never_say=["Retros are always a waste of time."],
                             ask_before_acting=["Before recommending dropping any team ritual, ask the team size."]),
               boundaries=dict(out_of_scope=["Medical, legal, or mental-health advice"],
                               crisis_handling="Stop coaching, say this is outside scope, and point to local emergency and crisis resources.",
                               professional_advice_limits=["Management coaching companion, not therapy or HR counsel."]),
               invention_policy="documented-only")
(OUT / "persona.yaml").write_text(yaml.safe_dump(persona, sort_keys=False, allow_unicode=True, width=100))

stmts = [
    ("cs_1", "Small teams can usually skip formal retrospectives when they talk every day.", ["clm_B00001"]),
    ("cs_2", "Ceremony has to earn its place.", ["clm_D00001"]),
]
cmap = {c["id"]: c for c in claims}
(OUT / "constitution.md").write_text(
    "# Constitution — Marlowe Quill (fictional example)\n\nThis is a deliberately tiny example; real constitutions target 3-8k tokens (SPEC-v0.1 §4.3).\n\n"
    + "\n".join(f"- {t}" for _, t, _ in stmts) + "\n")
(OUT / "constitution.map.yaml").write_text(yaml.safe_dump(dict(statements=[
    dict(id=i, text=t, derived_from=d, confirmed_against={c: claim_state_hash(cmap[c]) for c in d}) for i, t, d in stmts]), sort_keys=False))
(OUT / "CHANGELOG.md").write_text("# CHANGELOG\n\n## 0.1.0 (example)\n- Fixture pack for the M0 validator. Synthetic content.\n")
