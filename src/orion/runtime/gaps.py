"""Typed answer classification and machine-readable reason codes (SPEC-v0.1 §6.3).

`classification` is a required field of every non-blocked answer. `reason.code` is
always one of REASON_CODES so callers and evals never parse prose.
"""

DOCUMENTED = "documented"
INFERENCE = "inference"
NOT_IN_RECORD = "not_in_record"
RETRIEVAL_UNCERTAIN = "retrieval_uncertain"
CLASSIFICATIONS = (DOCUMENTED, INFERENCE, NOT_IN_RECORD, RETRIEVAL_UNCERTAIN)

REASON_CODES = {
    DOCUMENTED: ("adopted_evidence_supports", "history_narrated"),
    INFERENCE: ("framework_inference_opted_in",),
    NOT_IN_RECORD: ("no_adopted_evidence", "unreviewed_quotes_only"),
    RETRIEVAL_UNCERTAIN: ("coverage_below_floor", "ambiguous_record", "critic_failed", "query_unusable", "no_supported_claim"),
}

MESSAGES = {
    "no_adopted_evidence": "The record contains no adopted material that answers that.",
    "unreviewed_quotes_only": "The record contains no adopted position on that; only unreviewed quotes exist, shown below as quotes, not as the author's position.",
    "coverage_below_floor": "Retrieved material did not meet the evidence coverage floor, so no answer is given.",
    "ambiguous_record": "The record is ambiguous here: competing or contested positions are shown with their citations; none is chosen.",
    "critic_failed": "A drafted answer failed the citation-entailment check twice, so no answer is given.",
    "query_unusable": "That request has no searchable terms.",
    "no_supported_claim": "No adopted claim was retrieved that supports an answer.",
    "framework_inference_opted_in": "Labeled inference, not a documented position: the record has no adopted answer. No inferred content is generated offline; the closest documented positions are listed separately.",
}


def reason(code: str, **detail) -> dict:
    return {"code": code, "detail": detail}
