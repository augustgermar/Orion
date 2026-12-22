"""Book/long-form text adapter (task 015): structure, attribution, pinning,
segmentation, prose extraction, retrieval probe, end-to-end review."""
import hashlib
import json
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from orion.distill.cluster import cluster_mentions
from orion.distill.review import ReviewQueue
from orion.index import HashedNgramEmbedder, TenantContext, TenantKey, build_index, retrieve
from orion.index.documents import documents_from_records
from orion.index.providers import EmbeddingError
from orion.index.retrieve import RetrievalConfig
from orion.ingest import book as bk
from orion.ingest import manifest
from orion.ingest.errors import BookError, ManifestError, RightsError
from orion.ingest.ingest import ingest_text_file
from orion.ingest.pipeline import run_source
from orion.ingest.prompt import BOOK_PROMPT_VERSION
from orion.ingest.replay import GoldReplayExtractor
from orion.ingest.segment import SegmentOptions, default_max_chars, segment_book
from orion.ingest.transcript import canonicalize, sha256_text

from m1_support import REPO, Scripted, mention, out

BOOK_DIR = REPO / "corpus" / "book"
FIXTURE = BOOK_DIR / "the-workshop-ledger.md"
CHUNK_SCHEMA = Draft202012Validator(json.loads((REPO / "schemas" / "chunk.schema.json").read_text()))


def load_book():
    entry = manifest.find_source(manifest.load_manifest(BOOK_DIR / "sources.yaml"), "src_book_ledger")
    return entry, bk.build_book(FIXTURE.read_bytes(), entry, FIXTURE.name)


def make_book_source(tmp_path, text, *, sid="src_b1", type_="book", name="b.md", rights=None, text_extra=None):
    f = tmp_path / name
    f.write_text(text)
    raw = f.read_bytes()
    entry = {"id": sid, "generation": 1, "title": "t", "author": "A U Thor", "date": "1974",
             "date_precision": "year", "type": type_, "locator": "synthetic://b",
             "media_hash": "sha256:" + hashlib.sha256(raw).hexdigest(),
             "rights_basis": rights or {"kind": "public-domain"},
             "ingestion_status": "pending",
             "text": {"pointer": name, "text_hash": sha256_text(canonicalize(text)), **(text_extra or {})},
             "holdout": False}
    m = tmp_path / "sources.yaml"
    m.write_text(yaml.safe_dump({"schema_version": "0.1", "sources": [entry]}))
    return m, f, entry


# ---------- structure + attribution ----------

def test_fixture_structure_and_roles():
    _, b = load_book()
    roles = [(x.kind, x.role) for x in b.blocks]
    assert ("epigraph", "epigraph") in roles
    assert ("blockquote", "quoted-other") in roles
    assert ("footnote", "footnote") in roles
    editor = [x for x in b.blocks if x.role == "editor"]
    assert len(editor) == 5  # title page (3) + editor's introduction (2)
    assert all(not x.section or "Editor" in x.section[-1] for x in editor)
    author = [x for x in b.blocks if x.role == "author"]
    assert len(author) == 8
    assert not any("double its prices" in b.text[x.start:x.end] for x in author)


def test_locator_round_trips_to_exact_paragraph():
    _, b = load_book()
    blk = b.block_at_locator("Chapter One: The Kiln Yard, ¶2")
    assert blk is not None and blk.role == "author"
    assert b.text[blk.start:blk.end].startswith("A kiln should be fired slowly")
    blk = b.block_at_locator("Chapter Two: The Harbor Ledger, ¶3")
    assert "let the machine keep the ledger" in b.text[blk.start:blk.end]
    assert b.block_at_locator("Chapter Nine, ¶1") is None


def test_plain_text_headings_and_indented_quote(tmp_path):
    text = ("CHAPTER ONE\n\n"
            "The author argues the first point at some length here.\n\n"
            "    A quoted passage from another writer entirely.\n\n"
            "The author answers the quoted passage directly.\n")
    entry = {"id": "src_t", "generation": 1, "type": "book", "author": "A", "text": {"format": "text"}}
    b = bk.build_book(text.encode(), entry, "b.txt")
    kinds = [(x.kind, x.role, x.locator) for x in b.blocks]
    assert ("heading", "heading", "Chapter One") in kinds
    assert ("blockquote", "quoted-other", "Chapter One, ¶2") in kinds
    assert [x.role for x in b.blocks if x.kind == "paragraph"] == ["author", "author"]


def test_author_preface_override_and_role_marker(tmp_path):
    text = ("# Preface\n\nMy own preface, in my own voice, stating my position.\n\n"
            "# Chapter One\n\nBody text of the chapter follows here.\n")
    entry = {"id": "src_t", "generation": 1, "type": "book", "author": "A",
             "text": {"author_sections": ["Preface"]}}
    b = bk.build_book(text.encode(), entry, "b.md")
    assert b.blocks[1].role == "author"
    entry2 = {"id": "src_t", "generation": 1, "type": "book", "author": "A", "text": {}}
    b2 = bk.build_book(text.encode(), entry2, "b.md")
    assert b2.blocks[1].role == "editor"  # default: front matter excluded
    marked = "<!-- orion:role=author -->\n" + text
    b3 = bk.build_book(marked.encode(), entry2, "b.md")
    assert b3.blocks[1].role == "author"


def test_essay_without_headings_is_author():
    entry = {"id": "src_t", "generation": 1, "type": "essay", "author": "A", "text": {}}
    b = bk.build_book(b"First paragraph of the essay.\n\nSecond paragraph follows.\n", entry, "e.md")
    assert [x.role for x in b.blocks] == ["author", "author"]


# ---------- manifest / rights / pinning ----------

def test_manifest_book_without_speakers_ingests_and_pins(tmp_path):
    entry, _ = load_book()
    assert "speakers" not in entry and "transcript" not in entry
    r = ingest_text_file(BOOK_DIR / "sources.yaml", "src_book_ledger", FIXTURE, tmp_path)
    assert r.pinned_path.read_text() == r.book.text
    meta = json.loads((tmp_path / "texts" / "src_book_ledger.g1.json").read_text())
    assert meta["producer"] == {"kind": "book-markdown", "parser": bk.PARSER_VERSION}
    assert meta["text_hash"] == entry["text"]["text_hash"]
    assert any("editor/front-matter" in w for w in r.warnings)


def test_rights_gate_unchanged_for_books(tmp_path):
    m, f, e = make_book_source(tmp_path, "# Chapter One\n\nBody.\n",
                               rights={"kind": "licensed", "reference": " "})
    with pytest.raises(RightsError, match="reference"):
        ingest_text_file(m, e["id"], f, tmp_path / "out")
    m, f, e = make_book_source(tmp_path, "# Chapter One\n\nBody.\n", rights={"kind": "scraped"})
    with pytest.raises(ManifestError):
        ingest_text_file(m, e["id"], f, tmp_path / "out")


def test_hash_mismatch_and_generation_overwrite_refused(tmp_path):
    m, f, e = make_book_source(tmp_path, "# Chapter One\n\nOriginal body text.\n")
    ingest_text_file(m, e["id"], f, tmp_path / "out")
    # Same generation, different content pinned already -> refused, original kept.
    other = bk.build_book(b"# Chapter One\n\nDifferent body text.\n", e, "b.md")
    with pytest.raises(BookError, match="new generation"):
        bk.pin_book(other, tmp_path / "out")
    assert "Original body" in (tmp_path / "out" / "texts" / "src_b1.g1.txt").read_text()
    # Manifest pin mismatch -> refused before pinning.
    f.write_text("# Chapter One\n\nTampered body text.\n")
    with pytest.raises((BookError, ManifestError), match="hash"):
        ingest_text_file(m, e["id"], f, tmp_path / "out2")


# ---------- segmentation ----------

def test_chunk_size_is_per_source_type():
    assert default_max_chars("book") == 3000
    assert default_max_chars("essay") == 2400
    assert default_max_chars("podcast") == 1500
    assert SegmentOptions().resolved("book") == 3000
    assert SegmentOptions(max_chars=900).resolved("book") == 900


def test_chunks_exclude_editor_and_carry_structure():
    entry, b = load_book()
    chunks = segment_book(b, entry)
    assert chunks
    for c in chunks:
        assert "double its prices" not in c.text
        assert "modernized the spelling" not in c.text
        assert c.structure and c.structure["section"]
        assert c.search_text.startswith("Chapter")
        assert c.text == b.text[c.span_start:c.span_end]  # display verbatim
        CHUNK_SCHEMA.validate(c.to_json())
    assert [c.locator for c in chunks] == ["Chapter One: The Kiln Yard, ¶1–¶7",
                                           "Chapter Two: The Harbor Ledger, ¶1–¶4"]
    # Stable ids across re-runs.
    assert [c.chunk_id for c in segment_book(b, entry)] == [c.chunk_id for c in chunks]


def test_claim_and_qualifier_not_split_without_overlap(tmp_path):
    paras = ["Filler opening paragraph about the workshop and its tools. " * 3,
             "The claim itself is stated plainly here for the record. " * 3,
             "But only when the condition holds does the claim apply. " * 3,
             "Closing paragraph that wraps the argument up neatly. " * 3]
    text = "# Chapter One\n\n" + "\n\n".join(paras) + "\n"
    entry = {"id": "src_t", "generation": 1, "type": "book", "author": "A",
             "text": {}, "rights_basis": {"kind": "public-domain"}}
    b = bk.build_book(text.encode(), entry, "b.md")
    chunks = segment_book(b, entry, SegmentOptions(max_chars=420))
    assert len(chunks) >= 3
    claim_chunks = [c for c in chunks if "claim itself is stated" in c.text]
    assert claim_chunks
    # At least one chunk containing the claim also contains its qualifier (overlap).
    assert any("only when the condition holds" in c.text for c in claim_chunks)


# ---------- extraction: roles enforced by pipeline, not prompt alone ----------

def _run_fixture(tmp_path, extractor):
    return run_source(BOOK_DIR / "sources.yaml", "src_book_ledger", FIXTURE, tmp_path, extractor)


def test_gold_replay_extracts_author_positions_only(tmp_path):
    r = _run_fixture(tmp_path, GoldReplayExtractor(BOOK_DIR / "gold"))
    stances = [m["stance_fragment"] for m in r.extraction.mentions]
    assert len(stances) == 4
    assert not any("double its prices" in s or "Speed is the whole" in s for s in stances)
    assert all(m["speaker"] == "author" and m["speaker_role"] == "asserts"
               for m in r.extraction.mentions)
    kiln = next(m for m in r.extraction.mentions if m["topic_key"] == "kiln-firing")
    assert kiln["evidence"]["locator"].startswith("Chapter One")
    assert len(kiln["qualifiers"]) == 1
    assert "north pit" in kiln["qualifiers"][0]["text"]
    ledger = [m for m in r.extraction.mentions if m["topic_key"] == "ledger-machines"]
    assert len(ledger) == 2  # evolving position, both occurrences kept
    assert (tmp_path / "mentions" / "src_book_ledger.g1.jsonl").is_file()
    assert r.report["author_speech"]["author_chars"] > 0


def test_quoted_other_cannot_be_asserted_as_author(tmp_path):
    def evil(win, attempt):
        cid = next(c for c, t in win if "Speed is the whole of craft" in t)
        return out([mention(cid, "Speed is the whole of craft", "merely afraid of being judged",
                            topic="speed", stance="Speed is the whole of craft.")],
                   skipped=[(c, "no-position") for c, _ in win if c != cid])
    r = _run_fixture(tmp_path, Scripted(evil))
    assert r.extraction.mentions == []
    assert any(x["reason"] == "speaker-not-author" for x in r.extraction.rejections)


def test_editor_text_is_not_even_anchorable(tmp_path):
    def evil(win, attempt):
        cid = win[0][0]
        return out([mention(cid, "double its prices each spring", "apologize never",
                            topic="pricing", stance="Double prices each spring.")],
                   skipped=[(c, "no-position") for c, _ in win if c != cid])
    r = _run_fixture(tmp_path, Scripted(evil))
    assert r.extraction.mentions == []
    assert any(x["reason"].startswith("anchor-") for x in r.extraction.rejections)


def test_prose_prompt_and_roles_reach_model(tmp_path):
    seen = {}

    class Capture:
        def __call__(self, req):
            seen["system"], seen["user"] = req.system, req.user
            from orion.ingest.model import ModelResponse
            from orion.ingest.replay import parse_window
            win = parse_window(req.user)
            return ModelResponse(text=json.dumps(out(skipped=[(c, "no-position") for c, _ in win])),
                                 model="capture", model_version="1")
    _run_fixture(tmp_path, Capture())
    assert "prose, not dialogue" in seen["system"]
    assert "quoted-other" in seen["user"] and "roles=" in seen["user"]
    assert "double its prices" not in seen["user"]  # editor never reaches the model
    audit = [json.loads(p.read_text()) for p in (tmp_path / ".orion" / "audit" / "calls").glob("call_*.json")]
    assert audit and all(a["prompt_template_version"] == BOOK_PROMPT_VERSION for a in audit)


# ---------- end-to-end: cluster -> review -> index retrieval probe (FTS alone) ----------

class _FailingEmbedder:
    """Same profile as the build embedder, but embedding fails: forces FTS-only."""
    def __init__(self, inner):
        self.profile = inner.profile

    def embed(self, texts):
        raise EmbeddingError("embeddings unavailable (probe)")


def test_end_to_end_cluster_review_and_fts_retrieval_probe(tmp_path):
    r = _run_fixture(tmp_path / "run", GoldReplayExtractor(BOOK_DIR / "gold"))
    claims = cluster_mentions(r.extraction.mentions)
    assert {c["topic"] for c in claims} == {"kiln-firing", "ledger-machines", "harbor-fees"}
    queue = ReviewQueue(claims, actor="author")
    for c in claims:
        queue.decide(c["id"], "adopt")
    assert all(c["review"] == "adopted" for c in claims)
    events = tmp_path / "events.jsonl"
    queue.write_events(events)
    assert len(events.read_text().splitlines()) == len(claims)
    # Same decisions through the actual review CLI surface.
    from orion.pack.cli import main as pack_main
    claims_file = tmp_path / "claims.jsonl"
    fresh = cluster_mentions(r.extraction.mentions)
    claims_file.write_text("".join(json.dumps(c, sort_keys=True) + "\n" for c in fresh))
    rc = pack_main(["review", str(claims_file), fresh[0]["id"], "adopt",
                    "--events", str(tmp_path / "cli-events.jsonl")])
    assert rc == 0
    decided = [json.loads(x) for x in claims_file.read_text().splitlines()]
    assert next(c for c in decided if c["id"] == fresh[0]["id"])["review"] == "adopted"
    assert (tmp_path / "cli-events.jsonl").read_text().strip()

    entry, _ = load_book()
    docs = documents_from_records(claims, r.extraction.mentions,
                                  [c.to_json() for c in r.chunks], [entry])
    claim_docs = [d for d in docs if d.lane == "claim"]
    assert claim_docs and all("Chapter" in d.search_text for d in claim_docs)
    assert all("Chapter" not in d.text for d in claim_docs)  # display stays stance
    ev_docs = [d for d in docs if d.lane == "evidence"]
    assert ev_docs and all(d.search_text.startswith("Chapter") for d in ev_docs)
    assert all(not d.text.startswith("Chapter") for d in ev_docs)  # verbatim evidence

    emb = HashedNgramEmbedder(64)
    tenant = TenantKey("dep-book", "per-book")
    idx = tmp_path / "idx.sqlite"
    build_index(idx, tenant, docs, emb)
    ctx = TenantContext("dep-book", "per-book", "usr1")
    cfg = RetrievalConfig(final_k=3, degrade_to_fts=True)
    # Chapter-specific questions must retrieve that chapter's claim/evidence in
    # top-k under FTS alone (embedding lane degraded, asserted via trace).
    for query, chapter in [("slow kiln firing clay damper", "Chapter One"),
                           ("harbor tide fees ledger", "Chapter Two")]:
        res = retrieve(idx, ctx, query, _FailingEmbedder(emb), audience="author", config=cfg)
        assert res["trace"]["embedding"]["status"].startswith("degraded")
        hits = res["results"]["claims"] + res["results"]["evidence"]
        assert hits, query
        assert any(chapter in cite["locator"] for h in hits for cite in h["citations"]), (query, hits)
        assert all(h["score"] > 0 for h in hits)


# ---------- review fixes (PR #17: Duncan + Codex bot findings) ----------

def test_editor_attribution_inherits_through_nested_sections():
    text = ("# Editor's Introduction\n\nIntro prose by the editor.\n\n"
            "## Historical context\n\nMore editor prose, still not the author.\n\n"
            "# Chapter One\n\nThe author's own chapter text.\n")
    entry = {"id": "src_t", "generation": 1, "type": "book", "author": "A", "text": {},
             "rights_basis": {"kind": "public-domain"}}
    b = bk.build_book(text.encode(), entry, "b.md")
    paras = [(x.role, b.text[x.start:x.end]) for x in b.blocks if x.kind == "paragraph"]
    assert paras[0][0] == paras[1][0] == "editor"
    assert paras[2][0] == "author"
    chunks = segment_book(b, entry)
    assert all("Historical context" not in c.text and "More editor" not in c.text
               for c in chunks)


def test_multi_paragraph_footnote_continuation_stays_context_only():
    text = ("# Chapter One\n\nAuthor text with a note.[^1] More author text.\n\n"
            "[^1]: Editor note, first paragraph.\n\n"
            "    Second footnote paragraph, indented continuation.\n\n"
            "Author resumes after the note.\n")
    entry = {"id": "src_t", "generation": 1, "type": "book", "author": "A", "text": {}}
    b = bk.build_book(text.encode(), entry, "b.md")
    foot = [x for x in b.blocks if x.kind == "footnote"]
    assert len(foot) == 1 and foot[0].role == "footnote"
    assert "Second footnote paragraph" in b.text[foot[0].start:foot[0].end]
    author = [b.text[x.start:x.end] for x in b.blocks if x.role == "author"]
    assert not any("Second footnote" in t for t in author)
    assert any("Author resumes" in t for t in author)


def test_locators_include_section_path_no_collision():
    text = ("# Chapter One\n\n## Overview\n\nFirst overview paragraph.\n\n"
            "# Chapter Two\n\n## Overview\n\nSecond overview paragraph.\n")
    entry = {"id": "src_t", "generation": 1, "type": "book", "author": "A", "text": {},
             "rights_basis": {"kind": "public-domain"}}
    b = bk.build_book(text.encode(), entry, "b.md")
    locs = [x.locator for x in b.blocks if x.kind == "paragraph"]
    assert locs == ["Chapter One > Overview, ¶1", "Chapter Two > Overview, ¶1"]
    blk = b.block_at_locator("Chapter Two > Overview, ¶1")
    assert "Second overview" in b.text[blk.start:blk.end]
    chunk_locs = [c.locator for c in segment_book(b, entry)]
    assert len(chunk_locs) == len(set(chunk_locs))
    assert any(loc.startswith("Chapter Two > Overview") for loc in chunk_locs)


def test_pin_rejects_different_raw_media_same_generation(tmp_path):
    entry = {"id": "src_p", "generation": 1, "type": "book", "author": "A",
             "text": {}, "rights_basis": {"kind": "public-domain"}}
    a = bk.build_book(b"# Chapter One\n\nSame body.\n", entry, "a.md")
    b = bk.build_book(b"# Chapter One\r\n\r\nSame body.\r\n", entry, "b.md")
    assert a.text == b.text and a.media_hash != b.media_hash
    bk.pin_book(a, tmp_path)
    bk.pin_book(a, tmp_path)  # identical re-pin is idempotent
    with pytest.raises(BookError, match="new generation"):
        bk.pin_book(b, tmp_path)
    meta = json.loads((tmp_path / "texts" / "src_p.g1.json").read_text())
    assert meta["media_hash"] == a.media_hash  # provenance not overwritten


def test_context_mention_from_quoted_only_evidence_rejected(tmp_path):
    def evil(win, attempt):
        cid = next(c for c, t in win if "Speed is the whole of craft" in t)
        return out([mention(cid, "Speed is the whole of craft", "merely afraid of being judged",
                            role="context", topic="speed",
                            stance="Speed is the whole of craft.")],
                   skipped=[(c, "no-position") for c, _ in win if c != cid])
    r = _run_fixture(tmp_path, Scripted(evil))
    assert r.extraction.mentions == []
    assert any(x["reason"] == "context-without-author" for x in r.extraction.rejections)
