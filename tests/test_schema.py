import json
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).parents[1]
SCHEMA = ROOT / "reviews/claude/mention.schema.json"
EXAMPLE = ROOT / "reviews/claude/example-mention.json"


def test_schema_is_valid_and_example_conforms():
    schema = json.loads(SCHEMA.read_text())
    example = json.loads(EXAMPLE.read_text())
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(example), key=lambda error: list(error.path))
    assert not errors, [f"{list(error.path)}: {error.message}" for error in errors]


def test_example_has_complete_window_coverage():
    example = json.loads(EXAMPLE.read_text())
    window = {f"ch_{index:04d}" for index in range(1, 5)}
    mentioned = {evidence["anchor"]["chunk_id"] for mention in example["mentions"] for evidence in mention["evidence"]}
    skipped = {item["chunk_id"] for item in example["skipped"]}
    assert mentioned | skipped == window
    assert not mentioned & skipped
