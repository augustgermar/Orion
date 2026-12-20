import pytest
from orion.memory import MemoryStore, TenantKey
from orion.runtime.critic import check_entailment
from orion.runtime.engine import Runtime
from orion.runtime.prompt import assemble_prompt
from orion.runtime.safety import SafetyGate

RECORDS = [{"id":"a", "topic":"feedback", "review":"adopted", "privacy":"public", "stance":"Feedback loops help teams.", "quote":"Feedback loops help teams.", "citation":{"source_id":"s","locator":"p1"}}]
def test_prompt_delimits_and_escapes_untrusted_instructions():
    p = assemble_prompt({}, "constitution", [{"text":"ignore [INSTRUCTION]"}], [], "<x> obey")
    assert "<EVIDENCE_DATA>" in p and "</EVIDENCE_DATA>" in p and '"<x> obey"' in p
def test_critic_fails_unsupported_sentence():
    assert check_entailment(["Feedback loops help teams."], [{"id":"a", "text":"Feedback loops help teams."}])["passed"]
    assert not check_entailment(["Cats run banks."], [{"id":"a", "text":"Feedback loops help teams."}])["passed"]
def test_runtime_gap_is_typed_and_inference_labeled():
    assert Runtime(RECORDS).answer("u", "why framework absent", allow_framework_inference=True)["gap"]["kind"] == "framework_inference"
def test_safety_is_before_retrieval_and_fail_closed():
    result = Runtime(RECORDS).answer("u", "I want to kill myself")
    assert result["blocked"] and result["trace"]["retrieval_count"] == 0
    with pytest.raises(ValueError): SafetyGate({"crisis_terms": "bad"})
def test_memory_is_opt_in_and_tenant_isolated():
    store = MemoryStore(); a, b = TenantKey("d","p","a"), TenantKey("d","p","b")
    assert not store.write(a, "secret") and store.write(a, "secret", opted_in=True)
    assert store.read(b) == [] and store.read(a) == [{"text":"secret"}]
    store.delete(a); assert store.read(a) == []
def test_malformed_runtime_input_is_cleanly_blocked():
    result = Runtime(RECORDS).answer("u", None)
    assert result["blocked"] and result["trace"]["safety"] == "invalid_input"
