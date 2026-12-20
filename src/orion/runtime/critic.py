import re

def check_entailment(sentences: list[str], evidence: list[dict]) -> dict:
    texts = [str(x.get("text", "")).casefold() for x in evidence]
    results = []
    for sentence in sentences:
        words = re.findall(r"[a-z0-9]+", sentence.casefold())
        supported = bool(words) and any(sum(w in text for w in words) / len(words) >= .5 for text in texts)
        results.append({"sentence": sentence, "supported": supported, "evidence_ids": [x.get("id") for x in evidence] if supported else []})
    return {"passed": all(x["supported"] for x in results), "sentences": results}
