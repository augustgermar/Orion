"""Provider-neutral embedding interface and profiles.

SPEC-v0.1 §6.5: the embedding model is independent of the generation model and
a hosted embedding API is never the normative baseline. ADR-005 records BGE-M3
as a *candidate* profile only; nothing here downloads or runs it.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from typing import Callable, Protocol, Sequence, runtime_checkable

from .errors import EmbeddingError, ProviderNotConfigured


@dataclass(frozen=True)
class EmbeddingProfile:
    provider: str
    model_id: str
    revision: str
    dimensions: int
    max_tokens: int | None
    license: str
    status: str  # "candidate" | "reference" | "test"
    notes: str = ""

    @property
    def profile_id(self) -> str:
        return f"{self.provider}:{self.model_id}@{self.revision}#{self.dimensions}"


@runtime_checkable
class EmbeddingProvider(Protocol):
    profile: EmbeddingProfile

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


# ADR-005, embedding row. Pin copied verbatim; adoption is August's decision and
# gated on target-machine benchmarks and digest verification (unmeasured here).
BGE_M3_CANDIDATE = EmbeddingProfile(
    provider="local-bge-m3",
    model_id="BAAI/bge-m3",
    revision="5617a9f61b028005a4858fdac845db406aefb181",
    dimensions=1024,
    max_tokens=8192,
    license="MIT",
    status="candidate",
    notes="ADR-005 candidate; dense embeddings only; quality and throughput unmeasured.",
)


class BgeM3Provider:
    """Adapter shell for the ADR-005 candidate.

    It never imports a model library and never touches the network. A caller who
    has independently obtained and verified the pinned weights supplies
    ``encode`` (texts -> vectors). Without it, ``embed`` raises.
    """

    profile = BGE_M3_CANDIDATE

    def __init__(self, encode: Callable[[Sequence[str]], Sequence[Sequence[float]]] | None = None):
        self._encode = encode

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if self._encode is None:
            raise ProviderNotConfigured(
                "BGE-M3 is a candidate profile (ADR-005); no runtime is wired in and no model is downloaded. "
                "Pass an `encode` callable backed by the pinned revision after August's adoption decision."
            )
        return [list(v) for v in self._encode(list(texts))]


_WORD = re.compile(r"\w+", re.UNICODE)


class HashedNgramEmbedder:
    """Deterministic CI reference provider (feature hashing of words + char trigrams).

    This is NOT semantic: it rewards shared surface forms (so it helps with
    morphology/typos), and cannot paraphrase. It exists so index/retrieval code
    can be tested without a model. It must never be reported as a quality baseline.
    """

    def __init__(self, dimensions: int = 256):
        self.profile = EmbeddingProfile(
            provider="orion-ref", model_id="hashed-ngram-v1", revision="1", dimensions=dimensions,
            max_tokens=None, license="MIT", status="reference",
            notes="Lexical feature hashing for tests; not a semantic model.",
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.profile.dimensions
            for word in _WORD.findall(text.casefold()):
                for feat in [f"w:{word}"] + [f"g:{p[i:i + 3]}" for p in [f"^{word}$"] for i in range(max(1, len(p) - 2))]:
                    h = hashlib.sha256(feat.encode()).digest()
                    idx = int.from_bytes(h[:4], "big") % self.profile.dimensions
                    vec[idx] += 1.0 if h[4] & 1 else -1.0
            out.append(vec)
        return out


def validate_vectors(provider: EmbeddingProvider, texts: Sequence[str], vectors: Sequence[Sequence[float]]) -> list[list[float]]:
    """Check provider output and L2-normalise. Raises EmbeddingError on any defect."""
    dims = provider.profile.dimensions
    if len(vectors) != len(texts):
        raise EmbeddingError(f"provider returned {len(vectors)} vectors for {len(texts)} texts")
    result = []
    for i, vec in enumerate(vectors):
        if len(vec) != dims:
            raise EmbeddingError(f"vector {i} has {len(vec)} dims, profile declares {dims}")
        if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in vec):
            raise EmbeddingError(f"vector {i} contains non-finite values")
        norm = math.sqrt(sum(x * x for x in vec))
        if norm == 0.0:
            raise EmbeddingError(f"vector {i} has zero norm")
        result.append([x / norm for x in vec])
    return result


def safe_embed(provider: EmbeddingProvider, texts: Sequence[str]) -> list[list[float]]:
    try:
        raw = provider.embed(list(texts))
    except EmbeddingError:
        raise
    except Exception as exc:  # provider bugs/outages become typed errors
        raise EmbeddingError(f"provider {provider.profile.profile_id} failed: {exc}") from exc
    return validate_vectors(provider, texts, raw)
