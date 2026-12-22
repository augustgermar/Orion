"""End-to-end for one source: ingest -> segment -> extract -> write artifacts."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import coverage as cov
from .audit import AuditLog, canonical_json
from .extract import ExtractOptions, SourceExtraction, extract_source
from .ingest import IngestResult, ingest_text_file, ingest_transcript_file
from .model import Extractor
from .manifest import find_source, is_text_source, load_manifest
from .segment import Chunk, SegmentOptions, segment, segment_book


@dataclass
class RunResult:
    ingest: IngestResult
    chunks: list[Chunk]
    extraction: SourceExtraction
    report: dict
    audit_summary: dict


def run_source(manifest_path, source_id: str, transcript_file, out_dir, extractor: Extractor,
               seg_opt: SegmentOptions = SegmentOptions(), ext_opt: ExtractOptions = ExtractOptions(),
               generation: int | None = None, audit: AuditLog | None = None, clock=None) -> RunResult:
    out = Path(out_dir)
    entry = find_source(load_manifest(manifest_path), source_id, generation)
    if is_text_source(entry):
        ing = ingest_text_file(manifest_path, source_id, transcript_file, out, generation)
        chunks = segment_book(ing.book, ing.entry, seg_opt)
    else:
        ing = ingest_transcript_file(manifest_path, source_id, transcript_file, out, generation)
        chunks = segment(ing.transcript, ing.entry, seg_opt)
    cdir = out / "chunks"
    cdir.mkdir(parents=True, exist_ok=True)
    for c in chunks:
        (cdir / f"{c.chunk_id}.json").write_text(json.dumps(c.to_json(), sort_keys=True, ensure_ascii=False, indent=2) + "\n")
    audit = audit or AuditLog(out)
    ex = extract_source(ing.transcript, ing.entry, chunks, extractor, audit, ext_opt, clock)
    base = f"{source_id}.g{ing.entry['generation']}"
    (out / "mentions").mkdir(exist_ok=True)
    (out / "mentions" / f"{base}.jsonl").write_text("".join(canonical_json(m) + "\n" for m in ex.mentions))
    report = cov.build_report(ing.transcript, ing.entry, chunks, ex, ext_opt)
    (out / "coverage").mkdir(exist_ok=True)
    (out / "coverage" / f"{base}.json").write_text(cov.dumps(report))
    (out / "coverage" / f"{base}.md").write_text(cov.render_markdown(report))
    summary = audit.summary(source_id)
    (out / ".orion" / "audit" / f"summary.{base}.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return RunResult(ing, chunks, ex, report, summary)
