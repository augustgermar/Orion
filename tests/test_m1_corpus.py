"""The shared M1 corpus (corpus/m1) must be self-consistent: issue #10 builds on it."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from orion.ingest import anchors, manifest, transcript

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "corpus" / "m1"
SETS = {
    "real": (CORPUS / "sources.yaml", CORPUS / "transcripts", CORPUS / "gold"),
    "stress": (CORPUS / "stress" / "sources.yaml", CORPUS / "stress" / "transcripts", CORPUS / "stress" / "gold"),
}


def _sources(which):
    return manifest.load_manifest(SETS[which][0])["sources"]


def test_corpus_shape():
    assert len(_sources("real")) == 3
    assert len(_sources("stress")) == 10
    assert not (CORPUS / "stress" / "sources.yaml").read_text().count("holdout: true")


def test_generated_files_are_current():
    r = subprocess.run([sys.executable, str(REPO / "scripts" / "build_m1_corpus.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("which", ["real", "stress"])
def test_manifest_pins_and_rights(which):
    for e in _sources(which):
        manifest.check_rights(e)
        raw = (SETS[which][1] / f"{e['id']}.txt").read_bytes()
        t = transcript.build_transcript(raw, e)
        assert t.media_hash == e["media_hash"]
        assert t.transcript_hash == e["transcript"]["transcript_hash"]


@pytest.mark.parametrize("which", ["real", "stress"])
def test_gold_anchors_resolve_uniquely_in_transcripts(which):
    for e in _sources(which):
        text = transcript.canonicalize((SETS[which][1] / f"{e['id']}.txt").read_text())
        gold = json.loads((SETS[which][2] / f"{e['id']}.gold.json").read_text())
        assert gold["source_id"] == e["id"] and gold["positions"]
        for p in gold["positions"]:
            r = anchors.resolve(text, p["start_snippet"], p["end_snippet"])
            assert r.ok, (e["id"], p["id"], r.reason)
            for q in p["qualifiers"]:
                rq = anchors.resolve(text, q["start_snippet"], q["end_snippet"])
                assert rq.ok, (e["id"], p["id"], q["text"], rq.reason)
        for n in gold["non_positions"]:
            assert anchors.resolve(text, n["start_snippet"], n["end_snippet"]).ok, (e["id"], n)


def test_one_gold_position_change_and_timelines_reference_real_ids():
    tl = json.loads((CORPUS / "gold" / "timelines.gold.json").read_text())["timelines"]
    ids = {}
    for e in _sources("real"):
        for p in json.loads((CORPUS / "gold" / f"{e['id']}.gold.json").read_text())["positions"]:
            ids[p["id"]] = e["id"]
    rels = set()
    for t in tl:
        for o in t["ordered"]:
            assert ids[o["gold_id"]] == o["source_id"]
            rels.add(o.get("relation_to_prev"))
    assert "evolution" in rels  # the position change
    assert any(p.get("change_marker") for e in _sources("real")
               for p in json.loads((CORPUS / "gold" / f"{e['id']}.gold.json").read_text())["positions"])


def test_stress_is_marked_synthetic_and_repeats_one_idea():
    v = json.loads((CORPUS / "stress" / "variants.json").read_text())
    assert len(v["variants"]) == 10
    quals = {q["text"] for x in v["variants"] for q in x["qualifiers"]}
    assert len(quals) >= 9
    assert "NEVER evidence" in (CORPUS / "stress" / "sources.yaml").read_text()
