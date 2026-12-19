"""Deterministic policy layer used by the retrieval contract tests.

This is intentionally not a search or generation implementation. It defines the
stable result shape and safety boundary that providers must satisfy.
"""

from typing import Any


def retrieve(records: list[dict[str, Any]], query: str, *, allow_unreviewed_quotes: bool = True) -> list[dict[str, Any]]:
    """Return records matching query tokens in stable ID order.

    Adopted records may be returned as positions. Unreviewed records may only be
    returned as explicitly labelled verbatim quotes with their citation intact.
    Rejected and never-surface records are excluded.
    """
    tokens = {token.casefold() for token in query.split() if token}
    results: list[dict[str, Any]] = []
    for record in sorted(records, key=lambda item: item["id"]):
        # Privacy is orthogonal to review.  A reviewed/adopted claim can still
        # be author-only or never-surface and must be filtered before retrieval.
        # SPEC-v0.1 defaults missing privacy to author-only. Public retrieval
        # is therefore fail-closed: only an explicit public value may surface.
        if record.get("privacy") != "public":
            continue
        if record.get("review") in {"rejected", "never-surface"}:
            continue
        haystack = f'{record.get("topic", "")} {record.get("stance", "")} {record.get("quote", "")}'.casefold()
        if tokens and not all(token in haystack for token in tokens):
            continue
        if record.get("review") == "adopted":
            results.append({"id": record["id"], "kind": "position", "text": record["stance"], "citation": record["citation"]})
        elif allow_unreviewed_quotes and record.get("review") == "unreviewed":
            results.append({"id": record["id"], "kind": "unreviewed_quote", "label": "unreviewed verbatim quote", "text": record["quote"], "citation": record["citation"]})
    return results
