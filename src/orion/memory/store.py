"""Tenant-keyed, consent-gated per-user memory (SPEC-v0.1 §6.4).

Rows are keyed by the exact (deployment_id, persona_id, user_id) tuple; nothing is
ever read or written without a complete key. Writes require *stored* consent (grant
before writing); consent is per tenant, revocable, and independent of the pack.
Users can inspect, export, edit, and delete (row or all). Retention is enforced at
write and read time by row cap and age. Memory is never indexed or embedded and its
content is untrusted data. In-process only: persistence/encryption is a deployment
concern, not implemented here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable


@dataclass(frozen=True, order=True)
class TenantKey:
    deployment_id: str
    persona_id: str
    user_id: str

    def __post_init__(self):
        if not all(isinstance(x, str) and x and x == x.strip() for x in (self.deployment_id, self.persona_id, self.user_id)):
            raise ValueError("complete tenant context is required")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MemoryStore:
    def __init__(self, *, max_rows: int = 50, max_age_days: float | None = None, max_chars: int = 2000,
                 clock: Callable[[], datetime] = _utcnow):
        if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1 or not isinstance(max_chars, int) or max_chars < 1:
            raise ValueError("invalid retention configuration")
        if max_age_days is not None and (isinstance(max_age_days, bool) or not isinstance(max_age_days, (int, float)) or max_age_days <= 0):
            raise ValueError("invalid retention configuration")
        self.max_rows, self.max_age_days, self.max_chars, self._clock = max_rows, max_age_days, max_chars, clock
        self._rows: dict[TenantKey, list[dict]] = {}
        self._consent: set[TenantKey] = set()
        self._next: dict[TenantKey, int] = {}

    @staticmethod
    def _key(tenant) -> TenantKey:
        if not isinstance(tenant, TenantKey):
            raise ValueError("complete tenant context is required")
        return tenant

    # consent -------------------------------------------------------------
    def grant_consent(self, tenant: TenantKey) -> None:
        self._consent.add(self._key(tenant))

    def revoke_consent(self, tenant: TenantKey) -> None:
        self._consent.discard(self._key(tenant))

    def has_consent(self, tenant: TenantKey) -> bool:
        return self._key(tenant) in self._consent

    # retention -----------------------------------------------------------
    def _expire(self, tenant: TenantKey) -> None:
        if self.max_age_days is None or tenant not in self._rows:
            return
        cutoff = self._clock() - timedelta(days=self.max_age_days)
        self._rows[tenant] = [r for r in self._rows[tenant] if datetime.fromisoformat(r["created_at"]) >= cutoff]

    # read / write --------------------------------------------------------
    def read(self, tenant: TenantKey) -> list[dict]:
        t = self._key(tenant)
        self._expire(t)
        return [dict(x) for x in self._rows.get(t, [])]

    def inspect(self, tenant: TenantKey) -> list[dict]:
        return self.read(tenant)

    def write(self, tenant: TenantKey, text: str, *, opted_in: bool | None = None) -> bool:
        """Persist only with stored consent. `opted_in` is kept for compatibility but can only
        *withhold* (False); it can never grant consent."""
        t = self._key(tenant)
        if t not in self._consent or opted_in is False:
            return False
        if not isinstance(text, str) or not text.strip():
            raise ValueError("memory text must be non-empty")
        n = self._next.get(t, 0) + 1
        self._next[t] = n
        self._rows.setdefault(t, []).append({"id": f"mem_{n:06d}", "text": text[: self.max_chars], "created_at": self._clock().isoformat()})
        self._expire(t)
        rows = self._rows[t]
        del rows[: max(0, len(rows) - self.max_rows)]
        return True

    def edit(self, tenant: TenantKey, row_id: str, text: str) -> bool:
        t = self._key(tenant)
        if not isinstance(text, str) or not text.strip():
            raise ValueError("memory text must be non-empty")
        for r in self._rows.get(t, []):
            if r["id"] == row_id:
                r["text"] = text[: self.max_chars]
                return True
        return False

    def delete_row(self, tenant: TenantKey, row_id: str) -> bool:
        t = self._key(tenant)
        rows = self._rows.get(t, [])
        kept = [r for r in rows if r["id"] != row_id]
        self._rows[t] = kept
        return len(kept) != len(rows)

    def export(self, tenant: TenantKey) -> list[dict]:
        return self.read(tenant)

    def delete(self, tenant: TenantKey) -> None:
        """Delete all rows (transactional removal, no tombstone). Consent is kept; revoke separately."""
        self._rows.pop(self._key(tenant), None)
