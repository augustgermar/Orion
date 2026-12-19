import copy
import json
import shutil
from pathlib import Path

import pytest
import yaml

from orion.pack import spans
from orion.pack.validate import claim_state_hash, validate_pack

REPO = Path(__file__).resolve().parents[1]
EX = REPO / "packs" / "example-author"


def codes(issues, sev="error"):
    return {i.code for i in issues if i.severity == sev}


@pytest.fixture
def pack(tmp_path):
    dst = tmp_path / "p"
    shutil.copytree(EX, dst)
    return dst


def rewrite_jsonl(path, fn):
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    fn(rows)
    path.write_text("".join(json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows))


def claim(rows, cid):
    return next(r for r in rows if r["id"] == cid)


def test_example_packs_valid():
    for name in ("example-author", "example-fiction"):
        assert codes(validate_pack(REPO / "packs" / name)) == set(), name


def test_cli_exit_codes(pack, capsys):
    from orion.pack.cli import main
    assert main(["validate", str(pack)]) == 0
    assert main(["validate", str(pack), "--strict"]) == 1  # constitution below 3k tokens warns
    rewrite_jsonl(pack / "claims.jsonl", lambda r: r[0].update(stance=""))
    assert main(["validate", str(pack)]) == 1


def test_missing_dir():
    assert "MISSING" in codes(validate_pack(REPO / "nope"))


# ---- persona
def test_real_person_needs_authorization_and_disclosure(pack):
    p = yaml.safe_load((pack / "persona.yaml").read_text())
    p["kind"] = "real-person"
    (pack / "persona.yaml").write_text(yaml.safe_dump(p))
    assert "PERSONA" in codes(validate_pack(pack))
    p["authorization"] = dict(authorized_by="X", scope="s", date="2026-01-01", revocation_terms="r")
    (pack / "persona.yaml").write_text(yaml.safe_dump(p))
    assert codes(validate_pack(pack)) == set()
    p["disclosure"] = " "
    (pack / "persona.yaml").write_text(yaml.safe_dump(p))
    assert "PERSONA" in codes(validate_pack(pack))


def test_private_research_label_allows_missing_authorization(pack):
    p = yaml.safe_load((pack / "persona.yaml").read_text())
    p.update(kind="real-person", private_research=True)
    (pack / "persona.yaml").write_text(yaml.safe_dump(p))
    assert codes(validate_pack(pack)) == set()


def test_persona_schema_rejects_unknown_and_bad_enum(pack):
    p = yaml.safe_load((pack / "persona.yaml").read_text())
    p["invention_policy"] = "whatever"
    p["extra"] = 1
    (pack / "persona.yaml").write_text(yaml.safe_dump(p))
    assert "SCHEMA" in codes(validate_pack(pack))


# ---- anchors
def test_anchor_span_hash_mismatch(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_A00001")["evidence"][0].update(span_hash=spans.sha("x")))
    assert "ANCHOR" in codes(validate_pack(pack))


def test_anchor_out_of_range(pack):
    rewrite_jsonl(pack / "mentions.jsonl", lambda r: r[0]["evidence"].update(char_end=99999))
    assert "ANCHOR" in codes(validate_pack(pack))


def test_quote_short_not_from_span(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_A00001")["evidence"][0].update(quote_short="invented words"))
    assert "QUOTE" in codes(validate_pack(pack))


def test_quote_over_40_words(pack):
    def f(r):
        r[0]["evidence"]["quote_short"] = " ".join(["w"] * 41)
    rewrite_jsonl(pack / "mentions.jsonl", f)
    assert "QUOTE" in codes(validate_pack(pack))


def test_stale_transcript_hash(pack):
    d = yaml.safe_load((pack / "sources.yaml").read_text())
    d["sources"][0]["transcript"]["transcript_hash"] = spans.sha("new generation")
    (pack / "sources.yaml").write_text(yaml.safe_dump(d))
    c = codes(validate_pack(pack))
    assert c & {"ANCHOR", "CHUNK"}


def test_chunk_id_must_be_content_derived(pack):
    f = next((pack / "chunks").glob("*.json"))
    d = json.loads(f.read_text())
    d["span_end"] += 1
    f.write_text(json.dumps(d))
    assert "CHUNK" in codes(validate_pack(pack))


def test_licensed_source_not_redistributable(pack):
    d = yaml.safe_load((pack / "sources.yaml").read_text())
    d["sources"][0]["rights_basis"] = dict(kind="licensed", reference="contract 1")
    (pack / "sources.yaml").write_text(yaml.safe_dump(d))
    assert "RIGHTS" in codes(validate_pack(pack))


def test_licensed_requires_reference(pack):
    d = yaml.safe_load((pack / "sources.yaml").read_text())
    d["sources"][0]["rights_basis"] = dict(kind="licensed")
    (pack / "sources.yaml").write_text(yaml.safe_dump(d))
    assert "SCHEMA" in codes(validate_pack(pack))


# ---- basis / modality / assent
def test_documented_needs_author_asserts(pack):
    def f(r):
        c = claim(r, "clm_B00001")
        for e in c["evidence"]:
            e["role"] = "context"
    rewrite_jsonl(pack / "claims.jsonl", f)
    assert "BASIS" in codes(validate_pack(pack))


def test_documented_by_assent_alone_rejected(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_C00001").update(basis="documented"))
    assert "ASSENT" in codes(validate_pack(pack))


def test_documented_position_grounded_by_retrospective_only(pack):
    def f(r):
        c = claim(r, "clm_B00001")
        c["mention_ids"] = ["men_B00003"]
        c["mention_count"] = 1
        c["derived"]["mention_count"] = 1
        c["qualifiers"] = []
    rewrite_jsonl(pack / "claims.jsonl", f)
    assert "MODALITY" in codes(validate_pack(pack))


def test_hedged_mention_needs_hedge_qualifier(pack):
    def f(r):
        m = claim(r, "men_B00001")
        m["qualifiers"] = [q for q in m["qualifiers"] if q["kind"] != "hedge"]
    rewrite_jsonl(pack / "mentions.jsonl", f)
    assert "MODALITY" in codes(validate_pack(pack))


def test_merge_must_union_qualifiers(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_B00001").update(
        qualifiers=[q for q in claim(r, "clm_B00001")["qualifiers"] if q["kind"] != "scope"]))
    assert "MERGE" in codes(validate_pack(pack))


def test_merge_must_preserve_qualifier_kind_and_governs(pack):
    for field, new in (("kind", "hedge"), ("governs", "reasoning")):
        def f(rows, field=field, new=new):
            q = next(q for q in claim(rows, "clm_B00001")["qualifiers"] if q["kind"] == "scope")
            assert q[field] != new
            q[field] = new
        shutil.copy(EX / "claims.jsonl", pack / "claims.jsonl")
        rewrite_jsonl(pack / "claims.jsonl", f)
        assert "MERGE" in codes(validate_pack(pack)), field


def test_unknown_mention_and_relation_target(pack):
    def f(r):
        c = claim(r, "clm_B00001")
        c["mention_ids"].append("men_ZZZZZZ")
        c["relations"][0]["target"] = "clm_ZZZZZZ"
    rewrite_jsonl(pack / "claims.jsonl", f)
    c = codes(validate_pack(pack))
    assert {"MENTION", "RELATION"} <= c


def test_model_confidence_field_banned(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: r[0].update(confidence=0.9))
    assert "SCHEMA" in codes(validate_pack(pack))
    rewrite_jsonl(pack / "claims.jsonl", lambda r: r[0].pop("confidence"))
    rewrite_jsonl(pack / "mentions.jsonl", lambda r: r[0].update(confidence=0.9))
    assert "SCHEMA" in codes(validate_pack(pack))


# ---- lifecycle / privacy
def test_superseded_needs_valid_to_and_incoming_relation(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_A00001").update(valid_to=None))
    assert "LIFECYCLE" in codes(validate_pack(pack))


def test_superseded_without_relation(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_B00001").update(relations=[]))
    assert "LIFECYCLE" in codes(validate_pack(pack))


def test_current_with_valid_to(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_D00001").update(valid_to="2023-01-01"))
    assert "LIFECYCLE" in codes(validate_pack(pack))


def test_privacy_default_until_adopted(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_C00001").update(privacy="public"))
    assert "PRIVACY" in codes(validate_pack(pack))


def test_privacy_flagged_mention_not_public(pack):
    rewrite_jsonl(pack / "mentions.jsonl", lambda r: claim(r, "men_D00001").update(privacy_flags=["named-third-party"]))
    assert "PRIVACY" in codes(validate_pack(pack))


# ---- derived / lint
def test_derived_counts_checked(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_B00001").update(mention_count=7))
    assert "DERIVED" in codes(validate_pack(pack))


def test_universal_lint_warns(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_B00001").update(stance="Small teams should never run retros."))
    assert "LINT-UNIVERSAL" in codes(validate_pack(pack), "warning")


def test_assent_lift_lint_warns(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_C00001").update(
        stance="Feedback of any kind only works once people feel safe."))
    assert "LINT-LIFT" in codes(validate_pack(pack), "warning")


def test_unsorted_keys_warn(pack):
    p = pack / "claims.jsonl"
    rows = [json.loads(l) for l in p.read_text().splitlines()]
    p.write_text("\n".join(json.dumps(r, indent=None) for r in rows) + "\n")
    assert "ORDER" in codes(validate_pack(pack), "warning")


# ---- constitution
def test_constitution_stale_when_claim_changes(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_B00001").update(stance="Small teams must run retros."))
    assert "STALE" in codes(validate_pack(pack))


def test_constitution_stale_when_claim_unadopted(pack):
    rewrite_jsonl(pack / "claims.jsonl", lambda r: claim(r, "clm_D00001").update(review="edited-pending-confirm", privacy="author-only"))
    assert codes(validate_pack(pack)) & {"CONSTITUTION", "STALE"}


def test_constitution_orphan_statement(pack):
    m = yaml.safe_load((pack / "constitution.map.yaml").read_text())
    m["statements"][0].pop("derived_from")
    (pack / "constitution.map.yaml").write_text(yaml.safe_dump(m))
    assert "CONSTITUTION" in codes(validate_pack(pack))
    m["statements"][0]["origin"] = dict(kind="author-asserted", reference="src_int2022")
    (pack / "constitution.map.yaml").write_text(yaml.safe_dump(m))
    assert codes(validate_pack(pack)) == set()


def test_constitution_map_out_of_sync(pack):
    (pack / "constitution.md").write_text("# edited by hand\n")
    assert "CONSTITUTION" in codes(validate_pack(pack))


def test_constitution_over_budget(pack):
    (pack / "constitution.md").write_text((pack / "constitution.md").read_text() + "word " * 7000)
    assert "CONSTITUTION" in codes(validate_pack(pack))


def test_constitution_stale_when_qualifier_scope_changes(pack):
    def f(rows):
        q = claim(rows, "clm_B00001")["qualifiers"][0]
        q["scope"] = "some-sources" if q["scope"] != "some-sources" else "always"
    rewrite_jsonl(pack / "claims.jsonl", f)
    assert "STALE" in codes(validate_pack(pack))


def test_constitution_unmapped_text_fails(pack):
    md = pack / "constitution.md"
    md.write_text(md.read_text() + "\n- Always ship on Fridays.\n")
    assert "CONSTITUTION" in codes(validate_pack(pack))


def test_constitution_nonempty_with_empty_map_fails(pack):
    (pack / "constitution.map.yaml").write_text("statements: []\n")
    assert "CONSTITUTION" in codes(validate_pack(pack))


def test_constitution_headings_and_comments_allowed(pack):
    md = pack / "constitution.md"
    md.write_text("<!-- note -->\n## Extra heading\n" + md.read_text())
    assert codes(validate_pack(pack)) == set()


@pytest.mark.parametrize("bad", ["null", "[]", '"str"', "42"])
@pytest.mark.parametrize("fname", ["claims.jsonl", "mentions.jsonl"])
def test_non_object_jsonl_is_controlled_error(pack, fname, bad):
    with (pack / fname).open("a") as fh:
        fh.write(bad + "\n")
    issues = validate_pack(pack)  # must not raise
    assert any(i.code == "SCHEMA" and i.where.startswith(fname) for i in issues)
    from orion.pack.cli import main
    assert main(["validate", str(pack)]) == 1


def test_state_hash_ignores_derived_noise():
    c = json.loads((EX / "claims.jsonl").read_text().splitlines()[0])
    h = claim_state_hash(c)
    c2 = copy.deepcopy(c)
    c2["derived"]["importance"] = 0.5
    assert claim_state_hash(c2) == h


@pytest.mark.parametrize("name", sorted(p.name for p in (REPO / "schemas").glob("*.json")))
def test_schemas_are_valid_draft_2020_12(name):
    from jsonschema import Draft202012Validator
    Draft202012Validator.check_schema(json.loads((REPO / "schemas" / name).read_text()))
