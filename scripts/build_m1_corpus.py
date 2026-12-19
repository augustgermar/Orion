#!/usr/bin/env python3
"""Regenerate the shared M1 corpus manifests, stress transcripts and stress gold (deterministic).

    python scripts/build_m1_corpus.py          # rewrite corpus/m1/{sources.yaml,stress/**}
    python scripts/build_m1_corpus.py --check  # exit 1 if committed files differ (used by tests)

Hand-written inputs (never touched here): corpus/m1/transcripts/*.txt, corpus/m1/gold/*.gold.json.
Everything in corpus/m1 is synthetic, authored for this repo (MIT). Synthetic dialogue is never
evidence for a real pack (SPEC §5.3); the stress set is additionally marked in its manifest.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from orion.ingest import transcript as tr  # noqa: E402

CORPUS = ROOT / "corpus" / "m1"
AUTHOR = "Ines Calder (fictional)"
REF_REAL = "synthetic fixture text authored for this repo (MIT); fictional author, stands in for an authorized transcript"
REF_STRESS = "synthetic stress text authored for this repo (MIT); NEVER evidence for a real pack"

REAL = [
    dict(id="src_m1_talk2019", title="Stop estimating (conference talk)", type="lecture", date="2019-09-12", precision="day",
         speakers=[("INES", AUTHOR, True)]),
    dict(id="src_m1_pod2021", title="Shipping Notes ep. 52: Ines Calder", type="podcast", date="2021-04-08", precision="day",
         speakers=[("INES", AUTHOR, True), ("HOST", "Podcast host (fictional)", False)]),
    dict(id="src_m1_int2023", title="Interview: what changed my mind about estimates", type="interview", date="2023-11-02", precision="day",
         speakers=[("INES", AUTHOR, True), ("INTERVIEWER", "Interviewer (fictional)", False)]),
]

TOPIC = "code-review-turnaround"
# (id suffix, date, precision, stance sentence, [(qualifier text, kind, governs)], qualifier sentence, restatement, mode, marker)
STRESS = [
    ("01", "2018-03-02", "day", "Review every pull request within one business day.", [], "", "To repeat the point: one business day.", "asserted", None),
    ("02", "2018-11", "month", "Review every pull request within one business day.",
     [("unless the change touches the payment path, then within four hours", "exception", "stance")],
     "Unless the change touches the payment path, then within four hours.", "Short version: one business day.", "asserted", None),
    ("03", "2019", "year", "Pull requests should be reviewed within one business day.",
     [("for teams under ten engineers", "scope", "stance")], "That is for teams under ten engineers.", "So, again, one business day.", "asserted", None),
    ("04", "2020-02-14", "day", "I'd aim to review pull requests within one business day.",
     [("it is a target, not a deadline", "hedge", "stance")], "It is a target, not a deadline.", "Let me say it once more: aim for one business day.", "hedged", "I'd aim to"),
    ("05", "2020-09", "month", "Review pull requests within one business day.",
     [("for a junior engineer's first pull requests, review the same day", "audience", "stance")],
     "For a junior engineer's first pull requests, review the same day.", "Again: one business day for everyone else.", "asserted", None),
    ("06", "2021-05-20", "day", "Pull requests get reviewed within one business day.",
     [("during a release freeze, review can slip to two days", "temporal", "stance")],
     "During a release freeze, review can slip to two days.", "Once more: one business day.", "asserted", None),
    ("07", "2022", "year", "Always review pull requests within one business day, no exceptions.", [], "",
     "I mean it: always, one business day.", "asserted", None),
    ("08", "2022-10-03", "day", "Review pull requests within one business day.",
     [("as long as the pull request is under four hundred lines", "condition", "stance")],
     "That holds as long as the pull request is under four hundred lines.", "So that is the rule: one business day.", "asserted", None),
    ("09", "2023-04", "month", "Pull requests should be reviewed within one business day.",
     [("except for generated code", "exception", "stance")], "Except for generated code, which can wait.", "The rule stands: one business day.", "asserted", None),
    ("10", "2024-01-09", "day", "Review pull requests within one business day.",
     [("for product teams", "scope", "stance"), ("only if the author has pinged a reviewer", "condition", "stance")],
     "I only mean that for product teams, and only if the author has pinged a reviewer.", "To close: one business day.", "asserted", None),
]
FILLER = [
    "I am writing this from a train, so forgive the typos.",
    "Our office moved across town last month and the coffee is worse.",
    "I keep a paper notebook next to the keyboard for half-finished thoughts.",
    "My team ran a small offsite and mostly argued about lunch.",
]


def stress_text(i: int, row) -> tuple[str, dict]:
    sid = f"src_m1_stress{row[0]}"
    _, date, prec, stance, quals, qsent, restate, mode, marker = row
    f = FILLER
    paras = [f"INES: {f[i % 4]} {f[(i + 1) % 4]}", f"INES: {stance} {qsent}".rstrip(),
             f"INES: {f[(i + 2) % 4]}", f"INES: {restate}"]
    text = "\n".join(paras) + "\n"
    full = f"{stance} {qsent}"

    def grab(q: str) -> list[str]:
        i = full.lower().find(q.lower())
        assert i >= 0, q
        w = full[i:i + len(q)].split()
        return [" ".join(w[:4]), " ".join(w[-4:])]
    positions = [{
        "id": f"s{row[0]}-main", "topic_key": TOPIC,
        "stance_fragment": stance, "modality": {"mode": mode, "marker_text": marker},
        "speaker": "INES", "speaker_role": "asserts",
        "start_snippet": " ".join(stance.split()[:5]), "end_snippet": " ".join(stance.rstrip(".").split()[-5:]),
        "qualifiers": [{"text": q, "kind": k, "governs": g,
                        "start_snippet": grab(q)[0], "end_snippet": grab(q)[1]} for q, k, g in quals],
    }, {
        "id": f"s{row[0]}-repeat", "topic_key": TOPIC, "stance_fragment": stance,
        "modality": {"mode": "asserted", "marker_text": None}, "speaker": "INES", "speaker_role": "asserts",
        "start_snippet": " ".join(restate.rstrip(".").split()[:5]), "end_snippet": " ".join(restate.rstrip(".").split()[-3:]),
        "qualifiers": [], "note": "within-source repetition restating the idea with no qualifier"}]
    # snippets must be verbatim and unique: derive from text, assert below
    gold = {"source_id": sid, "schema": "orion-m1-gold-0.1", "synthetic": True, "positions": positions, "non_positions": []}
    return text, gold


def entry_for(spec, raw: bytes, text: str, ref: str, holdout=False, gen=1) -> dict:
    labels = [{"label": l, "person": p, "is_author": a} for l, p, a in spec["speakers"]]
    e = {"id": spec["id"], "generation": gen, "title": spec["title"], "author": AUTHOR, "date": spec["date"],
         "date_precision": spec["precision"], "type": spec["type"], "locator": f"synthetic://{spec['id']}",
         "media_hash": "sha256:" + __import__("hashlib").sha256(raw).hexdigest(),
         "rights_basis": {"kind": "author-owned", "reference": ref}, "speakers": labels, "ingestion_status": "pending",
         "transcript": {"pointer": f"transcripts/{spec['id']}.txt", "transcript_hash": tr.sha256_text(tr.canonicalize(text))},
         "holdout": holdout}
    return e


def build() -> dict[Path, str]:
    out: dict[Path, str] = {}
    dump = lambda d: yaml.safe_dump(d, sort_keys=True, allow_unicode=True)
    header = "# Synthetic M1 corpus manifest (generated by scripts/build_m1_corpus.py; do not hand-edit hashes).\n"
    real = []
    for spec in REAL:
        raw = (CORPUS / "transcripts" / f"{spec['id']}.txt").read_bytes()
        real.append(entry_for(spec, raw, raw.decode(), REF_REAL))
    out[CORPUS / "sources.yaml"] = header + dump({"schema_version": "0.1", "sources": real})
    stress_entries = []
    for i, row in enumerate(STRESS):
        text, gold = stress_text(i, row)
        sid = f"src_m1_stress{row[0]}"
        spec = dict(id=sid, title=f"Synthetic stress note {row[0]}: code review turnaround", type="essay", date=row[1],
                    precision=row[2], speakers=[("INES", AUTHOR, True)])
        raw = text.encode()
        out[CORPUS / "stress" / "transcripts" / f"{sid}.txt"] = text
        stress_entries.append(entry_for(spec, raw, text, REF_STRESS))
        out[CORPUS / "stress" / "gold" / f"{sid}.gold.json"] = json.dumps(gold, indent=2, ensure_ascii=False) + "\n"
    out[CORPUS / "stress" / "sources.yaml"] = header + "# SYNTHETIC REPETITION STRESS SET: never evidence for a real pack.\n" + dump(
        {"schema_version": "0.1", "sources": stress_entries})
    out[CORPUS / "stress" / "variants.json"] = json.dumps({
        "schema": "orion-m1-stress-0.1", "topic_key": TOPIC, "idea": "Review pull requests within one business day.",
        "expectation_for_clustering": "all 10 sources x2 mentions cluster into ONE canonical claim; qualifier union has "
        "9 distinct qualifiers; qualifier_variance must be true; a stance without qualifiers (01, 07, and every 'repeat' "
        "mention) must not erase the qualified ones; 07 is stronger (always/no exceptions) and 04 is hedged: merged stance "
        "may not be stronger than the weakest-qualified mention.",
        "variants": [{"source_id": f"src_m1_stress{r[0]}", "date": r[1], "date_precision": r[2], "mode": r[7],
                      "qualifiers": [{"text": q, "kind": k} for q, k, _ in r[4]]} for r in STRESS]}, indent=2) + "\n"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    files = build()
    bad = []
    for p, content in sorted(files.items()):
        if a.check:
            if not p.exists() or p.read_text() != content:
                bad.append(p)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
    for p in bad:
        print("stale:", p.relative_to(ROOT))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
