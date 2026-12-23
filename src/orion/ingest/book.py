"""Book / long-form text sources -> pinned immutable artifacts (SPEC-v0.1 §5.1-5.2).

A book is parsed into structural blocks (headings, paragraphs, block quotes, epigraphs,
footnotes, editor front matter), each with an attribution role and a chapter+paragraph
locator. The canonical text is the verbatim book text (LF newlines, trailing whitespace
stripped, single final newline — same canonicalization as transcripts); block offsets
index it, and the extracted-text hash pins it exactly as transcript_hash pins a
transcript (SPEC §5.2: "Text sources hash the extracted text; page/paragraph locators
retained").

Attribution is deterministic and conservative (SPEC §5.2 text-source analogue):
- author narration is the only assertable role;
- block-quoted others, epigraphs and footnotes are labeled context, never the author;
- editor/translator sections and (for books) pre-heading front matter are role
  ``editor`` and are excluded from segmentation entirely, so editor prose can never
  leak into an evidence chunk;
- a manifest may override the heuristics per source (``text.author_sections``,
  ``text.front_matter``), and an explicit ``<!-- orion:role=editor|author -->``
  comment before a heading or block overrides that section/block.

Inline quotation inside an author paragraph is not split deterministically; the
extraction prompt labels it ``quoting-other`` (modality), as with reading-aloud in
transcripts.

Producer interface: ``build_book`` consumes raw bytes of a declared format. A future
EPUB/PDF extractor plugs in as another producer of canonical text + format tag; it
must not bypass this parser's attribution/locator stage.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import BookError
from .transcript import Transcript, Turn, canonicalize, sha256_text

PARSER_VERSION = "book-0.1"
FORMATS = ("markdown", "text")
ROLES = ("author", "quoted-other", "epigraph", "footnote", "editor", "heading")
# Roles that may appear in evidence chunks. Editor/heading blocks never do.
CHUNK_ROLES = ("author", "quoted-other", "epigraph", "footnote")

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_SETEXT = re.compile(r"^(=+|-{3,})\s*$")
_TXT_HEADING = re.compile(
    r"^(PART|CHAPTER|BOOK|SECTION|LETTER|ESSAY|APPENDIX)\b[\s.:—-]*(\S.*)?$", re.IGNORECASE)
_ROMAN = re.compile(r"^(?=[IVXLCDM]+\.?$)[IVXLCDM]+\.?$")
_BLOCKQUOTE = re.compile(r"^>\s?")
_FOOTNOTE_DEF = re.compile(r"^\[\^[^\]]+\]:\s?")
_TXT_FOOTNOTE = re.compile(r"^\[\d+\]\s+\S")
_ROLE_MARKER = re.compile(r"^<!--\s*orion:role=(editor|author)\s*-->$")
_ITALIC_ONLY = re.compile(r"^([*_])(.+)\1$", re.S)
_EDITOR_TITLE = re.compile(r"\b(editor|translator|edited by|translated by)\b", re.IGNORECASE)
_FRONT_MATTER_TITLE = re.compile(
    r"^(introduction|preface|foreword|afterword|editor'?s note|translator'?s note)\b", re.IGNORECASE)
_TXT_LEVEL = {"PART": 1, "BOOK": 1, "CHAPTER": 2, "LETTER": 2, "ESSAY": 2, "SECTION": 3, "APPENDIX": 2}


@dataclass(frozen=True)
class Block:
    index: int
    kind: str            # heading | paragraph | blockquote | epigraph | footnote
    role: str            # one of ROLES
    start: int           # offsets into canonical text, half-open
    end: int
    line_start: int      # 1-based
    line_end: int
    section: tuple[str, ...] = ()   # heading path, outermost first
    paragraph: int | None = None    # 1-based ¶ index within innermost section

    @property
    def locator(self) -> str:
        # Full section path: duplicate subsection titles in different chapters
        # must not collide (round-trip would return the wrong paragraph).
        where = " > ".join(self.section) if self.section else "Front matter"
        if self.kind == "heading":
            return where
        return f"{where}, ¶{self.paragraph}"


@dataclass(frozen=True)
class Book:
    source_id: str
    generation: int
    text: str
    text_hash: str
    media_hash: str
    format: str
    blocks: tuple[Block, ...] = field(default_factory=tuple)

    @property
    def producer(self) -> dict:
        return {"kind": f"book-{self.format}", "parser": PARSER_VERSION}

    def as_transcript(self) -> Transcript:
        """Turn-shaped view for the shared downstream stages. Labels are attribution
        roles derived from structure, not manifest speakers; canonical text is verbatim."""
        turns = tuple(
            Turn(i, b.role, b.start, b.end, b.start, b.line_start, b.line_end, None, 1.0, 0.0)
            for i, b in enumerate(self.blocks))
        return Transcript(source_id=self.source_id, generation=self.generation, text=self.text,
                          transcript_hash=self.text_hash, media_hash=self.media_hash,
                          turns=turns, kind="book")

    def block_at_locator(self, locator: str) -> Block | None:
        for b in self.blocks:
            if b.locator == locator:
                return b
        return None


def detect_format(entry: dict, file_name: str = "") -> str:
    declared = (entry.get("text") or {}).get("format")
    if declared:
        if declared not in FORMATS:
            raise BookError(f"{entry['id']}: text.format {declared!r} not one of {FORMATS}")
        return declared
    return "markdown" if Path(file_name).suffix.lower() in (".md", ".markdown") else "text"


def _is_txt_heading(line: str) -> tuple[int, str] | None:
    s = line.strip()
    if not s or len(s) > 90:
        return None
    m = _TXT_HEADING.match(s)
    if m and (m.group(2) or len(s.split()) <= 4):
        return _TXT_LEVEL[m.group(1).upper()], s.title() if s.isupper() else s
    if _ROMAN.match(s):
        return 2, s
    # ALL-CAPS title line (Gutenberg chapter titles): letters present, no lowercase,
    # not a sentence (no terminal period unless short abbreviation-like).
    if (3 <= len(s) <= 80 and any(c.isalpha() for c in s) and not any(c.islower() for c in s)
            and not s.endswith((".", ",", ";", ":"))):
        return 2, s.title()
    return None


def _section_role(title: str, entry: dict, marker: str | None,
                  parent_role: str | None = None) -> str:
    if marker:
        return marker
    author_sections = {t.strip().casefold() for t in (entry.get("text") or {}).get("author_sections", [])}
    if title.strip().casefold() in author_sections or "author" in title.casefold():
        return "author"
    if _EDITOR_TITLE.search(title) or _FRONT_MATTER_TITLE.match(title.strip()):
        return "editor"
    # Attribution inherits through nesting: a neutrally titled subsection inside
    # an editor's introduction is still the editor's prose, never the author's.
    if parent_role == "editor":
        return "editor"
    return "author"


def parse_blocks(text: str, entry: dict, fmt: str) -> tuple[Block, ...]:
    lines = text.split("\n")[:-1]  # canonical text ends with single \n
    offsets, pos = [], 0
    for ln in lines:
        offsets.append(pos)
        pos += len(ln) + 1
    front_matter = (entry.get("text") or {}).get("front_matter")
    if front_matter not in (None, "exclude", "author"):
        raise BookError(f"{entry['id']}: text.front_matter {front_matter!r} must be 'exclude' or 'author'")
    # Essays often have no headings at all: pre-heading text is the essay. Books:
    # title page / copyright / dedication are not the author's positions.
    pre_heading_role = "author" if (front_matter == "author" or entry.get("type") == "essay") else "editor"

    raw: list[dict] = []          # blocks before role/paragraph finalization
    section_stack: list[tuple[int, str, str]] = []  # (level, title, role)
    section_role = pre_heading_role
    pending_marker: str | None = None
    i, n = 0, len(lines)

    def emit(kind, role, a, b):  # line indices [a, b)
        raw.append({"kind": kind, "role": role, "a": a, "b": b,
                    "section": tuple(t for _, t, _ in section_stack),
                    "section_role": section_role})

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        m = _ROLE_MARKER.match(line.strip())
        if m:
            pending_marker = m.group(1)
            i += 1
            continue
        # --- headings
        heading = None
        if fmt == "markdown":
            hm = _MD_HEADING.match(line)
            if hm:
                heading = (len(hm.group(1)), hm.group(2).strip())
            elif i + 1 < n and _SETEXT.match(lines[i + 1]) and not _BLOCKQUOTE.match(line):
                heading = (1 if lines[i + 1].startswith("=") else 2, line.strip())
                emit("heading", "heading", i, i + 2)
                i += 2
                section_role = _push(section_stack, heading, entry, pending_marker)
                pending_marker = None
                continue
        if heading is None and fmt == "text":
            heading = _is_txt_heading(line)
        if heading is not None:
            section_role = _push(section_stack, heading, entry, pending_marker)
            pending_marker = None
            emit("heading", "heading", i, i + 1)
            i += 1
            continue
        # --- footnote definitions (markdown) / bracketed notes (text)
        if _FOOTNOTE_DEF.match(line) or (fmt == "text" and _TXT_FOOTNOTE.match(line)):
            j = i + 1
            while j < n:
                if lines[j].strip() and lines[j].startswith(("    ", "\t")):
                    j += 1
                elif not lines[j].strip():
                    # Blank-line-separated indented paragraphs continue the
                    # footnote; they are not author prose.
                    k = j
                    while k < n and not lines[k].strip():
                        k += 1
                    if k < n and lines[k].startswith(("    ", "\t")):
                        j = k
                    else:
                        break
                else:
                    break
            emit("footnote", "footnote" if section_role == "author" else "editor", i, j)
            pending_marker = None
            i = j
            continue
        # --- block quotes: markdown '>' runs, or indented runs in plain text
        quoted = bool(_BLOCKQUOTE.match(line)) or (fmt == "text" and line.startswith(("    ", "\t")))
        if quoted:
            test = (lambda s: bool(_BLOCKQUOTE.match(s))) if _BLOCKQUOTE.match(line) \
                else (lambda s: s.startswith(("    ", "\t")))
            j = i
            while j < n and lines[j].strip() and test(lines[j]):
                j += 1
            role = pending_marker or ("quoted-other" if section_role == "author" else "editor")
            emit("blockquote", role, i, j)
            pending_marker = None
            i = j
            continue
        # --- ordinary paragraph: until blank line / heading / quote / footnote
        j = i + 1
        while j < n and lines[j].strip():
            nxt = lines[j]
            if _ROLE_MARKER.match(nxt.strip()) or _FOOTNOTE_DEF.match(nxt) or _BLOCKQUOTE.match(nxt):
                break
            if fmt == "markdown" and _MD_HEADING.match(nxt):
                break
            if fmt == "text" and _is_txt_heading(nxt):
                break
            j += 1
        body = "\n".join(lines[i:j]).strip()
        italic = fmt == "markdown" and bool(_ITALIC_ONLY.match(body)) and "\n\n" not in body
        role = pending_marker or section_role
        emit("paragraph", role, i, j)
        raw[-1]["italic"] = italic
        pending_marker = None
        i = j

    if not any(b["kind"] != "heading" for b in raw):
        raise BookError(f"{entry['id']}: book text has no body blocks")
    if not any(b["role"] == "author" for b in raw):
        raise BookError(f"{entry['id']}: no author-role blocks; check front-matter/section attribution")

    # Epigraphs: a quoted/italic block opening a section, followed by author prose in
    # the same section, is the section's epigraph — labeled, never the author.
    for k, b in enumerate(raw):
        if b["kind"] not in ("blockquote", "paragraph") or b["role"] not in ("quoted-other", "author"):
            continue
        if not (b["kind"] == "blockquote" or b.get("italic")):
            continue
        prev = raw[k - 1] if k else None
        if prev is None or prev["kind"] != "heading":
            continue
        nxt = next((x for x in raw[k + 1:] if x["kind"] != "heading"), None)
        if nxt is not None and nxt["section"] == b["section"] and nxt["role"] == "author":
            b["kind"], b["role"] = "epigraph", "epigraph"

    blocks, counters = [], {}
    for idx, b in enumerate(raw):
        para = None
        if b["kind"] != "heading":
            key = b["section"]
            counters[key] = counters.get(key, 0) + 1
            para = counters[key]
        a, z = b["a"], b["b"]
        blocks.append(Block(index=idx, kind=b["kind"], role=b["role"],
                            start=offsets[a], end=offsets[z - 1] + len(lines[z - 1]),
                            line_start=a + 1, line_end=z,
                            section=b["section"], paragraph=para))
    return tuple(blocks)


def _push(stack: list[tuple[int, str, str]], heading: tuple[int, str],
          entry: dict, marker: str | None) -> str:
    level, title = heading
    while stack and stack[-1][0] >= level:
        stack.pop()
    parent_role = stack[-1][2] if stack else None
    role = _section_role(title, entry, marker, parent_role)
    stack.append((level, title, role))
    return role


def build_book(raw_bytes: bytes, entry: dict, file_name: str = "") -> Book:
    try:
        raw = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as e:
        raise BookError(f"{entry['id']}: book text is not UTF-8: {e}") from e
    fmt = detect_format(entry, file_name)
    text = canonicalize(raw)
    return Book(source_id=entry["id"], generation=entry["generation"], text=text,
                text_hash=sha256_text(text),
                media_hash="sha256:" + hashlib.sha256(raw_bytes).hexdigest(),
                format=fmt, blocks=parse_blocks(text, entry, fmt))


def pin_book(book: Book, out_dir) -> Path:
    """Write the immutable pinned artifact. Never overwrites different content."""
    d = Path(out_dir) / "texts"
    d.mkdir(parents=True, exist_ok=True)
    base = f"{book.source_id}.g{book.generation}"
    txt, meta = d / f"{base}.txt", d / f"{base}.json"
    record = {"source_id": book.source_id, "generation": book.generation,
              "text_hash": book.text_hash, "media_hash": book.media_hash,
              "producer": book.producer,
              "blocks": [{"index": b.index, "kind": b.kind, "role": b.role,
                          "section": list(b.section), "paragraph": b.paragraph,
                          "locator": b.locator, "start": b.start, "end": b.end}
                         for b in book.blocks]}
    if txt.exists() or meta.exists():
        # A generation pins one artifact: identical canonical text from
        # different raw bytes (e.g. LF vs CRLF) is still a different artifact
        # and must not silently replace the recorded media hash.
        if not (txt.exists() and meta.exists()):
            raise BookError(
                f"{base}: incomplete pinned artifact already exists; "
                "register a new generation instead of overwriting (SPEC §3)")
        existing = json.loads(meta.read_text(encoding="utf-8"))
        identity = ("source_id", "generation", "text_hash", "media_hash", "producer")
        if txt.read_text(encoding="utf-8") != book.text or any(
                existing.get(k) != record[k] for k in identity):
            raise BookError(
                f"{base}: pinned artifact already exists with different content; "
                "register a new generation instead of overwriting (SPEC §3)")
        return txt  # idempotent re-pin of the identical artifact
    txt.write_text(book.text, encoding="utf-8")
    meta.write_text(json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    return txt
