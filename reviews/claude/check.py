"""Validate mention.schema.json and example-mention.json.
Checks: schema is valid Draft 2020-12; example validates; plus semantic rules a
JSON Schema cannot express (coverage, anchor-in-chunk, assent rule).
Usage: python3 -I check.py   (run from this directory)"""
import json, sys
from pathlib import Path
try:
    from jsonschema import Draft202012Validator
except ImportError:
    sys.exit("jsonschema not installed: pip install jsonschema")

here = Path(__file__).parent
schema = json.loads((here / "mention.schema.json").read_text())
ex = json.loads((here / "example-mention.json").read_text())
Draft202012Validator.check_schema(schema)
errs = list(Draft202012Validator(schema).iter_errors(ex))
for e in errs:
    print("SCHEMA:", list(e.path), e.message)

problems = []
# semantic rules
win_chunks = {f"ch_{i:04d}" for i in range(1, 5)}  # demo window ch_0001..ch_0004
seen = set()
for m in ex["mentions"]:
    roles = [ev["role"] for ev in m["evidence"]]
    if m["modality"]["mode"] not in ("assents-to-other",) and "asserts" not in roles:
        problems.append(f'{m["local_id"]}: no "asserts" evidence')
    if m["modality"]["mode"] == "assents-to-other" and "assents" not in roles:
        problems.append(f'{m["local_id"]}: assent mode without assents evidence')
    for ev in m["evidence"]:
        seen.add(ev["anchor"]["chunk_id"])
        if ev["anchor"]["chunk_id"] not in win_chunks:
            problems.append(f'{m["local_id"]}: anchor outside window')
    for q in m["qualifiers"]:
        if q["anchor"]["chunk_id"] not in win_chunks:
            problems.append(f'{m["local_id"]}: qualifier anchor outside window')
    if m["temporal"]["retrospective"] != (m["modality"]["mode"] == "retrospective") and m["modality"]["mode"] == "retrospective":
        problems.append(f'{m["local_id"]}: retrospective mode but temporal.retrospective false')
skipped = {s["chunk_id"] for s in ex["skipped"]}
if seen & skipped:
    problems.append(f"chunks both used and skipped: {seen & skipped}")
missing = win_chunks - seen - skipped
if missing:
    problems.append(f"coverage gap, chunks neither used nor skipped: {sorted(missing)}")
for p in problems:
    print("SEMANTIC:", p)
print("OK" if not errs and not problems else "FAIL")
sys.exit(1 if errs or problems else 0)
