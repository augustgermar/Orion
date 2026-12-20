"""Durable, tenant-keyed, consent-gated per-user memory (SPEC-v0.1 §6.4), stored in SQLite.

Rows and consent are keyed by the exact (deployment_id, persona_id, user_id) tuple; nothing is read or
written without a complete key, and every SQL statement filters on all three columns. Writes require
*stored* consent (grant before writing); consent is per tenant, revocable, persisted, and independent of
the pack. Users can inspect, export, edit, and delete (row or all). Retention (row cap, age, length) is
enforced at write and read time against the stored rows, so a fresh `MemoryStore` on the same file sees
exactly the same data and applies the same limits. Memory is never indexed or embedded and its content is
untrusted data.

`MemoryStore()` (no path) is an in-memory database for tests/ephemeral sessions; `MemoryStore(path)` is
durable across restarts. Not implemented: encryption at rest (a deployment/disk concern) and cross-process
write locking beyond SQLite's own.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

SCHEMA_VERSION = 1
_SCHEMA = """
CREATE TABLE IF NOT EXISTS consent(
  deployment_id TEXT NOT NULL, persona_id TEXT NOT NULL, user_id TEXT NOT NULL, granted_at TEXT NOT NULL,
  PRIMARY KEY (deployment_id, persona_id, user_id));
CREATE TABLE IF NOT EXISTS memory(
  deployment_id TEXT NOT NULL, persona_id TEXT NOT NULL, user_id TEXT NOT NULL, seq INTEGER NOT NULL,
  text TEXT NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY (deployment_id, persona_id, user_id, seq));
CREATE TABLE IF NOT EXISTS counters(
  deployment_id TEXT NOT NULL, persona_id TEXT NOT NULL, user_id TEXT NOT NULL, next_seq INTEGER NOT NULL,
  PRIMARY KEY (deployment_id, persona_id, user_id));
"""


class MemoryStoreError(ValueError):
    """Malformed input, unusable database, or schema mismatch. Always fails closed (nothing is read or written)."""


@dataclass(frozen=True, order=True)
class TenantKey:
    deployment_id: str
    persona_id: str
    user_id: str

    def __post_init__(self):
        if not all(isinstance(x, str) and x and x == x.strip() for x in (self.deployment_id, self.persona_id, self.user_id)):
            raise ValueError("complete tenant context is required")

    @property
    def parts(self) -> tuple[str, str, str]:
        return (self.deployment_id, self.persona_id, self.user_id)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _row_id(seq: int) -> str:
    return f"mem_{seq:06d}"


def _parse_row_id(row_id) -> int | None:
    if not isinstance(row_id, str) or not row_id.startswith("mem_") or not row_id[4:].isdigit():
        return None
    return int(row_id[4:])


class MemoryStore:
    def __init__(self, path: str | Path | None = None, *, max_rows: int = 50, max_age_days: float | None = None,
                 max_chars: int = 2000, clock: Callable[[], datetime] = _utcnow):
        if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1 or not isinstance(max_chars, int) or isinstance(max_chars, bool) or max_chars < 1:
            raise MemoryStoreError("invalid retention configuration")
        if max_age_days is not None and (isinstance(max_age_days, bool) or not isinstance(max_age_days, (int, float)) or max_age_days <= 0):
            raise MemoryStoreError("invalid retention configuration")
        if path is not None and not isinstance(path, (str, Path)):
            raise MemoryStoreError("path must be a string or Path")
        self.max_rows, self.max_age_days, self.max_chars, self._clock = max_rows, max_age_days, max_chars, clock
        self.path = None if path is None else Path(path)
        try:
            self._db = sqlite3.connect(":memory:" if self.path is None else str(self.path))
            self._db.execute("PRAGMA journal_mode=WAL" if self.path is not None else "PRAGMA journal_mode=MEMORY")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise MemoryStoreError(f"memory database schema_version {version} != {SCHEMA_VERSION}")
            with self._db:
                self._db.executescript(_SCHEMA)
                self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except sqlite3.Error as exc:
            raise MemoryStoreError(f"cannot open memory database: {exc}") from exc

    # lifecycle -----------------------------------------------------------
    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "MemoryStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @staticmethod
    def _key(tenant) -> TenantKey:
        if not isinstance(tenant, TenantKey):
            raise ValueError("complete tenant context is required")
        return tenant

    # consent -------------------------------------------------------------
    def grant_consent(self, tenant: TenantKey) -> None:
        t = self._key(tenant)
        with self._db:
            self._db.execute("INSERT OR IGNORE INTO consent VALUES (?,?,?,?)", (*t.parts, self._clock().isoformat()))

    def revoke_consent(self, tenant: TenantKey) -> None:
        t = self._key(tenant)
        with self._db:
            self._db.execute("DELETE FROM consent WHERE deployment_id=? AND persona_id=? AND user_id=?", t.parts)

    def has_consent(self, tenant: TenantKey) -> bool:
        t = self._key(tenant)
        return self._db.execute("SELECT 1 FROM consent WHERE deployment_id=? AND persona_id=? AND user_id=?", t.parts).fetchone() is not None

    # retention -----------------------------------------------------------
    def _expire(self, t: TenantKey) -> None:
        """Drop expired rows, and any row whose timestamp cannot be parsed (fail closed: unverifiable age == expired)."""
        if self.max_age_days is None:
            return
        cutoff = self._clock() - timedelta(days=self.max_age_days)
        dead = []
        for seq, created in self._db.execute("SELECT seq, created_at FROM memory WHERE deployment_id=? AND persona_id=? AND user_id=?", t.parts).fetchall():
            try:
                if datetime.fromisoformat(created) < cutoff:
                    dead.append(seq)
            except (TypeError, ValueError):
                dead.append(seq)
        if dead:
            with self._db:
                self._db.executemany("DELETE FROM memory WHERE deployment_id=? AND persona_id=? AND user_id=? AND seq=?", [(*t.parts, s) for s in dead])

    # read / write --------------------------------------------------------
    def read(self, tenant: TenantKey) -> list[dict]:
        t = self._key(tenant)
        self._expire(t)
        rows = self._db.execute("SELECT seq, text, created_at FROM memory WHERE deployment_id=? AND persona_id=? AND user_id=? ORDER BY seq", t.parts).fetchall()
        return [{"id": _row_id(s), "text": x, "created_at": c} for s, x, c in rows]

    def inspect(self, tenant: TenantKey) -> list[dict]:
        return self.read(tenant)

    def write(self, tenant: TenantKey, text: str, *, opted_in: bool | None = None) -> bool:
        """Persist only with stored consent. `opted_in` can only *withhold* (False); it can never grant consent."""
        t = self._key(tenant)
        if opted_in is False or not self.has_consent(t):
            return False
        if not isinstance(text, str) or not text.strip():
            raise ValueError("memory text must be non-empty")
        with self._db:  # one transaction: sequence bump + insert + row-cap trim
            n = (self._db.execute("SELECT next_seq FROM counters WHERE deployment_id=? AND persona_id=? AND user_id=?", t.parts).fetchone() or (1,))[0]
            self._db.execute("INSERT OR REPLACE INTO counters VALUES (?,?,?,?)", (*t.parts, n + 1))
            self._db.execute("INSERT INTO memory VALUES (?,?,?,?,?,?)", (*t.parts, n, text[: self.max_chars], self._clock().isoformat()))
        self._expire(t)
        with self._db:
            self._db.execute(
                "DELETE FROM memory WHERE deployment_id=? AND persona_id=? AND user_id=? AND seq NOT IN "
                "(SELECT seq FROM memory WHERE deployment_id=? AND persona_id=? AND user_id=? ORDER BY seq DESC LIMIT ?)",
                (*t.parts, *t.parts, self.max_rows))
        return True

    def edit(self, tenant: TenantKey, row_id: str, text: str) -> bool:
        t = self._key(tenant)
        if not isinstance(text, str) or not text.strip():
            raise ValueError("memory text must be non-empty")
        seq = _parse_row_id(row_id)
        if seq is None:
            return False
        self._expire(t)
        with self._db:
            cur = self._db.execute("UPDATE memory SET text=? WHERE deployment_id=? AND persona_id=? AND user_id=? AND seq=?",
                                   (text[: self.max_chars], *t.parts, seq))
        return cur.rowcount > 0

    def delete_row(self, tenant: TenantKey, row_id: str) -> bool:
        t = self._key(tenant)
        seq = _parse_row_id(row_id)
        if seq is None:
            return False
        with self._db:
            cur = self._db.execute("DELETE FROM memory WHERE deployment_id=? AND persona_id=? AND user_id=? AND seq=?", (*t.parts, seq))
        return cur.rowcount > 0

    def export(self, tenant: TenantKey) -> list[dict]:
        return self.read(tenant)

    def delete(self, tenant: TenantKey) -> None:
        """Delete all of this tenant's rows and its sequence counter (real removal, no tombstone). Consent is kept; revoke separately."""
        t = self._key(tenant)
        with self._db:
            self._db.execute("DELETE FROM memory WHERE deployment_id=? AND persona_id=? AND user_id=?", t.parts)
            self._db.execute("DELETE FROM counters WHERE deployment_id=? AND persona_id=? AND user_id=?", t.parts)
