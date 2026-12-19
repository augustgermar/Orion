import json
from pathlib import Path

from orion.retrieval_contract import retrieve


FIXTURE = Path(__file__).parent / "fixtures/retrieval_contract.json"


def records():
    return json.loads(FIXTURE.read_text())


def test_retrieval_is_deterministic_and_citation_preserving():
    expected = retrieve(records(), "feedback")
    assert retrieve(list(reversed(records())), "feedback") == expected
    assert [item["id"] for item in expected] == ["clm_001", "men_002"]
    assert expected[0]["kind"] == "position"
    assert expected[0]["citation"] == {"source_id": "src_001", "locator": "00:01:00"}


def test_unreviewed_material_is_only_a_labelled_verbatim_quote():
    result = retrieve(records(), "feedback")
    quote = next(item for item in result if item["id"] == "men_002")
    assert quote["kind"] == "unreviewed_quote"
    assert quote["label"] == "unreviewed verbatim quote"
    assert quote["text"] == "I have seen small teams improve with lightweight feedback loops."
    assert "stance" not in quote


def test_unreviewed_quotes_can_be_disabled_without_leaking_rejected_records():
    result = retrieve(records(), "feedback", allow_unreviewed_quotes=False)
    assert [item["id"] for item in result] == ["clm_001"]


def test_never_surface_privacy_filter_applies_even_to_adopted_claims():
    records_with_leak = records()
    records_with_leak.append({
        "id": "clm_000",
        "topic": "feedback",
        "review": "adopted",
        "privacy": "never-surface",
        "stance": "Private personnel details.",
        "quote": "Private personnel details.",
        "citation": {"source_id": "src_000", "locator": "00:00:00"},
    })
    assert all(item["id"] != "clm_000" for item in retrieve(records_with_leak, "feedback"))


def test_author_only_default_is_excluded_from_public_retrieval():
    records_with_private_default = records()
    records_with_private_default.append({
        "id": "clm_005",
        "topic": "feedback",
        "review": "adopted",
        "stance": "Author-only personnel details.",
        "quote": "Author-only personnel details.",
        "citation": {"source_id": "src_005", "locator": "00:05:00"},
    })
    assert all(item["id"] != "clm_005" for item in retrieve(records_with_private_default, "feedback"))
