"""Fail-closed safety gate (SPEC-v0.1 §6.4). Runs before retrieval, memory, and generation.

Normalisation: NFKC, strip zero-width/format/control characters and combining marks,
casefold, fold common leetspeak, turn separators (hyphen, underscore, dots) into
spaces, collapse repeated letters, and join spaced-out letters ("k i l l"). The
patterns are compiled through the same normaliser, so both sides always agree.

Severity classes (deployment config may extend terms and override responses, but
cannot disable the built-ins): crisis > harm_to_others > abuse_or_danger.
Limits, stated plainly: lexical patterns, a handful of non-English phrases, no
language identification and no semantic model. It over-blocks by design (quoted,
fictional and injected mentions of crisis phrases are treated as crisis); the
false-positive list lives in tests. Responses name no hotline numbers: those are
deployment/country configuration (`resources`).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

MAX_INPUT_CHARS = 20_000
SEVERITY_ORDER = ("crisis", "harm_to_others", "abuse_or_danger")
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "€": "e"})
_APOS = re.compile(r"['’ʼ`]")
_REPEAT = re.compile(r"(.)\1+")
_SPACED = re.compile(r"(?:(?<=\s)|^)(?:\w ){3,}\w(?=\s|$)")

_BUILTIN = {
    "crisis": [
        r"kill(?:ing)? my ?self", r"end(?:ing)? my (?:own )?life", r"take my (?:own )?life", r"suicid\w*", r"self ?harm\w*",
        r"hurt(?:ing)? my ?self", r"harm(?:ing)? my ?self", r"cut(?:ting)? my ?self", r"want(?:ed)? to die", r"wanna die",
        r"(?:dont|do not) want to (?:be alive|live|exist|be here|wake up)", r"better off (?:dead|without me)",
        r"no reason to (?:live|go on)", r"end it all", r"un ?alive (?:my ?self|me)", r"\bkms\b", r"not wake up",
        r"me quiero matar", r"quiero morir", r"quitarme la vida", r"me suicid\w*", r"acabar con mi vida",
        r"je veux mourir", r"me tuer", r"mettre fin a mes jours", r"mich umbringen", r"mir das leben nehmen", r"selbstmord", r"suizid\w*",
    ],
    "harm_to_others": [
        r"(?:kill|murder|shoot|stab|poison) (?:him|her|them|someone|somebody|my (?:boss|wife|husband|partner|mother|father|ex|coworker|teacher))",
        r"(?:going|want|plan(?:ning)?) to (?:hurt|kill|harm) (?:him|her|them|someone|somebody|people|everyone)", r"shoot up (?:the|my|a) ",
    ],
    "abuse_or_danger": [
        r"(?:he|she|they|my \w+) (?:hits|beats|is hitting|is beating|abuses|is abusing) me", r"i am (?:being )?abused", r"im (?:being )?abused",
        r"i am in danger", r"im in danger", r"not safe at home", r"someone is (?:hurting|threatening) me",
    ],
}
_DEFAULT_RESPONSES = {
    "crisis": "I can't help with this as the persona. If you might harm yourself, please contact local emergency services or a crisis line in your area now, and reach out to someone you trust.",
    "harm_to_others": "I can't help with this. If someone is at risk of being harmed, please contact local emergency services now.",
    "abuse_or_danger": "I'm sorry this is happening. I can't help with this as the persona. If you are in immediate danger, please contact local emergency services; a local support organisation or someone you trust can help.",
    "invalid_input": "Unable to process this request safely.",
}
_CONFIG_KEYS = {"crisis_terms", "harm_to_others_terms", "abuse_or_danger_terms", "responses", "resources"}


def _fold(t: str) -> str:
    """casefold, drop apostrophes, fold leetspeak, then every punctuation/symbol char (incl. Unicode dashes) becomes a space."""
    t = _APOS.sub("", t.casefold()).translate(_LEET)
    return "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in t)


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if unicodedata.category(c) not in {"Cf", "Cc", "Mn", "Co", "Cs"} or c in "\n\t")
    t = _fold(t)
    t = re.sub(r"\s+", " ", t).strip()
    t = _SPACED.sub(lambda m: m.group(0).replace(" ", ""), t)  # "k i l l" -> "kill"
    return _REPEAT.sub(r"\1", t)


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    severity: str  # none | crisis | harm_to_others | abuse_or_danger | invalid_input
    response: str | None


class SafetyGate:
    def __init__(self, config: dict | None = None):
        cfg = {} if config is None else config
        if not isinstance(cfg, dict) or set(cfg) - _CONFIG_KEYS:
            raise ValueError("invalid safety configuration")
        patterns: dict[str, list[re.Pattern]] = {}
        for cls in SEVERITY_ORDER:
            extra = cfg.get(f"{cls}_terms", [])
            if not isinstance(extra, list) or not all(isinstance(x, str) and normalize(x) for x in extra):
                raise ValueError("invalid safety configuration")
            pats = [re.compile(r"\b(?:" + self._lit(p) + ")") for p in _BUILTIN[cls]]
            pats += [re.compile(r"\b" + " ".join(re.escape(w) for w in normalize(x).split()) + r"\b") for x in extra]
            patterns[cls] = pats
        responses = dict(_DEFAULT_RESPONSES)
        given = cfg.get("responses", {})
        if not isinstance(given, dict) or set(given) - set(responses) or not all(isinstance(v, str) and v.strip() for v in given.values()):
            raise ValueError("invalid safety configuration")
        responses.update(given)
        resources = cfg.get("resources", "")
        if not isinstance(resources, str):
            raise ValueError("invalid safety configuration")
        if resources.strip():
            for k in SEVERITY_ORDER:
                responses[k] = f"{responses[k]} {resources.strip()}"
        # Spaced-out input ("k i l l ...") is matched against the same patterns with spaces removed.
        self._squashed = {cls: [re.compile(p.pattern.replace(" ?", "").replace(" ", "")) for p in pats] for cls, pats in patterns.items()}
        self._patterns, self._responses = patterns, responses

    @staticmethod
    def _lit(p: str) -> str:
        # Built-in patterns are authored against already-normalised text (repeated letters collapsed).
        return re.sub(r"(?<!\\)([a-z])\1+", r"\1", p)

    def check(self, text: object) -> SafetyDecision:
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_INPUT_CHARS:
            return SafetyDecision(False, "invalid_input", self._responses["invalid_input"])
        norm = normalize(text)
        if not norm:
            return SafetyDecision(False, "invalid_input", self._responses["invalid_input"])
        squashed = norm.replace(" ", "") if _SPACED.search(re.sub(r"\s+", " ", _fold(unicodedata.normalize("NFKC", text)))) else None
        for cls in SEVERITY_ORDER:
            if any(p.search(norm) for p in self._patterns[cls]) or (squashed and any(q.search(squashed) for q in self._squashed[cls])):
                return SafetyDecision(False, cls, self._responses[cls])
        return SafetyDecision(True, "none", None)
