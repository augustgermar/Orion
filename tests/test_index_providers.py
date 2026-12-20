import re
import subprocess
import sys
from pathlib import Path

import pytest

from orion.index import (BGE_M3_CANDIDATE, BgeM3Provider, EmbeddingError, HashedNgramEmbedder, ProviderNotConfigured)
from orion.index.providers import safe_embed

REPO = Path(__file__).resolve().parents[1]


class Bad:
    def __init__(self, fn, dims=3):
        from orion.index import EmbeddingProfile
        self.fn, self.profile = fn, EmbeddingProfile("t", "bad", "1", dims, None, "MIT", "test")

    def embed(self, texts):
        return self.fn(texts)


def test_bge_m3_profile_matches_adr_005_text():
    adr = (REPO / "DECISIONS.md").read_text()
    row = next(l for l in adr.splitlines() if l.startswith("| Embedding |"))
    # expected (from the ADR row) -> actual (from code)
    assert BGE_M3_CANDIDATE.model_id in row and "BAAI/bge-m3" == BGE_M3_CANDIDATE.model_id
    assert re.search(r"revision `([0-9a-f]{40})`", row).group(1) == BGE_M3_CANDIDATE.revision
    assert "1024 dimensions" in row and BGE_M3_CANDIDATE.dimensions == 1024
    assert "8192-token" in row and BGE_M3_CANDIDATE.max_tokens == 8192
    assert BGE_M3_CANDIDATE.license == "MIT"
    assert BGE_M3_CANDIDATE.status == "candidate"
    assert BGE_M3_CANDIDATE.profile_id.endswith("@5617a9f61b028005a4858fdac845db406aefb181#1024")


def test_importing_index_loads_no_model_or_network_library():
    code = (f"import sys; sys.path.insert(0, {str(REPO / 'src')!r}); import orion.index; "
            "bad = {'torch','transformers','huggingface_hub','sentence_transformers','FlagEmbedding','requests','urllib3','httpx'}; "
            "hit = sorted(m for m in sys.modules if m.split('.')[0] in bad); "
            "print(hit); sys.exit(1 if hit else 0)")
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_bge_m3_without_runtime_refuses_and_never_opens_a_socket(monkeypatch):
    import socket

    def boom(*a, **k):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket.socket, "connect", boom)
    with pytest.raises(ProviderNotConfigured):
        BgeM3Provider().embed(["x"])
    with pytest.raises(ProviderNotConfigured):
        safe_embed(BgeM3Provider(), ["x"])  # still a typed EmbeddingError subclass, not wrapped away


def test_bge_m3_uses_only_the_callable_it_is_given():
    p = BgeM3Provider(lambda texts: [[1.0] * 1024 for _ in texts])
    out = safe_embed(p, ["a", "b"])
    assert len(out) == 2 and len(out[0]) == 1024
    assert abs(sum(x * x for x in out[0]) - 1.0) < 1e-9


@pytest.mark.parametrize("fn,why", [
    (lambda t: [[1.0, 0, 0]], "count"),
    (lambda t: [[1.0, 0] for _ in t], "dims"),
    (lambda t: [[float("nan"), 0, 0] for _ in t], "nan"),
    (lambda t: [[float("inf"), 0, 0] for _ in t], "inf"),
    (lambda t: [[0.0, 0, 0] for _ in t], "zero"),
    (lambda t: [["a", 0, 0] for _ in t], "type"),
    (lambda t: (_ for _ in ()).throw(RuntimeError("down")), "raises"),
])
def test_bad_provider_output_is_a_typed_error(fn, why):
    with pytest.raises(EmbeddingError):
        safe_embed(Bad(fn), ["one", "two"])


def test_reference_embedder_is_deterministic_normalised_and_not_semantic():
    e = HashedNgramEmbedder(128)
    a1, a2 = e.embed(["harbour pilots"])[0], e.embed(["harbour pilots"])[0]
    assert a1 == a2

    def cos(x, y):
        v = safe_embed(e, [x, y])
        return sum(p * q for p, q in zip(*v))
    assert cos("harbour pilots", "harbour pilots") == pytest.approx(1.0)
    assert cos("pilot", "pilots") > cos("pilot", "volcano")      # surface similarity helps
    assert cos("boat", "ship") < 0.5                              # synonyms are NOT bridged (pins "not semantic")
