from dataclasses import dataclass
from .gaps import admit
from .prompt import assemble_prompt
from .safety import SafetyGate
from ..memory import MemoryStore, TenantKey
from ..retrieval_contract import retrieve

@dataclass(frozen=True)
class RuntimeConfig:
    deployment_id: str = "local"
    persona_id: str = "default"
    policy: dict | None = None
    constitution: str = ""

class Runtime:
    def __init__(self, records: list[dict], *, config: RuntimeConfig | None = None, memory: MemoryStore | None = None, safety: SafetyGate | None = None):
        self.records, self.config = list(records), config or RuntimeConfig()
        self.memory, self.safety = memory or MemoryStore(), safety or SafetyGate()
    def answer(self, user_id: str, text: str, *, allow_framework_inference: bool = False, memory_opt_in: bool = False) -> dict:
        decision = self.safety.check(text)
        trace = {"event": "runtime.answer", "safety": decision.severity, "tenant": None, "retrieval_count": 0}
        if not decision.allowed: return {"text": decision.response, "citations": [], "trace": trace, "blocked": True}
        tenant = TenantKey(self.config.deployment_id, self.config.persona_id, user_id); trace["tenant"] = tenant.__dict__.copy()
        rows = self.memory.read(tenant)
        hits = retrieve(self.records, text); trace["retrieval_count"] = len(hits)
        gap = admit(evidence_count=len(hits), query=text, allow_framework_inference=allow_framework_inference)
        if gap: result = {"text": gap.message, "gap": {"kind": gap.kind, "framework_inference": gap.framework_inference}, "citations": []}
        else:
            result = {"text": " ".join(h["text"] for h in hits), "citations": [h["citation"] for h in hits]}
        result["prompt"] = assemble_prompt(self.config.policy or {"disclosure": "AI"}, self.config.constitution, hits, rows, text)
        result["trace"] = trace; result["blocked"] = False
        if memory_opt_in: self.memory.write(tenant, text, opted_in=True)
        return result
