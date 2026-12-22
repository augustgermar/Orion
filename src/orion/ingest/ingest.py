"""Transcript-file ingestion: manifest + rights gate -> pinned transcript (SPEC-v0.1 §5.1)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import book as bk
from . import manifest as mf
from . import transcript as tr
from .errors import BookError, ManifestError, TranscriptError


@dataclass
class IngestResult:
    entry: dict
    transcript: tr.Transcript
    pinned_path: Path
    warnings: list[str] = field(default_factory=list)
    book: bk.Book | None = None  # set for book/essay sources; transcript is its turn-shaped view


def ingest_transcript_file(manifest_path, source_id: str, file_path, out_dir, generation: int | None = None) -> IngestResult:
    """Refuses (raising) unless: manifest entry exists, rights OK, media_hash matches the file bytes,
    labels are declared, and any manifest-pinned transcript_hash equals the parsed transcript's."""
    manifest = mf.load_manifest(manifest_path)
    entry = mf.find_source(manifest, source_id, generation)
    mf.check_rights(entry)
    fp = Path(file_path)
    if not fp.is_file():
        raise TranscriptError(f"{source_id}: transcript file not found: {fp}")
    raw = fp.read_bytes()
    t = tr.build_transcript(raw, entry)
    if t.media_hash != entry["media_hash"]:
        raise ManifestError(f"{source_id}: media_hash in manifest does not match file bytes "
                            f"(manifest {entry['media_hash'][:19]}…, file {t.media_hash[:19]}…); "
                            "a changed source is a new generation, not an edit")
    pinned = entry["transcript"]["transcript_hash"]
    if pinned != t.transcript_hash:
        raise TranscriptError(f"{source_id}: transcript_hash differs from manifest pin "
                              f"({pinned[:19]}… vs {t.transcript_hash[:19]}…); register a new generation")
    warnings = []
    for other in manifest["sources"]:
        if other["id"] != source_id and other["media_hash"] == entry["media_hash"]:
            warnings.append(f"duplicate media_hash with {other['id']} g{other['generation']}")
    if entry.get("holdout"):
        warnings.append("source is holdout: must not feed pack evidence until the final-build protocol (SPEC §7.1)")
    path = tr.pin(t, out_dir)
    return IngestResult(entry=entry, transcript=t, pinned_path=path, warnings=warnings)


def ingest_text_file(manifest_path, source_id: str, file_path, out_dir, generation: int | None = None) -> IngestResult:
    """Book/essay analogue of ingest_transcript_file: same gates, text_hash pin instead
    of transcript_hash, no manifest speakers (attribution comes from structure)."""
    manifest = mf.load_manifest(manifest_path)
    entry = mf.find_source(manifest, source_id, generation)
    if not mf.is_text_source(entry):
        raise BookError(f"{source_id}: type {entry.get('type')!r} is not a book/essay text source")
    mf.check_rights(entry)
    fp = Path(file_path)
    if not fp.is_file():
        raise BookError(f"{source_id}: book text file not found: {fp}")
    raw = fp.read_bytes()
    book = bk.build_book(raw, entry, fp.name)
    if book.media_hash != entry["media_hash"]:
        raise ManifestError(f"{source_id}: media_hash in manifest does not match file bytes "
                            f"(manifest {entry['media_hash'][:19]}…, file {book.media_hash[:19]}…); "
                            "a changed source is a new generation, not an edit")
    pinned = entry["text"]["text_hash"]
    if pinned != book.text_hash:
        raise BookError(f"{source_id}: text_hash differs from manifest pin "
                        f"({pinned[:19]}… vs {book.text_hash[:19]}…); register a new generation")
    warnings = []
    for other in manifest["sources"]:
        if other["id"] != source_id and other["media_hash"] == entry["media_hash"]:
            warnings.append(f"duplicate media_hash with {other['id']} g{other['generation']}")
    if entry.get("holdout"):
        warnings.append("source is holdout: must not feed pack evidence until the final-build protocol (SPEC §7.1)")
    excluded = sum(1 for b in book.blocks if b.role == "editor")
    if excluded:
        warnings.append(f"{excluded} editor/front-matter block(s) excluded from segmentation")
    path = bk.pin_book(book, out_dir)
    return IngestResult(entry=entry, transcript=book.as_transcript(), pinned_path=path,
                        warnings=warnings, book=book)
