"""Transcript files -> pinned immutable artifacts (SPEC-v0.1 §3, §5.2).

Text transcript format (one turn per paragraph/line):

    [00:14:32 conf=0.71 overlap=0.14] LABEL: what they said
    continuation lines belong to the same turn

The bracket prefix is optional (timestamp = first bare token). Missing conf/overlap
default to 1.0 / 0.0: a text source has no acoustic uncertainty (author-supplied labels).
Canonical text = LF newlines, trailing whitespace stripped, single final newline.
transcript_hash = sha256(canonical text, UTF-8). Chunk offsets index the canonical text.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import TranscriptError

PARSER_VERSION = "txt-0.1"
_TURN = re.compile(r"^(?:\[(?P<meta>[^\]]*)\]\s*)?(?P<label>[A-Z][A-Z0-9_]*):[ \t]*(?P<rest>.*)$")


@dataclass(frozen=True)
class Turn:
    index: int
    label: str
    start: int  # offsets into canonical text, half-open, from line start (incl. bracket prefix)
    end: int
    body_start: int  # offset of the first character after "LABEL: "
    line_start: int  # 1-based
    line_end: int
    ts: str | None
    conf: float
    overlap: float


@dataclass(frozen=True)
class Transcript:
    source_id: str
    generation: int
    text: str
    transcript_hash: str
    media_hash: str
    turns: tuple[Turn, ...] = field(default_factory=tuple)
    kind: str = "transcript"  # "book" for text sources: transcript_hash is then the extracted-text hash

    def turn_at(self, offset: int) -> Turn | None:
        for t in self.turns:
            if t.start <= offset < t.end:
                return t
        return None

    def turns_overlapping(self, a: int, b: int) -> list[Turn]:
        return [t for t in self.turns if t.start < b and a < t.end]


def canonicalize(raw: str) -> str:
    lines = [ln.rstrip() for ln in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


def sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _meta(meta: str | None, line_no: int) -> tuple[str | None, float, float]:
    ts, conf, overlap = None, 1.0, 0.0
    for tok in (meta or "").split():
        if "=" in tok:
            k, _, v = tok.partition("=")
            try:
                val = float(v)
            except ValueError:
                raise TranscriptError(f"line {line_no}: bad {k} value {v!r}") from None
            if not 0.0 <= val <= 1.0:
                raise TranscriptError(f"line {line_no}: {k}={val} outside [0,1]")
            if k == "conf":
                conf = val
            elif k == "overlap":
                overlap = val
            else:
                raise TranscriptError(f"line {line_no}: unknown turn annotation {k!r}")
        elif ts is None:
            ts = tok
        else:
            raise TranscriptError(f"line {line_no}: unexpected token {tok!r} in turn prefix")
    return ts, conf, overlap


def parse_turns(text: str, allowed_labels) -> tuple[Turn, ...]:
    allowed = set(allowed_labels)
    turns: list[dict] = []
    pos = 0
    for n, line in enumerate(text.split("\n")[:-1], 1):
        start, end = pos, pos + len(line)
        pos = end + 1
        if not line.strip():
            continue
        m = _TURN.match(line)
        if m:
            label = m.group("label")
            if label not in allowed:
                raise TranscriptError(f"line {n}: speaker label {label!r} not declared in the manifest speakers {sorted(allowed)}")
            ts, conf, overlap = _meta(m.group("meta"), n)
            turns.append(dict(label=label, start=start, end=end, body_start=m.start("rest"), ln0=n, ln1=n,
                              ts=ts, conf=conf, overlap=overlap))
            turns[-1]["body_start"] = start + m.start("rest")
        elif turns:
            turns[-1]["end"], turns[-1]["ln1"] = end, n
        else:
            raise TranscriptError(f"line {n}: text before the first speaker turn")
    if not turns:
        raise TranscriptError("transcript has no speaker turns")
    return tuple(Turn(i, t["label"], t["start"], t["end"], t["body_start"], t["ln0"], t["ln1"], t["ts"], t["conf"], t["overlap"])
                 for i, t in enumerate(turns))


def build_transcript(raw_bytes: bytes, entry: dict) -> Transcript:
    try:
        raw = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as e:
        raise TranscriptError(f"{entry['id']}: transcript is not UTF-8: {e}") from e
    text = canonicalize(raw)
    labels = [s["label"] for s in entry["speakers"]]
    turns = parse_turns(text, labels)
    return Transcript(
        source_id=entry["id"], generation=entry["generation"], text=text,
        transcript_hash=sha256_text(text),
        media_hash="sha256:" + hashlib.sha256(raw_bytes).hexdigest(), turns=turns,
    )


def pin(transcript: Transcript, out_dir) -> Path:
    """Write the immutable pinned artifact. Never overwrites different content (new generation instead)."""
    d = Path(out_dir) / "transcripts"
    d.mkdir(parents=True, exist_ok=True)
    base = f"{transcript.source_id}.g{transcript.generation}"
    txt, meta = d / f"{base}.txt", d / f"{base}.json"
    if txt.exists():
        if txt.read_text(encoding="utf-8") != transcript.text:
            raise TranscriptError(
                f"{base}: pinned transcript already exists with different content; "
                "register a new generation instead of overwriting (SPEC §3)")
    else:
        txt.write_text(transcript.text, encoding="utf-8")
    record = {"source_id": transcript.source_id, "generation": transcript.generation,
              "transcript_hash": transcript.transcript_hash, "media_hash": transcript.media_hash,
              "producer": {"kind": "transcript-file", "parser": PARSER_VERSION}, "turns": len(transcript.turns)}
    meta.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n")
    return txt
