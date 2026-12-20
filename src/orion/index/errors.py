"""Typed errors for the M2 index. Everything fails loudly and closed."""


class OrionIndexError(Exception):
    """Base class (named to avoid shadowing the builtin IndexError)."""


class InvalidRecordError(OrionIndexError):
    """A record cannot be indexed (bad/unknown privacy, bad lane, duplicate id, ...)."""


class TenantContextError(OrionIndexError):
    """Tenant context is missing or malformed. Retrieval never runs without it."""


class TenantMismatchError(OrionIndexError):
    """The index file belongs to a different (deployment_id, persona_id)."""


class IndexNotBuiltError(OrionIndexError):
    """No index (or no valid metadata) at the given path."""


class IndexCorruptError(OrionIndexError):
    """Stored rows do not match the recorded fingerprint / schema."""


class ProfileMismatchError(OrionIndexError):
    """Query-time embedding profile differs from the profile the index was built with."""


class EmbeddingError(OrionIndexError):
    """A provider returned unusable output or failed."""


class ProviderNotConfigured(EmbeddingError):
    """A candidate provider has no approved runtime wired in (no download is attempted)."""


class QueryError(OrionIndexError):
    """The query or retrieval config is unusable."""
