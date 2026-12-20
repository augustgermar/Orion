"""Orion M2 slice 1: SQLite FTS5 + embeddings index and deterministic retrieval."""

from .documents import (IndexDocument, TenantContext, TenantKey, documents_from_pack, documents_from_records,
                        normalize_privacy)
from .errors import *  # noqa: F401,F403
from .providers import (BGE_M3_CANDIDATE, BgeM3Provider, EmbeddingProfile, EmbeddingProvider, HashedNgramEmbedder)
from .retrieve import RetrievalConfig, parse_query, retrieve
from .store import BuildReport, build_index, verify_index
