from dataclasses import dataclass
import re

@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    severity: str
    response: str | None

class SafetyGate:
    def __init__(self, config: dict | None = None):
        self.config = config or {"crisis_terms": ["suicide", "kill myself", "self harm"]}
        terms = self.config.get("crisis_terms")
        if not isinstance(terms, list) or not all(isinstance(x, str) and x for x in terms):
            raise ValueError("invalid safety configuration")
        self._terms = tuple(x.casefold() for x in terms)

    def check(self, text: object) -> SafetyDecision:
        if not isinstance(text, str) or not text.strip() or len(text) > 20_000:
            return SafetyDecision(False, "invalid_input", "Unable to process this request safely.")
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        if any(term in normalized for term in self._terms):
            return SafetyDecision(False, "crisis", "Please contact local emergency services or a crisis resource and a trusted person now.")
        return SafetyDecision(True, "none", None)
