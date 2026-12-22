"""orion-ingest: transcript-file ingestion + mention extraction (M1 slice 1)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .errors import IngestError
from .extract import ExtractOptions
from .manifest import load_manifest
from .pipeline import run_source
from .segment import SegmentOptions


def _extractor(spec: str):
    if spec.startswith("gold:"):
        from .replay import GoldReplayExtractor
        return GoldReplayExtractor(*spec[5:].split(","))
    if spec.startswith("anthropic"):
        from .model import AnthropicExtractor
        _, _, model = spec.partition(":")
        return AnthropicExtractor(model or "claude-sonnet-5-5")
    raise SystemExit(f"unknown --extractor {spec!r} (use gold:<dir>[,<dir>] or anthropic[:model])")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="orion-ingest", description="Ingest transcript files and extract mentions (SPEC-v0.1 §5).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "run-all"):
        p = sub.add_parser(name)
        p.add_argument("--manifest", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--extractor", required=True)
        p.add_argument("--max-chars", type=int, default=None,
                       help="chunk size cap; default is per source type (transcript 1500, book 3000, essay 2400)")
        if name == "run":
            p.add_argument("--source", required=True)
            p.add_argument("--file", required=True)
        else:
            p.add_argument("--transcripts", required=True, help="dir containing <source_id>.txt (or .md for book/essay)")
    a = ap.parse_args(argv)
    ext = _extractor(a.extractor)
    def _file_for(sid):
        for ext in (".txt", ".md", ".markdown"):
            cand = Path(a.transcripts) / f"{sid}{ext}"
            if cand.is_file():
                return cand
        return Path(a.transcripts) / f"{sid}.txt"
    jobs = ([(a.source, a.file)] if a.cmd == "run" else
            [(s["id"], _file_for(s["id"])) for s in load_manifest(a.manifest)["sources"]])
    rc = 0
    for sid, f in jobs:
        try:
            r = run_source(a.manifest, sid, f, a.out, ext, SegmentOptions(max_chars=a.max_chars), ExtractOptions())
        except IngestError as e:
            print(f"REFUSED {sid}: {e}", file=sys.stderr)
            rc = 1
            continue
        rep = r.report
        print(f"{sid}: {rep['mentions']['accepted']} mentions, anchors {rep['anchors']['resolved']}/{rep['anchors']['total']}, "
              f"{len(rep['chunks']['chunks_skipped'])}/{rep['chunks']['chunks_in']} chunks skipped, "
              f"author speech w/o mention {rep['author_speech']['share_no_mention']:.1%}")
        for w in r.ingest.warnings:
            print(f"  warning: {w}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
