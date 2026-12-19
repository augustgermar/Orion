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
