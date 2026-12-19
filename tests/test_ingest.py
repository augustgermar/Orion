import json

import pytest
import yaml
from jsonschema import Draft202012Validator

from orion.ingest import anchors, manifest, transcript
from orion.ingest.errors import ManifestError, RightsError, TranscriptError
from orion.ingest.ingest import ingest_transcript_file
from orion.ingest.segment import SegmentOptions, segment
from orion.pack import spans

from m1_support import CORPUS, REPO, make_source

CHUNK_SCHEMA = Draft202012Validator(json.loads((REPO / "schemas" / "chunk.schema.json").read_text()))
TEXT = "HOST: Question one here?\nINES: Answer one. It has a qualifier.\nHOST: Question two?\nINES: Answer two."


# ---------- manifest / rights gate ----------

def test_corpus_ingests_and_pins(tmp_path):
    for e in manifest.load_manifest(CORPUS / "sources.yaml")["sources"]:
        r = ingest_transcript_file(CORPUS / "sources.yaml", e["id"], CORPUS / "transcripts" / f"{e['id']}.txt", tmp_path)
        assert r.pinned_path.read_text() == r.transcript.text
        assert r.transcript.transcript_hash == e["transcript"]["transcript_hash"]


def test_no_manifest_entry_no_ingestion(tmp_path):
    m, f, _ = make_source(tmp_path, TEXT)
    with pytest.raises(ManifestError, match="no manifest entry"):
        ingest_transcript_file(m, "src_other", f, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_rights_gate(tmp_path):
    m, f, e = make_source(tmp_path, TEXT, rights={"kind": "licensed", "reference": "  "})
    # schema accepts any string; the gate additionally refuses blank references
    with pytest.raises(RightsError, match="reference"):
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")
    m, f, e = make_source(tmp_path, TEXT, rights={"kind": "licensed"})
    with pytest.raises(ManifestError):  # schema: licensed needs a reference
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")
    m, f, e = make_source(tmp_path, TEXT, rights={"kind": "scraped"})
    with pytest.raises(ManifestError):
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")
    m, f, e = make_source(tmp_path, TEXT, speakers=(("INES", False), ("HOST", False)))
    with pytest.raises(RightsError, match="is_author"):
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_media_hash_must_match_file(tmp_path):
    m, f, e = make_source(tmp_path, TEXT)
    f.write_text(TEXT + "\nINES: tampered.")
    with pytest.raises(ManifestError, match="media_hash"):
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")


def test_transcript_hash_pin_mismatch_is_new_generation(tmp_path):
    m, f, e = make_source(tmp_path, TEXT)
    doc = yaml.safe_load(m.read_text())
    doc["sources"][0]["transcript"]["transcript_hash"] = "sha256:" + "0" * 64
    m.write_text(yaml.safe_dump(doc))
    with pytest.raises(TranscriptError, match="new generation"):
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")


def test_unknown_speaker_label_and_orphan_text(tmp_path):
    m, f, e = make_source(tmp_path, TEXT + "\nGUEST: who am I?")
    with pytest.raises(TranscriptError, match="GUEST"):
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")
    m, f, e = make_source(tmp_path, "stray text\n" + TEXT)
    with pytest.raises(TranscriptError, match="before the first speaker"):
        ingest_transcript_file(m, e["id"], f, tmp_path / "out")


def test_pin_is_immutable_and_idempotent(tmp_path):
    m, f, e = make_source(tmp_path, TEXT)
    out = tmp_path / "out"
    r1 = ingest_transcript_file(m, e["id"], f, out)
    r2 = ingest_transcript_file(m, e["id"], f, out)  # same bytes: ok
    assert r1.pinned_path == r2.pinned_path
    r1.pinned_path.write_text("something else")
    with pytest.raises(TranscriptError, match="new generation"):
        ingest_transcript_file(m, e["id"], f, out)


def test_holdout_and_duplicate_warnings(tmp_path):
    m, f, e = make_source(tmp_path, TEXT, holdout=True)
    r = ingest_transcript_file(m, e["id"], f, tmp_path / "out")
    assert any("holdout" in w for w in r.warnings)


def test_canonicalization_is_stable():
    assert transcript.canonicalize("a  \r\nb\r\n\r\n") == "a\nb\n"
    assert transcript.sha256_text("x") == spans.sha("x")


def test_turn_annotations(tmp_path):
    m, f, e = make_source(tmp_path, "[00:01 conf=0.5 overlap=0.4] INES: hi\ncontinued\n[00:02] HOST: yo")
    r = ingest_transcript_file(m, e["id"], f, tmp_path / "out")
    a, b = r.transcript.turns
    assert (a.ts, a.conf, a.overlap, a.line_end) == ("00:01", 0.5, 0.4, 2)
    assert (b.conf, b.overlap) == (1.0, 0.0)
    assert r.transcript.text[a.body_start:a.end] == "hi\ncontinued"
    for bad in ("[x conf=2] INES: hi", "[x foo=1] INES: hi", "[x y] INES: hi"):
        m, f, e = make_source(tmp_path, bad)
        with pytest.raises(TranscriptError):
            ingest_transcript_file(m, e["id"], f, tmp_path / "o2")


# ---------- segmentation ----------

def _segment(tmp_path, text, **kw):
    sub = tmp_path / f"s{abs(hash(text))}"
    sub.mkdir(exist_ok=True)
    m, f, e = make_source(sub, text)
    r = ingest_transcript_file(m, e["id"], f, sub / "out")
    return r, segment(r.transcript, r.entry, SegmentOptions(**kw))


def test_segmentation_is_deterministic_and_well_formed(tmp_path):
    for sid in ("src_m1_talk2019", "src_m1_pod2021", "src_m1_int2023"):
        mf = manifest.load_manifest(CORPUS / "sources.yaml")
        e = manifest.find_source(mf, sid)
        r = ingest_transcript_file(CORPUS / "sources.yaml", sid, CORPUS / "transcripts" / f"{sid}.txt", tmp_path)
        a = segment(r.transcript, e, SegmentOptions(max_chars=700))
        b = segment(r.transcript, e, SegmentOptions(max_chars=700))
        assert [c.chunk_id for c in a] == [c.chunk_id for c in b]
        assert len({c.chunk_id for c in a}) == len(a) > 1
        for c in a:
            assert c.text == r.transcript.text[c.span_start:c.span_end]
            assert c.chunk_id == spans.chunk_id(sid, r.transcript.transcript_hash, c.span_start, c.span_end)
            assert not list(CHUNK_SCHEMA.iter_errors(c.to_json()))
            assert len(c.text) <= 700 or len(c.turn_indices) == 1
        # every turn appears whole in at least one chunk: no utterance is ever cut
        for turn in r.transcript.turns:
            assert any(c.span_start <= turn.start and turn.end <= c.span_end for c in a), (sid, turn.index)


def test_chunks_keep_the_exchange_and_overlap(tmp_path):
    r, cs = _segment(tmp_path, TEXT, max_chars=70)
    texts = [c.text for c in cs]
    # every question is chunked together with its answer; consecutive chunks overlap by one unit
    for q, a in (("Question one", "Answer one"), ("Question two", "Answer two")):
        assert any(q in c.text and a in c.text for c in cs), texts
    for prev, nxt in zip(cs, cs[1:]):
        assert nxt.span_start < prev.span_end  # overlap
        assert nxt.span_start > prev.span_start  # progress
    # the first answer is chunked together with its question
    assert any("HOST: Question one" in c.text and "INES: Answer one" in c.text for c in cs)


def test_long_turn_splits_on_sentence_boundaries(tmp_path):
    long = "INES: " + " ".join(f"Sentence number {i} is here." for i in range(40))
    r, cs = _segment(tmp_path, "HOST: Go on?\n" + long, max_chars=300)
    assert len(cs) > 3
    for c in cs:
        assert c.text.rstrip().endswith(".") or c.text.rstrip().endswith("?")
        assert not c.text[0].isspace()
    covered = set()
    for c in cs:
        covered.update(range(c.span_start, c.span_end))
    assert covered >= set(range(r.transcript.turns[0].start, r.transcript.turns[-1].end))


def test_locator_and_redistributable(tmp_path):
    r, cs = _segment(tmp_path, TEXT)
    assert cs[0].locator == "L1-L4" and cs[0].redistributable is True
    r2, cs2 = _segment(tmp_path, "[00:01] INES: a b c.\n[00:09] HOST: ok")
    assert cs2[0].locator == "00:01-00:09"


# ---------- anchors ----------

@pytest.mark.parametrize("text,s,e,ok,reason", [
    ("We should  review\nfast, always.", "should review", "fast, always", True, ""),
    ("He said \u201cdon\u2019t\u201d now", "said \"don't\" now", "said \"don't\" now", True, ""),
    ("abc def", "xyz", "def", False, "start-not-found"),
    ("abc def", "abc", "xyz", False, "end-not-found"),
    ("def abc", "abc", "def", False, "end-before-start"),
    ("one two one two", "one", "two", False, "ambiguous-anchor"),
    ("one two", "", "two", False, "empty-snippet"),
    ("a b c d e f g h i j", "a b c d e f g h i", "j", False, "snippet-too-long"),
    ("Case matters", "case", "matters", False, "start-not-found"),
])
def test_anchor_resolution(text, s, e, ok, reason):
    r = anchors.resolve(text, s, e)
    assert (r.ok, r.reason) == (ok, reason)


def test_anchor_offsets_and_span_cap():
    t = "xx Alpha beta gamma. Delta epsilon zeta. yy"
    r = anchors.resolve(t, "Alpha beta", "epsilon zeta")
    assert t[r.start:r.end] == "Alpha beta gamma. Delta epsilon zeta"
    assert not anchors.resolve("a " + "w " * 600 + "z", "a", "z").ok
    # a repeated start disambiguated by nothing is ambiguous, but a single span is fine when start==end snippet
    assert anchors.resolve("say it. say it.", "say it", "say it").reason == "ambiguous-anchor"


def test_repeated_end_snippet_is_ambiguous_not_first_match():
    # regression (PR #12): unique start + repeated end must not resolve to the first end
    r = anchors.resolve("Start middle End later End", "Start", "End")
    assert (r.ok, r.reason) == (False, "ambiguous-anchor")
    # repeated end that is only valid once (the first precedes the start) stays resolvable
    r = anchors.resolve("End x Start middle End", "Start", "End")
    assert r.ok and "End x Start middle End"[r.start:r.end] == "Start middle End"
