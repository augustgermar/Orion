"""SQLite index: build (idempotent, atomic), verify, open.

Layout (one file per (deployment_id, persona_id)):
  meta(key, value)                      schema, tenant, profile, fingerprint
  docs(rowid, doc_id, lane, privacy, lifecycle, text, search_text, citations, meta, content_hash)
  fts_public(search_text)               rowid = docs.rowid, only privacy=public
  fts_author(search_text)               rowid = docs.rowid, public + author-only
  vectors(rowid, content_hash, vec)     L2-normalised float32 little-endian

`never-surface` documents are dropped at build time and exist in no table.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .documents import IndexDocument, TenantKey
from .errors import (IndexCorruptError, IndexNotBuiltError, InvalidRecordError, ProfileMismatchError,
                     TenantMismatchError)
from .providers import EmbeddingProvider, safe_embed

SCHEMA_VERSION = "1"
TOKENIZER = "unicode61 remove_diacritics 2"

_DDL = f"""
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE docs(
  rowid INTEGER PRIMARY KEY, doc_id TEXT NOT NULL UNIQUE, lane TEXT NOT NULL, privacy TEXT NOT NULL,
  lifecycle TEXT NOT NULL, text TEXT NOT NULL, search_text TEXT NOT NULL, citations TEXT NOT NULL,
  meta TEXT NOT NULL, content_hash TEXT NOT NULL);
CREATE VIRTUAL TABLE fts_public USING fts5(search_text, tokenize='{TOKENIZER}');
CREATE VIRTUAL TABLE fts_author USING fts5(search_text, tokenize='{TOKENIZER}');
CREATE TABLE vectors(rowid INTEGER PRIMARY KEY, content_hash TEXT NOT NULL, vec BLOB NOT NULL);
"""


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_hash(d: IndexDocument) -> str:
    return hashlib.sha256(_canon([d.doc_id, d.lane, d.privacy, d.lifecycle, d.text, d.search_text,
                                  list(d.citations), d.meta]).encode()).hexdigest()


def fingerprint(tenant: TenantKey, profile_id: str, hashes: Sequence[tuple[str, str]]) -> str:
    return hashlib.sha256(_canon([SCHEMA_VERSION, TOKENIZER, tenant.deployment_id, tenant.persona_id, profile_id,
                                  sorted(hashes)]).encode()).hexdigest()


def pack_vec(v: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(v)}f", *v)


def unpack_vec(b: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(b) // 4}f", b))


@dataclass(frozen=True)
class BuildReport:
    status: str               # "built" | "unchanged"
    fingerprint: str
    documents: int
    embedded: int             # provider calls' worth of new vectors
    reused_vectors: int
    excluded_never_surface: int


def _read_meta(conn: sqlite3.Connection) -> dict:
    try:
        return dict(conn.execute("SELECT key, value FROM meta").fetchall())
    except sqlite3.DatabaseError as exc:
        raise IndexNotBuiltError(f"not an Orion index: {exc}") from exc


def _connect(path: Path, *, readonly: bool) -> sqlite3.Connection:
    uri = f"file:{path}?mode={'ro' if readonly else 'rwc'}"
    conn = sqlite3.connect(uri, uri=True, isolation_level=None)
    return conn


def verify_index(path: str | Path, tenant: TenantKey) -> dict:
    """Recompute everything checkable from stored rows. Returns meta; raises IndexCorruptError."""
    path = Path(path)
    if not path.exists():
        raise IndexNotBuiltError(f"no index at {path}")
    conn = _connect(path, readonly=True)
    try:
        meta = _read_meta(conn)
        _check_meta(meta, tenant)
        rows = conn.execute("SELECT rowid, doc_id, lane, privacy, lifecycle, text, search_text, citations, meta, content_hash FROM docs").fetchall()
        hashes = []
        for rid, doc_id, lane, privacy, lifecycle, text, search_text, cites, dmeta, stored in rows:
            if privacy == "never-surface" or privacy not in ("public", "author-only"):
                raise IndexCorruptError(f"{doc_id}: illegal stored privacy {privacy!r}")
            doc = IndexDocument(doc_id, lane, text, search_text, privacy, lifecycle,
                                tuple(json.loads(cites)), json.loads(dmeta))
            if content_hash(doc) != stored:
                raise IndexCorruptError(f"{doc_id}: row content does not match its content_hash")
            hashes.append((doc_id, stored))
        if fingerprint(tenant, meta["profile_id"], hashes) != meta["fingerprint"]:
            raise IndexCorruptError("document set does not match recorded fingerprint")
        ids = {r[0] for r in rows}
        pub = {r[0] for r in rows if r[3] == "public"}
        for table, expect in (("fts_public", pub), ("fts_author", ids)):
            if {r[0] for r in conn.execute(f"SELECT rowid FROM {table}")} != expect:
                raise IndexCorruptError(f"{table} rows do not match docs")
        dims = int(meta["dimensions"])
        vecs = {r[0]: (r[1], len(r[2])) for r in conn.execute("SELECT rowid, content_hash, vec FROM vectors")}
        by_rowid = {r[0]: r[9] for r in rows}
        if set(vecs) != ids or any(vecs[i][0] != by_rowid[i] or vecs[i][1] != dims * 4 for i in ids):
            raise IndexCorruptError("vectors do not match docs")
        return meta
    except sqlite3.DatabaseError as exc:
        raise IndexCorruptError(f"sqlite error: {exc}") from exc
    finally:
        conn.close()


def _check_meta(meta: dict, tenant: TenantKey) -> None:
    for k in ("schema_version", "deployment_id", "persona_id", "profile_id", "dimensions", "fingerprint"):
        if k not in meta:
            raise IndexCorruptError(f"meta missing {k}")
    if meta["schema_version"] != SCHEMA_VERSION:
        raise IndexCorruptError(f"schema_version {meta['schema_version']} != {SCHEMA_VERSION}; rebuild required")
    if (meta["deployment_id"], meta["persona_id"]) != (tenant.deployment_id, tenant.persona_id):
        raise TenantMismatchError("index belongs to a different (deployment_id, persona_id)")


def build_index(path: str | Path, tenant: TenantKey, documents: Sequence[IndexDocument],
                provider: EmbeddingProvider) -> BuildReport:
    """Build or refresh the index. Same input -> status "unchanged" and no writes.

    All validation and embedding happen before the write transaction, so any
    failure leaves an existing index untouched.
    """
    path = Path(path)
    docs: list[IndexDocument] = []
    seen: set[str] = set()
    for raw in documents:
        d = raw.validated()
        if d.doc_id in seen:
            raise InvalidRecordError(f"duplicate doc_id {d.doc_id}")
        seen.add(d.doc_id)
        docs.append(d)
    excluded = sum(1 for d in docs if d.privacy == "never-surface")
    docs = sorted((d for d in docs if d.privacy != "never-surface"), key=lambda d: d.doc_id)
    profile = provider.profile
    hashes = [(d.doc_id, content_hash(d)) for d in docs]
    fp = fingerprint(tenant, profile.profile_id, hashes)

    old_vectors: dict[str, bytes] = {}
    if path.exists() and path.stat().st_size > 0:
        conn = _connect(path, readonly=True)
        try:
            meta = _read_meta(conn)
            if not meta:
                raise IndexCorruptError(f"{path} exists but is not an Orion index; refusing to overwrite")
            if "deployment_id" in meta and (meta["deployment_id"], meta.get("persona_id")) != (tenant.deployment_id, tenant.persona_id):
                raise TenantMismatchError("existing index belongs to a different tenant; refusing to overwrite")
            same_profile = meta.get("profile_id") == profile.profile_id
            if same_profile and meta.get("fingerprint") == fp:
                try:
                    verify_index(path, tenant)
                    return BuildReport("unchanged", fp, len(docs), 0, len(docs), excluded)
                except IndexCorruptError:
                    pass  # fall through to rebuild
            if same_profile and meta.get("schema_version") == SCHEMA_VERSION:
                try:
                    old_vectors = {h: v for h, v in conn.execute("SELECT content_hash, vec FROM vectors")}
                except sqlite3.DatabaseError:
                    old_vectors = {}
        finally:
            conn.close()

    # Embed what we cannot reuse (outside the write transaction).
    need = [(d, h) for d, (_, h) in zip(docs, hashes) if h not in old_vectors]
    fresh: dict[str, bytes] = {}
    if need:
        vecs = safe_embed(provider, [d.search_text for d, _ in need])
        fresh = {h: pack_vec(v) for (_, h), v in zip(need, vecs)}
    all_vecs = {**{h: old_vectors[h] for _, h in hashes if h in old_vectors}, **fresh}

    path.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect(path, readonly=False)
    try:
        conn.execute("BEGIN IMMEDIATE")
        for t in ("vectors", "fts_author", "fts_public", "docs", "meta"):
            conn.execute(f"DROP TABLE IF EXISTS {t}")
        for stmt in [s for s in _DDL.split(";\n") if s.strip()]:
            conn.execute(stmt)
        for d, (_, h) in zip(docs, hashes):
            cur = conn.execute(
                "INSERT INTO docs(doc_id, lane, privacy, lifecycle, text, search_text, citations, meta, content_hash) VALUES (?,?,?,?,?,?,?,?,?)",
                (d.doc_id, d.lane, d.privacy, d.lifecycle, d.text, d.search_text, _canon(list(d.citations)), _canon(d.meta), h))
            rid = cur.lastrowid
            conn.execute("INSERT INTO fts_author(rowid, search_text) VALUES (?,?)", (rid, d.search_text))
            if d.privacy == "public":
                conn.execute("INSERT INTO fts_public(rowid, search_text) VALUES (?,?)", (rid, d.search_text))
            conn.execute("INSERT INTO vectors(rowid, content_hash, vec) VALUES (?,?,?)", (rid, h, all_vecs[h]))
        conn.executemany("INSERT INTO meta(key, value) VALUES (?,?)", [
            ("schema_version", SCHEMA_VERSION), ("deployment_id", tenant.deployment_id), ("persona_id", tenant.persona_id),
            ("profile_id", profile.profile_id), ("dimensions", str(profile.dimensions)), ("fingerprint", fp)])
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return BuildReport("built", fp, len(docs), len(fresh), len(docs) - len(fresh), excluded)


def open_index(path: str | Path, tenant: TenantKey, provider: EmbeddingProvider | None = None) -> tuple[sqlite3.Connection, dict]:
    """Open read-only after cheap checks (schema, tenant, profile). Use verify_index for a full audit."""
    path = Path(path)
    if not path.exists():
        raise IndexNotBuiltError(f"no index at {path}")
    conn = _connect(path, readonly=True)
    try:
        meta = _read_meta(conn)
        _check_meta(meta, tenant)
        if provider is not None and meta["profile_id"] != provider.profile.profile_id:
            raise ProfileMismatchError(f"index built with {meta['profile_id']}, query provider is {provider.profile.profile_id}")
    except BaseException:
        conn.close()
        raise
    return conn, meta
