"""sources.yaml loading and the rights gate (SPEC-v0.1 §4.7, §5.1: no manifest entry, no ingestion)."""
from __future__ import annotations

import hashlib
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from orion.pack import validate as _pack_validate

from .errors import ManifestError, RightsError

ALLOWED_RIGHTS = ("author-owned", "licensed", "public-domain", "permission-granted")
NEEDS_REFERENCE = ("licensed", "permission-granted")
REDISTRIBUTABLE = ("author-owned", "public-domain")


def file_media_hash(path) -> str:
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_manifest(path) -> dict:
    p = Path(path)
    if not p.is_file():
        raise ManifestError(f"manifest not found: {p}")
    try:
        doc = yaml.safe_load(p.read_text())
    except yaml.YAMLError as e:
        raise ManifestError(f"manifest unparsable: {e}") from e
    schema = _pack_validate.SCHEMA_DIR / "sources.schema.json"
    import json
    v = Draft202012Validator(json.loads(schema.read_text()))
    errs = sorted(v.iter_errors(doc), key=lambda e: list(map(str, e.path)))
    if errs:
        e = errs[0]
        loc = "/".join(map(str, e.path)) or "<root>"
        raise ManifestError(f"manifest fails sources.schema.json at {loc}: {e.message[:200]} ({len(errs)} error(s))")
    ids = [(s["id"], s["generation"]) for s in doc["sources"]]
    if len(ids) != len(set(ids)):
        raise ManifestError("duplicate (id, generation) in manifest")
    return doc


def find_source(manifest: dict, source_id: str, generation: int | None = None) -> dict:
    cands = [s for s in manifest["sources"] if s["id"] == source_id]
    if not cands:
        raise ManifestError(f"{source_id}: no manifest entry; no ingestion (SPEC §5.1)")
    if generation is None:
        return max(cands, key=lambda s: s["generation"])
    for s in cands:
        if s["generation"] == generation:
            return s
    raise ManifestError(f"{source_id}: no manifest entry for generation {generation}")


TEXT_TYPES = ("book", "essay")
# Attribution role labels for text sources (derived from structure, not manifest speakers).
TEXT_ROLE_LABELS = {"author": True, "quoted-other": False, "epigraph": False,
                    "footnote": False, "editor": False, "heading": False}


def is_text_source(entry: dict) -> bool:
    """A text source carries a `text` pin (book/essay prose); a transcript source
    carries `transcript` + speakers. Type alone does not decide: an essay can be
    delivered as a transcript, and then it is attributed like one."""
    return "text" in entry


def author_labels(entry: dict) -> set[str]:
    if is_text_source(entry):
        return {"author"}
    return {sp["label"] for sp in entry.get("speakers", []) if sp.get("is_author")}


def pinned_text_hash(entry: dict) -> str:
    """The manifest hash pinning the canonical text, whichever source kind."""
    if is_text_source(entry):
        return entry["text"]["text_hash"]
    return entry["transcript"]["transcript_hash"]


def check_rights(entry: dict) -> None:
    rb = entry.get("rights_basis") or {}
    kind = rb.get("kind")
    if kind not in ALLOWED_RIGHTS:
        raise RightsError(f"{entry['id']}: rights_basis.kind {kind!r} not one of {ALLOWED_RIGHTS}")
    if kind in NEEDS_REFERENCE and not (rb.get("reference") or "").strip():
        raise RightsError(f"{entry['id']}: rights basis {kind!r} requires a non-empty reference")
    if not is_text_source(entry) and not any(sp.get("is_author") for sp in entry.get("speakers", [])):
        raise RightsError(f"{entry['id']}: no speaker is marked is_author; cannot attribute positions")


def is_redistributable(entry: dict) -> bool:
    return entry["rights_basis"]["kind"] in REDISTRIBUTABLE
