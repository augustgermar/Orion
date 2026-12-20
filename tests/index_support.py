"""Shared helpers for M2 index tests. Vocabulary is deliberately unrelated to the M0 'feedback' fixture."""
import hashlib
import shutil

from orion.index import HashedNgramEmbedder, IndexDocument, TenantContext, TenantKey, build_index
from orion.index.documents import LANE_CLAIM, LANE_EVIDENCE, LANE_UNREVIEWED

TENANT = TenantKey("dep1", "per1")
CTX = TenantContext("dep1", "per1", "usr1")
EMB = HashedNgramEmbedder(64)


def cite(n=1):
    return ({"source_id": f"src_{n}", "locator": f"00:0{n}:00", "chunk_id": f"chk_{n:016x}"},)


def claim(doc_id, text, *, privacy="public", lifecycle="current", topic="tides", contrasts=(), n=1):
    return IndexDocument(doc_id, LANE_CLAIM, text, f"{topic} {text}", privacy, lifecycle, cite(n),
                         {"topic": topic, "qualifiers": [], "contrasts_with": list(contrasts), "evidence_ids": []})


def evidence(doc_id, text, *, privacy="public", lifecycle="current", n=1):
    return IndexDocument(doc_id, LANE_EVIDENCE, text, text, privacy, lifecycle, cite(n), {})


def quote(doc_id, text, *, privacy="author-only", n=1):
    return IndexDocument(doc_id, LANE_UNREVIEWED, text, text, privacy, "unreviewed", cite(n), {})


def build(tmp_path, docs, provider=EMB, tenant=TENANT, name="idx.sqlite"):
    path = tmp_path / name
    return path, build_index(path, tenant, docs, provider)


class CountingProvider:
    def __init__(self, inner):
        self.inner, self.profile, self.texts = inner, inner.profile, []

    def embed(self, texts):
        self.texts.extend(texts)
        return self.inner.embed(texts)


class TableEmbedder:
    """Explicit text->vector table so the embedding path is tested independently of vocabulary."""
    def __init__(self, table, dims=4, default=None):
        from orion.index import EmbeddingProfile
        self.table, self.default = table, default or [0.0, 0.0, 0.0, 1.0]
        self.profile = EmbeddingProfile("test", "table", "1", dims, None, "MIT", "test")

    def embed(self, texts):
        return [list(self.table.get(t, self.default)) for t in texts]


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump_all(path):
    import sqlite3
    conn = sqlite3.connect(path)
    try:
        return "\n".join(conn.iterdump())
    finally:
        conn.close()
