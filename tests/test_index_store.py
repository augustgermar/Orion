import json
import sqlite3

import pytest

from index_support import *  # noqa: F401,F403
from orion.index import (EmbeddingError, IndexCorruptError, IndexDocument, IndexNotBuiltError, InvalidRecordError,
                         TenantContextError, TenantKey, TenantMismatchError, build_index, normalize_privacy, verify_index)
from orion.index import TenantContext


def docs():
    return [claim("clm_a1", "Spring tides crest higher near the equinox", n=1),
            claim("clm_a2", "Harbour pilots refuse night crossings", privacy="author-only", n=2),
            evidence("chk_e1", "The pilot said the bar is unsafe after dark.", n=3),
            quote("men_q1", "We never cross the bar at night.", n=4)]


def tables(path):
    c = sqlite3.connect(path)
    try:
        return {
            "docs": {r[0]: r[1] for r in c.execute("SELECT doc_id, privacy FROM docs")},
            "pub": {r[0] for r in c.execute("SELECT d.doc_id FROM fts_public f JOIN docs d ON d.rowid=f.rowid")},
            "auth": {r[0] for r in c.execute("SELECT d.doc_id FROM fts_author f JOIN docs d ON d.rowid=f.rowid")},
        }
    finally:
        c.close()


def test_privacy_defaults_and_unknown_values():
    assert normalize_privacy(None) == "author-only"
    for ok in ("public", "author-only", "never-surface"):
        assert normalize_privacy(ok) == ok
    for bad in ("", "Public", " public", "private", 1, True, ["public"]):
        with pytest.raises(InvalidRecordError):
            normalize_privacy(bad)


def test_document_without_privacy_is_stored_author_only_and_not_in_public_fts(tmp_path):
    d = IndexDocument("clm_x", "claim", "Moorings need chain", "moorings need chain", None, "current", cite(1), {})
    path, rep = build(tmp_path, [d])
    t = tables(path)
    assert t["docs"] == {"clm_x": "author-only"}
    assert t["pub"] == set() and t["auth"] == {"clm_x"}


def test_unknown_privacy_aborts_build_and_writes_nothing(tmp_path):
    d = IndexDocument("clm_x", "claim", "t", "t", "internal", "current", cite(1), {})
    with pytest.raises(InvalidRecordError):
        build(tmp_path, [d])
    assert not (tmp_path / "idx.sqlite").exists()


def test_never_surface_is_stored_nowhere(tmp_path):
    secret = "zebrafish-ledger-7731"
    path, rep = build(tmp_path, docs() + [claim("clm_nv", f"Private {secret}", privacy="never-surface", n=5)])
    assert rep.excluded_never_surface == 1
    assert secret not in dump_all(path)
    assert "clm_nv" not in dump_all(path)
    # FTS shadow tables hold tokens; assert on a token of the text too
    assert "zebrafish" not in dump_all(path)


def test_author_only_is_absent_from_public_fts_only(tmp_path):
    path, _ = build(tmp_path, docs())
    t = tables(path)
    assert "clm_a2" not in t["pub"] and "clm_a2" in t["auth"]
    assert t["pub"] == {"clm_a1", "chk_e1"}


@pytest.mark.parametrize("bad", [
    IndexDocument("m1", "memory", "t", "t", "public", "current", cite(1), {}),
    IndexDocument("m1", "claim", "t", "t", "public", "weird", cite(1), {}),
    IndexDocument("m1", "claim", "t", "t", "public", "current", (), {}),
    IndexDocument("m1", "claim", "  ", "t", "public", "current", cite(1), {}),
    IndexDocument("m1", "unreviewed_quote", "t", "t", "public", "current", cite(1), {}),
    IndexDocument("", "claim", "t", "t", "public", "current", cite(1), {}),
])
def test_invalid_documents_are_rejected(tmp_path, bad):
    with pytest.raises(InvalidRecordError):
        build(tmp_path, [bad])


def test_duplicate_ids_rejected(tmp_path):
    with pytest.raises(InvalidRecordError):
        build(tmp_path, [claim("clm_a", "one"), claim("clm_a", "two")])


def test_rebuild_is_idempotent_and_writes_nothing(tmp_path):
    prov = CountingProvider(EMB)
    path, r1 = build(tmp_path, docs(), prov)
    before, calls = file_digest(path), len(prov.texts)
    r2 = build_index(path, TENANT, docs(), prov)
    assert (r1.status, r2.status) == ("built", "unchanged")
    assert r1.fingerprint == r2.fingerprint
    assert file_digest(path) == before            # byte-identical file
    assert len(prov.texts) == calls               # no provider calls


def test_fingerprint_is_independent_of_input_order(tmp_path):
    _, a = build(tmp_path, docs(), name="a.sqlite")
    _, b = build(tmp_path, list(reversed(docs())), name="b.sqlite")
    assert a.fingerprint == b.fingerprint


def test_changed_document_reembeds_only_that_document(tmp_path):
    prov = CountingProvider(EMB)
    path, _ = build(tmp_path, docs(), prov)
    prov.texts.clear()
    changed = docs()
    changed[0] = claim("clm_a1", "Neap tides are the weakest of the month", n=1)
    rep = build_index(path, TENANT, changed, prov)
    assert (rep.status, rep.embedded, rep.reused_vectors) == ("built", 1, 3)
    assert prov.texts == ["tides Neap tides are the weakest of the month"]
    assert verify_index(path, TENANT)["fingerprint"] == rep.fingerprint


def test_removed_and_downgraded_documents_leave_no_trace(tmp_path):
    path, _ = build(tmp_path, docs())
    smaller = [d for d in docs() if d.doc_id != "chk_e1"]
    smaller[0] = claim("clm_a1", "Spring tides crest higher near the equinox", privacy="never-surface", n=1)
    build_index(path, TENANT, smaller, EMB)
    t = tables(path)
    assert set(t["docs"]) == {"clm_a2", "men_q1"}
    assert "equinox" not in dump_all(path) and "chk_e1" not in dump_all(path)


def test_profile_change_rebuilds_and_reembeds_everything(tmp_path):
    from orion.index import HashedNgramEmbedder
    prov = CountingProvider(EMB)
    path, _ = build(tmp_path, docs(), prov)
    other = CountingProvider(HashedNgramEmbedder(32))
    rep = build_index(path, TENANT, docs(), other)
    assert (rep.status, rep.embedded) == ("built", 4)
    assert verify_index(path, TENANT)["profile_id"] == other.profile.profile_id


def test_failed_embedding_leaves_existing_index_intact(tmp_path):
    path, _ = build(tmp_path, docs())
    before = file_digest(path)

    class Down:
        profile = EMB.profile
        def embed(self, texts):
            raise RuntimeError("provider outage")
    changed = docs() + [claim("clm_new", "A new tide claim", n=9)]
    with pytest.raises(EmbeddingError):
        build_index(path, TENANT, changed, Down())
    assert file_digest(path) == before
    verify_index(path, TENANT)


def test_tampered_row_is_detected_and_repaired_by_rebuild(tmp_path):
    path, rep = build(tmp_path, docs())
    c = sqlite3.connect(path)
    c.execute("UPDATE docs SET text = 'tampered' WHERE doc_id = 'clm_a1'")
    c.commit(); c.close()
    with pytest.raises(IndexCorruptError):
        verify_index(path, TENANT)
    rep2 = build_index(path, TENANT, docs(), EMB)       # same fingerprint in meta, but rows differ
    assert rep2.status == "built"
    verify_index(path, TENANT)


@pytest.mark.parametrize("sql", [
    "UPDATE docs SET privacy='never-surface' WHERE doc_id='clm_a1'",
    "DELETE FROM fts_public WHERE rowid=(SELECT rowid FROM docs WHERE doc_id='clm_a1')",
    "INSERT INTO fts_public(rowid, search_text) SELECT rowid, search_text FROM docs WHERE doc_id='clm_a2'",
    "DELETE FROM vectors WHERE rowid=(SELECT rowid FROM docs WHERE doc_id='clm_a1')",
    "UPDATE vectors SET vec = x'00' WHERE rowid=(SELECT rowid FROM docs WHERE doc_id='clm_a1')",
    "UPDATE meta SET value='0' WHERE key='schema_version'",
])
def test_verify_catches_each_kind_of_tampering(tmp_path, sql):
    path, _ = build(tmp_path, docs())
    c = sqlite3.connect(path); c.execute(sql); c.commit(); c.close()
    with pytest.raises(IndexCorruptError):
        verify_index(path, TENANT)


def test_tenant_mismatch_refuses_overwrite_and_open(tmp_path):
    path, _ = build(tmp_path, docs())
    before = file_digest(path)
    for other in (TenantKey("dep2", "per1"), TenantKey("dep1", "per2")):
        with pytest.raises(TenantMismatchError):
            build_index(path, other, docs(), EMB)
        with pytest.raises(TenantMismatchError):
            verify_index(path, other)
    assert file_digest(path) == before


def test_foreign_files_are_not_overwritten(tmp_path):
    p = tmp_path / "other.sqlite"
    c = sqlite3.connect(p); c.execute("CREATE TABLE notes(x)"); c.execute("INSERT INTO notes VALUES ('keep me')"); c.commit(); c.close()
    before = file_digest(p)
    with pytest.raises(IndexNotBuiltError):
        build_index(p, TENANT, docs(), EMB)
    assert file_digest(p) == before
    g = tmp_path / "garbage.sqlite"; g.write_bytes(b"not a database at all" * 10)
    with pytest.raises(IndexNotBuiltError):
        build_index(g, TENANT, docs(), EMB)


def test_missing_index(tmp_path):
    with pytest.raises(IndexNotBuiltError):
        verify_index(tmp_path / "nope.sqlite", TENANT)


@pytest.mark.parametrize("args", [("", "p"), ("d", ""), (" d", "p"), (None, "p"), ("d", None), (1, "p")])
def test_tenant_key_requires_both_parts(args):
    with pytest.raises(TenantContextError):
        TenantKey(*args)


@pytest.mark.parametrize("args", [("d", "p", ""), ("d", "p", None), ("d", "p", "  "), ("", "p", "u")])
def test_tenant_context_requires_user_id_too(args):
    with pytest.raises(TenantContextError):
        TenantContext(*args)
