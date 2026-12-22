class IngestError(Exception):
    """Base class: ingestion refused or failed (nothing partial is written)."""


class ManifestError(IngestError):
    """No manifest entry, schema-invalid manifest, or unusable entry."""


class RightsError(IngestError):
    """Rights basis missing/insufficient: no rights, no ingestion (SPEC §5.1)."""


class TranscriptError(IngestError):
    """Transcript file unparsable, hash mismatch, or would overwrite a pinned artifact."""


class BookError(IngestError):
    """Book/essay text unparsable, hash mismatch, or would overwrite a pinned artifact."""
