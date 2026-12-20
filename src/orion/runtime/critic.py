"""Deterministic sentence-level entailment critic (SPEC-v0.1 §6.3).

Conservative by design: false rejections route to gap admission, false passes are
the failure we refuse. It is lexical, not semantic: it checks, per sentence and
against *only the evidence that sentence cites*,
  * the citation exists, is retrievable support, and is not an unreviewed quote;
  * content-word coverage by a single cited item (no union across items);
  * polarity (negation) agreement, so contradictions fail;
  * quantifier agreement (never / always / sometimes ...), so qualifier reversal fails;
  * conditional markers (only / unless / except ...) are not dropped;
  * a superseded claim is not asserted as current;
  * every qualifier of every cited claim is carried by the answer;
  * ANY cited item that contradicts (polarity) or reverses a qualifier fails the whole sentence, even when
    another cited item supports it; those IDs are reported in `contradicted_ids`, never dropped;
  * speaker attribution: a cited item whose stored speaker/role metadata says the author did not assert the
    passage (`wrong_speaker`), or carries no such metadata (`speaker_unknown`), fails the sentence the same way.
Not covered: true paraphrase, and speaker attribution finer than the chunk/claim-evidence metadata the index
stores. A model-backed critic is a deployment concern.
"""

from __future__ import annotations

import re

_WORD = re.compile(r"\w+", re.UNICODE)
_STOP = frozenset("a an the and or of to in on at by for with is are was were be been it its this that these those as do does did "
                  "should would could can will i you we they he she them their our your my so but if than then there here from "
                  "d s t ll re ve".split())
_NEG = frozenset({"not", "no", "never", "cannot", "nothing", "none", "nobody", "neither", "nor", "without", "nt"})
_UNIVERSAL = frozenset({"always", "every", "everyone", "everything", "all", "each", "invariably", "universalmark"})
_PARTIAL = frozenset({"sometimes", "often", "usually", "most", "mostly", "some", "generally", "typically", "occasionally",
                      "rarely", "seldom", "may", "might", "perhaps", "maybe"})
_COND = frozenset({"only", "unless", "except", "provided", "if", "when", "whenever", "whereas"})
_NO_EXC = re.compile(r"\b(?:without|with no|no) exceptions?\b")

SENTENCE_REASONS = ("no_citation", "unknown_evidence", "cites_unreviewed", "too_short", "low_coverage", "contradiction",
                    "qualifier_reversal", "qualifier_dropped", "superseded_claim_as_current", "qualifier_mismatch",
                    "wrong_speaker", "speaker_unknown")
# A cited item with one of these verdicts poisons the sentence: it cannot be offset by another supporting citation.
HARD_FAIL = ("contradiction", "qualifier_reversal", "wrong_speaker", "speaker_unknown")


def _tokens(text: str) -> list[str]:
    s = _NO_EXC.sub(" universalmark ", str(text).casefold().replace("n't", " nt").replace("’t", " nt"))
    return _WORD.findall(s)


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _profile(text: str) -> dict:
    toks = _tokens(text)
    content = {_stem(t) for t in toks if t not in _STOP and t not in _NEG and t not in _UNIVERSAL and t not in _PARTIAL
               and t not in _COND}
    # "never" is both negation and a universal-negative quantifier.
    return {
        "content": content,
        "neg": sum(t in _NEG for t in toks) % 2,
        "universal": {t for t in toks if t in _UNIVERSAL or t == "never"},
        "partial": {t for t in toks if t in _PARTIAL},
        "cond": {t for t in toks if t in _COND},
    }


def _norm(text: str) -> str:
    return " ".join(_WORD.findall(str(text).casefold()))


def _judge(sent_p: dict, sup_p: dict) -> str | None:
    """None when this single support item entails the sentence; else a reason code."""
    if len(sent_p["content"]) < 2:
        return "too_short"
    if len(sent_p["content"] & sup_p["content"]) / len(sent_p["content"]) < 0.85:
        return "low_coverage"
    if sent_p["neg"] != sup_p["neg"]:
        return "contradiction"
    s_univ, e_univ = sent_p["universal"], sup_p["universal"]
    if (s_univ - e_univ) or (sent_p["partial"] and e_univ and not sup_p["partial"]):
        return "qualifier_reversal"
    if sup_p["cond"] - sent_p["cond"]:
        return "qualifier_dropped"
    return None


def author_voice(item: dict, claim_id: str | None = None) -> bool | None:
    """Did the author assert this cited passage/claim? True/False from stored metadata, None when there is none.

    `cited_as` ([{claim_id, role, speaker}], from the adopted claim's own evidence entries) is span-level and wins;
    when the sentence names its claim only that claim's entries count. Otherwise the source manifest's `speakers`
    ([{label, is_author}]) decides."""
    entries = item.get("cited_as")
    if isinstance(entries, list) and entries:
        if claim_id is not None:
            own = [e for e in entries if isinstance(e, dict) and e.get("claim_id") == claim_id]
            entries = own or entries
        return any(isinstance(e, dict) and e.get("role") == "asserts" and e.get("speaker") == "author" for e in entries)
    flags = [s.get("is_author") for s in item.get("speakers") or [] if isinstance(s, dict) and isinstance(s.get("is_author"), bool)]
    return any(flags) if flags else None


def check_entailment(sentences: list[dict], support: dict[str, dict], *, non_support_ids: frozenset | set = frozenset()) -> dict:
    """sentences: [{"text", "evidence_ids", "kind"?: "claim"|"qualifier", "temporal"?: "current"|"historical"}].
    support: id -> {"id", "kind": "position"|"evidence", "text", "lifecycle", "qualifiers": [str]}.
    Returns {"passed", "sentences": [...per-sentence...], "issues": [...answer-level...]}; every failure carries a reason code."""
    results, cited_claims, carried = [], set(), {}
    for raw in sentences:
        text = raw.get("text") if isinstance(raw, dict) else None
        ids = raw.get("evidence_ids") if isinstance(raw, dict) else None
        res = {"sentence": text, "supported": False, "evidence_ids": [], "cited_ids": [], "contradicted_ids": [], "misattributed_ids": [], "reasons": []}
        results.append(res)
        if not isinstance(text, str) or not text.strip() or not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            res["reasons"].append("no_citation")
            continue
        if any(i in non_support_ids for i in ids):
            res["reasons"].append("cites_unreviewed")
        if any(i not in support and i not in non_support_ids for i in ids):
            res["reasons"].append("unknown_evidence")
        usable = [support[i] for i in ids if i in support]
        if not usable and not res["reasons"]:
            res["reasons"].append("no_citation")
        res["cited_ids"] = list(dict.fromkeys(ids))
        if res["reasons"]:
            continue
        kind = raw.get("kind", "claim")
        if kind == "qualifier":
            hits = [u for u in usable if any(_norm(text) == _norm(q) for q in u.get("qualifiers", []) or [])]
            if hits:
                res["supported"], res["evidence_ids"] = True, [u["id"] for u in hits]
                for u in hits:
                    carried.setdefault(u["id"], set()).add(_norm(text))
            else:
                res["reasons"].append("qualifier_mismatch")
            continue
        sent_p = _profile(text)
        supporters, fails, hard = [], [], []
        for u in usable:
            why = _judge(sent_p, _profile(u.get("text", "")))
            if why is None:  # lexically entails: now attribute it to a speaker
                voice = author_voice(u, raw.get("claim_id"))
                why = "wrong_speaker" if voice is False else "speaker_unknown" if voice is None else None
            if why in HARD_FAIL:
                hard.append((u["id"], why))
            (fails if why else supporters).append(why or u["id"])
        if raw.get("temporal", "current") == "current":
            supporters = [i for i in supporters if support[i].get("lifecycle") != "superseded"]
            if not supporters and not fails:
                fails.append("superseded_claim_as_current")
        if hard:  # any contradicting / reversing / mis-attributed citation fails the sentence; keep the IDs visible
            res["contradicted_ids"] = [i for i, w in hard if w in ("contradiction", "qualifier_reversal")]
            res["misattributed_ids"] = [i for i, w in hard if w in ("wrong_speaker", "speaker_unknown")]
            res["evidence_ids"] = supporters
            res["reasons"].append(min((w for _, w in hard), key=HARD_FAIL.index))
        elif supporters:
            res["supported"], res["evidence_ids"] = True, supporters
            cited_claims.update(i for i in supporters if support[i].get("kind") == "position")
        else:
            # Report the most specific failure (contradiction/reversal outrank plain low coverage).
            order = ("contradiction", "qualifier_reversal", "wrong_speaker", "speaker_unknown", "qualifier_dropped", "superseded_claim_as_current", "low_coverage", "too_short")
            res["reasons"].append(min(fails, key=order.index) if fails else "low_coverage")
    issues = []
    for cid in sorted(cited_claims):
        for q in support[cid].get("qualifiers", []) or []:
            if _norm(q) not in carried.get(cid, set()):
                issues.append({"code": "qualifier_dropped", "claim_id": cid, "qualifier": q})
    passed = bool(results) and all(r["supported"] for r in results) and not issues
    return {"passed": passed, "sentences": results, "issues": issues}
