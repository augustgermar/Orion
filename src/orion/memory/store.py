from dataclasses import dataclass

@dataclass(frozen=True, order=True)
class TenantKey:
    deployment_id: str
    persona_id: str
    user_id: str
    def __post_init__(self):
        if not all(isinstance(x, str) and x for x in (self.deployment_id, self.persona_id, self.user_id)):
            raise ValueError("complete tenant context is required")

class MemoryStore:
    def __init__(self): self._rows: dict[TenantKey, list[dict]] = {}
    def read(self, tenant: TenantKey) -> list[dict]: return [dict(x) for x in self._rows.get(tenant, [])]
    def write(self, tenant: TenantKey, text: str, *, opted_in: bool = False) -> bool:
        if not opted_in: return False
        if not isinstance(text, str) or not text: raise ValueError("memory text must be non-empty")
        self._rows.setdefault(tenant, []).append({"text": text})
        return True
    def export(self, tenant: TenantKey) -> list[dict]: return self.read(tenant)
    def delete(self, tenant: TenantKey) -> None: self._rows.pop(tenant, None)
